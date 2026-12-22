// Fixture for tests/test_motion.mjs: the scene follows its motion plan (cause, then result, then a planned hold).
import { C, txt, rrect, chip, cue, fade, lerp } from '/engine/core.js';

const panelAt = (ctx, x, label, a, dark = 0) => {
  rrect(ctx, x, 300, 560, 320, 14, '#16324a', '#4aa3d8', 3, a);
  rrect(ctx, x + 40, 340, 480, 240, 8, '#7fc4e8', null, 0, a);
  if (dark > 0) rrect(ctx, x + 40, 340, 480, 240, 8, '#000000', null, 0, a * dark);
  txt(ctx, label, x + 20, 280, { size: 30, weight: 700, color: '#ffffff', alpha: a });
};
const scene = bad => () => ({
  draw(ctx, S) {
    const a = cue(S, 'panels', 0, 0, .15);
    // the cause: the candidate panel goes dark over the middle of sentence 1 (in the bad variant, only late in it)
    const dip = bad ? cue(S, 'dip', 1, .6, .8) : cue(S, 'dip', 1, .15, .4);
    panelAt(ctx, 300, 'Reference: cross-dissolve', a);
    panelAt(ctx, 1060, 'Candidate: dip to black', a, dip);
    if (dip > 0) txt(ctx, 'black frame', 1100, 660, { size: 28, weight: 600, color: C.orange, alpha: dip });
    // the result: planned for sentence 2, after the dip (the bad variant shows it as sentence 1 starts)
    const v = bad ? cue(S, 'verdict', 1, 0, .08) : cue(S, 'verdict', 2, 0, .12);
    if (v > 0) chip(ctx, 'FAIL', 1490, 290, C.pink, v, 30);
  },
});
export const title = () => ({ draw(ctx, S) { txt(ctx, 'Motion fixture', 300, 520, { size: 72, weight: 800, color: '#ffffff', alpha: fade(S, 0, 0, .3) }); } });
export const case_good = scene(false), case_bad = scene(true);
export { case_good as case };
export const end = () => ({ draw(ctx, S) { txt(ctx, 'End', 300, 520, { size: 72, weight: 800, color: '#ffffff', alpha: fade(S, 0, 0, .3) }); } });
