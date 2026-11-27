# Shorts

A short is a 45-60 second vertical video (1080x1920, 30 fps, H.264 + AAC) made from a job that already passed
verification. One file serves YouTube Shorts and Instagram Reels. It is re-rendered for a phone: the 16:9 video is
never cropped or letterboxed, because its text does not read at phone size.

One short = one angle on the paper. A job has at most 3. Nothing is uploaded or posted.

```
jobs/<id>/shorts/plan.json            the 2-3 candidate angles (the only file planning writes)
jobs/<id>/shorts/<slug>/script.json   format, short { hook_claims, claims, allow_numbers }, scenes
jobs/<id>/shorts/<slug>/scenes.js     one factory per scene, built from engine/templates_vertical.js
jobs/<id>/shorts/<slug>/VERIFY.md     written by the fresh-context verifier
jobs/<id>/shorts/<slug>/build/        <id>_<slug>.mp4, contact.jpg, contact_safe.jpg, preview_*.jpg, VERIFY_brief.md ...
<videos>/<job's video name>_short-<slug>.mp4
```

A short has no `claims.json`. It cites claim ids of the job's `claims.json`, so it cannot state anything the job
did not already source. A short is also a job with the id `<id>/shorts/<slug>`: `p2v check`, `tts`, `preview`,
`frames` and `clean` accept it.

## Workflow

| # | Step | Command / output |
|---|---|---|
| 1 | Brief | `p2v short <id> --plan` with no plan yet prints the job's claims, the hooks other shorts already took and the schema (exit 4). It refuses a job whose `VERIFY.md` does not end in `overall: PASS` |
| 2 | Plan | Write `shorts/plan.json`: 2-3 angles, each `{ slug, hook, hook_claims, claims, est_seconds, why }` |
| 3 | Show the plan | `p2v short <id> --plan` again checks it and prints the angles. Show them to the user; build the one they pick (one by default) |
| 4 | Skeleton | `p2v short <id> <slug>` creates `script.json` and `scenes.js` from `templates/short/` (exit 4) |
| 5 | Write | The script and the scenes (rules below) |
| 6 | Build | `p2v short <id> <slug>`: check, narration, length 45-60 s, preview, check again. It stops with exit 5 and `build/VERIFY_brief.md` |
| 7 | Look | Every `build/preview_*.jpg` and `preview_safe_*.jpg` (overlap, legibility, everything inside the yellow box) |
| 8 | Verify | A fresh-context verifier follows `build/VERIFY_brief.md` and the Shorts section of `references/verification.md`, and writes `VERIFY.md`. Fix and repeat 6-8, at most 3 rounds |
| 9 | Render | `p2v short <id> <slug>` once more: renders, checks the MP4 (1080x1920, 30 fps, h264 + aac, 45-60 s), checks the text of every frame, then links the video into the videos folder |

Exit codes of `p2v short`: 0 done, 1 a check failed, 2 usage or the job may not have shorts, 4 something has to be
written first, 5 the short needs verification. Running a slug again rebuilds only that angle; other angles are read
(for the hook-overlap check) but never written.

`VERIFY.md` must carry the `inputs:` line from the brief. It is a hash of the short's `script.json` and `scenes*.js`
and the job's `claims.json`, so an edit after verification sends the short back to the verifier.

## The script

```json
{ "title": "...", "lang": "en", "tts": {},
  "format": { "w": 1080, "h": 1920, "fps": 30 },
  "short": { "hook_claims": ["c71"],
             "claims": { "hook.0": ["c71", "c74"], "bars.0": ["c69", "c70"] },
             "allow_numbers": ["2610.35607"] },
  "scenes": [ { "id": "hook", "label": "", "s": [["subtitle", "tts text"]] } ] }
```

- **6-9 sentences, 45-60 s.** Narration runs at about 2.67 words a second plus about 6 s of pauses, so aim for
  105-140 words. The build measures the real length after TTS.
- **First sentence: a number hook.** The number comes from `hook_claims` and is said with what it measures and the
  condition that matters most. It must only fit this paper: no stock openers ("did you know", "this changes
  everything"), and not another short's sentence with the numbers swapped.
- **Every sentence but the last cites at least one claim** in `short.claims` (`<scene id>.<index>` → claim ids).
  A number above 10 must come from a claim cited for that same sentence.
- **No new numbers and no new claims.** Do not compute a ratio or a difference unless the job has a `derived` claim
  for it. Keep the paper's qualifiers: say them, or put them on screen in the same scene (hook card `qualifier`,
  figure `footnote`).
- **Last sentence: the pointer to the full video.** It cites no claim, has no number, and says "full video".
- `allow_numbers` lists keys of the job's `allow_numbers` that this short shows or says (arXiv id, license version,
  product names such as H100).
- Hooks of two shorts of one job may not rest on the same claim (or one derived from it) or open with the same number.

## The frame

```
1080 x 1920                       SAFE = x 48..888, y 288..1248 (840 x 960); its centre is x = 468, not 540
+----------------------------+    Platform UI covers the top 288 px, the bottom 672 px, the left 48 px and the
|  top 288: platform UI      |    right 192 px. No text and no key graphic goes there; background and
|+----------------------+....|    decoration may. SAFE lies inside the centred 4:5 crop (y 285..1635) that
|| tag                  | UI |    Instagram shows in the feed.
|| ZONE  840 x 728      |    |
||  hook number, figure |192 |    ZONE = SAFE without the caption band: where the templates draw.
||                      |    |
|| captions, 64 px bold |    |    Captions: at most two lines, centred on SAFE, in its bottom 232 px.
|+----------------------+....|    A longer sentence is shown as chunks, each timed by its share of the sentence.
|  bottom 672: platform UI   |
+----------------------------+
```

Sizes follow phone legibility: a 1080 px frame is shown about 390-430 pt wide, so captions at 64 px are 23-25 pt,
other text is 40 px or more and credits are 36 px. `contact.jpg` uses 360 px tiles, close to a phone's width in
points: text that reads in the sheet at 100% reads on a phone.

The player records every string drawn outside SAFE in `build/onscreen.json` (`violations`), and the check fails on
any. Shapes are not checked mechanically: look at `preview_safe_*.jpg` and `contact_safe.jpg` (yellow = SAFE,
red = covered by UI, cyan = the 4:5 crop).

Templates (`engine/templates_vertical.js`), called from the short's `scenes.js`:

| Template | Use |
|---|---|
| `hookCard({ value, unit, label, qualifier, tag })` | The number hook. The number is on screen from frame 0 |
| `keyFigure({ heading, kind, rows \| steps \| draw, footnote, tag })` | One figure: `bars` (2-4 rows), `steps` (2-4 boxes; `arrows: false` for fact cards), or `custom` (`draw(ctx, S, box)`, clipped to the box) |
| `shortEndCard({ title, cta, lines })` | The pointer to the full video and the credits of the long video's end card |

Numbers are never animated as counting digits: every string drawn is checked against the claims. A template throws
when its content does not fit; shorten the text instead of shrinking it.

## The MP4

1080x1920, 30 fps, H.264 (yuv420p, limited-range BT.709, CRF 20, faststart) and AAC 48 kHz stereo. These are the
upload recommendations YouTube Shorts and Instagram Reels share. `build/frames` is deleted after the mux under the
same rule as for a job.

`p2v smoke --short` renders the bundled portrait fixture `jobs/_smoke/shorts/demo` (toolchain only, no claims).

## Not done yet (phase 2)

- Landscape templates still use 1920x1080 pixel coordinates and cannot be used in a portrait job:
  `titleCard`, `bulletCards`, `barCompare`, `lineChart`, `flow`, `endCard`, `groupBars`, `cardGrid`, `checkTable`,
  `splitBar`, `ablationLadder`, `hBars`, `sketchCurves`, `dotAxis`, `countFunnel`, `whereStrip`, `seriesStrip`
  and the 160x90 grid of `laplaceField`. In `engine/main.js` the landscape caption width (1560 px), the label chip
  position and the 60 px background grid are fixed too, as is the 16:9 rule in `engine/index.html`.
- Reusing a job's custom or 3D scenes in portrait (camera framing, `setViewOffset`).
- Word-level caption timing (needs alignment from the TTS engine; chunks are timed by text share for now).
- A Korean portrait fixture and a check for the "full video" pointer in languages other than English.
- Frame rates other than 30, 1:1 and 4:5 formats, a chosen cover frame, shorts in `p2v run`.
