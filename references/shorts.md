# Shorts

A short is a 45-60 second vertical video (1080x1920, 30 fps, H.264 + AAC) made from a job that already passed
verification. One file serves YouTube Shorts and Instagram Reels. It is re-rendered for a phone: the 16:9 video is
never cropped or letterboxed, because its text does not read at phone size.

One short = one angle on the paper. A job has at most 3. Nothing is uploaded or posted.

```
jobs/<id>/shorts/plan.json            the 2-3 candidate angles (the only file planning writes)
jobs/<id>/shorts/<slug>/script.json   format, short { payoff, payoff_claims, claims, figures, allow_numbers }, scenes
jobs/<id>/shorts/<slug>/scenes.js     one factory per scene, built from engine/templates_vertical.js
jobs/<id>/shorts/<slug>/VERIFY.md     written by the fresh-context verifier
jobs/<id>/shorts/<slug>/build/        <id>_<slug>.mp4, contact.jpg, contact_safe.jpg, preview_*.jpg, VERIFY_brief.md, CREDITS.md ...
jobs/<id>/figures.json                the paper figures shorts may show (only when one does)
jobs/<id>/paper/figures/              those images, as paper.pdf stores them
<videos>/<job's video name>_short-<slug>.mp4
```

A short has no `claims.json`. It cites claim ids of the job's `claims.json`, so it cannot state anything the job
did not already source. A short is also a job with the id `<id>/shorts/<slug>`: `p2v check`, `tts`, `preview`,
`frames` and `clean` accept it.

## Workflow

| # | Step | Command / output |
|---|---|---|
| 1 | Brief | `p2v short <id> --plan` with no plan yet prints the job's claims, its registered figures, the payoffs other shorts already took and the schema (exit 4). It refuses a job whose `VERIFY.md` does not end in `overall: PASS` |
| 2 | Plan | Write `shorts/plan.json`: the paper's colour (`accent`, `accent_why`: see "The colour") and 2-3 angles, each `{ slug, hook, visual, payoff, payoff_claims, claims, figures, est_seconds, why }`. For an angle that opens on a paper figure, look at the candidates first (`p2v figures <id>` lists them and writes nothing) and give the figure the id it will be registered under; the plan check only notes that it is not registered yet |
| 3 | Show the plan | `p2v short <id> --plan` again checks it and prints the angles. Show them to the user; build the one they pick (one by default) |
| 4 | Skeleton | `p2v short <id> <slug>` creates `script.json` and `scenes.js` from `templates/short/` (exit 4) |
| 5 | Write | The script and the scenes (rules below). For a paper figure of the angle being built: extract it (`p2v figures <id> --page N --object K`), register it in `figures.json` and do its third-party check (rules 1, 2 and 8 below). Angles that are not built need none of this |
| 6 | Build | `p2v short <id> <slug>`: check, narration, length 45-60 s, preview, check again. Every run measures the frames again (it never reuses the last preview's numbers). It stops with exit 5 and writes `build/VERIFY_brief.md` and `build/CREDITS.md` (what a description has to credit, and what is not cleared) |
| 7 | Look | Every `build/preview_*.jpg` and `preview_safe_*.jpg`: nothing overlaps, text reads, text inside the yellow box. For one exact moment at full size (does a mark touch a label?): `p2v frames <id>/shorts/<slug> --at 16.8 --exact` (works before the render) |
| 8 | Verify | A fresh-context verifier follows `build/VERIFY_brief.md` and the Shorts section of `references/verification.md`, and writes `VERIFY.md`. Fix, build again, and send it back to the same verifier, which appends a round to `VERIFY.md`; at most 3 rounds |
| 9 | Render | `p2v short <id> <slug>` once more: renders, checks the MP4 (1080x1920, 30 fps, h264 + aac, 45-60 s), checks the text again, then links the video into the videos folder and refreshes `build/CREDITS.md`. Look at `contact.jpg` and `contact_safe.jpg` (their first tile is frame 0, the frame a feed shows): no large empty area |

Exit codes of `p2v short`: 0 done, 1 a check failed, 2 usage or the job may not have shorts, 4 something has to be
written first, 5 the short needs verification. Running a slug again rebuilds only that angle; other angles are read
(for the overlap check) but never written.

`VERIFY.md` must carry the `inputs:` line from the brief. It is a hash of the short's `script.json` and `scenes*.js`,
the job's `claims.json` and, when the short shows paper figures, `figures.json` and the image files. An edit after
verification sends the short back to the verifier.

**The cover.** When a short is done, `build/cover.jpg` holds the frame to upload as its cover: frame 0, or the
frame at `"cover": seconds` in `short`. Frame 0 is what a feed shows before the video plays, so it should work as a
still either way.

**Unattended.** `p2v run short <id> [slug]` runs the whole workflow through `claude -p`: it plans, picks one angle
(or builds the slug given), has it verified and renders it. Such a run cannot read licence pages on the web, so a
paper figure with third-party content comes out `open`, for the user to settle. It may create and edit files only
under the jobs folder: a problem in the skill itself stops it and is reported, not patched.

**Two files, one per platform.** A short is posted on YouTube Shorts and on Instagram Reels, and only YouTube lets
it link to the full video (the uploader sets a "related video"; the player shows it under the channel's handle).
So `p2v short` renders the short twice, with the end card as the only difference:

| file | end card says |
|---|---|
| `<video name>_short-<slug>.mp4` (YouTube) | `Full video: tap the link below` (`cta`) |
| `<video name>_short-<slug>_reels.mp4` (Instagram) | `Full video on YouTube: <handle>` (`ctaReels`; the handle comes from `brand.json`) |

The narration is the same in both, so the last sentence stays neutral ("The full video ..."): it must not say
"tap the link". When uploading to YouTube, set the related video to the full video, or the card points at nothing.
`--no-reels` skips the second render.

**The channel's mark.** A short can carry the channel's logo and name like a watermark. Put them in the work
folder, outside the repository (`brand/` is in `.gitignore`):

```
<work folder>/brand/brand.json    { "name": "Channel name", "handle": "@handle", "logo": "logo.png", "position": "top" }
<work folder>/brand/logo.png      square; drawn as a circle ("size": its diameter, 48-160 px, default 100)
```

With that file every short shows the mark, centred just above the safe area and steady through every cut
(`"position": "bottom"` puts it just under the safe area, where the platform already writes the channel's name).
Either of `name` and `logo` may be left out; without the file there is no mark. It is the channel's, not the
paper's: the claim and safe-area checks do not look at it, and it is not part of a short's `inputs:` hash. The full
video does not show it.

**Revising a published short.** Set `"rev": 2` (then 3, ...) in `short`. The files are then named
`build/<id>_<slug>-r2.mp4` and `<video name>_short-<slug>-r2.mp4`, and the earlier MP4s stay where they are.

## The script

```json
{ "title": "...", "lang": "en", "tts": {},
  "format": { "w": 1080, "h": 1920, "fps": 30 },
  "short": { "accent": "#3fd0ff", "payoff": "reward.0", "payoff_claims": ["c71", "c68"],
             "claims":  { "hook.0": ["c01"], "how.0": ["c22", "c23"], "reward.0": ["c71", "c68", "c74"] },
             "figures": { "hook.0": ["stop-base", "stop-ours"] },
             "allow_numbers": ["2610.35607"] },
  "scenes": [ { "id": "hook", "label": "", "s": [["subtitle", "tts text"]] } ] }
```

- **6-9 sentences, 45-60 s.** Narration runs at about 3 words a second plus about 6 s of pauses, so 115-155 words
  is the range to start from. That is a rough guide (spelled-out numbers and letters such as "D P O" read slower,
  and five shorts came out within 6% of the estimate): aim the estimate at 50-56 s, write the script, run the
  build, which measures the real length after TTS in a few seconds, then trim or add. Do not cut sentences to an
  estimate. The last scene holds 2.5 s after its sentence, so the end card stays about 5 s; `"end_hold": 4` in
  `short` (1.5 to 5 seconds) changes that hold when the credits need longer to read or the length needs trimming.
- **The hook is a picture.** The first one or two seconds decide whether anyone keeps watching, and a large number
  with a bar chart does not stop a thumb. Open on something to look at: a result figure of the paper (below), or an
  original illustration or animation made for the short, the way the long video's custom and 3D scenes are made.
  It is on screen from frame 0, because a feed shows that frame. What makes it a hook picture:
  - **One subject, large.** The thing to look at takes a third of the frame or more and reads on a 360 px tile of
    `contact.jpg`. A diagram of six small boxes is not one subject.
  - **A tension the first sentence names.** Two outcomes side by side (it fails, it works), something visibly
    wrong, a before and an after, or a motion whose end is not yet seen. A picture that only decorates the topic
    (a chip, a robot, a brain) gives no reason to stay.
  - **Frame 0 already shows it.** Not an empty stage that fills up, not a title: the still must make sense alone.
    The build measures how much of frame 0 has any detail (`fill.detail0` in `onscreen.json`): hook pictures come
    out at 27-61%, a backdrop with a few labels at about 10%, and under 20% is noted for the verifier.
  - **It moves within the first second**: a push-in, a cross-fade to the second state, a part that starts to run.
  - **Few words.** The paper's tag, the labels of what is shown, and for a paper figure its note and credit. No
    heading sentence, no number card. The build notes a frame 0 with more than 30 words for the verifier.
- **First sentence: 10 words at most**, about that picture: a short question or statement that only fits this paper.
  No stock openers ("did you know", "this changes everything"). It cites a claim or a figure. It needs no number.
- **The number is the payoff.** One later sentence, named by `short.payoff`, states the headline number with what it
  measures; `payoff_claims` are the claims behind it. Say it against the baseline the paper itself compares with,
  not only against the weakest row of a table. Every number in that sentence must come from a payoff claim: the
  baseline's value and a condition with a number ("sixteen-second videos") too, so list their claims as well.
- **Captions.** A subtitle that needs more than two lines of 64 px is shown in parts, cut where they come out
  about equal, preferably after punctuation. The build lists the parts of every such sentence in
  `build/VERIFY_brief.md` ("Caption chunks") and in `onscreen.json` (`captions`). A part must not read as a
  different claim on its own ("DPO drops the separate reward"): reword, or force the break with ` | ` in the
  subtitle (`"DPO drops | the separate reward model"`); the mark is not shown.
- **Every sentence but the last cites at least one claim or figure** in `short.claims` / `short.figures`
  (`<scene id>.<index>` → ids). A number above 10 must come from a claim cited for that same sentence.
- **No new numbers and no new claims.** Do not compute a ratio or a difference unless the job has a `derived` claim
  for it. Keep the paper's qualifiers: say them, or put them on screen in the same scene (payoff card `qualifier`,
  figure `footnote`). The one that gets lost most easily is **what exactly was measured**: which pass (forward only,
  or forward and backward), which part of the model or pipeline (attention alone, or the whole model), per step or
  end to end. Then benchmark, split, metric direction, comparison set, training or tuning condition, hardware and
  input size, "up to", "on average". A caveat keeps what it is about: "not directly comparable" needs its "to what"
  (the paper's "to other sections of this work" is not "to the other rows of this chart").
- **Last sentence: the pointer to the full video.** It cites no claim, has no number, and says "full video" (in a
  Korean short: "전체 영상", "풀영상" or "본편"; for other languages the verifier checks it).
- **A short in another language** follows the job's `lang` (the skeleton copies it, and the narration engine with
  it). The first sentence still has at most 10 words (어절 in Korean). The length estimate counts Korean in
  characters (about 6.4 a second, from a small sample); as always, only the measured length counts.
- `allow_numbers` lists keys of the job's `allow_numbers` that this short shows or says (arXiv id, license version,
  product names such as H100). A name with a digit in it (T4, A100, GPT-2) that stands word for word in the quote or
  text of a claim the short cites needs no entry: it is that claim's wording. A short cannot allow a number of its
  own: a count that is only layout ("tile 1 of 15") is worded without the number ("first tile"). The license names
  the end card shows (`Apache-2.0`, `CC BY 4.0`) are not numbers for the check.
- **The plan is a starting point.** The script may cite claims the plan did not list; only `payoff_claims` must be
  the plan's. The skeleton copies the hook and payoff sentences from the plan once; after that `script.json` is the
  source, and `plan.json` is updated to match when they change.
- Scene `label` stays `""` in a short: its chip would land on the tag.
- Two shorts of one job may not share a payoff claim (or one derived from it) or a payoff number, and may not open
  on the same figure.

## The colour

Every paper gets one colour of its own, the `accent`. It draws what belongs to the paper: its bars and columns, the
payoff number, the end card. The background stays black. Choose it while planning, after reading
the paper, and write it into `plan.json` with a few words on where it comes from:

```json
{ "job": "1903.11027", "accent": "#5b8cff", "accent_why": "night driving is the angle; the blue of the paper's lidar plots",
  "angles": [ ... ] }
```

- **Where it comes from:** the colour the paper's own figures give its method or its data, or the subject (night
  scenes: a deep blue; a robot kitchen: a warm orange). Not a random pick and not the same colour for every paper.
- **Not a company's brand colour**, even for a paper from that company: the short is not affiliated with the
  authors, and a brand colour says it is. The engine's default green is one, and the check refuses it.
- **Readable:** the payoff number is drawn in it on the black background, so it needs a contrast of 4.5 or more,
  and it has to be a colour, not a gray. The check measures both.
- **One per paper.** The skeleton copies it into `short.accent` of every short of the job, and the check holds them
  to it. The templates take it as their `color` unless a scene gives another one; a hand-written scene imports it:
  `import { ACCENT } from '/engine/core.js'`.
- **Other colours are for contrast inside a scene:** gray for baselines (the templates do that), and one colour
  from the palette (`C.cyan`, `C.orange`, `C.pink`, `C.purple`, `C.yellow`) for a second method or a second
  measure. Do not use `C.green` for the paper: it is the full video's accent and the brand green named above.

## The frame

```
1080 x 1920
+----------------------------+    y    0..288    picture only (platform UI)
|  picture                   |
|..+----------------------+..|    y  288..1268   ZONE: text and numbers, x 120..960 (centre x = 540)
|  | ZONE  840 x 980      |  |
|  |  text, numbers       |  |    120 px on both sides
|  |                      |  |    y 1268..1500   caption band: 64 px bold, at most two lines; a longer sentence is
|  | captions             |  |                   shown as chunks, each timed by its share of the sentence
|..+----------------------+..|
|  picture                   |    y 1500..1920   picture only: a figure or the columns of a chart may carry on
+----------------------------+                   to the bottom edge
SAFE = ZONE + caption band = x 120..960, y 288..1500 (840 x 1212), centred on the frame
```

**The safe area is a rule for what must be read: text, numbers and captions.** Platform UI covers the top 288 px, the
bottom 420 px and a column of buttons at the right edge (about the last 120 px, from the middle of the screen down),
so none of those go there. A picture is not bound by it: a paper photo (`figureCompare`), a 3D scene or the columns
of a chart may run to the edges of the frame.

**Everything is centred on the frame.** The safe area keeps 120 px on both sides. Shorts on a phone are centred:
a title on top, the picture in the middle, a line under it. A layout shifted to the left to clear the buttons (the
margins of an ad spec: 48 px left, 192 px right) looks off-centre, which is how the first builds looked.

**The background is plain black.** A frame holds the subject, its labels and the captions, and nothing behind or
beside them: no tinted or animated backdrop, no blurred copy of a figure, no close-up added to fill a gap. An area
with nothing in it is black, and that is fine. (Earlier builds tinted the whole frame in one colour and animated it;
on a phone that was busy, and with the engine's default green it looked like one company's branding.)

The top margin is the one Google publishes for vertical video ads. Its bottom margin for ads is
672 px, a third of the screen; on a normal post the title, caption and audio rows take about 300-450 px, so 420 px
is used (the channel row starts at about 76% of the height, so the last caption line comes close to it). The platforms publish no figure for normal posts, so look at a new layout on a phone before it is posted.

- **Charts stay inside the safe area.** Columns stand on a floor line right above the captions and grow upward, with
  their labels on top. When the text above them leaves too little room, the template says so: shorten the
  qualifier or use `rowBars`.
- **Cards end above the captions.** Their text is at the top; a picture drawn by the card sits under it.
- **Figures cover the frame, and the text spreads over the whole safe area.** `figureCompare` stacks two images with
  the captions between them: the paper's name, then each image with its label on it and its point of interest inside
  SAFE, and the note and credit at the bottom of SAFE. Do not pile every label on the upper image.
- **The paper is named from the first frame** (the `tag` chip: short name and arXiv id), in the hook too.
- **Something moves.** A still image gets a slow push-in, a pan, a cross-fade between two frames or a wipe.
- SAFE lies inside the centred 4:5 crop (y 285..1635) that Instagram shows in the feed.

Sizes follow phone legibility: a 1080 px frame is shown about 390-430 pt wide, so captions at 64 px are 23-25 pt,
other text is 40 px or more and notes and credits are 36 px. `contact.jpg` uses 360 px tiles, close to a phone's
width in points: text that reads in the sheet at 100% reads on a phone.

One thing is measured, written to `build/onscreen.json` by preview and render, and failed by the check:
`violations`, every string drawn outside SAFE. (`fill` in the same file says how much of the strips above and below
SAFE holds anything; it is information only.)

Shapes are not checked for meaning: look at `preview_safe_*.jpg` and `contact_safe.jpg` (yellow = SAFE, red = covered
by UI, cyan = the 4:5 crop).

## Paper figures

When the paper's license allows it (`paper/meta.json` `figure_reuse` starts with "allowed": CC BY, CC BY-SA, CC0), a
short may show the paper's own result images, and should when the real model output is the point. Rules:

1. **Take the image from the PDF, unchanged.** `p2v figures <id>` lists the image objects of `paper.pdf` by page,
   in reading order, each with the place the page draws it (`at x 77 y 76, 89x89 pt`, measured from the top-left
   corner of the page): in a grid of panels, equal `y` is a row and `x` gives the column, so the object of "row 1,
   column 5" can be read off the list with the PDF page open. `p2v figures <id> --page N --object K[,K..]` writes
   those objects to `paper/figures/pNN_obj<object>.<ext>` with their bytes untouched (the highest resolution there
   is); without `--object` it writes every image of the page. Look at each file. Mind the size: a panel stored 224 px
   wide and drawn across the frame is enlarged about six times and looks soft. The build notes every figure drawn
   at more than 4 times its stored size (a REVIEW row for the verifier): prefer the paper's larger panels. Extracted files that no short
   cites are harmless (the `inputs:` hash covers only the cited ones) and may be deleted. Crop, zoom and motion
   happen on screen.
   **A figure the PDF draws as vector graphics** (a plot, a diagram) has no image object: take the region of the
   page instead. `p2v figures <id> --page N --render` writes the page with a grid every 50 points,
   labelled in points (`paper/figures/pNN_page.png`, a working file to delete afterwards); read the figure's left
   edge, top edge, width and height off it, then
   `p2v figures <id> --page N --rect X,Y,W,H` renders that region at 300 dpi to `pNN_rect_X_Y_W_H.png`. Leave the
   caption and the neighbouring text outside the rect. This needs `pdftoppm` (poppler). The entry in
   `figures.json` then has `"rect": [X, Y, W, H]`, `"dpi": 300` and `"poppler": "<version>"` instead of `"object"`;
   the check renders the region again and compares (equal pixels are required with the same poppler version;
   with another version the verifier compares the picture with the page). The numbers and words inside such a
   picture are the paper's: say only what the claims cited for the sentence cover.
2. **Register it** in `jobs/<id>/figures.json`:
   ```json
   { "paper": "2610.35607", "credit": "K. Kim, arXiv 2610.35607",
     "figures": [ { "id": "stop-base", "figure": "Fig. 1", "page": 1, "object": 2231,
        "file": "paper/figures/p01_obj2231.jpg", "flip": "v",
        "panel": "which row and column of the figure", "caption": "verbatim words of the caption",
        "shows": "what the image shows", "selected": true, "changes": "cropped", "note": "anything a verifier must know" } ] }
   ```
   `flip: "v"` when the PDF stores the image upside down. The check compares the file with the PDF object byte for
   byte and looks for the caption quote in `paper.txt`.
3. **Cite it** in `short.figures` for every sentence spoken over it, and load it with `loadFigures()` in `scenes.js`
   (it returns only the figures the script cites).
4. **Say where it is from, in the same scene:** `selected example (paper Fig. N)` (papers choose the examples they
   print; say so, small), the credit and license (`K. Kim, arXiv 2610.35607 · CC BY 4.0`) and the change
   (`cropped`). `figureCompare` takes them as `note` and `credit`; the end card repeats the credit. The check looks
   for four strings among the text of that scene: `paper <figure>` (`paper Fig. 12`), the license name as
   `paper/meta.json` has it (`CC BY 4.0`), the words of the entry's `changes`, and `selected example` (unless the
   entry says `"selected": false`). Keep `changes` to what was done to the picture's content (`cropped`, `two
   panels of 15`): it has to fit the note, one line of about 45 characters. Scaling an image up to fill the frame
   is display, not a change to name. **When the figure opens the short, all four are in frame 0** at full strength,
   because a feed shows that frame as the still: no fade-in on the label, the note or the credit (`figureCompare`
   draws them that way; the check reads the text of frame 0).
5. **Say only what the panel shows.** Labels are the paper's ("Base", "Ours", "fail", "success"). If a label is
   ambiguous, do not resolve it beyond what the paper states. A visible difference may be shown; a cause the paper
   does not give may not be claimed for it. A grid of panels without printed labels, whose caption gives only a
   range ("from 2 to 16 seconds, every 1 second"), does not label single panels: say the range, not a value per
   panel, unless the paper states the order.
6. **Never draw a model output.** A picture made for the short must not look like a result. Pictures that stand for
   how a model behaves carry the word `illustration` on screen.
7. **Only the paper.** Project pages, videos and repositories have their own terms, usually none stated: do not use
   them.
8. **Check what else is in the picture, before the image goes into a scene.** The paper's license covers what its
   authors made. A figure often shows more: a frame rendered in someone's simulator, an image from a dataset, the
   output of another party's model, a product or a logo. For every figure, find out and write it down in
   `figures.json`:
   ```json
   "third_party": { "status": "open",
     "what": "frame rendered in the X simulator: robot arm (Y), objects from Z, textures",
     "terms": "X: code MIT, datasets CC BY 4.0. Z: CC BY 4.0. Object W is a stock model: license type not stated",
     "sources": ["https://github.com/.../X", "https://.../license"],
     "checked": "2026-11-27",
     "credit": "Robot frames were rendered by the paper's authors in the X simulator (link; license).",
     "open": "what is still unverified, in one or two sentences for the user" }
   ```
   - How to check: read the paper's own words on where the image comes from (setup and appendix), then the license
     file and the asset folders of the simulator, dataset or model it names, then the license of each asset source
     those name (stock model sites, scanned-object sets, texture packs). Record the pages you read in `sources`.
   - `status`: `none` (everything in the picture is the authors' own work; `what` says why), `cleared` (every
     third-party part has terms that allow showing it in a published video, and `terms` names them) or `open`
     (something could not be verified, or its terms restrict use; `open` says what).
   - `credit` is the sentence that names every third party in the picture wherever the short is described (the
     simulator, and each asset source that asks for attribution, such as a CC BY object set). It speaks of the images
     that are registered and shown ("the two Fig. 1 images shown (row X, columns A and B)"), never of the whole
     figure, whose other panels may come from somewhere else. The build collects it,
     with the paper's own credit and the list of figures shown, in `build/CREDITS.md`: its first part is copied into
     the description of an upload, so the credit does not depend on anyone remembering it; its second part lists
     for the user what is not cleared.
   - `open` does not stop the build, because nothing is published by it. It is listed by the check, shown to the
     verifier, printed when the short is done and written into `build/CREDITS.md`. `figures.json` is the one record
     of figure use: the job's `BRIEF.md` describes the full video and is not edited for a short. Tell the user in
     the final report, with what was found and what was not: publishing is their decision.
   - If the terms clearly forbid the use (no redistribution of renders, non-commercial only for a monetized
     channel, "editorial use only"), do not use the image: pick another panel or draw an illustration.

## Templates (`engine/templates_vertical.js`)

| Template | Use |
|---|---|
| `figurePanel({ frames, tag, note, credit })` | One paper figure shown **whole**, as wide as the safe area, on a plate over the black background. For plots and diagrams, which are read with their axes, legend and title: use this, not `figureCompare`. `frames`: 1-3 of `{ img, label, chip, at, marks }` shown one after another; `marks` are dashed rings around a region, and a mark's `label: { text, bg, at }` is a chip beside its ring ("pink = PPO"): what a ring is about is said at the ring, where the eye already is. The template puts the chip at the place around the ring where it covers least of the figure (`side`, `dx`, `dy` place it by hand), measures how much of the figure's ink lies under it (`figure_labels` in `onscreen.json`), and the check fails a chip that hides data. (`chip` on a frame puts a key beside the frame's label instead, for a key that belongs to the whole figure.) Nothing else is drawn: a plot is busy enough |
| `figureCompare({ top, bottom, tag, aside, note, credit, heading })` | Two paper images on the whole frame, one above the captions and one below (this scene moves the captions to `seam`, between the images). Each side: `frames` (one image, or two that cross-fade: before and after), `focus` / `at` (which image point lands where), `label`, `verdict` (a chip that appears later: "fail", "success"), `ring` (an outline around a region) |
| `payoffCard({ value, unit, label, qualifier, rows, race, limit })` | The payoff number, large, with its conditions, over 2-4 columns that stand on a floor above the captions. `race: true` grows them at one speed (for times). `limit: { text, at }` shows the condition or limit of the scene's second sentence. Columns suit values far apart (41.7 against 7.3); for values within about twice each other use `rowBars` |
| `twoMeasures({ measures, heading, qualifier, limit })` | Two results with different units side by side (a speed-up and a memory saving, an accuracy and a time): each half has its number, label and 2-3 columns on its own axis, with a divider between them. The second half comes in with the scene's second sentence (`at` per measure changes that) |
| `rowBars({ heading, rows, min, log, lowerBetter, footnote })` | A result table with 2-6 rows as horizontal bars: label and value on one line, the bar under it. The axis note is printed (`axis starts at 50`, `log scale`, the direction) |
| `curveChart({ heading, points, labels, highlight, xLabel, yLabel, logX, footnote })` | A curve of 2-12 points drawn point by point, with the values of chosen points printed. `schematic: true` for a trend the paper only shows as a picture: no values, marked `schematic · not paper data` |
| `keyFigure({ heading, kind, rows \| steps \| draw, footnote, stage })` | `columns` (2-4), `steps` (2-4 cards with arrows; `arrows: false` for fact cards), or `custom` (`draw(ctx, S, { zone, frame })` paints the whole frame; `heading` is optional, so it can be a hook) |
| `tallCards({ heading, cards, footnote })` | 2-3 cards side by side, from under the heading down to the captions: text on top, `draw(ctx, S, box, a)` paints the card's picture under its text |
| `shortEndCard({ title, cta, ctaReels, lines })` | The pointer to the full video and the credits of the long video's end card. Leave `cta` and `ctaReels` out for the default lines (YouTube: tap the link below; Reels: the channel's handle); a short in another language gives its own |

**A 3D scene of the full video** can be shown again instead of being drawn anew: `reuse3D(full.someScene(), { fov,
width, at, overlay })` keeps the scene and its animation, reframes the camera for 9:16 every frame and drops the
full video's 16:9 overlay.

```js
import { reuse3D, tagChip } from '/engine/templates_vertical.js';
import * as full from '/jobs/1903.11027/scenes.js';          // the job's own scenes, by URL
export const hook = () => reuse3D(full.rig(), {
  fov: 40,          // the vertical field of view the scene was built with: persp(40) in the job's scenes.js
  width: .8,        // share of the 16:9 picture's width that fits the frame: 1 = all of it (small), 0.32 = the full video's scale
  at: .36,          // where the centre of that picture lands, as a share of the frame height from the top
  overlay(ctx, S) { tagChip(ctx, 'nuScenes · arXiv 1903.11027'); }   // the short's own labels, inside ZONE
});
```

`S.P(k)` counts the short's sentences, so give the short's scene as many sentences as the animation expects, or
drive it by `S.t`. The scene's own background colour is replaced by the short's black. 2D scenes of the full video are laid out for 1920x1080
and are drawn again for the short. A short that imports the job's scenes has them in its `inputs:` hash.

Numbers are never animated as counting digits: every string drawn is checked against the claims. A template throws
when its content does not fit; shorten the text instead of shrinking it.

`figureCompare` with every option (only `frames`, `label`, `note` and `credit` are required):

```js
const FIG = await loadFigures();                         // { id: canvas } of the figures the script cites
export const hook = () => figureCompare({
  tag: 'NWM · arXiv 2412.03572',                         // the paper's chip, top left of SAFE
  aside: 'simulation',                                   // a small chip at the right end of the tag row
  labelInTagRow: false,                                  // true: the upper label sits in the tag row, leaving the upper image more room
  top: {
    frames: [FIG['base-mid'], FIG['base-final']],        // one image, or two that cross-fade (before, after)
    swap: S => S.P(1, .1, .4),                           // 0..1: how far the second frame has replaced the first (default: early in sentence 1)
    label: 'Base policy',                                // the paper's own label, on this image
    verdict: { text: 'fail', color: C.red, at: 1, from: .3 },   // a second chip from sentence 1 on, 30% into it
    focus: [.5, .62],                                    // the point of the IMAGE that matters: fractions of its width and height (0,0 = top left)
    at: [540, 700],                                      // where that point lands on the FRAME, in pixels (default: the middle of this side's room)
    zoom: 1.1,                                           // multiplies the common zoom for this side
    ring: { at: [.5, .62], rx: .12, ry: .08, from: 1, delay: .2 }   // dashed outline, in fractions of the image, from sentence 1 on
  },
  bottom: { frames: [FIG['ours-final']], label: 'Ours', verdict: { text: 'success', color: C.green, at: 1 } },
  zoom: 1.18,                                            // image width in frame widths (1 = the image is as wide as the frame)
  push: .05,                                             // slow push-in over the scene: +5%
  seam: SEAM,                                            // y of the middle of the caption band between the two images
  heading: '', headingAt: 0,                             // an optional line under the upper label, from sentence `headingAt` on
  note: 'selected examples (paper Fig. 1) · cropped',    // one line, about 45 characters
  credit: 'K. Kim, arXiv 2610.35607 · CC BY 4.0'         // one line
});
```

An image always covers its half of the frame: `focus`, `at` and `zoom` choose which part is seen, and a position
that would leave a gap is moved back to the edge. To show a darker or lower part of an image, move `focus` down
(`[.5, .8]`) instead of choosing another panel. That cropping suits photos and renders. **A plot or a diagram is
shown whole**, with `figurePanel`:

```js
export const hook = () => figurePanel({
  tag: 'DPO · arXiv 2305.18290',
  frames: [
    { img: FIG['tldr-temp'], label: 'Summaries: win rate',          // the first frame is there from frame 0
      marks: [{ at: [.78, .62], rx: .14, ry: .2, from: 1,            // a dashed ring: centre and radii in fractions of the image, from sentence 1 on
                label: { text: 'pink = PPO', bg: '#e7298a' } }] },   // a chip beside the ring; the template finds an empty part of the plot for it
    { img: FIG['imdb-frontier'], label: 'Sentiment: reward vs KL', at: 2 }   // replaces the first one with sentence 2
  ],
  note: 'paper Fig. 2 · panels separated',                           // "selected": false in figures.json: a whole plot is not a selected example
  credit: 'R. Rafailov et al., arXiv 2305.18290 · CC BY 4.0'
});
```

The chart templates, each with every row shape it takes (all of them also take `tag`, the paper's chip, and
`sentence`, the sentence that starts the reveal):

```js
payoffCard({ tag, value: '15.4', unit: 's', label: 'per image, this method', qualifier: 'Table 3 · one H100',
  rows: [{ label: 'Baseline', value: 54.5, text: '54.5 s' }, { label: 'Ours', value: 15.4, text: '15.4 s', color: C.cyan }],   // 2-4; the last row takes the scene colour
  race: true, limit: { text: 'needs a trained value head', at: 1 } });
twoMeasures({ tag, heading: 'Faster and smaller', qualifier: 'GPT-2 medium, A100',
  measures: [{ value: '7.3', unit: 'ms', label: 'runtime, lower is better', rows: [{ label: 'Standard', value: 41.7 }, { label: 'Ours', value: 7.3 }] },
             { value: '4.4', unit: 'GB', label: 'memory traffic', rows: [{ label: 'Standard', value: 40.3 }, { label: 'Ours', value: 4.4 }], at: 1 }] });
rowBars({ tag, heading: 'Win rate on news articles', min: 0, lowerBetter: false, footnote: 'Table 1 · GPT-4 judge',
  rows: [{ label: 'DPO · temp 0', value: 0.36, hi: true }, { label: 'PPO · temp 0', value: 0.26, color: C.pink },   // 2-6; hi = the paper's own row; color = a row's own colour
         { label: 'DPO · temp 0.25', value: 0.31, hi: true, at: 1 }, { label: 'PPO · temp 0.25', value: 0.23, color: C.pink, at: 1 }] });
curveChart({ tag, heading: 'Accuracy by training steps', xLabel: 'steps (thousands)', yLabel: 'top-1 accuracy, %',
  points: [[1, 41.5], [2, 52.3], [4, 57.4], [8, 59.2], [16, 60.9]],   // 2-12 [x, y] pairs, every value from a cited claim
  logX: true, labels: [0], highlight: 4 });                           // print y at index 0; ring and print index 4
keyFigure({ tag, heading: 'Human raters', kind: 'columns', footnote: 'Table 2',
  rows: [{ label: 'GPT-4 (S)', value: 47 }, { label: 'GPT-4 (C)', value: 54 }, { label: 'Human', value: 58, at: 1 }] });   // 2-4 columns
```

`tallCards` cards: `{ title, text, color, at, draw }`. `title` is required; `text` is the line under it; `at` is the
sentence that brings the card in; `draw(ctx, S, box, a)` paints the card's picture in `box = { x, y, w, h }` (the
part of the card under its text; `a` is the card's opacity) and draws no text.
`keyFigure` with `steps` stacks 2-4 cards in ZONE, above the captions.

### A scene written by hand

A paper whose license grants no figure reuse (the arXiv default) has no figure to open on, and most "how it works"
scenes fit no template: write the scene. A scene is an object with `draw(ctx, S)`, called once per frame.

```js
import { ambient, tagChip, pill, ZONE } from '/engine/templates_vertical.js';
import { C, W, H, eo, seg, rrect, arrow, rng } from '/engine/core.js';

const DOTS = (() => { const r = rng(7); return Array.from({ length: 90 }, () => [r(), r(), r()]); })();   // fixed: every render is the same
export const how = () => ({
  draw(ctx, S) {
    ambient(ctx);                                                    // 1. the plain black background
    const settle = eo(S.P(0, .1, .8));                               // 2. the picture: to the frame edges, moving from frame 0
    for (const [u, v, w] of DOTS) {
      const x = W * u + (W / 2 - W * u) * settle * .7 + Math.sin(S.t * 2 + w * 6) * 12 * (1 - settle), y = H * v;
      rrect(ctx, x - 14, y - 14, 28, 28, 6, w > .5 ? C.cyan : C.orange, null, 0, .35 + .5 * w);
    }
    arrow(ctx, W / 2, 380, W / 2, H - 120, C.white, 8, eo(S.P(0, .5, 1)), .9, 26);
    tagChip(ctx, 'Paper · arXiv id');                                // 3. text: inside ZONE, 36 px or more
    pill(ctx, 'scattered at first', ZONE.x + 6, ZONE.y + 76, { size: 40, weight: 800, color: C.orange, alpha: 1 - settle });
    pill(ctx, 'lined up by the method', ZONE.x + 6, ZONE.y + 76, { size: 40, weight: 800, color: C.cyan, alpha: eo(S.P(0, .6, .8)) });
    pill(ctx, 'illustration', ZONE.x + 6, ZONE.y + ZONE.h - 58, { size: 36, weight: 600, alpha: eo(seg(S.t, .2, .7)) });
  }
});
```

`S` is the scene clock: `S.t` seconds into the scene, `S.dur` its length, `S.P(k, a = 0, b = 1)` the progress 0..1
through the part a..b of sentence k's time (0 before, 1 after). Tie every reveal to the sentence that says it.

| Helper | What it does |
|---|---|
| `ambient(ctx)` | The plain black background over the whole frame. First call of a scene that draws its own picture |
| `tagChip(ctx, tag, alpha)` | The paper's name at the top left of ZONE. A hand-written scene calls it itself; returns the chip's width |
| `pill(ctx, text, x, y, { size, weight, color, bg, alpha, align })` | Text on a dark plate, readable over a picture. (x, y) is the plate's **top** left (top right with `align: 'right'`); the plate is `1.42 * size` tall; returns its width |
| `block(ctx, text, x, y, maxW, { size, weight, lh, align, color, alpha, shadow })` | Wrapped text; y is the **top** of the first line; returns the y under the last line |
| `lines(ctx, text, maxW, size, weight)`, `fit(ctx, text, maxW, max, min, weight, maxLines)` | The wrapped lines; the largest size at which the text fits |
| `columns(ctx, S, rows, { top, color, grow })` | Columns standing on a floor line above the captions, labels on top |
| `loadFigures()`, `place(ctx, img, rect, { focus, at, zoom, alpha, fit })` | Paper figures (above): load the cited ones and draw one into `rect`. Default `fit: 'cover'`: the image is `zoom` frame widths wide (1 = 1080 px; it is enlarged further if it would not cover `rect`), clipped to `rect`; `focus: [fx, fy]` is the point of the image (fractions, default its centre) that lands on `at: [x, y]` (frame pixels, default the centre of `rect`). `fit: 'contain'`: the whole image inside `rect`, centred, nothing cut off (`zoom`, `focus`, `at` are ignored). Returns the box `{ x, y, w, h }` the image was drawn in |
| `ZONE`, `FRAME`, `SEAM` | The text zone `{ x, y, w, h, cx }`, the whole frame, the default seam of `figureCompare` |
| from `core.js`: `txt(ctx, s, x, y, { size, color, align, weight, alpha, shadow })` | One line of text; y is the **baseline** |
| from `core.js`: `rrect(ctx, x, y, w, h, r, fill, stroke, lw, alpha)`, `panel(ctx, x, y, w, h, alpha, border)`, `arrow(ctx, x1, y1, x2, y2, color, lw, prog, alpha, head)` | Shapes: rounded box, dark card, arrow drawn up to `prog` |
| from `core.js`: `eo`, `ease`, `seg(t, a, b)`, `clamp`, `lerp`, `rng(seed)` | Easing, a 0..1 ramp between two times, a seeded random source (never `Math.random`: renders must repeat) |

- **Pictures and text both centre on the frame (x = 540);** ZONE is x 120..960. Fill the width: a
  picture 400 px wide in a 1080 px frame reads as a diagram, not as a picture.
- The captions are drawn by the player with their own plate, in the caption band; a scene object may set
  `captionTop` to move them inside SAFE.
- The part of the picture that carries the point stays inside SAFE; what runs into the bottom strip is the rest of
  it (the floor, the source, the tail of a column), which nobody has to read.
- The templates in `engine/templates.js` are for 16:9 and do not work here; the primitives of `core.js` do.
- Any picture drawn for the short that stands for how a model or an algorithm behaves, or for its data, says
  `illustration`. One whose sizes encode the paper's numbers says so instead (`widths to scale`).

## The MP4

1080x1920, 30 fps, H.264 (yuv420p, limited-range BT.709, CRF 20, faststart) and AAC 48 kHz stereo. These are the
upload recommendations YouTube Shorts and Instagram Reels share. `build/frames` is deleted after the mux under the
same rule as for a job.

`p2v smoke --short` renders the bundled portrait fixture `jobs/_smoke/shorts/demo` (toolchain only, no claims).

## Not done yet (phase 2)

- The full video's templates (`engine/templates.js`) are laid out for 1920x1080 with text sizes for a monitor, so
  a short does not call them; it uses the portrait template that does the same job:
  `hBars` → `rowBars`; `barCompare`, `groupBars`, `splitBar` → `payoffCard`, `keyFigure` columns, `twoMeasures`;
  `lineChart`, `sketchCurves` → `curveChart`; `flow`, `ablationLadder`, `countFunnel` → `keyFigure` steps;
  `cardGrid`, `bulletCards` → `tallCards` or steps with `arrows: false`; `endCard` → `shortEndCard`.
  `titleCard` and `whereStrip` have no place in a short (it opens on a picture and has no chapters). Still
  without a portrait version: `checkTable`, `dotAxis`, `seriesStrip`, `laplaceField`: draw them as a `custom`
  scene. The 16:9 parts of `engine/main.js` (caption width, label chip, background grid) stay landscape-only.
- Reusing a job's 2D custom scenes in portrait (3D scenes: `reuse3D`).
- Embedded images other than JPEG and 8-bit Flate RGB or gray (JPEG 2000, CMYK, indexed colour) are not written
  as they are stored: take the region with `--rect` instead. Where the PDF draws an image upside down, `flip` is
  set by hand.
- A measure of what a picture shows. `detail0` says that frame 0 is not just the black background; it cannot tell
  a good picture from a busy one. That stays with the verifier and the user.
- Word-level caption timing (needs alignment from the TTS engine). Chunks are timed by their share of the text;
  a chunk boundary after punctuation moves to the nearest pause found in the narration (`timing.json` `pauses`).
- Frame rates other than 30, and 1:1 and 4:5 formats. The player and the safe area follow `format`, but the
  templates and the checks are written for 1080x1920 at 30 fps, which is what Shorts and Reels both take.
