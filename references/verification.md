# Verification (replaces script approval)

The writer and the verifier must be different contexts. The agent that wrote the script does not
grade it. Two readers do, one after the other, and both are started by a command that says exactly what they read:

1. **Verifier** (SKILL.md step 9, `p2v verify <id>`): a fresh subagent, ideally on a different model, that follows
   `build/VERIFY_brief.md`. It sees only `paper/paper.txt`, `paper/meta.json`, `script.json`, `claims.json`, the scene
   files, `build/VERIFY_auto.md`, `build/preview_*.jpg`, `build/onscreen.json`, this file and `error-types.md`. It works
   through all five layers below and writes `VERIFY.md`.
2. **Second reviewer** (step 10, `p2v review <id>`): a different model again, with a short adversarial brief and a copy
   of the files. It writes no verdict on layers; it lists what is wrong, with the paper passage. See "Second review".

`error-types.md` is the list both use: the ways about 200 earlier videos went wrong after a verifier had passed them.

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

Conditions (`"schema": 2` in claims.json, which every job made from the current template has). Every claim the video
uses (opinions aside) has a `conditions` list: what the paper attaches to that number or result, each as a
few words the video actually uses (`"ImageNet validation"`, `"86M base predictor"`, `"zero-shot|without fine-tuning"`,
where `|` separates wordings that count as the same). `[]` says the paper attaches none. A result without a number
has conditions too: "every technique helps" was measured "on 14 tasks", "larger models score higher" "on Crafter and
one DMLab task". A claim that says a number and has no list is a WARN of its own; the other claims without one are
listed in one WARN. For every sentence in the claim's `used_in`, each condition must be in that sentence or in a string
drawn on screen in the same scene (known after `p2v preview`); otherwise WARN. The check only finds a missing condition the writer wrote
down: whether the list is complete is the verifier's question in layer 2.

Settings per benchmark (`"settings"` in claims.json). What the paper fixes for every result on a benchmark sits in its
setup section, far from the results: model size ("Dreamer uses the 200M model size by default", 12M on the control
suites), environment variant (sticky actions, hard difficulty, unlimited levels, a block-breaking helper), step budget.
The writer lists it once, with the paper's words:
`"settings": {"Atari": {"quote": "We use the sticky action simulator setting", "conditions": ["sticky actions", "200M"]}}`
(`"aka"` adds other names the claims use). Every claim whose sentence says one of its numbers, and that names one or two
of these benchmarks in its text, quote, table or row (or in a `benchmark` field: a name, a list, or `[]` for none), must
list each of the benchmark's conditions; a result measured otherwise says so in its own conditions and
`"setting_exceptions": {"200M": "this one is the 12M model"}`. A job that reports numbers and has no `settings` is a
WARN (`{}` when the paper runs one setup the claims already state), and so is a setting whose quote is not in paper.txt.
The second reviewers kept finding these missing after every check had passed.

End card (same schema): the strings of the last scene include the paper license, "not affiliated" (English jobs) and
the narration voice; otherwise WARN.

Title card (same schema, once `p2v preview` has run: the starter scene is not judged): the title (`titleCard({ title })`, or what the first scene draws at 80 px or more) is a part of
the paper's title or contains the name the abstract introduces ("We present DreamerV3"); otherwise WARN. A shorter name
("Dreamer") can be the family of methods or another paper. A `titleCard` with no `art`, or an `art` that draws nothing, is a WARN too: the
title card carries one drawn picture of the paper's core idea (`scene-authoring.md`).

Load, terms and labels (same schema; error types 11 and 12). WARN for: a subtitle with more than 2 numbers (counts of
one digit do not count) or a narration sentence of more than 28 words, unless `claims.json` `"allow_load"` excuses the
sentence with a reason; an acronym or coined name (`VLA`, `mIoU`, `RT-2-X`) in a subtitle, or only drawn in a scene (a
chart row, an axis label; known after `p2v preview`), that `script.json` `"terms"` does not list; a listed term whose gloss is neither in the sentence where it first appears, nor in the one before, nor
on screen in that scene (`"terms": { "LIBERO": "benchmark of simulated tasks", "FID": "common" }`; `"common"` means this
audience knows it, and the verifier is shown every term marked so). A gloss is matched by its words, so write it as the
short phrase the video says or draws ("benchmark of simulated tasks" for "LIBERO, a benchmark of simulated tasks"). When
one scene names several things of a kind (the baselines of a chart), gloss them once on screen ("earlier robot models")
instead of repeating "another robot model" in every sentence: a key may name several things of one kind, separated by
commas (`"RT-2-X, SpatialVLA, OpenVLA": "robot models it is compared with"`), and its gloss is looked for once, where the
first of them appears. WARN too for a gloss that only names the kind of thing (a single name needs two words that are
not "another", "earlier", "model", "method" ...; naming another listed term counts), for the same gloss given to two
entries, for a gloss that brings in another unexplained name ("pre-trained on the OXE dataset": say "on a large
multi-robot dataset"), and for a gloss that is only drawn and drawn below 24 px (the preview records the size of every string; a
gloss in footnote type is on screen and still not read); any line of text of 4 characters or more drawn under 16 px
(a symbol such as "Q1" in a diagram may be smaller; the end card is left out); a `derived` or `opinion` claim whose
`on_screen_label` is in no subtitle and no on-screen string of the scenes that use it (a label may describe the tag,
"yellow tag 'our view'": then the quoted words have to be there).

Length (same schema). A full video is written for 300 s, and 290 to 310 s passes (both ends included): WARN under 290 s
and over 310 s. When another length was asked for, `script.json` has `"seconds": [min, max]` and the rule is the older one:
WARN only when the video runs more than 10 s over that maximum. Shorts have their own length (45-60 s). The length is
reached with what is said: no added silence, no filler sentence, no change of voice speed. It is
measured from `build/timing.json` once narration exists, estimated from the word count before that (English), with the
number of words to cut.

To rule on. `build/VERIFY_auto.md` ends with rows `R-3fa9`, `R-0c21`, ... (the id names the rule, the place and the
text, so it changes when the sentence does): sentences and on-screen strings that contain an
absolute (best, first, the only, beats, state of the art ...), a phrase whose kind of number is easy to get wrong
("40% better", "3 times faster", "succeeded 75%"), a lower-is-better metric next to a direction word, or a chart with
no note on which way is better, or a label of a picture built step by step that comes in a sentence before the
narration first names it (rule `reveal`: "Encoder" drawn while the narration still says "three networks"; the
preview records when each string first shows). They never
count as FAIL or WARN, and most are fine. The writer reads each against the paper before step 6; the verifier gives
each id a verdict.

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
- The row `viewer`: someone who knows basic ML but not this subfield, hearing each sentence once. Terms used before
  anyone says what they are (also the ones without capitals, which the check cannot find), sentences that carry too
  much, results that do not say what is compared with what or which way is better. `unclear` when one of these stands
  between that viewer and the paper's main claim or headline result; otherwise `ok` with the rest as a note.

## Layer 4. Screen (verifier, with `build/preview_*.jpg` or `contact.jpg`)
- On-screen numbers = subtitles = claims (same rounding everywhere).
- On-screen names are the paper's names: the title card, labels, chart rows and legends call the method, its parts and
  the baselines what the paper calls them (the abstract's name for the method, not the name of its family or an older
  version). A wrong name is `wrong` even when no number is involved.
- Approximations and opinions carry the `on_screen_label` shown in claims.json.
- Every mark is explained: an arrow, slash, break in a bar, tick or icon has a label or a sentence that says what it means.
  Two diagonal strokes across a bar with nothing saying "cut off" read as a stray line.
- Motion is not on the sheets. What appears out of empty background in a single frame is found by `p2v preview`
  (onscreen.json `pops`) and listed by `p2v check` before anyone reads the job.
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
inputs: <12 hex characters from build/VERIFY_brief.md>
layer1: FAIL 0 WARN 0 (attach VERIFY_auto summary)
| item | layer | verdict | note (the paper passage it was checked against) | fix |
| c12 | 2 | ok | ... | none |          one row per claim that backs a number, per derived or opinion claim, per R- id
| flow | 3 | ... |    | viewer | 3 | ok / unclear | ... |    | screen | 4 | ... |    | licensing | 5 | ... |
Required fixes: numbered list, or "none"
overall: PASS | FIX-AND-RERUN | BLOCKED (needs user)
```
`p2v verify <id>` writes the brief with the `inputs:` value and the list of ids that need a row, and accepts the
report only when: the last `overall:` line is PASS, the `inputs:` line names the files as they are now, every listed id
is the first cell of some row (several ids may share a row, separated by commas; no ranges), and no row of the last
round says `missing-qualifier`, `misleading`, `wrong` or `unclear`. A grouped row "c01-c40 ok" is how a wrong number got through
before, so it is not accepted.

Loop: fix → re-run layer 1 (and tts / preview for what changed) → `p2v verify <id>` again, which sends the job back to
the same verifier with the message the command prints: it appends a `## Round N` section with the new `inputs:` line,
and the last `overall:` line counts. The brief of a later round lists what changed since the round before (sentences,
claims, scene files) and the ids that need a row again; rows of earlier rounds stand for the rest.
Stop after 3 rounds without a PASS and report BLOCKED with the open items. Only a PASS goes on to the second review and the render.
A job made before reports named their inputs keeps its PASS; `p2v verify <id> --again` verifies it anew.

## Second review (`p2v review <id>`, SKILL.md step 10)
A verifier that passes a video is usually right about the layers and still misses single sentences: when a second
model read about 200 passed videos, it found something serious in more than half of them, almost always a number tied
to the wrong slice or stripped of a condition (`error-types.md`). A reader of another model family that reported
"no issues" on most of the same videos missed nearly all of those. So the second review is a different model from the
writer and the verifier where one is available, and its brief is short and adversarial: do not trust the first
verdict, open the paper at every number, report only what is wrong and quote the passage.

What it reads: a copy of the job in `build/review/r<N>/` (`paper.txt`, `meta.json`, `script.json`, `claims.json`,
`onscreen.json`, the preview sheets, and `UPLOAD.md` / `upload.json` when a publishing add-on wrote them) with
`PROMPT.md`, the brief. It does not get `VERIFY.md`, the scene code or this folder.

A command-line verifier (`verifier=claude:<model>`, `codex`, `agy`, ...): `p2v verify` runs it in the job folder with
`build/VERIFY_brief.md`, read-only, files its answer as a round of VERIFY.md with the `inputs:` line, and holds it to the
same rules (a row for every id, no failing row under a PASS). The references it needs are copied to `build/refs/`.

Who it is: `p2v models` (`reviewer=`). A subagent (`agent`, `agent:<model>`): the command stops with exit 5 and
prints the prompt; the subagent writes `REPORT.md` in the packet; run the command again. Another command-line tool
(`claude:<model>`, `codex`, `gemini`, `grok`, `cmd:<command>`): the command runs it in the packet folder, read-only,
and takes the report from its output. Exit 3 means the tool gave no report in the required format: run it once more,
then use a subagent for this job (`P2V_REVIEWER=agent`).

What the command does with the report: checks the format, looks up every quoted passage in `paper.txt` (a finding whose
quote is not in the paper is marked; about 3 in 100 serious findings were false alarms), decides the verdict from the
rows (any BLOCKER row → `review: BLOCKER`, whatever the reviewer's last line says) and appends a round to
`jobs/<id>/REVIEW.md` with the reviewer's name and the `inputs:` value.

What the writer does with it:
- `review: OK` or `MINOR` → render. MINOR items are not fixed on their own (a wording change means narration, preview
  and verification again); they go into the final report, and are fixed together with the next change that is made anyway.
- `review: BLOCKER` → open `paper.txt` at the quoted passage for each BLOCKER. If the finding is right: fix the job
  files, re-run check, tts and preview for what changed, then `p2v verify <id>` (the same verifier rules on the change)
  and `p2v review <id>` (round 2: the reviewer gets its earlier report and the list of changed sentences, confirms
  the fixes and reports only new BLOCKERs). If the files already match the paper: write why, with the passage, in
  `jobs/<id>/REVIEW_reply.md` and run `p2v review <id>` again; the reviewer judges the reply against the paper.
- A fix that rests on arithmetic the reviewer did over a table (a mean recomputed from the rows, a gap in points)
  goes into `claims.json` as a `derived` claim with the derivation and an `on_screen_label`, so the verifier recomputes
  it in the next round instead of comparing the new wording with the paper's prose and asking for the old one back.
- The two readers require opposite changes to the same sentence, or the paper's prose contradicts its own table → do
  not pick a side: stop and report BLOCKED (needs user) with both passages.
- Still BLOCKER after 3 rounds (the report, the check of the fixes, and one more) → stop and report BLOCKED (needs
  user) with the open rows. After the user decided:
  `p2v review <id> --again`.

`p2v render` refuses a job on the current schema until `REVIEW.md` ends in OK or MINOR for the files as they are now
(`reviewer=off` skips the step; `--no-gate` renders a look at the motion that is not a finished video).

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
