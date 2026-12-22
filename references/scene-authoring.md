# Writing scenes

What a scene that explains a mechanism has to do is decided before any code: `references/mechanism-scenes.md` (one
idea, one concrete case, a change one can see). This page is how to draw it.

`jobs/<id>/scenes.js` exports one factory per scene id in `script.json`:

```js
import { titleCard, barCompare, lineChart, bulletCards, flow, endCard, stack } from '/engine/templates.js';
import { THREE, baseScene, persp, look, makeCar, rigFrusta, txt, chip, eo, seg, C } from '/engine/core.js';

export const results = () => barCompare({ heading: '...', rows: [...] });
export const rig = () => {               // custom 3D scene
  const scene = baseScene(), camera = persp(40);
  const car = makeCar(0x76b900); car.add(rigFrusta(.6)); scene.add(car);
  return {
    scene, camera,
    update(S) { look(camera, [Math.cos(S.t * .1) * 20, 10, Math.sin(S.t * .1) * 20], [0, 1, 0]); },
    draw(ctx, S) { chip(ctx, '6 cameras', 80, 200, C.green, eo(S.P(0, .1, .3)), 28); }
  };
};
```

## Choose the background by what the viewer needs to see

For **new landscape explainers**, plan each shot as `object`, `diagram`, `result` or `mixed`.
Keep the engine's dark frame, titles, subtitles, progress and credits. Do not restyle old jobs, shorts or thumbnails.

- **Object:** when the viewer must recognize a physical object, action or experiment, draw it in a bounded, softly lit area. Use dark outlines, a restrained highlight and a contact shadow. A tabletop suits a gripper, not a satellite. Keep the same object's silhouette, materials and colours from the title to the explanation. For 3D, use local light and material contrast; do not cover the scene with a panel.
- **Diagram:** draw abstract architecture, equations and flows directly on dark. A theory paper may need no light area at all. Never add a white box just to meet a style rule.
- **Result:** retain the dark chart, scales, legend, conditions and direction. No gradients on quantitative marks. If two tasks are hard to tell apart, show their drawings during setup or beside the chart in reserved space. Never put art over a plot or imply a drawing is measured footage.
- **Mixed:** keep labels, arrows between panels and the reasoning on dark. Light only the object area. Reuse the illustration in `titleCard` and the mechanism scene; mark illustrative material with `artLabel` or `tag`. No borrowed figures or generated images are needed.

Example: a filmed object is represented by a shaded cylinder. Replace its shape with the paper's actual subject. The callback draws in local pixels. Native canvas calls inherit the fade; pass `a` explicitly to helpers such as `txt` or `rrect` that set their own alpha. Use `colors.ink` for text **inside** the light area. Omit `horizon` for a plain background. `groundShadow` takes horizontal and vertical radii. `enamel` returns a horizontal fill gradient.

```js
import { lightStage, groundShadow, enamel } from '/engine/illustration.mjs';

function objectArt(ctx, box, t, alpha) {
  lightStage(ctx, box, alpha, (g, { w, h, colors }) => {
    const x = w / 2, y = h * .78, r = Math.min(w, h) * .21;
    groundShadow(g, x, y, 1.55 * r, .24 * r);
    g.fillStyle = enamel(g, x - r, 2 * r, '#4fbdac', colors.teal, '#075451');
    g.beginPath(); g.roundRect(x - r, y - 2 * r, 2 * r, 2 * r, r * .18); g.fill();
    g.fillStyle = colors.rim;
    g.beginPath(); g.ellipse(x, y - 1.92 * r, r, r * .23, 0, 0, 2 * Math.PI); g.fill();
  }, { horizon: .66 });
}
// titleCard({ title, subtitle, art: objectArt }); draw the same object in a later shot.
```

Preview the opening, one return to the object and the busiest result at small size. Check silhouettes, clipping, dark-on-light contrast, fades and room for labels and subtitles. Keep the chart alone if the illustration would crowd it. All existing evidence, licensing, accuracy and timing checks still apply.

## Timing model
- `S.t` seconds into the scene, `S.dur` scene length.
- `S.P(k, a=0, b=1)` progress 0→1 across sentence k's window, optionally a sub-range [a, b].
  Sentence k's window runs from its start to the next sentence's start (or scene end).
- Tie every visual beat to the sentence that talks about it. When the narration changes, timing follows.
- `eo()` ease-out, `ease()` in-out, `seg(t, a, b)` clamp-normalize.
- Every frame must be a pure function of `S` (time): set all state in `update`/`draw` from `S.t`/`S.P`, never
  accumulate across frames (`x += dx`, counters, `Math.random()` per frame; seed with `rng(seed)` at build time).
  `p2v render` draws frames in parallel pages, each starting mid-video, and `preview` jumps to arbitrary times.

## Building blocks (core.js)
- 3D: `baseScene`, `persp`, `look`, `makeCar`, `rigFrusta`/`frustumAlpha` (6-camera rig), `makeFrustum`,
  `makeWorld` (procedural street: road, sidewalks, buildings, trees, poles, cars),
  `samplePoints` (surface point sampling), `makePointsObj` + `splatMaterial` (soft points / Gaussian splats;
  `uMax` caps on-screen size), `turbo` (depth colormap), `project` (3D → screen for labels).
- 2D: `txt`, `chip`, `panel`, `rrect`, `arrow`, `drawMini` (camera thumbnail tile).
- 2D shapes, so a job does not define them again (most earlier jobs wrote their own copies of exactly these):
  `fade(S, k, a = 0, b = .2)` (the alpha of something that appears with sentence k), `dot(ctx, x, y, r, color, a)`,
  `ring(ctx, x, y, r, color, a, lw, dash)`, `line(ctx, pts, color, a, lw, dash, prog)` (a polyline through `[[x, y], ...]`,
  drawn progressively with `prog`), `cross` / `check(ctx, x, y, r, a, color)` (wrong / right marks),
  `person(ctx, x, y, s, a, color)`, `carTop(ctx, x, y, s, ang, color, a)` (a car from above), `axes(ctx, x, y, w, h, a, xLabel, yLabel)`
  (for a sketch), `grid(ctx, x, y, w, h, rows, cols, a, (row, col) => colour)`. In `templates.js`: `labelBox` (a labelled box
  with an optional second line), `whereStrip` (where in the pipeline this scene is), `tag`, `wrapText`.
  Write a new helper only for something these do not draw, and list it as a template candidate in BRIEF.md.
- Templates (templates.js): `titleCard`, `bulletCards`, `barCompare`, `lineChart`, `flow`, `endCard` (long titles shrink to fit), `stack`.
- A picture built step by step brings each piece in with the sentence that names it (`S.P(k)`): a label that shows up a
  sentence early is a word the viewer reads before anyone says it. A chart or a set of panels may come in whole and be
  walked through. `p2v check` lists the early ones to rule on (rule `reveal`).
- The title card carries the paper's key visual: `titleCard({ title, subtitle, tag, art: (ctx, box, t, a, S) => ... })` puts the
  text on the left and draws `art` inside `box` (`{ x, y, w, h }`, the right half) with fade `a`, tagged "illustration". It is
  one picture of the core idea that a viewer takes in within two seconds, drawn for this paper, not a paper figure pasted in:
  StreamingLLM shows its KV cache streaming (first tokens kept, the middle evicted), VideoDex a human hand and then a robot
  hand, a diagonal state-space paper its diagonal matrix. Reuse the drawing function of the method scene when there is one,
  so the picture comes back when the idea is explained. No numbers, no chart, at most three short words of text: the title
  scene says what the paper is, and the explanation starts in the next scene.
  `endCard({ title, lines })` draws the credits itself from `paper/meta.json` and the job's voice: authors (never "et al." for
  two), arXiv id, paper license, "Not affiliated with the authors", narration voice. Pass only what is extra in `lines`.
  `glossary(ctx, [[term, gloss], ...], x, y, a)` is a legend that says once what the names in a scene are, at 24 px: a
  gloss is there to be read, and `p2v check` refuses one drawn smaller. Give it room of its own (beside or under a chart,
  shown while the names are on screen) rather than squeezing it under a row label.
  Any other line of text (4 characters or more) is 16 px or more at the size it settles at: `p2v check` warns below that.
  A `maxWidth` that squeezes a long line counts (the record is the drawn size), so give a long label two lines or fewer words.
  A chart of results says which way is better: `better: 'higher' | 'lower'` in `barCompare` and `lineChart` (any other text is drawn
  as given, for a scale where neither is better), `lowerBetter: true` in `groupBars` and `hBars` (their default note is "higher is better").
- A term's gloss or a number's condition may be drawn instead of spoken (a `chip` or `tag` in the same scene): `p2v check` reads every
  string the scene draws.
- Labels and series framing: `tag(ctx, s, x, y, a, 'right')` (opaque yellow label for illustration / opinion / series framing),
  `seriesStrip(ctx, items, { current, linked, litPrev, reveal, note })` (where this video sits in a lecture series; wraps into rows).
- Robot learning (2D): `binStrip` (an action value cut into bins, the chosen bin in yellow), `chunkBars` (an action chunk as bars,
  dimmed beyond `prog`, yellow from `hiFrom`).
- Robot learning (3D): `makeArm` + `arm.reach(p, grip)` (tabletop arm with analytic IK, gripper down, optional wrist camera),
  `makeTabletop`, `pickPlace(t, { from, to, home, T })` (looping pick-and-place keyframes that never pop the object),
  `makeQuadruped` + `setQuadruped` + `trotPose` (four-legged robot, in-place trot with feet on the ground).
  Worked examples: the Robotics Roadmap jobs (2304.13705 ACT rig, 2506.01844 desk arm, 2109.11978 quadruped crowd).
- PDEs / potential fields / random walks (2D): `laplaceField({ nx, ny, solid })` (toy Laplace solve, Dirichlet 0 left / 1 right,
  zero-flux obstacles from `solid(fx, fy)`; `.at`, `.grad`, `.isSolid`), `drawField(ctx, F, box, { noise, seed })` (heat-colored
  image, optional fixed noise as a stand-in for a Monte Carlo estimate), `traceStreamline(F, fx, fy)` + `drawPath(ctx, pts, box, { prog })`
  (streamlines / any unit-box polyline drawn progressively), `wosPath(x, y, dist, rnd)` (Walk on Spheres steps), `heatColor` / `heatCss`.
  Tag toy solves on screen as illustrations. Worked example: `jobs/acm-3811340/scenes.js` (warehouse heat flow, WoS, tiles, Markov chain).
- Agent / benchmark papers (2D): `toolCall` (one tool call as a chip on an agent task lane), `countFunnel({ stages })`
  (dataset/benchmark construction funnel, log-scale widths, labelled). Worked example: `jobs/2611.09218/scenes.js` (BOXBOX pit stop, kernel band, review session).
- Worked example with every pattern: `jobs/2610.30340/scenes_a.js`, `scenes_b.js` (rig, ego/rig pose,
  depth → point cloud fly-out, query-based detection, BEV → voxels, Gaussian splats + sky, pose graph,
  tracking, LiDAR accumulation, results, limits).

## Lessons from the first videos
- Camera inside geometry: drop buildings/trees on the camera side, or raise the camera.
- Point sizes are in world units: `gl_PointSize = uSize * psize * 12 / depth`. Cap with `uMax` for splats near the camera.
- Transparent sky spheres need `renderOrder = -10` or they cover everything.
- Lines drawn under opaque tiles disappear: draw connections after tiles.
- Long English labels overflow cards: keep chip text under ~45 characters, use `maxW`.
- Viewers need a location cue before a mechanism (where on the car / which part of the pipeline).
- Keep the subtitle band (bottom ~170 px) clear of content.
- Nothing pops in mid-scene. Nodes that appear when their line arrives (`if (g >= 1) ring(...)`) and branches that switch colour
  with a threshold (`pick > .5 ? green : purple`) read as glitches; give each its own short fade (`seg(g, .8, 1)` as alpha,
  `lerp` between the colours). `p2v preview` records every frame where something appears out of empty background
  (onscreen.json `pops`) and `p2v check` lists them. A highlight that switches on something already drawn is not listed.
- An example object moves like itself or stays still. A brick game whose ball rode on the paddle, swaying with it
  (`sin(t)` for both) and never touching a brick, and a maze dot that slid through walls and jumped back, were called
  "weird" by the viewer. One real step of the thing (ball up, brick gone; dot along a corridor) or a still icon.
- Unexplained marks read as stray lines: a viewer asked what the diagonal strokes on a "huge" bar were (a broken-axis mark).
  Label every arrow, slash or icon, or leave it out; in an illustration, scale the bars so they fit instead of breaking one.

## Portrait scenes (shorts)
A short (`jobs/<id>/shorts/<slug>/`) has `"format": { "w": 1080, "h": 1920, "fps": 30 }` in its script.json, and `W`, `H`
and `FPS` from `core.js` follow it. Its scenes use `engine/templates_vertical.js` (`figureCompare`, `figurePanel`, `payoffCard`,
`twoMeasures`, `rowBars`, `curveChart`, `keyFigure`, `tallCards`, `shortEndCard`, `reuse3D` for a 3D scene of the full video, and helpers such as `ambient`, `loadFigures`, `place`, `columns`, `pill`).
A short has a plain black background; a picture may run to the edges of the frame, and text, numbers and captions stay
inside `SAFE` (840x1212 at 120, 288, centred on the frame), the part of the frame platform UI never covers. `core.js` also exports `PORTRAIT`,
`SAFE`, `FEED` (the 4:5 feed crop) and `CAPTION_BAND`. The templates in `templates.js` are laid out in 1920x1080 pixels
and do not work in a portrait job yet. Layout, sizes, paper figures and rules: `references/shorts.md`.
