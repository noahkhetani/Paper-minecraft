"""
Enchantment levels for the item table (Sharpness I-V, Efficiency I-V, Protection I-IV,
Unbreaking I-III).

The game has no per-item enchant data: every enchanted item is its own row in
_BLOCK_DATA_SAVE ("Netherite Sword (Sharpness)"), and effects come either from that row's
stats or from substring checks on its name. So levels are added the same way, as more rows.
This script renames the existing enchanted items to carry a level, appends a row for every
other level combination, and adds the anvil recipes and enchanting-table pools that hand
them out. See docs/systems/crafting-enchanting-trading.md.

Usage:
  python tools/enchant_levels.py --check    # print what would change
  python tools/enchant_levels.py --apply    # write it
  python tools/enchant_levels.py --strip    # undo --apply using the manifest it wrote

No .bak is written: the player build zips every file next to project.json, and --strip
restores the original byte for byte.
"""

import argparse
import itertools
import json
import os
import sys
from dataclasses import dataclass, field

# Enchants that get levels, and their max level.
LEVELLED = {'Sharpness': 5, 'Efficiency': 5, 'Protection': 4, 'Unbreaking': 3}

# Misspellings in the shipped item names.
ALIASES = {'Effiency': 'Efficiency'}

ROMAN = ['I', 'II', 'III', 'IV', 'V']


def to_roman(n):
    return ROMAN[n - 1]


def from_roman(s):
    return ROMAN.index(s) + 1


def parse_name(name):
    """'Netherite Axe (Efficiency II, Mending)' -> ('Netherite Axe', [('Efficiency', 2), ('Mending', None)]).

    A levelled enchant without a numeral parses as level None. Returns None for a name with
    no enchant list."""
    name = str(name)
    if not name.endswith(')') or ' (' not in name:
        return None
    base, inner = name[:-1].split(' (', 1)
    enchants = []
    for part in inner.split(', '):
        words = part.split(' ')
        level = None
        if len(words) > 1 and words[-1] in ROMAN:
            head = ALIASES.get(' '.join(words[:-1]), ' '.join(words[:-1]))
            if head in LEVELLED:
                part, level = head, from_roman(words[-1])
        part = ALIASES.get(part, part)
        enchants.append((part, level))
    return base, enchants


def format_name(base, enchants):
    parts = [e if level is None else f'{e} {to_roman(level)}' for e, level in enchants]
    return f'{base} ({", ".join(parts)})'


# _BLOCK_DATA_SAVE rows are 21 cells; code offset +k is cell k-1.
NAME, TOOL, DAMAGE, DURABILITY, ROOT = 1, 4, 13, 17, 18


def _num(cell):
    return float(cell)


def _fmt(x):
    return str(int(x)) if float(x).is_integer() else str(x)


def apply_level(row, base, enchant, level):
    """Copy of `row` with the stat `enchant` owns set for `level`, measured from `base`."""
    out = list(row)
    if enchant == 'Sharpness':
        out[DAMAGE] = _fmt(_num(base[DAMAGE]) + 0.5 * level + 0.5)
    elif enchant == 'Efficiency':
        tier = str(base[TOOL])
        if len(tier) != 2 or not tier[1].isdigit():
            raise ValueError(f'{base[NAME]!r} has no tool tier digit: {tier!r}')
        # Get Dig Speed reads letter(2, tool): one character, so 9 is the ceiling.
        out[TOOL] = tier[0] + str(min(9, int(tier[1]) + level))
    elif enchant == 'Protection':
        out[DAMAGE] = _fmt(_num(base[DAMAGE]) - level)  # armour is stored negative
    elif enchant == 'Unbreaking':
        out[DURABILITY] = _fmt(_num(base[DURABILITY]) * (level + 1))
    else:
        raise ValueError(f'not a levelled enchant: {enchant}')
    return out


def derive_level(row, base, enchant):
    """The level whose stats `row` has under apply_level's curves, clamped to [1, max]."""
    return max(1, min(LEVELLED[enchant], derive_level_raw(row, base, enchant)))


def derive_level_raw(row, base, enchant):
    if enchant == 'Sharpness':
        level = round(2 * (_num(row[DAMAGE]) - _num(base[DAMAGE])) - 1)
    elif enchant == 'Efficiency':
        level = int(str(row[TOOL])[1]) - int(str(base[TOOL])[1])
    elif enchant == 'Protection':
        level = round(_num(base[DAMAGE]) - _num(row[DAMAGE]))
    elif enchant == 'Unbreaking':
        level = round(_num(row[DURABILITY]) / _num(base[DURABILITY])) - 1
    else:
        raise ValueError(f'not a levelled enchant: {enchant}')
    return level


BOOK = 'Enchanted Book'


@dataclass
class ItemPlan:
    renames: dict = field(default_factory=dict)   # existing id -> new name
    new_rows: list = field(default_factory=list)  # appended rows, ids contiguous from max+1
    by_key: dict = field(default_factory=dict)    # (base, sorted ((enchant, level|None), ...)) -> id
    warnings: list = field(default_factory=list)  # existing items whose stats didn't fit a curve


def item_key(base, enchants):
    return (base, tuple(sorted(enchants)))


def find_base(rows, base_name):
    """The unenchanted item called exactly `base_name`, or None."""
    return next((r for r in rows.values() if r[NAME] == base_name), None)


def plan_items(rows):
    """Work out the renames and new rows. `rows` is {id: row} for _BLOCK_DATA_SAVE; not modified."""
    plan = ItemPlan()
    families = []  # (existing id, base row, enchants with levels resolved)
    for i in sorted(rows):
        parsed = parse_name(rows[i][NAME])
        if not parsed:
            continue
        base_name, enchants = parsed
        if base_name == BOOK:
            resolved = [(e, 1 if e in LEVELLED else None) for e, _ in enchants]
            base = None
        else:
            base = find_base(rows, base_name)
            resolved = []
            for e, lvl in enchants:
                if e in LEVELLED and base is not None:
                    lvl = derive_level(rows[i], base, e)
                    raw = derive_level_raw(rows[i], base, e)
                    if raw != lvl:
                        plan.warnings.append(f'{i} {rows[i][NAME]!r}: {e} stats fit level {raw}, named {lvl}')
                resolved.append((e, lvl))
        k = item_key(base_name, resolved)
        if k in plan.by_key:
            if any(e in LEVELLED for e, _ in resolved):
                plan.warnings.append(f'{i} {rows[i][NAME]!r} duplicates id {plan.by_key[k]}; left as is')
            continue
        plan.by_key[k] = i
        new_name = format_name(base_name, resolved)
        if new_name != rows[i][NAME]:
            plan.renames[i] = new_name
        if any(lvl for _, lvl in resolved):
            families.append((i, base, base_name, resolved))

    next_id = max(rows) + 1
    for i, base, base_name, resolved in families:
        slots = [n for n, (e, lvl) in enumerate(resolved) if lvl is not None]
        ranges = [range(1, LEVELLED[resolved[n][0]] + 1) for n in slots]
        for levels in itertools.product(*ranges):
            combo = list(resolved)
            for n, lvl in zip(slots, levels):
                combo[n] = (combo[n][0], lvl)
            k = item_key(base_name, combo)
            if k in plan.by_key:
                continue
            row = list(rows[i])
            if base is not None:
                for e, lvl in combo:
                    if lvl is not None:
                        row = apply_level(row, base, e, lvl)
            row[0] = row[ROOT] = str(next_id)
            row[NAME] = format_name(base_name, combo)
            plan.by_key[k] = next_id
            plan.new_rows.append(row)
            next_id += 1
    return plan


def _slot(item):
    item = str(item)
    return item if len(item) > 3 else item.rjust(3)


def pattern(a, b):
    """Recipe pattern for `a` and `b` in the anvil's two slots (grid cells 3 and 5). Check Recipe
    shifts the grid up before comparing, so they land in the top row."""
    return _slot(a) + '  #' + _slot(b) + '  #' * 6


def plan_recipes(plan, rows):
    """Anvil (type A) recipes that hand out the levels in `plan`, as 6-cell records."""
    id_name = {int(r[0]): r[NAME] for r in plan.new_rows}
    recs, seen = [], set()

    def add(a, b, product, both_orders=True):
        for x, y in ([(a, b), (b, a)] if both_orders and a != b else [(a, b)]):
            pat = pattern(x, y)
            if pat in seen:
                continue
            seen.add(pat)
            name = plan.renames.get(product) or id_name.get(product) or rows[product][NAME]
            recs.append(['-- LVL ' + name, str(product), '1', pat, 'A', ''])

    for (base_name, enchants), item in plan.by_key.items():
        for n, (e, lvl) in enumerate(enchants):
            if lvl is None or lvl >= LEVELLED[e]:
                continue
            book = plan.by_key[(BOOK, ((e, lvl),))]
            up = list(enchants)
            up[n] = (e, lvl + 1)
            target = plan.by_key.get(item_key(base_name, up))
            if target is None:
                continue
            if base_name == BOOK:
                add(item, item, target)       # two books of the same level
            else:
                add(item, book, target)       # item + matching book

    for (base_name, enchants), item in plan.by_key.items():
        if base_name == BOOK or len(enchants) != 1 or enchants[0][1] is None:
            continue
        base = find_base(rows, base_name)
        if base is not None:
            add(int(base[0]), plan.by_key[(BOOK, enchants)], item)  # book on a plain item

    books = [(k[1][0], i) for k, i in plan.by_key.items() if k[0] == BOOK and len(k[1]) == 1]
    for (base_name, enchants), item in plan.by_key.items():
        if base_name == BOOK:
            continue
        have = {e for e, _ in enchants}
        for (e, lvl), book in books:
            if e in have:
                continue
            target = plan.by_key.get(item_key(base_name, list(enchants) + [(e, lvl)]))
            if target is not None:
                add(item, book, target)       # book adds a second enchant
    return recs


# The six enchanting-table recipes Misc Code re-rolls every frame, by recipe description:
# the item family each pool holds, and the label cell that starts its group in Enchant Data.
TABLE_POOLS = {
    '-- EN Netherite Shovel': 'Netherite Shovel',
    '-- EN Netherite Axe': 'Netherite Axe',
    '-- EN Netherite Sword': 'Netherite Sword',
    '-- EN Netherite Pickaxe': 'Netherite Pickaxe',
    '-- Enchanted Fishing Rod': 'Fishing Rod',
    '--EN mace': 'Mace',
}
POOL_LABELS = {
    '-- EN Netherite Shovel': 'shovel',
    '-- EN Netherite Axe': 'axe',
    '-- EN Netherite Sword': 'sword',
    '-- EN Netherite Pickaxe': 'pickaxe',
    '-- Enchanted Fishing Rod': '-- Fishing Rod',
    '--EN mace': '-Mace',
}
TABLE_MAX_LEVEL = 3


def _is_id(cell):
    return str(cell).isdigit()


def plan_enchant_data(old, plan):
    """New Enchant Data list, and per pool description the 1-based (a, b) for random(a, b).

    Each pool keeps its items and gains their variants with every levelled enchant at
    1..TABLE_MAX_LEVEL; anything above that only comes from the anvil."""
    key_of = {i: k for k, i in plan.by_key.items()}
    label_to_desc = {v: k for k, v in POOL_LABELS.items()}
    data, ranges = [], {}
    n = 0
    while n < len(old):
        cell = old[n]
        data.append(cell)
        n += 1
        desc = label_to_desc.get(cell)
        if desc is None:
            continue
        members = []
        while n < len(old) and _is_id(old[n]):
            members.append(old[n])
            n += 1
        pool = []
        for m in members:
            base_name, enchants = key_of[int(m)]
            slots = [i for i, (e, lvl) in enumerate(enchants) if lvl is not None]
            if not slots:
                pool.append(int(m))
                continue
            for levels in itertools.product(*[range(1, TABLE_MAX_LEVEL + 1)] * len(slots)):
                combo = list(enchants)
                for i, lvl in zip(slots, levels):
                    combo[i] = (combo[i][0], lvl)
                pool.append(plan.by_key[item_key(base_name, combo)])
        pool = list(dict.fromkeys(pool))
        ranges[desc] = (len(data) + 1, len(data) + len(pool))
        # keep the cell type the shipped list used (most ids are numbers, the mace's strings)
        as_str = all(isinstance(m, str) for m in members)
        data.extend(str(i) if as_str else i for i in pool)
    return data, ranges


HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PROJECT = os.path.join(HERE, '..', 'extracted-sb3-file', 'project.json')
DEFAULT_MANIFEST = os.path.join(HERE, 'enchant_levels_manifest.json')
STRIDE = 21
RECIPE_HEADER = 6


def _stage_list(project, name):
    stage = next(t for t in project['targets'] if t['isStage'])
    return next(v for v in stage['lists'].values() if v[0] == name)


def _random_blocks(project):
    """{pool description: the operator_random block that picks from Enchant Data for it}."""
    misc = next(t for t in project['targets'] if t['name'] == 'Misc Code')
    blocks = misc['blocks']
    found = {}
    for b in blocks.values():
        if not isinstance(b, dict) or b.get('opcode') != 'data_replaceitemoflist':
            continue
        if b['fields']['LIST'][0] != '_Recipes':
            continue
        index = blocks.get(b['inputs']['INDEX'][1])
        item = blocks.get(b['inputs']['ITEM'][1])
        if not index or not item or item.get('opcode') != 'data_itemoflist':
            continue
        lookup = blocks.get(index['inputs'].get('NUM1', [None, None])[1])
        if not lookup or lookup.get('opcode') != 'data_itemnumoflist':
            continue
        desc = lookup['inputs']['ITEM'][1][1]
        if desc in TABLE_POOLS:
            found[desc] = blocks[item['inputs']['INDEX'][1]]
    if set(found) != set(TABLE_POOLS):
        raise SystemExit(f'expected the {len(TABLE_POOLS)} re-roll blocks in Misc Code, found {sorted(found)}')
    return found


def misc_code_randoms(project):
    """{pool description: (from, to)} as the literals currently in Misc Code."""
    return {d: (b['inputs']['FROM'][1][1], b['inputs']['TO'][1][1])
            for d, b in _random_blocks(project).items()}


def _block_rows(data):
    # The last row is stored without its trailing '' cell (Tiles' Duplicate Traits adds it
    # before writing the next row), so round up.
    return {i: data[i * STRIDE:(i + 1) * STRIDE] for i in range(1, -(-len(data) // STRIDE))}


def _load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _save(project, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(project, f, ensure_ascii=False)


def build(project):
    rows = _block_rows(_stage_list(project, '_BLOCK_DATA_SAVE')[1])
    plan = plan_items(rows)
    recipes = plan_recipes(plan, rows)
    enchant_data, ranges = plan_enchant_data(_stage_list(project, 'Enchant Data')[1], plan)
    return rows, plan, recipes, enchant_data, ranges


MANIFEST_VERSION = 2

# Output Craft's anvil branch prices the result as (count / dur(input)) * dur(product), which
# is NaN for book + book (both durability 0). These blocks add "and dur_iv is not 0" to that
# branch's condition, so products without durability take the normal count path instead.
GUARD_IDS = ('enchlvl_and', 'enchlvl_not', 'enchlvl_eq')


def _gui(project):
    return next(t for t in project['targets'] if t['name'] == 'gui_invrow')


def _anvil_branch(project):
    """The if/else in gui_invrow::Output Craft that handles the anvil (tile 317 or 1184)."""
    blocks = _gui(project)['blocks']
    defn = next(b for b in blocks.values() if isinstance(b, dict)
                and b.get('opcode') == 'procedures_definition'
                and blocks[b['inputs']['custom_block'][1]]['mutation']['proccode'] == 'Output Craft')
    stack = [defn['next']]
    while stack:
        bid = stack.pop()
        while bid:
            b = blocks[bid]
            for name, inp in b.get('inputs', {}).items():
                if name.startswith('SUBSTACK') and isinstance(inp[1], str):
                    stack.append(inp[1])
            if b['opcode'] == 'control_if_else':
                cond = blocks[b['inputs']['CONDITION'][1]]
                operands = [blocks.get(v[1]) for v in cond.get('inputs', {}).values()
                            if isinstance(v[1], str)]
                if cond['opcode'] == 'operator_or' and '"317"' in json.dumps(operands):
                    return bid
            bid = b.get('next')
    raise SystemExit('could not find the anvil branch in gui_invrow::Output Craft')


def _add_guard(project):
    gui = _gui(project)
    blocks = gui['blocks']
    branch = _anvil_branch(project)
    cond_id = blocks[branch]['inputs']['CONDITION'][1]
    and_id, not_id, eq_id = GUARD_IDS
    dur = next(k for k, v in gui['variables'].items() if v[0] == 'dur_iv')
    common = {'next': None, 'shadow': False, 'topLevel': False, 'fields': {}}
    blocks[and_id] = dict(common, opcode='operator_and', parent=branch,
                          inputs={'OPERAND1': [2, cond_id], 'OPERAND2': [2, not_id]})
    blocks[not_id] = dict(common, opcode='operator_not', parent=and_id,
                          inputs={'OPERAND': [2, eq_id]})
    blocks[eq_id] = dict(common, opcode='operator_equals', parent=not_id,
                         inputs={'OPERAND1': [3, [12, 'dur_iv', dur], [10, '']],
                                 'OPERAND2': [1, [10, '0']]})
    blocks[cond_id]['parent'] = and_id
    blocks[branch]['inputs']['CONDITION'] = [2, and_id]
    return branch, cond_id


def _remove_guard(project, branch, cond_id):
    blocks = _gui(project)['blocks']
    blocks[branch]['inputs']['CONDITION'] = [2, cond_id]
    blocks[cond_id]['parent'] = branch
    for bid in GUARD_IDS:
        del blocks[bid]


def retarget_shipped(recipe_list, recipes):
    """Shipped anvil rows that share a pattern with a generated row, as
    [(product cell, old product, new product)]. Check Recipe takes the first match and the
    shipped rows come first, so without this 'Mending sword + Sharpness I book' would still
    give the old Sharpness V item."""
    wanted = {r[3]: r[1] for r in recipes}
    changes = []
    for n in range(RECIPE_HEADER + 3, len(recipe_list), 6):
        if str(recipe_list[n + 1]).upper() != 'A':
            continue
        new = wanted.get(recipe_list[n])
        if new is not None and str(recipe_list[n - 2]) != new:
            changes.append((n - 2, recipe_list[n - 2], new))
    return changes


def apply(project):
    """Patch `project` in place; returns the manifest needed to undo it."""
    rows, plan, recipes, enchant_data, ranges = build(project)
    block_data = _stage_list(project, '_BLOCK_DATA_SAVE')[1]
    recipe_list = _stage_list(project, '_Recipies_Save')[1]
    enchant_list = _stage_list(project, 'Enchant Data')
    randoms = _random_blocks(project)
    manifest = {
        'version': MANIFEST_VERSION,
        'block_data_len': len(block_data),
        'recipes_len': len(recipe_list),
        'enchant_data': enchant_list[1],
        'names': {str(i): rows[i][NAME] for i in plan.renames},
        'randoms': misc_code_randoms(project),
    }
    for i, name in plan.renames.items():
        block_data[i * STRIDE + NAME] = name
    if plan.new_rows:
        # keep the shipped convention: complete the last row, append, leave the new last row open
        block_data.append('')
        for row in plan.new_rows:
            block_data.extend(row)
        block_data.pop()
    changes = retarget_shipped(recipe_list, recipes)
    for cell, _, new in changes:
        recipe_list[cell] = new
    # Appended, not inserted: Misc Code runs indexOf on the EN descriptions every frame, so
    # anything placed in front of them costs time on every frame.
    for rec in recipes:
        recipe_list.extend(rec)
    enchant_list[1] = enchant_data
    for desc, (a, b) in ranges.items():
        randoms[desc]['inputs']['FROM'][1][1] = str(a)
        randoms[desc]['inputs']['TO'][1][1] = str(b)
    branch, cond_id = _add_guard(project)
    manifest.update({
        'retargeted': [[cell, old, new] for cell, old, new in changes],
        'guard': [branch, cond_id],
        'block_data_applied_len': len(block_data),
        'recipes_applied_len': len(recipe_list),
        'enchant_data_applied': enchant_data,
    })
    return manifest


def check_strippable(project, manifest):
    """Exit unless `project` is exactly what apply() left, so strip can't cut the wrong cells
    after someone has edited the lists."""
    def refuse(why):
        raise SystemExit(f'refusing to strip: {why}')
    if manifest.get('version') != MANIFEST_VERSION:
        refuse(f'manifest version {manifest.get("version")!r}, this script writes {MANIFEST_VERSION}')
    block_data = _stage_list(project, '_BLOCK_DATA_SAVE')[1]
    recipe_list = _stage_list(project, '_Recipies_Save')[1]
    if len(block_data) != manifest['block_data_applied_len']:
        refuse('_BLOCK_DATA_SAVE changed length since --apply')
    if len(recipe_list) != manifest['recipes_applied_len']:
        refuse('_Recipies_Save changed length since --apply')
    if any(not str(recipe_list[n]).startswith('-- LVL ')
           for n in range(manifest['recipes_len'], len(recipe_list), 6)):
        refuse('the appended recipe rows are not all generated ones')
    if any(str(recipe_list[cell]) != new for cell, _, new in manifest['retargeted']):
        refuse('a retargeted shipped recipe was edited since --apply')
    if _stage_list(project, 'Enchant Data')[1] != manifest['enchant_data_applied']:
        refuse('Enchant Data was edited since --apply')
    if any(bid not in _gui(project)['blocks'] for bid in GUARD_IDS):
        refuse('the Output Craft guard blocks are missing')


def strip(project, manifest):
    check_strippable(project, manifest)
    block_data = _stage_list(project, '_BLOCK_DATA_SAVE')[1]
    del block_data[manifest['block_data_len']:]
    for i, name in manifest['names'].items():
        block_data[int(i) * STRIDE + NAME] = name
    recipe_list = _stage_list(project, '_Recipies_Save')[1]
    del recipe_list[manifest['recipes_len']:]
    for cell, old, _ in manifest['retargeted']:
        recipe_list[cell] = old
    _stage_list(project, 'Enchant Data')[1] = manifest['enchant_data']
    randoms = _random_blocks(project)
    for desc, (a, b) in manifest['randoms'].items():
        randoms[desc]['inputs']['FROM'][1][1] = a
        randoms[desc]['inputs']['TO'][1][1] = b
    _remove_guard(project, *manifest['guard'])


def _already_applied(project):
    for name in _stage_list(project, '_BLOCK_DATA_SAVE')[1][1::STRIDE]:
        parsed = parse_name(name)
        if parsed and any(lvl and lvl >= 2 for _, lvl in parsed[1]):
            return True
    return False


def main():
    ap = argparse.ArgumentParser(description='Add enchantment levels to the item table.')
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--strip', action='store_true')
    ap.add_argument('--project', default=DEFAULT_PROJECT)
    ap.add_argument('--manifest', default=DEFAULT_MANIFEST)
    args = ap.parse_args()
    project = _load(args.project)

    if args.strip:
        if not os.path.exists(args.manifest):
            sys.exit(f'no manifest at {args.manifest}; nothing to strip')
        strip(project, _load(args.manifest))
        _save(project, args.project)
        os.remove(args.manifest)
        print('stripped enchant levels')
        return

    if os.path.exists(args.manifest) or _already_applied(project):
        sys.exit('enchant levels are already applied (run --strip first)')
    rows, plan, recipes, enchant_data, ranges = build(project)
    print(f'{len(plan.renames)} renamed, {len(plan.new_rows)} new items, {len(recipes)} anvil recipes')
    for desc, (a, b) in ranges.items():
        print(f'  table pool {desc!r}: random({a}, {b})')
    for w in plan.warnings:
        print('  note:', w)
    if args.check:
        return

    manifest = apply(project)
    _save(project, args.project)
    with open(args.manifest, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print(f'applied; undo with --strip (manifest: {args.manifest})')


if __name__ == '__main__':
    main()
