// Scenes of a short: one factory per scene id in script.json, built from the portrait templates
// (engine/templates_vertical.js). A short is full bleed: pictures, charts and animation fill the 1080x1920 frame, and
// only text, numbers and captions stay inside the safe area (the templates take care of that; a scene written by hand
// keeps its text inside ZONE). Only use numbers and wording that the cited claims of the job's claims.json cover.
// See references/shorts.md.
import { keyFigure, payoffCard, shortEndCard, ZONE, pill } from '/engine/templates_vertical.js';
import { C, W, H, rrect } from '/engine/core.js';

// The hook is a picture, on screen from frame 0. Two ways:
//  - a result figure of the paper (license permitting): register it in the job's figures.json, cite it in
//    script.json "short.figures", then
//      import { figureCompare, loadFigures } from '/engine/templates_vertical.js';
//      const FIG = await loadFigures();
//      export const hook = () => figureCompare({ tag: 'Paper name', top: { frames: [FIG['a']], label: 'Base' }, bottom: { frames: [FIG['b']], label: 'Ours' },
//        note: 'selected example (paper Fig. 1) · cropped', credit: 'Authors, arXiv id · CC BY 4.0' });
//  - an original animation that fills the frame (below). Never draw something that looks like a model output; a
//    picture that stands for how the model behaves says "illustration".
export const hook = () => keyFigure({ kind: 'custom', tag: 'Paper name',   // no heading: the picture has the frame from frame 0
  draw(ctx, S, { zone }) {
    for (let i = 0; i < 6; i++) rrect(ctx, 80 + i * 160, H - 240 - ((S.t * .3 + i / 6) % 1) * (H - 240), 110, 200, 26, C.cyan, null, 0, .22);
    pill(ctx, 'illustration', zone.x + 6, zone.y + zone.h - 58, { size: 36, weight: 600 });
  } });
export const how = () => keyFigure({ heading: 'How it works', kind: 'steps', tag: 'Paper name', steps: [{ text: 'Input' }, { text: 'Method', color: C.cyan }, { text: 'Output', color: C.orange }] });
// The payoff: the number the short was heading for, with the paper's conditions and the comparison it belongs to.
export const reward = () => payoffCard({ value: '0', unit: '', label: 'what the number measures', qualifier: "the paper's conditions for it: benchmark, split, hardware", tag: 'Paper name',
  rows: [{ label: 'Baseline', value: 1 }, { label: 'This paper', value: 2 }],
  limit: { text: 'the condition or limit that goes with it', at: 1 } });
export const end = () => shortEndCard({ title: 'Paper title', cta: 'Full video on this channel', lines: ['Authors · arXiv id (year)', 'license · not affiliated with the authors', 'Narration: Kokoro af_heart (Apache-2.0)'] });
