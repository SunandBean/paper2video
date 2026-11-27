import { hookCard, keyFigure, shortEndCard } from '/engine/templates_vertical.js';
import { C } from '/engine/core.js';

export const hook = () => hookCard({ value: '60.9', unit: 'pts', label: 'Example metric, new method', qualifier: 'Smoke test numbers, not from a paper. Higher is better.', tag: 'paper2video' });
export const bars = () => keyFigure({ heading: 'Example comparison', kind: 'bars', tag: 'paper2video',
  rows: [{ label: 'Baseline', value: 59.2, max: 70 }, { label: 'New method', value: 60.9, max: 70 }], footnote: 'Smoke test numbers. Higher is better.' });
export const steps = () => keyFigure({ heading: 'From driving logs to labels', kind: 'steps', tag: 'paper2video',
  steps: [{ text: 'Driving logs', sub: 'camera video', color: C.cyan }, { text: 'Model' }, { text: 'Labels + 3D scenes', sub: 'ready for simulation', color: C.orange }] });
export const end = () => shortEndCard({ title: 'paper2video smoke test', cta: 'Full video on this channel', lines: ['no paper · silent TTS', 'portrait 1080 x 1920'] });
