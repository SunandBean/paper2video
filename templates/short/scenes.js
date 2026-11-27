// Scenes of a short: one factory per scene id in script.json, built from the portrait templates.
// Everything a viewer must read stays inside the safe area; the templates take care of that (engine/templates_vertical.js).
// Only use numbers and wording that the cited claims of the job's claims.json cover. See references/shorts.md.
import { hookCard, keyFigure, shortEndCard } from '/engine/templates_vertical.js';
import { C } from '/engine/core.js';

export const hook = () => hookCard({ value: '0', unit: '', label: 'what the number measures', qualifier: "the paper's conditions for it", tag: 'Paper name' });
export const figure = () => keyFigure({ heading: 'The key comparison', kind: 'bars', tag: 'Paper name',
  rows: [{ label: 'Baseline', value: 1, at: 0 }, { label: 'This paper', value: 2, at: 1 }], footnote: 'benchmark, split, metric direction' });
export const why = () => keyFigure({ heading: 'How it works', kind: 'steps', tag: 'Paper name', steps: [{ text: 'Input' }, { text: 'Method', color: C.cyan }, { text: 'Output', color: C.orange }] });
export const end = () => shortEndCard({ title: 'Paper title', cta: 'Full video on this channel', lines: ['Authors · arXiv id (year)', 'license · not affiliated with the authors', 'Narration: Kokoro af_heart (Apache-2.0)'] });
