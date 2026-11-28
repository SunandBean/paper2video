// Portrait fixture of the smoke test: every vertical template once, no paper and no claims.
import { keyFigure, payoffCard, twoMeasures, tallCards, rowBars, curveChart, shortEndCard, ZONE, block } from '/engine/templates_vertical.js';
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
export const pair = () => twoMeasures({ tag: 'paper2video', heading: 'Two measures, two axes', qualifier: 'Smoke test numbers, not from a paper.',
  measures: [{ value: '60.9', unit: 'pts', label: 'example score, higher is better', rows: [{ label: 'Baseline', value: 59.2 }, { label: 'New', value: 60.9 }] },
             { value: '15.4', unit: 's', label: 'example time, lower is better', rows: [{ label: 'Baseline', value: 54.5 }, { label: 'New', value: 15.4 }] }] });
export const cards = () => tallCards({ heading: 'Cards run to the bottom edge', tag: 'paper2video', footnote: 'text on top, a picture under the captions',
  cards: [{ title: 'First', text: 'a short line', color: C.cyan, draw: (ctx, S, b, a) => rrect(ctx, b.x + 24, b.y + 30 + 30 * Math.sin(S.t * 2), b.w - 48, b.h, 30, C.cyan, null, 0, .5 * a) },
          { title: 'Second', text: 'another line', color: C.orange, at: 1, draw: (ctx, S, b, a) => rrect(ctx, b.x + 24, b.y + 30 + 30 * Math.cos(S.t * 2), b.w - 48, b.h, 30, C.orange, null, 0, .5 * a) }] });
export const rows = () => rowBars({ heading: 'Row bars for a longer table', tag: 'paper2video', min: 50, footnote: 'Smoke test numbers, not from a paper.',
  rows: [{ label: 'Method A', value: 55.1 }, { label: 'Method B', value: 57.4 }, { label: 'Baseline', value: 59.2 }, { label: 'New method', value: 60.9, hi: true }] });
export const curve = () => curveChart({ heading: 'A curve, drawn point by point', tag: 'paper2video', xLabel: 'steps', yLabel: 'example score', footnote: 'Smoke test numbers, not from a paper.',
  points: [[1, 41.5], [2, 52.3], [4, 57.4], [8, 59.2], [16, 60.9]], logX: true, labels: [0], highlight: 4 });
export const end = () => shortEndCard({ title: 'paper2video smoke test', cta: 'Full video on this channel', lines: ['no paper · silent TTS', 'portrait 1080 x 1920'] });
