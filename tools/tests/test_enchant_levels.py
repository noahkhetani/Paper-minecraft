import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from enchant_levels import (  # noqa: E402
    LEVELLED, TABLE_POOLS, apply_level, derive_level, find_base, format_name, from_roman, parse_name,
    misc_code_randoms, pattern, plan_enchant_data, plan_items, plan_recipes, to_roman)

import enchant_levels  # noqa: E402

STRIDE = 21


def _pristine_project():
    """Path to the project as it was before --apply: the real file, or a temp copy with the
    manifest's undo applied when the levels are already in."""
    real = enchant_levels.DEFAULT_PROJECT
    if not os.path.exists(enchant_levels.DEFAULT_MANIFEST):
        return real
    with open(real, encoding='utf-8') as f:
        project = json.load(f)
    with open(enchant_levels.DEFAULT_MANIFEST, encoding='utf-8') as f:
        enchant_levels.strip(project, json.load(f))
    path = os.path.join(tempfile.mkdtemp(), 'project.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(project, f, ensure_ascii=False)
    return path


PROJECT = _pristine_project()
_rows = None


def load_list(name, project=PROJECT):
    with open(project, encoding='utf-8') as f:
        stage = next(t for t in json.load(f)['targets'] if t['isStage'])
    return next(v[1] for v in stage['lists'].values() if v[0] == name)


def load_rows():
    """_BLOCK_DATA_SAVE as {id: 21-cell row}, cell 0 = id, 1 = name (code offset +k = cell k-1)."""
    global _rows
    if _rows is None:
        data = load_list('_BLOCK_DATA_SAVE')
        # the last row is stored without its trailing '' cell, so round up
        _rows = {i: data[i * STRIDE:(i + 1) * STRIDE] for i in range(1, -(-len(data) // STRIDE))}
    return {i: list(r) for i, r in _rows.items()}


BASES = {39: 'Diamond Pickaxe', 62: 'Diamond Shovel', 63: 'Diamond Axe', 522: 'Netherite Pickaxe',
         523: 'Netherite Axe', 543: 'Netherite Sword', 157: 'Diamond Chestplate',
         549: 'Netherite Chestplate'}


class NameTests(unittest.TestCase):
    def test_roman(self):
        self.assertEqual([to_roman(n) for n in range(1, 6)], ['I', 'II', 'III', 'IV', 'V'])
        self.assertEqual([from_roman(s) for s in ['I', 'II', 'III', 'IV', 'V']], [1, 2, 3, 4, 5])

    def test_roundtrip(self):
        for n in ['Netherite Sword (Sharpness V)', 'Netherite Axe (Efficiency II, Mending)',
                  'Diamond Pickaxe (Mending, Silk Touch)', 'Enchanted Book (Protection IV)']:
            self.assertEqual(format_name(*parse_name(n)), n)

    def test_levels_parsed(self):
        self.assertEqual(parse_name('Netherite Axe (Efficiency II, Mending)'),
                         ('Netherite Axe', [('Efficiency', 2), ('Mending', None)]))

    def test_unlevelled_and_alias(self):
        self.assertEqual(parse_name('Netherite Axe (Unbreaking, Effiency)'),
                         ('Netherite Axe', [('Unbreaking', None), ('Efficiency', None)]))
        self.assertIsNone(parse_name('Netherite Sword'))

    def test_numeral_only_on_levelled_enchants(self):
        # 'Wind Burst' and 'Mending' aren't levelled in phase 1, so a trailing word stays put
        self.assertEqual(parse_name('Mace (Wind Burst)'), ('Mace', [('Wind Burst', None)]))

    def test_name_checks_survive(self):
        # substrings the game's blocks test with Scratch's case-insensitive contains
        for name, needle in [('Netherite Pickaxe (Efficiency III, Silk Touch)', 'silk touch'),
                             ('Netherite Pickaxe (Efficiency II, Fortune)', 'fortune'),
                             ('Netherite Sword (Sharpness IV, Mending)', 'mending')]:
            self.assertIn(needle, format_name(*parse_name(name)).lower())


class CurveTests(unittest.TestCase):
    def setUp(self):
        self.r = load_rows()
        for i, name in BASES.items():
            self.assertEqual(self.r[i][1], name)

    def test_derive_existing(self):
        r = self.r
        self.assertEqual(derive_level(r[544], r[543], 'Sharpness'), 5)   # 8 -> 11
        self.assertEqual(derive_level(r[540], r[523], 'Sharpness'), 3)   # 10 -> 12
        self.assertEqual(derive_level(r[435], r[63], 'Sharpness'), 1)    # 9 -> 8, below base: clamped
        self.assertEqual(derive_level(r[524], r[522], 'Efficiency'), 2)  # P5 -> P7
        self.assertEqual(derive_level(r[440], r[62], 'Efficiency'), 1)   # S3 -> S4
        self.assertEqual(derive_level(r[552], r[549], 'Protection'), 1)  # -8 -> -9
        self.assertEqual(derive_level(r[331], r[157], 'Protection'), 2)  # -8 -> -10
        self.assertEqual(derive_level(r[945], r[522], 'Unbreaking'), 3)  # 2030 -> 8000

    def test_apply_curves(self):
        r = self.r
        self.assertEqual(apply_level(r[543], r[543], 'Sharpness', 1)[13], '9')
        self.assertEqual(apply_level(r[543], r[543], 'Sharpness', 2)[13], '9.5')
        self.assertEqual(apply_level(r[522], r[522], 'Efficiency', 5)[4], 'P9')  # capped
        self.assertEqual(apply_level(r[157], r[157], 'Protection', 4)[13], '-12')
        self.assertEqual(apply_level(r[522], r[522], 'Unbreaking', 1)[17], '4060')

    def test_apply_is_against_base_not_cumulative(self):
        r = self.r
        # applying to an already-enchanted row uses the base's stat, not the row's
        self.assertEqual(apply_level(r[544], r[543], 'Sharpness', 1)[13], '9')

    def test_apply_touches_only_its_field(self):
        r = self.r
        out = apply_level(r[544], r[543], 'Sharpness', 2)
        self.assertEqual(out[:13] + out[14:], r[544][:13] + r[544][14:])
        self.assertEqual(r[544][13], '11')  # input not mutated

    def test_efficiency_digit_never_exceeds_9(self):
        r = self.r
        for base_id in (522, 39, 62, 63, 523):
            for lvl in range(1, 6):
                tier = apply_level(r[base_id], r[base_id], 'Efficiency', lvl)[4]
                self.assertTrue(len(tier) == 2 and tier[1].isdigit() and int(tier[1]) <= 9, tier)


def key(base, *enchants):
    return (base, tuple(sorted(enchants)))


class ItemPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_rows()
        cls.before = copy.deepcopy(cls.rows)
        cls.p = plan_items(cls.rows)

    def test_find_base(self):
        self.assertEqual(find_base(self.rows, 'Netherite Sword')[0], '543')

    def test_existing_rows_untouched_except_name(self):
        self.assertEqual(self.rows, self.before)                  # input not mutated
        self.assertTrue(all(i <= 1903 for i in self.p.renames))  # renames only touch existing ids
        self.assertIn(544, self.p.renames)
        self.assertIn(313, self.p.renames)

    def test_netherite_sword_family(self):
        p = self.p
        self.assertEqual(p.renames[544], 'Netherite Sword (Sharpness V)')
        self.assertEqual(p.renames[546], 'Netherite Sword (Sharpness V, Mending)')
        self.assertEqual(len([k for k in p.by_key if k[0] == 'Netherite Sword']), 11)  # 5 + 5 + Mending
        self.assertEqual(p.by_key[key('Netherite Sword', ('Sharpness', 5))], 544)
        self.assertEqual(p.by_key[key('Netherite Sword', ('Mending', None))], 545)

    def test_variant_row_contents(self):
        p = self.p
        new = {int(r[0]): r for r in p.new_rows}
        s2 = new[p.by_key[key('Netherite Sword', ('Sharpness', 2))]]
        self.assertEqual(s2[1], 'Netherite Sword (Sharpness II)')
        self.assertEqual(s2[13], '9.5')
        self.assertEqual(s2[15:17], self.rows[544][15:17])  # sprites copied from the existing variant
        eu = new[p.by_key[key('Netherite Pickaxe', ('Efficiency', 4), ('Unbreaking', 2))]]
        self.assertEqual((eu[4], eu[17]), ('P9', '6090'))

    def test_books(self):
        p = self.p
        self.assertEqual(p.renames[313], 'Enchanted Book (Sharpness I)')
        self.assertEqual(p.renames[845], 'Enchanted Book (Unbreaking I)')
        self.assertNotIn(326, p.renames)  # Mending has no levels
        for e, top in [('Sharpness', 5), ('Efficiency', 5), ('Protection', 4), ('Unbreaking', 3)]:
            for lvl in range(1, top + 1):
                self.assertIn(key('Enchanted Book', (e, lvl)), p.by_key)

    def test_ids_and_roots(self):
        ids = [int(r[0]) for r in self.p.new_rows]
        self.assertEqual(ids, list(range(1904, 1904 + len(ids))))
        self.assertTrue(all(r[18] == r[0] for r in self.p.new_rows))
        self.assertTrue(200 <= len(ids) <= 260, len(ids))

    def test_names_unique(self):
        names = [r[1] for i, r in self.rows.items() if i not in self.p.renames]
        names += list(self.p.renames.values()) + [r[1] for r in self.p.new_rows]
        enchanted = [n for n in names
                     if parse_name(n) and any(e in LEVELLED for e, _ in parse_name(n)[1])]
        dupes = {n for n in enchanted if enchanted.count(n) > 1}
        self.assertEqual(dupes, set())


def name_of(plan, rows, i):
    new = {int(r[0]): r[1] for r in plan.new_rows}
    return plan.renames.get(i) or new.get(i) or rows[i][1]


class RecipeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_rows()
        cls.p = plan_items(cls.rows)
        cls.recs = plan_recipes(cls.p, cls.rows)

    def test_pattern(self):
        self.assertEqual(pattern(313, 544), '313  #544  #  #  #  #  #  #')
        self.assertEqual(pattern(1903, 39), '1903  # 39  #  #  #  #  #  #')

    def test_record_shape(self):
        for r in self.recs:
            self.assertEqual(len(r), 6)
            self.assertTrue(r[0].startswith('-- LVL '))
            self.assertEqual((r[2], r[4], r[5]), ('1', 'A', ''))
        # level-ups, book merges, book on plain item, and adding a second enchant
        self.assertTrue(1300 <= len(self.recs) <= 1700, len(self.recs))

    def test_level_up_recipe_exists(self):
        p, recs = self.p, self.recs
        s2 = p.by_key[key('Netherite Sword', ('Sharpness', 2))]
        s3 = p.by_key[key('Netherite Sword', ('Sharpness', 3))]
        b2 = p.by_key[key('Enchanted Book', ('Sharpness', 2))]
        self.assertIn(['-- LVL Netherite Sword (Sharpness III)', str(s3), '1', pattern(s2, b2), 'A', ''], recs)
        self.assertIn(pattern(b2, s2), [r[3] for r in recs if r[1] == str(s3)])

    def test_book_combining(self):
        p = self.p
        b4 = p.by_key[key('Enchanted Book', ('Sharpness', 4))]
        b5 = p.by_key[key('Enchanted Book', ('Sharpness', 5))]
        self.assertIn([str(b5), pattern(b4, b4)], [[r[1], r[3]] for r in self.recs])
        self.assertNotIn(pattern(b5, b5), [r[3] for r in self.recs])  # nothing past max

    def test_book_on_plain_item(self):
        p = self.p
        b3 = p.by_key[key('Enchanted Book', ('Protection', 3))]
        out = p.by_key[key('Netherite Chestplate', ('Protection', 3))]
        self.assertIn([str(out), pattern(549, b3)], [[r[1], r[3]] for r in self.recs])

    def test_mending_kept_when_levelling(self):
        p = self.p
        src = p.by_key[key('Netherite Sword', ('Mending', None), ('Sharpness', 1))]
        b1 = p.by_key[key('Enchanted Book', ('Sharpness', 1))]
        out = [r[1] for r in self.recs if r[3] == pattern(src, b1)]
        self.assertEqual(out, [str(p.by_key[key('Netherite Sword', ('Mending', None), ('Sharpness', 2))])])

    def test_add_enchant_to_levelled_item(self):
        # review #3: a levelled item can still take Mending
        p = self.p
        src = p.by_key[key('Diamond Sword', ('Sharpness', 2))]
        out = p.by_key[key('Diamond Sword', ('Mending', None), ('Sharpness', 2))]
        self.assertIn([str(out), pattern(src, 326)], [[r[1], r[3]] for r in self.recs])
        self.assertIn([str(out), pattern(326, src)], [[r[1], r[3]] for r in self.recs])

    def test_add_levelled_enchant_to_mending_item(self):
        # review #2: Mending item + Sharpness I book gives Sharpness I, not the shipped V
        p = self.p
        out = p.by_key[key('Diamond Sword', ('Mending', None), ('Sharpness', 1))]
        self.assertIn([str(out), pattern(329, 313)], [[r[1], r[3]] for r in self.recs])

    def test_table_ranges_point_at_their_family(self):
        data, ranges = plan_enchant_data(load_list('Enchant Data'), self.p)
        self.assertEqual(set(ranges), set(TABLE_POOLS))
        for desc, family in TABLE_POOLS.items():
            a, b = ranges[desc]
            self.assertLessEqual(a, b)
            for v in data[a - 1:b]:
                base, ench = parse_name(name_of(self.p, self.rows, int(v)))
                self.assertEqual(base, family, desc)
                self.assertTrue(all(lvl is None or lvl <= 3 for _, lvl in ench), v)

    def test_table_sword_pool_levels(self):
        data, ranges = plan_enchant_data(load_list('Enchant Data'), self.p)
        a, b = ranges['-- EN Netherite Sword']
        names = sorted(name_of(self.p, self.rows, int(v)) for v in data[a - 1:b])
        self.assertIn('Netherite Sword (Mending)', names)
        self.assertIn('Netherite Sword (Sharpness III, Mending)', names)
        self.assertNotIn('Netherite Sword (Sharpness IV)', names)
        self.assertEqual(len(names), 7)  # Sharpness I-III, Sharpness I-III + Mending, Mending

    def test_non_pool_groups_unchanged(self):
        old = load_list('Enchant Data')
        data, _ = plan_enchant_data(old, self.p)
        self.assertEqual(data[:2], old[:2])            # 'Bow', 355
        self.assertEqual(data[-3:], old[-3:])          # '-Mace', 1668, 1723 (no levelled enchants)
        i = data.index('Ancient City ')
        self.assertEqual(data[i:i + 6], old[old.index('Ancient City '):old.index('Ancient City ') + 6])


TOOL = os.path.join(os.path.dirname(__file__), '..', 'enchant_levels.py')


def run_cli(d, *args, check=True):
    proj = os.path.join(d, 'project.json')
    cmd = [sys.executable, TOOL, *args, '--project', proj, '--manifest', os.path.join(d, 'manifest.json')]
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.proj = os.path.join(self.d, 'project.json')
        shutil.copy(PROJECT, self.proj)

    def tearDown(self):
        shutil.rmtree(self.d)

    def read(self):
        with open(self.proj, 'rb') as f:
            return f.read()

    def test_check_writes_nothing(self):
        before = self.read()
        out = run_cli(self.d, '--check').stdout
        self.assertIn('239 new items', out)
        self.assertEqual(self.read(), before)

    def test_apply_strip_roundtrip(self):
        before = self.read()
        run_cli(self.d, '--apply')
        self.assertNotEqual(self.read(), before)
        self.assertTrue(os.path.exists(os.path.join(self.d, 'manifest.json')))
        run_cli(self.d, '--strip')
        self.assertEqual(self.read(), before)
        self.assertFalse(os.path.exists(os.path.join(self.d, 'manifest.json')))

    def test_apply_twice_refused(self):
        run_cli(self.d, '--apply')
        after = self.read()
        self.assertNotEqual(run_cli(self.d, '--apply', check=False).returncode, 0)
        self.assertEqual(self.read(), after)

    def test_applied_lists(self):
        run_cli(self.d, '--apply')
        data = load_list('_BLOCK_DATA_SAVE', self.proj)
        # same convention as the shipped list: last row has no trailing '' (mods add it)
        self.assertEqual(len(data), (1904 + 239) * STRIDE - 1)
        self.assertEqual(data[544 * STRIDE + 1], 'Netherite Sword (Sharpness V)')
        self.assertEqual(data[1903 * STRIDE + 1], 'Netherite Horse Armor')
        for i in (1904, 1904 + 238):
            self.assertEqual(data[i * STRIDE], str(i))
            self.assertEqual(data[i * STRIDE + 18], str(i))
        self.assertEqual(data[1903 * STRIDE + 20], '')
        recipes = load_list('_Recipies_Save', self.proj)
        self.assertEqual(len(recipes) % 6, 0)
        self.assertIn('-- LVL Netherite Sword (Sharpness III)', recipes)

    def test_generated_recipes_win_over_old_ones(self):
        # Check Recipe takes the first match, so the levels must come before the shipped
        # 'book + plain item -> enchanted item' rows or slot order changes the result.
        run_cli(self.d, '--apply')
        recipes = load_list('_Recipies_Save', self.proj)
        data = load_list('_BLOCK_DATA_SAVE', self.proj)
        names = {int(data[i]): data[i + 1] for i in range(STRIDE, len(data), STRIDE)}

        def first(pat):
            for n in range(9, len(recipes), 6):  # pattern cells, as Check Recipe walks them
                if recipes[n] == pat and recipes[n + 1] == 'A':
                    return names[int(recipes[n - 2])]
        b1 = next(i for i, n in names.items() if n == 'Enchanted Book (Sharpness I)')
        self.assertEqual(first(pattern(543, b1)), 'Netherite Sword (Sharpness I)')
        self.assertEqual(first(pattern(b1, 543)), 'Netherite Sword (Sharpness I)')

    def test_shipped_conflicts_retargeted(self):
        # review #2: shipped 'Diamond Sword (Mending) + Sharpness book' row gave Sharpness V
        run_cli(self.d, '--apply')
        recipes = load_list('_Recipies_Save', self.proj)
        data = load_list('_BLOCK_DATA_SAVE', self.proj)
        names = {int(data[i]): data[i + 1] for i in range(STRIDE, len(data), STRIDE)}
        firsts = [names[int(recipes[n - 2])] for n in range(9, len(recipes), 6)
                  if recipes[n] == pattern(329, 313) and recipes[n + 1] == 'A']
        self.assertEqual(firsts[0], 'Diamond Sword (Sharpness I, Mending)')

    def test_table_descriptions_stay_put(self):
        # review #4: Misc Code runs indexOf on these every frame; inserting in front slows it
        before = load_list('_Recipies_Save', self.proj)
        run_cli(self.d, '--apply')
        after = load_list('_Recipies_Save', self.proj)
        for desc in TABLE_POOLS:
            self.assertEqual(after.index(desc), before.index(desc), desc)

    def test_output_craft_guard(self):
        # review #1: anvil output count is (count / dur(input)) * dur(product), NaN for book + book.
        # Products with no durability must take the normal count path instead.
        run_cli(self.d, '--apply')
        with open(self.proj, encoding='utf-8') as f:
            project = json.load(f)
        blocks = next(t for t in project['targets'] if t['name'] == 'gui_invrow')['blocks']
        cond = blocks[blocks['+%']['inputs']['CONDITION'][1]]
        self.assertEqual(cond['opcode'], 'operator_and')
        self.assertEqual(blocks[cond['inputs']['OPERAND1'][1]]['opcode'], 'operator_or')
        neg = blocks[cond['inputs']['OPERAND2'][1]]
        eq = blocks[neg['inputs']['OPERAND'][1]]
        self.assertEqual((neg['opcode'], eq['opcode']), ('operator_not', 'operator_equals'))
        self.assertEqual(eq['inputs']['OPERAND1'][1][1:], ['dur_iv', 'We'])
        self.assertEqual(eq['inputs']['OPERAND2'][1], [10, '0'])

    def test_strip_refuses_after_later_edit(self):
        # review #5: a recipe added after --apply made strip cut shipped rows
        run_cli(self.d, '--apply')
        with open(self.proj, encoding='utf-8') as f:
            project = json.load(f)
        stage = next(t for t in project['targets'] if t['isStage'])
        rl = next(v for v in stage['lists'].values() if v[0] == '_Recipies_Save')
        rl[1].extend(['-- hand added', '59', '1', '  8  #  #  #  #  #  #  #  #', 'N', ''])
        with open(self.proj, 'w', encoding='utf-8') as f:
            json.dump(project, f, ensure_ascii=False)
        edited = self.read()
        self.assertNotEqual(run_cli(self.d, '--strip', check=False).returncode, 0)
        self.assertEqual(self.read(), edited)

    def test_strip_refuses_unknown_manifest_version(self):
        run_cli(self.d, '--apply')
        mpath = os.path.join(self.d, 'manifest.json')
        with open(mpath, encoding='utf-8') as f:
            m = json.load(f)
        m.pop('version', None)
        with open(mpath, 'w', encoding='utf-8') as f:
            json.dump(m, f)
        applied = self.read()
        self.assertNotEqual(run_cli(self.d, '--strip', check=False).returncode, 0)
        self.assertEqual(self.read(), applied)

    def test_misc_code_literals(self):
        run_cli(self.d, '--apply')
        with open(self.proj, encoding='utf-8') as f:
            ranges = {d: (int(a), int(b)) for d, (a, b) in misc_code_randoms(json.load(f)).items()}
        data = load_list('Enchant Data', self.proj)
        self.assertEqual(len(ranges), 6)
        self.assertEqual(ranges['-- EN Netherite Sword'], (28, 34))
        self.assertTrue(all(1 <= a <= b <= len(data) for a, b in ranges.values()))


if __name__ == '__main__':
    unittest.main()
