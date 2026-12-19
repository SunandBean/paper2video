# Thumbnails

A thumbnail is a 1280x720 JPEG (under 2 MB) for a finished, verified video, with a 320x180 copy that shows how it
reads in a phone's feed. It is drawn locally from data: 2-4 words that rest on claims the video already verified, a
tag that names the paper, and one picture of the paper's idea, drawn as a vector scene of known primitives (with
optional local PNG/JPEG artwork). No model, account, key or network is used, and p2v uploads nothing.

There are two kinds of output, kept apart:

- **Preview** (`build/preview-<inputs>.jpg`): what the checks and the layout produced. It is not approved, and it is
  never called verified. Runs without approval stop with `PREVIEW ONLY, not approved`.
- **Release candidate** (`approved/<job>_<slug>-<inputs>.jpg`): the same bytes, copied only when a `REVIEW.md` by a
  reviewer who did not make the thumbnail approves exactly this image, and the job's verification is a current PASS.
  Setting it as the video's custom thumbnail is up to you.

## Steps

| # | Step | Command / output |
|---|---|---|
| 1 | Brief | `p2v thumbnail <id> --plan` with no plan yet: the claims the words may rest on (said in the verified video, opinions left out), the rules and the plan schema. Exit 4; it writes nothing |
| 2 | Plan | Write `<jobs>/<id>/thumbnails/plan.json`: the paper's colour and 1-3 concepts (below). Nothing else is written at this stage |
| 3 | Show | `p2v thumbnail <id> --plan` again checks the plan and prints it. Show the concepts to the user; build the one they pick |
| 4 | Skeleton | `p2v thumbnail <id> <slug>` creates `thumbnails/<slug>/thumb.json` from the concept (exit 4). It never replaces an existing one |
| 5 | Draw | Write the picture into `scene.items` (or give local artwork in `art`), the illustration note, and check the tag |
| 6 | Build | `p2v thumbnail <id> <slug>`: check, draw, write the preview, the 320x180 copy, the box overlay and the review brief. It stops with exit 5 (preview only) |
| 7 | Look | `build/preview-<inputs>.jpg`, `build/mobile-<inputs>.png` and `build/safe-<inputs>.jpg` (cyan: the picture; yellow: text boxes; red: the duration badge zone, with a badge and a progress bar drawn as YouTube does) |
| 8 | Review | A reviewer who did not make it (a fresh-context subagent or another model) follows `build/review-<inputs>.md` and writes `thumbnails/<slug>/REVIEW.md` |
| 9 | Candidate | `p2v thumbnail <id> <slug>` once more: with an approving `REVIEW.md` for these inputs and this image, and a current PASS, it copies the preview to `approved/` and prints `"uploaded": false` |

Exit codes: 0 approved candidate written (or there already), 1 a check failed or the layout was refused, 2 usage or
the job is not a verified video as it is now, 4 something has to be written first, 5 preview only (a reviewer has to act).

## The gate

The job has to be a verified video as it is now, judged by the same helper as `p2v render`
(`review.gate_reason`): its `VERIFY.md` passes for exactly the current `script.json`, `claims.json` and scenes, and
the second review passed where the job's claims schema asks for one. Neither `--no-gate` nor `P2V_GATE=off` skips
this check. Even with `reviewer=off`, thumbnails require any second review specified by the schema.
A job whose PASS was written before reports named their inputs ("legacy") can have previews; an approved
candidate needs a current PASS, so verify it again first (`p2v verify <id>`).

## plan.json

```json
{ "job": "<id>", "accent": "#ff9f43", "accent_why": "where the colour comes from",
  "concepts": [ { "slug": "short-slug", "hook": "why someone who sees it in a feed would click",
      "headline": "TWO TO FOUR WORDS", "emphasis": 3, "claims": ["c07"], "source": "scene.1",
      "metaphor": "the one picture that carries the idea", "why": "optional" } ] }
```

- 1-3 concepts (YouTube's Test & Compare takes up to three thumbnails of one video), with different slugs and
  different headlines.
- `accent` is the paper's one colour, chosen as for shorts (`references/shorts.md`, "The colour"; the same check
  applies). When the job has shorts, use their colour.
- `claims`: 1-4 claim ids of the job's `claims.json`, each said in the video and not an opinion. `source` is the
  sentence of the video the words come from (`<scene id>.<n>`), and it has to use one of the cited claims.
- `emphasis`: the index of one word drawn in the accent colour, or null.

## The words

- **Headline:** 2-4 words a glance takes in (letters, digits and `% × . , ' ! ? & + : / -`). The size is chosen
  automatically: the largest size from 150 px down to 60 px at which some breaking of the words into lines fits its
  box, every line whole. If none fits at 60 px the build refuses and names the word that is too long; words are never
  shrunk below 60 px, squeezed or cut.
- **Numbers** only from the cited claims (digits or number words). A qualifier the paper puts in front of the number
  stays: dropping "up to", "at most", "on average", "median", "peak" fails; dropping "about", "nearly", "over" is a
  REVIEW row. Replacing a maximum with an average fails. A numeric percentage or multiplier needs that unit in the
  cited evidence. A table number identifies a source, not a result. Review briefs list table rows and values or
  the calculation behind a derived claim. Check the meaning and scope of every number by hand too; the parser is not a
  semantic verifier.
- **No promise beyond the paper:** absolute and hype words (best, beats, the only, first to, SOTA, insane,
  breakthrough, replaces, ...) fail unless a cited claim says the word itself, and then they are a REVIEW row. Units the rules
  module would rule on are REVIEW rows too.
- **Tag:** a line of its own above the headline, at most 60 characters: the paper's short name and its arXiv id
  (`Name · arXiv 2601.00001`). A number in it comes only from the id or the name; no absolute or hype word.
- The words are text in `thumb.json`, drawn by the renderer. The picture contains no text.

## The picture

One strong visual metaphor of the paper's idea, not a screenshot of the video, not a chart of results, and nothing
that looks like model output or data. `illustration` says in words what it shows and that it is an illustration.

`scene` is data, `{ "bg": null | colour, "items": [ ... ] }`, drawn in a square of 1000 x 1000 units that fills the
picture box (640x640 px at the left). At most 300 items; coordinates -1000 to 2000 (parts may run off the edge; the
box clips them). Unknown types or fields fail: nothing in a scene is run as code.

| type | required | optional |
|---|---|---|
| `rect` | `x y w h` | `r` (corner radius), `rotate` (degrees) |
| `circle` | `cx cy r` | |
| `ellipse` | `cx cy rx ry` | `rotate` |
| `arc` | `cx cy r from to` (degrees) | |
| `line` | `x1 y1 x2 y2` | |
| `arrow` | `x1 y1 x2 y2` | `head` (length of the head) |
| `poly` | `points` (2-200 pairs `[x, y]`) | `closed` (true or false) |
| `grid` | `x y cols rows w h` (at most 400 cells) | `gap`, `r`, `on` (cells `[col, row]`), `onFill` |

Every item may have `fill`, `stroke`, `width` (0-200), `alpha` (0-1), `dash` (1-4 lengths) and `cap` (round, butt,
square). A colour is `"#rrggbb"` or one of `accent bg white gray dim cyan orange pink purple yellow red`. An item
other than a line, arrow or arc needs a fill or a stroke.

**Artwork** (optional, instead of or under the scene): `"art": { "file": "art/picture.png", "fit": "contain" | "cover",
"credit": "who made it", "license": "under which terms", "generated": false, "tool": "if generated", "note": "" }`.
The file is a local PNG or JPEG inside `thumbnails/<slug>/` (a relative path, no `..`, not a link out of it), at most
10 MB and 8192 px a side, at least 256 px, and its bytes must match its extension. Drawn larger than 1.5 times its
size it is a REVIEW row. Credit and license are shown in the review output; a generated picture names its tool. No
third-party logo or likeness. Paper figures are not used in thumbnails.

**Channel mark** (optional): `"brand": true` draws the name and logo of `<work folder>/brand/brand.json`
(`P2V_BRAND` to point elsewhere) at the bottom left of the text column, left of the badge zone. `false` draws none.

## The layout

Fixed boxes on 1280x720 (`engine/thumb_layout.mjs`): the picture at the left (32, 40, 640x640), the tag (712, 48,
520x48), the headline (712, 124, 520x472), the channel mark (712, 624, 340x56). The bottom right corner (from x 1072,
y 616) is the duration badge zone: nothing is drawn there. Every run measures the strings drawn and refuses the
preview if one runs off the thumbnail, is cut by its box, reaches the badge zone, or a headline line is under 60 px
(15 px on the 320x180 copy). Fonts are the bundled Liberation Sans; nothing is fetched.

## Files

```
thumbnails/plan.json                       the concepts (written by the agent)
thumbnails/<slug>/thumb.json               words, claims, source, picture (written by the agent)
thumbnails/<slug>/art/...                  optional local artwork
thumbnails/<slug>/build/preview-<h>.jpg    1280x720 preview, under 2 MB (4:4:4 JPEG)
thumbnails/<slug>/build/mobile-<h>.png     320x180 copy
thumbnails/<slug>/build/safe-<h>.jpg       the boxes and the badge zone over the preview
thumbnails/<slug>/build/layout-<h>.json    every string drawn, its size, lines and box
thumbnails/<slug>/build/review-<h>.md      the reviewer's brief: source copy, attribution, rows to rule on
thumbnails/<slug>/REVIEW.md                the review (written by the reviewer)
thumbnails/<slug>/approved/<job>_<slug>-<h>.jpg   release candidate
```

`<h>` is the inputs hash: `thumb.json`, the cited claims, the job's verified files and verification reports, the artwork,
the channel mark when drawn, and the renderer (including the encoder script, layout code and fonts). Any change
gives new names, so the earlier files stay and an old review no longer applies.

The CLI rechecks the plan on each build. It redraws the preview, mobile copy, overlay
and layout on every run, comparing existing files byte for byte. Different results (including changes from a
different font or encoder environment) stop the build without overwriting the files. Use the same environment for
review and release. Existing review briefs are preserved. `build/` and `approved/` are git-ignored.

## REVIEW.md

```
# Thumbnail review: <id>/thumbnails/<slug>
reviewer: <model or name>, <date>
inputs: <h>
image: <the preview's sha256, first 12 hex characters>

| item | verdict | note |
|---|---|---|
| identity | ok | |
| headline | ok | |
| source | ok | |
| numbers | ok | |
| qualifiers | ok | |
| picture | ok | |
| rights | ok | |
| mobile | ok | |
| badge | ok | |

thumbnail: APPROVED | CHANGES | REJECTED
```

Replace the placeholders and choose exactly one decision, e.g. `thumbnail: APPROVED`. Approval needs each row
exactly once with `ok`, a named `reviewer:`, and the `inputs:` and `image:` of the current preview. A later round
appends `## Round N` with its own lines and rows; the last one counts and inherits nothing from earlier rounds.
The review brief says what each row asks. Use regular files, not symbolic links, for the job reports and review.

## Limits

- The scene has no text primitive: every word on a thumbnail is the tag, the headline or the channel name.
- Paper figures are not drawn in thumbnails, and no image is generated: artwork is a local file you provide.
- The reviewer is named in `REVIEW.md`, but p2v cannot prove who wrote it: use a reader that did not make it.
- Previews accumulate in `build/` under new names as the inputs change; `p2v clean` does not touch them.
