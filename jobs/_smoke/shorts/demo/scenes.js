// Portrait fixture of the smoke test: every vertical template once, no paper and no claims.
import { keyFigure, payoffCard, shortEndCard, ZONE, block } from '/engine/templates_vertical.js';
import { C, W, H, rrect } from '/engine/core.js';

// The hook is a picture, not a number: here a phone outline whose screen fills from the bottom edge up.
export const hook = () => keyFigure({ kind: 'custom', tag: 'paper2video', color: C.cyan,
  draw(ctx, S, { zone }) {
    const u = (S.t * .35) % 1;
    for (let i = 0; i < 7; i++) rrect(ctx, 60 + i * 140, H - 200 - ((u + i / 7) % 1) * (H - 200), 100, 180, 24, C.cyan, null, 0, .22);
    rrect(ctx, 150, 560, W - 300, H - 620, 70, null, C.white, 10, .9);
    block(ctx, 'illustration', zone.x + 8, zone.y + zone.h - 54, zone.w, { size: 36, color: '#cfd8e3' });
  } });
export const payoff = () => payoffCard({ value: '60.9', unit: 'pts', label: 'Example metric, new method', qualifier: 'Smoke test numbers, not from a paper. Higher is better.', tag: 'paper2video',
  rows: [{ label: 'Baseline', value: 59.2 }, { label: 'New method', value: 60.9 }], limit: { text: 'The limit that goes with the number sits here.', at: 1 } });
export const steps = () => keyFigure({ heading: 'From driving logs to labels', kind: 'steps', tag: 'paper2video',
  steps: [{ text: 'Driving logs', sub: 'camera video', color: C.cyan }, { text: 'Model' }, { text: 'Labels + 3D scenes', sub: 'ready for simulation', color: C.orange }] });
export const end = () => shortEndCard({ title: 'paper2video smoke test', cta: 'Full video on this channel', lines: ['no paper · silent TTS', 'portrait 1080 x 1920'] });
