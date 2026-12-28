# Crafting, enchanting, brewing and trading (gui_invrow)

Every workstation in the game shares one matcher. Crafting tables, anvils, smithing tables,
the enchanting table, the brewing stand, the cartography table and villager trading all go
through `gui_invrow::Check Recipe %n` against a single recipe list. The station only changes
which recipe types are allowed and how the output is priced.

Read from `Check Recipe`, `Append %s`, `Register Shapeless`, `Register Villager Trade`,
`Output Craft`, `remove Craft %n`, `Change Mode %s %b`, `Misc Code`'s `animate` handler and
`Mobs::Add Villager Trades`. The matching behaviour below was checked by calling the real
`Check Recipe` block inside the running VM (see [Testing recipes](#testing-recipes)), not
just read off the decompiler.

## The recipe list

`_Recipies_Save` (Stage, 5,892 cells) is copied into `_Recipes` by
`Menu::Switch Lists (MODS)` when a world loads. Mods append more rows at runtime through
`Tiles::Add Recipe`. Records are 6 cells (one is a blank separator) after a 6-cell header:

| cell | contents | example |
|---|---|---|
| 1 | description, only for humans | `-- EN Netherite Sword` |
| 2 | product item id | `544` |
| 3 | quantity made | `1` |
| 4 | pattern: 9 slots, each id right-padded to 3 chars, `#` = empty | `695543  #  #  #  #  #  #  #` |
| 5 | type | `EN` |
| 6 | blank | |

`Check Recipe` walks the list with `x2 = 10, 16, 22, …`, so `@_Recipes[x2]` is a pattern and
`@_Recipes[x2+1]` is its type. **The first matching recipe wins.**

Types (981 records in the shipped list):

| type | count | where it matches |
|---|---|---|
| `N` | 313 | crafting table / inventory grid; compares by *root* item id |
| `L` | 266 | same, but compares exact item ids only (used where root ids would collide, e.g. plank types) |
| `S` | 156 | shapeless, exact ids |
| `A` | 124 | anvil (317) or damaged anvil (1184) |
| `M` | 33 | smithing table (458) |
| `BW` | 22 | brewing stand (always shapeless, see below) |
| `EN` | 21 | enchanting table (696) |
| `CT` | 1 | cartography table (747) |
| `V1`…`V45` | 45 | villager trades; the pattern is `cost-id-count`, e.g. `272-1` |

Type tests use Scratch's `contains`, which is a case-insensitive substring check. So the
lowercase `n` / `s` / `l` rows behave like their uppercase versions, and any type containing
an `S` is treated as shapeless.

## How the grid becomes a string

`Append %s` builds two strings from the 3×3 grid (`_INV[81…98]`, item/count pairs). Grid
cells are numbered 0–8, left to right, top to bottom; cell `i` is `_INV[2i+81]` (item) and
`_INV[2i+82]` (count).

- `match` uses each item's **root id** (`_BLOCK_DATA[id*21 + 19]`), so every log or
  every colour of wool can share one `N` recipe.
- `bmatch` uses the **exact id**. `L`, shapeless and brewing recipes compare against this.

Before building the strings, the grid is trimmed: `x` = leftmost occupied column, `y` =
topmost occupied row. Empty rows above the shape are dropped and padded at the bottom.

Then it tries two passes:

1. `dir = 1`: each row is cells `x…2`, then `x` empties. A plain left-aligned copy.
2. `dir = -1` (only if pass 1 found nothing): each row is cells `x…2` **reversed**, then `x`
   empties.

Pass 2 is meant to be the mirror image, but it only reverses the occupied part of the row.
When `x = 0` that's a true mirror. When `x = 1` it puts the item one column in, so a lone item
in the middle column becomes `  #453  #`. That accident is why the 70-odd recipes stored
one column to the right (`  #453  #  …`) still work. Raw Iron, the Spyglass, Soul Torches
and the copper tools all match through pass 2.

The side effect: **a recipe stored with column 1 empty only matches when placed mirrored.**
Packed Mud is stored as mud then wheat, but you have to put the wheat on the left. Every
`EN` recipe ends up wanting the lapis on the left of the item (see below).

Nothing equivalent happens vertically. A recipe stored with an empty top row can never
match.

## Output — `Output Craft`

- `CraftMul` = the smallest stack on the grid. Output count = `quantity × CraftMul`, reduced
  by `quantity` until it fits under the stack limit. The output slot shows the
  craft-everything amount.
- Items with durability (`_BLOCK_DATA[+18] > 0`) come out at full durability, stored in the
  count field.
- **Anvil:** the result keeps the input tool's wear ratio:
  `outDurability = inputRemaining / inputMax × outputMax`, reading the tool from grid cell 3
  or 5.
- **Smithing table:** same rule, reading the tool from the centre cell.
- Any recipe whose `match` contains `310` (Shears) always outputs 1.
- The grindstone (575) never gets an output from here; `Output Craft` skips it.

## Paying for it — `remove Craft %n`

Taking the output consumes one of each ingredient per craft, with these exceptions:

- Anvil and grindstone clear the whole grid.
- Smithing keeps everything except the ingredients, decrementing Netherite Ingot (520),
  the Netherite Smithing Template (590) and the Enderite mod equivalents by one.
- Milk Bucket gives back a Bucket; Honey Bottle gives back a Bottle. A short list of items
  is always removed whole (Fishing Rod, Warped Fungus on a Stick, Bow, the four leather
  armour pieces, Turtle Shell), and so is any item with durability on the enchanting table.
- **Anvil:** each use has a 1-in-9 chance to degrade it: Anvil (317) → Damaged Anvil (1184)
  → Air. There's no "chipped" stage. The anvil screen only accepts input at XP level 2+
  (otherwise it shows the `Anvil NO` costume), and each anvil craft costs one level
  (`gameMode == "av"`).
- **Enchanting table:** costs one XP level, but only if you're above level 1. At level 0 or 1
  it's free.
- Advancements fire from here: 9 (anvil), 17 and 74 (trading), 86 (brewing).

## Enchanting

There are no bookshelves. Enchanted gear is a set of separate item ids
(`Netherite Sword (Sharpness III)`, `Netherite Pickaxe (Fortune, Mending)`, …), and the
enchanting table is just the matcher with type `EN`: **lapis (695) + item → enchanted
item**.

The randomness comes from `Misc Code`. Every frame its `animate` handler overwrites the
product of six `EN` recipes with a random pick from `Enchant Data`:

| recipe description | `Enchant Data` range | possible results |
|---|---|---|
| `-- EN Netherite Shovel` | 4–10 | Efficiency I–III, with or without Mending; Mending alone |
| `-- EN Netherite Axe` | 12–26 | Sharpness I–III (± Mending), Efficiency I–III + Sharpness I–III |
| `-- EN Netherite Sword` | 28–34 | Sharpness I–III, with or without Mending; Mending alone |
| `-- EN Netherite Pickaxe` | 36–49 | Mending, Silk Touch, Fortune and their combos, Efficiency I–III with each |
| `-- Enchanted Fishing Rod` | 71–73 | Luck of the Sea / Lure / both |
| `--EN mace` | 75–76 | Density / Wind Burst |

These ranges are written by `tools/enchant_levels.py` (see below). The roll you get
depends on the frame the output is computed. Every other `EN` recipe (bow, armour, diamond
tools, elytra, trident) always gives the same item. The recipe is found by `indexOf` on its
description, so **renaming a description breaks the re-roll**.

Placement: the lapis has to be on the **left**. Swords, axes, shovels, pickaxes and the bow
are stored lapis-first, so pass 1 matches them. Armour, diamond tools, the fishing rod,
trident and mace are stored item-first one column in, so only pass 2 matches them, which
also needs lapis on the left.

`Enchant Data` also carries unused groups (`chestplate`, `hemet`, `legigngs`, `Ancient
City`, the diamond armour). The `legigngs` entry points at 533, which is actually
*Netherite Axe (Efficiency II)*.

Anvil (`A`) recipes are book + item, e.g. `Enchanted Book (Mending)` + `Netherite Sword` →
`Netherite Sword (Mending)`. Combining two single-enchant items into a double is also an
anvil recipe. `_Enchanted_Booklist` (19 books) is only used for loot tables, not crafting.

### Enchant levels

Sharpness (I–V), Efficiency (I–V), Protection (I–IV) and Unbreaking (I–III) have levels.
They're generated by [`tools/enchant_levels.py`](../../tools/enchant_levels.py), which
works the same way the game always has: one item row per combination.

- **Stats per level,** measured from the plain item:
  - Sharpness: damage + 0.5 × level + 0.5 (Minecraft's curve).
  - Efficiency: tool tier digit + level, capped at 9. `Get Dig Speed` reads the tier with
    `letter(2, …)`, a single character, so Netherite Efficiency V digs no faster than IV.
  - Protection: armour value − level (armour is stored negative).
  - Unbreaking: durability × (level + 1).
- **The shipped enchanted items kept their ids and stats** and were renamed to the level
  their stats match. Netherite Sword (Sharpness) did 11 damage on an 8-damage sword, which
  is Sharpness V. A handful didn't fit any level (Diamond Axe Sharpness does *less* damage
  than a plain Diamond Axe; several Netherite Boots/Helmet Protection rows have unchanged
  armour). They're named level I and keep their stats. `--check` lists them.
- **Generated rows** (ids 1904–2142) copy the shipped variant's sprites and flags, so the
  glint carries over. Their root id is their own id.
- **Getting levels:**
  - Enchanting table: levels I–III (the pools above).
  - Anvil, with the two items in cells 3 and 5, either order:
    - two books of the same level → the next level;
    - an item with an enchant at level L + a book of that enchant at L → the item at L+1,
      other enchants kept;
    - a book at level L + the plain item → the single-enchant item at L;
    - a book for an enchant the item doesn't have yet → the item with that enchant added,
      when that combination exists (Sharpness II sword + Mending book → Sharpness II,
      Mending).
  - Books at levels II and up only come from combining.
- **Recipe order matters.** `Check Recipe` takes the first match. The 1,513 generated
  anvil rows are appended to `_Recipies_Save`, and the 29 shipped anvil rows that share a
  pattern with one of them have their product repointed to the levelled item. Without that,
  Diamond Sword (Mending) + Sharpness I book still gave Sharpness V. Appending rather than
  inserting at the front matters for speed: `Misc Code` runs `indexOf` on the `EN`
  descriptions every frame, and rows in front of them made that about 1.4 ms slower.
- **One block edit.** `Output Craft` prices anvil output as
  `count / durability(input) × durability(product)`, which is NaN when neither has
  durability (two books). The generator adds `and dur_iv ≠ 0` to that branch's condition,
  so those products use the normal count path and come out as 1. This also fixes shipped
  combos like Bow (Power) + Infinity book, which used to output a count of 0.
- **Mods:** mods add their items after the vanilla rows, with id = list length, so the 239
  new rows moved every mod item id up by 239. A world saved with mod items before this
  change will show the wrong items for them.
- **Not levelled yet:** Power, Fortune, Feather Falling, Looting, Lure, Luck of the Sea.
  Those are name checks with a fixed effect (`contains(name, "power")` → `BowPull += 1`),
  so levelling them needs new block logic, not more rows.

Re-running: `python tools/enchant_levels.py --strip` restores `project.json` byte for byte
from `tools/enchant_levels_manifest.json`; edit the script, then `--apply` again. Strip
refuses to run if the lists or the guard blocks changed since `--apply`, or if the manifest
was written by a different version of the script. Run it before hand-editing recipes or
`Enchant Data`, not after. Tests: `python -m unittest discover -s tools/tests`.

## Brewing

The brewing stand (costume 13) sends **every** recipe through the shapeless matcher,
whatever its type. That has two consequences:

- Any recipe works in the brewing stand if the ingredients are on the grid, in any shape.
  A log on the grid gives planks.
- `Register Shapeless` cuts `bmatch` and the pattern into fixed 3-character chunks, then
  checks one multiset against the other. A 4-digit id (anything ≥ 1000) shifts every chunk
  after it, so the comparison only works when the grid string lines up exactly with the stored
  one. Potions of Leaping (1199), Turtle Master (1327) and Decay (1598) don't brew at their
  stored positions. They do brew shifted into the left column: Awkward Potion in cell 0, the
  rabbit's foot or turtle shell in cell 1, blaze powder in cell 3 (Decay wants the
  Regeneration potion in cell 0 instead). Slowness is stored in four different orderings,
  presumably to get around this, and the two orderings that aren't stored don't brew.

The `tileUnderCursor == 1172` (brewing stand) branch that checks for type `BWS` is never
reached, because costume 13 is always handled by the shapeless branch first. No `BWS` recipes
exist anyway.

## Villager trading

Trades are recipes `V1`…`V45` with pattern `costId-costCount`. Professions get a fixed
range when the villager spawns (`Mobs::Spawn Mob At` → `Add Villager Trades`), which picks
3 distinct numbers from it and stores them as `"a-b-c-"` in `@_MOB[mob + 20]`:

| mob type | profession | trades |
|---|---|---|
| 7 | generic villager | V1–V9 |
| 23 | farmer | V10–V18 |
| 33 | blacksmith | V19–V27 |
| 51 | wandering trader | V28–V44 |

V45 (1 emerald → Prismarine Shards) sits outside every range, so no villager offers it.

Opening a villager copies that string into `currentVillagerTrade`; the `Villager Trading`
sprite splits it with `Read Trade` and shows three buttons. Clicking one sets
`itemTrading`. `Check Recipe` then only looks at the `V` recipe whose number equals
`itemTrading`, and `Register Villager Trade` checks the payment in grid cell 5:
`CraftMul = floor(count / costCount)`, so you can buy in bulk up to the stack limit.

There are no levels, no XP, no restocking and no price changes. Trades never lock.

## Known dead or broken entries

Found by sweeping every positional recipe through the real matcher:

- **Blue Harness** (1809): pattern starts with an empty row. Can't be crafted.
- **Weathered Copper Bulb** (1498): `match` compares root ids, and the plain Copper Bulb
  recipe earlier in the list matches first. Always gives a Copper Bulb.
- `--Wooden Spear` with pattern ending `#24`: the last id isn't padded. Harmless, the other
  plank variants work.
- One `--NP E` anvil row has an empty pattern. Harmless duplicate.
- `Netherite Axe (Unbreaking, Sharpness` (954) is missing its closing bracket, so the
  enchant-level generator skips it.
- **Leaping / Turtle Master / Decay** potions only brew in one shifted layout; see
  [Brewing](#brewing).

Another 30 recipes (most `EN` armour/diamond-tool rows, Packed Mud, Andesite, Granite,
Diorite, Leather, the map, and so on) work, but only mirrored. The sweep tool prints the
working layout for each.

## Fix cookbook

- **Add a crafting recipe:** append 6 cells to `_Recipies_Save` (desc, product, qty,
  pattern, type, blank). Store the pattern **left-aligned and top-aligned** so pass 1
  matches it the way it looks. Ids ≥ 1000 take 4 characters with no padding.
- **Add an enchant option:** add the item id to the right group in `Enchant Data` and widen
  the `random(a, b)` range for that tool in `Misc Code`'s `animate` handler. To make an
  enchant fixed, add an `EN` row and don't touch `Misc Code`.
- **Change enchant level curves or add a levelled enchant:** edit `LEVELLED` and
  `apply_level` / `derive_level` in `tools/enchant_levels.py`, then `--strip` and `--apply`.
- **Arbitrary enchant combinations on one item:** not a data change. Each enchanted item
  is its own id with its own `_BLOCK_DATA` row, so free-form stacking needs a per-item
  data model.
- **Villager levels / restocking:** trades live in `@_MOB[mob + 20]` as a plain string.
  Levels would need another mob field and a way to append to that string.
- **Change what a profession sells:** edit the `V` rows, or the `(start, end)` ranges
  in `Mobs::Spawn Mob At`.
- **Fix the brewing 4-digit bug:** in `Register Shapeless`, split on the padded token
  boundaries `Append` writes instead of fixed 3-char slices, or pad every id to 4 chars in
  both `Append` and the stored patterns.
- **XP cost of enchanting:** `$XP_LEVEL += -1` in the `costume.number == 14` branch of
  `remove Craft`.
- **Anvil break chance:** `random(1, 9) == 4` in `remove Craft`.

## Testing recipes

[`tools/recipe-sweep.js`](../../tools/recipe-sweep.js) runs every recipe except trades and
plain shapeless ones through the real `Check Recipe` in the browser player. Anything that
fails at its stored position gets retried at every offset, plain and mirrored. It prints the
recipes that never work, plus the working layout for the ones that only work moved. Paste it
into the dev console once the player has loaded (no need to start a game), and re-run it
after editing recipes. It also leaves `recipeCheck(costume, tile, {cell: id, …})` on
`window` for one-off checks.
