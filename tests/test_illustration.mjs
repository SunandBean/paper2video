// Landscape illustration tests. Run with ./p2v test or node tests/test_illustration.mjs.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { toolsRequire } from '../scripts/lib.mjs';
import { lightStage, groundShadow, enamel, artColors } from '../engine/illustration.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const box = { x: 10, y: 20, w: 80, h: 60 };
const noop = () => {};
for (const x of ['x', 'y', 'w', 'h']) assert.throws(() => lightStage({}, { ...box, [x]: NaN }, 1, noop), /invalid/);
for (const h of [0, -1, 1, NaN]) assert.throws(() => lightStage({}, box, 1, noop, { horizon: h }), /invalid/);
assert.throws(() => enamel({}, 0, 0), /span/);
assert.throws(() => groundShadow({}, 0, 0, 1, -1), /ellipse/);
assert.throws(() => lightStage({}, box, 1.1, noop), /invalid/);
assert(Object.isFrozen(artColors));
console.log('ok   illustration: reject invalid bounds, surface, alpha and shading');
let chromium;
try { ({ chromium } = toolsRequire(root)('playwright')); } catch (e) { if (e.code !== 'MODULE_NOT_FOUND') throw e; }
if (!chromium || !fs.existsSync(chromium.executablePath())) {
  console.log('skip illustration canvas tests (no Playwright Chromium)');
} else {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    const src = fs.readFileSync(new URL('../engine/illustration.mjs', import.meta.url));
    const test = await page.evaluate(async ({ url, box }) => {
      const { lightStage, groundShadow, enamel } = await import(url);
      const canvas = document.createElement('canvas'); canvas.width = canvas.height = 100;
      const g = canvas.getContext('2d', { willReadFrequently: true });
      const px = (x, y) => [...g.getImageData(x, y, 1, 1).data];
      const empty = () => { g.clearRect(0, 0, 100, 100); g.globalAlpha = .8; };
      empty();
      lightStage(g, box, 0, () => { throw Error('zero alpha should not draw'); });
      lightStage(g, box, .5, (ctx, { a }) => {
        if (a !== .4) throw Error('lost inherited alpha');
        ctx.fillStyle = 'red'; ctx.fillRect(-30, -30, 200, 200);
      });
      const corner = px(10, 20), outside = px(5, 50), inside = px(45, 40);
      const frame = () => {
        empty();
        lightStage(g, box, 1, (ctx, { colors }) => {
          groundShadow(ctx, 40, 49, 25, 5);
          ctx.fillStyle = enamel(ctx, 25, 30, colors.rim, colors.teal, colors.ink);
          ctx.fillRect(25, 14, 30, 33);
        }, { horizon: .65 });
        return canvas.toDataURL();
      };
      const first = frame(), shaded = px(37, 46)[1] > px(62, 46)[1];
      let caught = false;
      try { lightStage(g, box, 1, ctx => { ctx.scale(2, 2); throw Error('abort'); }); }
      catch (e) { caught = e.message === 'abort'; }
      const restored = g.getTransform().isIdentity && g.globalAlpha === .8;
      g.fillStyle = '#fff'; g.fillRect(0, 0, 10, 10);
      const unclipped = px(2, 2)[3] > 0;
      return { corner, outside, inside, caught, restored, unclipped, shaded, repeat: frame() === first };
    }, { url: 'data:text/javascript;base64,' + src.toString('base64'), box });
    assert.equal(test.corner[3], 0); assert.equal(test.outside[3], 0);
    assert(test.inside[3] > 0 && test.inside[3] < 255);
    console.log('ok   illustration: fade and rounded clip stay inside the illustration');
    assert(test.caught && test.restored && test.unclipped);
    console.log('ok   illustration: restores canvas after a failed draw');
    assert(test.shaded && test.repeat);
    console.log('ok   illustration: object shading is deterministic across seeks');
  } finally { await browser.close(); }
}
