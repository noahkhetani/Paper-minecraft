// Recipe sweep: runs every positional recipe through gui_invrow's real `Check Recipe`
// and reports the ones that don't produce their own product at their stored position.
//
// Usage: open the player (cd player && npm start), wait for it to load, then paste this
// whole file into the browser dev console. No need to click the green flag.
//
// It loads _BLOCK_DATA / _Recipes from their *_SAVE copies, injects one hidden broadcast
// script into gui_invrow, and steps the VM directly, so it doesn't depend on game state.
// Reload the page afterwards to get a clean game.

(() => {
  const vm = window.scaffolding.vm;
  const rt = vm.runtime;
  const stage = rt.getTargetForStage();
  const gui = rt.getSpriteTargetByName('gui_invrow');
  const list = name => stage.lookupVariableByNameAndType(name, 'list');
  const variable = (target, name) =>
    Object.values(target.variables).find(v => v.name === name && v.type === '');

  list('_BLOCK_DATA').value = list('_BLOCK_DATA_SAVE').value.slice();
  list('_Recipes').value = list('_Recipies_Save').value.slice();
  variable(stage, 'blockDataStride').value = 21;

  const BROADCAST = 'recipe_sweep';
  if (!gui.blocks.getBlock('sweep_hat')) {
    gui.blocks.createBlock({
      id: 'sweep_hat', opcode: 'event_whenbroadcastreceived', topLevel: true,
      parent: null, next: 'sweep_call', inputs: {}, shadow: false, x: 0, y: 0,
      fields: {BROADCAST_OPTION: {name: 'BROADCAST_OPTION', id: 'sweep_bc', value: BROADCAST}},
    });
    gui.blocks.createBlock({
      id: 'sweep_call', opcode: 'procedures_call', topLevel: false, parent: 'sweep_hat',
      next: null, fields: {}, shadow: false,
      inputs: {q: {name: 'q', block: 'sweep_num', shadow: 'sweep_num'}},
      mutation: {tagName: 'mutation', children: [], proccode: 'Check Recipe %n',
        argumentids: '["q"]', warp: 'true'},
    });
    gui.blocks.createBlock({
      id: 'sweep_num', opcode: 'math_number', topLevel: false, parent: 'sweep_call',
      next: null, inputs: {}, fields: {NUM: {name: 'NUM', value: '1'}}, shadow: true,
    });
  }

  // costume = gui_invrow costume number, tile = block id the station is (tileUnderCursor)
  function check(costume, tile, cells) {
    const inv = list('_INV').value;
    while (inv.length < 120) inv.push('#');
    for (let i = 0; i < 9; i++) { inv[i * 2 + 80] = '#'; inv[i * 2 + 81] = 0; }
    for (const [cell, id] of Object.entries(cells)) {
      inv[cell * 2 + 80] = String(id);
      inv[cell * 2 + 81] = 1;
    }
    gui.setCostume(costume - 1);
    variable(stage, 'tileUnderCursor').value = String(tile);
    variable(gui, 'x2').value = 0;
    const threads = rt.startHats('event_whenbroadcastreceived', {BROADCAST_OPTION: BROADCAST}, gui);
    for (let k = 0; k < 200 && threads.some(t => rt.threads.includes(t)); k++) rt._step();
    const matched = Number(variable(gui, 'x2').value) > 99999;
    return {matched, product: matched ? String(variable(gui, 'ix').value) : null};
  }

  const blockData = list('_BLOCK_DATA_SAVE').value;
  const itemName = id => blockData[id * 21 + 1];
  const isToken = t => t === '#' || (/^\d+$/.test(t) && itemName(+t) !== undefined);

  // Patterns are 9 ids padded to 3 chars, except ids >= 1000 which take 4 unpadded.
  function parsePattern(s) {
    const memo = {};
    const go = (i, n) => {
      if (n === 9) return i === s.length ? [] : null;
      const key = i + ',' + n;
      if (key in memo) return memo[key];
      let res = null;
      const three = s.slice(i, i + 3);
      if (three.length === 3 && isToken(three.trim())) {
        const rest = go(i + 3, n + 1);
        if (rest) res = [three.trim(), ...rest];
      }
      const four = s.slice(i, i + 4);
      if (!res && /^\d{4}$/.test(four) && isToken(four)) {
        const rest = go(i + 4, n + 1);
        if (rest) res = [four, ...rest];
      }
      return (memo[key] = res);
    };
    return go(0, 0);
  }

  const STATIONS = {A: [8, 317], EN: [14, 696], M: [10, 458], CT: [18, 747], BW: [13, 1172]};

  // Try the shape at every offset, plain and mirrored. Returns the first placement that
  // produces `product`, or null.
  function findPlacement(costume, tile, cells, product) {
    const items = Object.entries(cells).map(([c, id]) => [Math.floor(c / 3), c % 3, id]);
    const rows = items.map(x => x[0]), cols = items.map(x => x[1]);
    const [minR, maxR, minC, maxC] =
      [Math.min(...rows), Math.max(...rows), Math.min(...cols), Math.max(...cols)];
    for (const mirror of [false, true]) {
      for (let dr = -minR; dr <= 2 - maxR; dr++) {
        for (let dc = -minC; dc <= 2 - maxC; dc++) {
          const placed = {};
          for (const [r, c, id] of items) {
            const col = mirror ? maxC - (c - minC) : c;
            placed[(r + dr) * 3 + col + dc] = id;
          }
          if (check(costume, tile, placed).product === String(product)) return placed;
        }
      }
    }
    return null;
  }

  const raw = list('_Recipies_Save').value.slice(6);
  const problems = [];
  const elsewhere = [];
  let tested = 0;
  for (let i = 0; i < raw.length;) {
    if (raw[i] === '') { i++; continue; }
    const [desc, product, , pattern, rawType] = raw.slice(i, i + 5);
    i += 5;
    const type = String(rawType).toUpperCase();
    if (type.startsWith('V') || (type.includes('S') && type !== 'BW')) continue;
    const tokens = parsePattern(String(pattern));
    if (!tokens) { problems.push(`unparseable  ${desc}  ${JSON.stringify(pattern)}`); continue; }
    const cells = {};
    tokens.forEach((t, cell) => { if (t !== '#') cells[cell] = t; });
    const [costume, tile] = STATIONS[type] || [3, 47];
    const r = check(costume, tile, cells);
    tested++;
    if (r.product === String(product)) continue;
    const placed = findPlacement(costume, tile, cells, product);
    if (placed) {
      elsewhere.push(`[${type}] ${itemName(+product)}  works as ${JSON.stringify(placed)}`);
    } else if (r.matched) {
      problems.push(`shadowed     [${type}] ${itemName(+product)} -> always gives ${itemName(+r.product)}`);
    } else {
      problems.push(`never matches [${type}] ${itemName(+product)}  ${JSON.stringify(pattern)}`);
    }
  }
  console.log(`Tested ${tested} recipes: ${problems.length} broken, ` +
    `${elsewhere.length} only work in a different placement (cells 0-8, row by row).\n\n` +
    'BROKEN\n' + problems.join('\n') + '\n\nDIFFERENT PLACEMENT\n' + elsewhere.join('\n'));
  window.recipeCheck = check;
})();
