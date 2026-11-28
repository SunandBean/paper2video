# Verification (replaces script approval)

The writer and the verifier must be different contexts. The agent that wrote the script does not
grade it. Spawn a fresh subagent (ideally a different model) that sees only: `paper/paper.txt`,
`paper/meta.json`, `script.json`, `claims.json`, the scene files, `build/VERIFY_auto.md`, `build/preview_*.jpg`,
`build/onscreen.json`, and this file. It runs after the scenes exist and the preview is made (SKILL.md step 9).

## Layer 1. Numbers and sentences (mechanical, `p2v check <id>` = `scripts/check_claims.py`)
Required: **FAIL 0, WARN 0**.

Numbers it looks at: subtitles, narration text, string literals in the job's `.js` files, and `build/onscreen.json`,
the list of every string the player actually drew (written by `p2v preview` and `p2v render`). The last source is
what catches numbers that templates draw from JS values (bar values, axis ticks, `${v.toFixed(1)}s`).
Narration numbers are read both as digits and as English number words ("sixty point nine" = 60.9).
A number counts as covered only through a claim that itself passed, or through `allow_numbers` with a reason
(axis gridlines, animated parameter values, ids, product names like H100 read aloud). A subtitle or narration
number above 10 must also come from a claim whose `used_in` lists that sentence, so a count of 42 objects cannot
vouch for "42% higher". `table` claims are searched only inside the cited table (between the neighbouring captions). Illustrative numbers that are not from the paper must not
appear on screen unless they are labeled as illustrative there.

claims.json kinds:
| kind | required fields | passes when |
|---|---|---|
| `quote` | `quote` (verbatim from paper.txt, prose only, avoid math glyphs) | substring match after whitespace/hyphenation normalization |
| `table` | `table` ("Table 9"), `row` (row label as printed), `values` (exact printed strings) | caption exists and one text line holds the row label and all values |
| `derived` | `from` (claim ids), `derivation` (show the arithmetic), `on_screen_label` | always REVIEW: verifier recomputes |
| `opinion` | `on_screen_label` | always REVIEW: verifier judges framing |

Coverage: every number in subtitles and on-screen string literals must appear in some claim's
`values`/`quote`/`text`/`row`/`table`/`derivation`, or in `allow_numbers` with a reason.
Rounded display values go in the claim `text` next to the exact value ("31.26 (≈31)").

## Layer 2. Conditions and context (verifier)
For each result claim, check the conditions the paper attaches, and that the video keeps them:
- benchmark, split, metric direction (higher/lower is better), units
- comparison set ("among compared methods") and who the baseline is
- training condition (fine-tuned per benchmark? ablation subset? number of cameras?)
- hardware and input size for speed/memory numbers
- whether a number is the paper's headline or a cherry-picked row
Verdict per claim: `ok` / `missing-qualifier` / `misleading` / `wrong`.

## Layer 3. Flow (verifier)
- Script order follows the paper's logic: problem → method → results → limits.
- The paper's own contributions are not confused with prior work it cites (e.g. VGGT, PETR, Instant NuRec).
- The headline claims in the abstract are represented; nothing important is contradicted later in the paper.
- Limitations section is reflected. If a design choice hurt a metric (an ablation got worse), the video does not hide it.
- No claim the paper does not make ("real-time", "state of the art" without qualifier, "first ever").

## Layer 4. Screen (verifier, with `build/preview_*.jpg` or `contact.jpg`)
- On-screen numbers = subtitles = claims (same rounding everywhere).
- Approximations and opinions carry the `on_screen_label` shown in claims.json.
- Text does not overflow panels, collide, or sit under subtitles; nothing important is off-frame.
- Every mechanism scene has a location cue first.

## Layer 5. Licensing (verifier)
- `meta.json.license` and `figure_reuse` recorded in BRIEF.md.
- No paper figures unless allowed; if used, credited with "adapted from ..., CC BY 4.0, changes made".
- No dataset imagery (Waymo, nuScenes, etc.) inside the video unless its terms allow it.
- Voice and music licenses recorded. No logos.

## Output: `jobs/<id>/VERIFY.md`
```
# Verification: <id>
verifier: <model/agent>, date
layer1: FAIL 0 WARN 0 (attach VERIFY_auto summary)
| claim | layer | verdict | note | fix |
...
overall: PASS | FIX-AND-RERUN | BLOCKED (needs user)
```
Loop: fix → re-run layer 1 → re-verify changed claims. Stop after 3 loops and report BLOCKED with
the open items. Only a PASS goes to the final render.

## Shorts (`jobs/<id>/shorts/<slug>/`)
A short retells part of a job that already passed, in 6-9 sentences. It cannot add claims: it cites claim ids of the
job's `claims.json`, and it may show images of the paper that the job's `figures.json` registers. What can go wrong
is the shortening itself and the use of those images, so that is what its verifier checks. The verifier is again a
fresh context that did not write the short. It reads only the files listed in `build/VERIFY_brief.md` (written by
`p2v short <id> <slug>` when it stops with exit code 5), which also puts the paper's words, the full video's
sentence and the short's sentence side by side for every claim, and lists every paper figure with its page.

**S1. Mechanical** (`p2v check <id>/shorts/<slug>` = `scripts/check_short.py`). Required: **FAIL 0, WARN 0**.
On top of layer 1 it checks: 1080x1920 at 30 fps; 6-9 sentences; every claim id exists in the job; every sentence
but the last cites a claim or a figure; the first sentence has at most 10 words; the payoff sentence (`short.payoff`)
has a number that `payoff_claims` vouch for; the last sentence cites no claim, has no number and points to the full
video; no other short of the job has the same payoff claim or number or opens on the same figure; at most 3 shorts
per job; every figure file is byte for byte the image object of `paper.pdf` and its caption quote is in the paper;
the scene that shows a figure also shows its source, license, change and selection note; no text outside the safe
area (`build/onscreen.json` `violations`).

**S2. Qualifiers kept** (the main job of this verifier). For every claim in the brief, list the conditions the paper
attaches (what exactly was measured: which pass, which part of the model or pipeline, per step or end to end; then
benchmark, split, metric direction, comparison set, training or tuning condition, number of seeds, simulation vs.
real, hardware and input size, "up to", "on average") and check that the short keeps each one that
changes how the number reads. A condition may be spoken or shown (payoff card qualifier, figure footnote), but it
must be on screen in the same scene as the number. Verdict per claim: `ok` / `missing-qualifier` / `misleading` /
`wrong`. The full video's sentence is the reference: a condition it kept and the short dropped needs a reason.

**S3. Nothing new.** No number, comparison, cause, ranking or superlative that the cited claims do not carry.
A ratio the short computes itself ("three times faster") is new unless the job has a `derived` claim for it.
`derived` and `opinion` claims keep their `on_screen_label`.

**S4. The hook and the payoff.** The first two seconds are a picture (a paper figure with real results, or an
original animation), not a number card, and the first frame already shows it. Look at the first tile of
`contact.jpg` (frame 0) as a still: one subject that is large enough to read on that tile; a tension the first
sentence names (two outcomes, a before and an after, something visibly wrong), not a decoration of the topic; few
words (tag, labels, and a figure's note and credit). FIX-AND-RERUN if frame 0 is a title, a number card, an empty
stage or a page of text. The first sentence is short, is about
this picture, could not open a video about another paper, and promises nothing the short does not deliver. If it is
a question, the short answers it with what the paper shows, no more: a single selected example is not proof that the
method always wins. The payoff number is the claim's number, it is the paper's own result under the stated
condition, and it is not a cherry-picked row set against the paper's headline. A hook figure and a payoff number
that come from different variants or settings of the method must not be presented as one result.

**S5. Screen** (with `build/preview_*.jpg` and `build/preview_safe_*.jpg`). The short has a colour of its own
(`short.accent`; `plan.json` says where it comes from): it fits the paper, it is not a company's brand colour, and
text drawn in it reads. Text that belongs to a paper figure (a plot title, a legend) is not shown cut off or at
caption size outside the yellow box: there it reads as a broken word of the short. On-screen numbers = captions = claims.
Text is readable at phone size and nothing overlaps. On the safe-area sheets (yellow box = safe area, red = covered
by platform UI, cyan = the 4:5 feed crop) every word and every number is inside the yellow box. The one exception is the channel's own mark (a small logo and
the channel's name from `brand/brand.json`, centred just above or just under the box): it is the channel's, not text
of the short, and it is meant to sit there. The background is plain black:
nothing is put behind or beside the subject to fill the frame (no tinted or animated backdrop, no second copy of
a figure or a chart), and charts, cards and the end card stay inside the yellow box. Only a paper photo shown with
`figureCompare` or a reused 3D scene covers the whole frame. The part of a figure that carries the point is not hidden behind the captions. Captions are chunks of a
sentence: check that no chunk reads as a different claim on its own.

**S6. End card and licensing.** The last sentence points to the full video and claims nothing, and it does not
say "tap the link" (the Reels render has no link; the sheets show the YouTube render). The end card carries
authors, arXiv id, license, "not affiliated" and the narration voice (check them against `paper/meta.json` and the
License section of `BRIEF.md`; that section describes the full video, so "figures not used" there is no finding:
what a short shows of the paper's figures is recorded in `figures.json`), plus the credit of any paper figure the short showed, and it is on screen long
enough to read (about 5 s). `build/CREDITS.md` (the lines for a description) names the paper, the
figures shown and every third party whose work is in them, and lists what is not cleared; each credit is true of the
images shown, not a statement about a whole figure. Layer 5 applies.

**S7. Paper figures** (only when the brief lists any). Open `paper/paper.pdf` at the page the brief gives and find
the panel. For each figure:
- **Still a picture.** A figure the check lists as drawn at more than 4 times its stored size: on the sheet at
  100%, does it still show what the sentence says it shows? If the point is lost in the blur, FIX-AND-RERUN.
- **Nothing covered.** A chip or mark the short draws on a figure hides no point, line, error bar or label of it
  (the check measures this for chips: `figure_labels` in `onscreen.json`; compare the sheet with the figure file).
- **Same image.** What the sheets show is that panel: cropped, scaled, moved or cross-faded, and nothing else.
  For a figure taken as a region of the page (`rect` in the brief): the picture is that region of the PDF page, with
  nothing of the caption or the neighbouring text cut into it and nothing of the figure cut off that the sentence
  needs. No
  retouching, no added objects, nothing drawn over it that reads as part of the result. Marks the short adds (a
  ring, a label, a verdict chip) are clearly the short's own.
- **Same labels.** Method names, "fail" / "success", prompts and task names on screen match what the paper prints
  for that panel. If the paper's label is ambiguous ("Ours"), the short does not resolve it beyond what the paper
  states elsewhere (the brief's `note` says where).
- **Honest reading.** Every sentence that cites the figure says only what the panel and its caption show. A
  difference the viewer can see (a misspelt word, an object in another place) may be shown; a cause the paper does
  not state may not be claimed for it.
- **Marked as selected.** The scene shows `selected example(s) (paper Fig. N)`, the source and the license, and the
  change ("cropped"). The paper's own statement about how the examples were chosen (the brief quotes it when there is
  one) is not contradicted.
- **No look-alikes.** Nothing the short drew itself looks like a model output or a robot rollout. Original pictures
  that stand for model behaviour carry the word `illustration` on screen.
- **License.** `meta.json` allows reuse; nothing comes from a project page or a video.
- **From the first frame.** When the figure opens the short, the first tile of `contact.jpg` (frame 0) already shows
  its label, the selection note and the credit.
- **Third-party content.** The brief shows each figure's `third_party` record. Look at the image: is anything in it
  not the authors' own work (a simulator scene, a dataset image, another model's output, a product, a logo) that the
  record does not name? Does `status` follow from `terms` (`cleared` only when every part has terms that allow it)?
  An `open` item is not a failure: repeat it under "for the user" in VERIFY.md so it reaches the final report.
  BLOCKED if the recorded terms clearly forbid the use, FIX-AND-RERUN if the record misses something in the picture.
  The verifier judges that record against the pictures and for consistency; it does not open the `sources` again,
  and `build/CREDITS.md` says so to the user, with the terms and the links to read before publishing. So `terms`
  must quote the license sentence it rests on, and `sources` the page that sentence stands on.

Output: `jobs/<id>/shorts/<slug>/VERIFY.md`
```
# Verification: <id>/shorts/<slug>
verifier: <model/agent>, date
inputs: <12 hex characters from build/VERIFY_brief.md>
layer S1: FAIL 0 WARN 0
| claim or figure | check | verdict | qualifiers the paper attaches | kept in the short? | fix |
| c12 (reward.0) | S2 | ok | ... | ... | none |          one row per claim, and per figure for S7
| all sentences | S3 nothing new | ... |
| hook.0, first frame | S4 hook | ... |
| payoff | S4 payoff | ... |
| screen | S5 | ... |
| end card, CREDITS.md | S6 | ... |
## For the user          open third-party items and anything else the user has to decide
overall: PASS | FIX-AND-RERUN | BLOCKED (needs user)
```
The `inputs:` line names the exact files that were judged (the short's `script.json` and `scenes*.js`, the job's
`claims.json`, and `figures.json` with the cited image files when the short shows paper figures). `p2v short` renders
only when it matches the files on disk and the last `overall:` line is PASS, so any edit after verification sends
the short back here.

How to hand it over. Spawn the verifier with this and nothing more (no summary of the short, no hints about what
to look at; ideally a different model than the writer: pass the model when spawning, and if the spawn fails with
a name given to the agent, spawn it without one):

```
You are the verifier of a vertical short. You did not write it. Follow <jobs>/<id>/shorts/<slug>/build/VERIFY_brief.md
exactly: read only the files it lists, and write only <jobs>/<id>/shorts/<slug>/VERIFY.md in the format it gives.
Reply with the overall line and, for anything that is not ok, the fix you require.
```

Rounds. The first round is a fresh context. After FIX-AND-RERUN the writer fixes, builds again and sends the short
back to **the same verifier**, which knows what it asked for: it re-reads the regenerated brief and appends a
`## Round N` section with the new `inputs:` line and an `overall:` line. VERIFY.md is never overwritten, so the
rounds stay on record; the last `overall:` line is the verdict. At most 3 rounds for one set of findings, then
BLOCKED. A change the user asks for after a PASS starts a new count.
