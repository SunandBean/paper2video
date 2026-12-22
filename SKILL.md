---
name: "paper2video"
description: "Turn an arXiv paper into a narrated, fact-checked explainer video (1080p MP4) with animated 2D/3D scenes, subtitles and a verification report. Run with /paper2video <arxiv link or id> [overrides]."
argument-hint: <arxiv link or id> [overrides] | synthesis <folder> [--json] [--out DIR] | short <job id> --plan | short <job id> <slug> | thumbnail <job id> --plan | thumbnail <job id> <slug>
disable-model-invocation: true
license: MIT
compatibility: Claude Code with a local shell. Needs Node 18+, Python 3.10-3.13, ~1 GB disk (voice model + headless Chromium). Tools install on first run.
allowed-tools: Bash(${CLAUDE_SKILL_DIR}/p2v *)
---

# paper2video

Paper in, explainer video out. The user picks the paper; everything after that is this workflow, with
**strict cross-checking instead of script approval**. The skill never publishes anything.

Paper to process: **$ARGUMENTS**

If the arguments start with `synthesis`, skip setup, fetch, the unattended pipeline and any publishing steps. Follow **Multi-paper synthesis** below and stop after validation or the requested export.
If the arguments start with `short`, this is a request for a vertical short of a finished job: skip the pipeline
and follow **Shorts** below. `short <job id>` with neither `--plan` nor a slug is an unattended request (`p2v run
short <job id>`): plan, pick the angle with the strongest hook picture yourself, and build that one to the end.
If the arguments start with `thumbnail`, this is a request for a thumbnail preview of a verified job: skip the pipeline
and follow **Thumbnails** below.

Every step runs through one command: `${CLAUDE_SKILL_DIR}/p2v <subcommand>` (works from any directory).
Always type that full path exactly as written here, not a shell variable or `cd` + `./p2v`: the pre-approved
permission matches this exact command, so other spellings stop for a permission prompt.
1. Run `${CLAUDE_SKILL_DIR}/p2v doctor`. It prints the folders (skill, tools, jobs, videos). If it ends with `-> run: ... setup`,
   tell the user "first run: installing tools (~1 GB, a few minutes)" and run `${CLAUDE_SKILL_DIR}/p2v setup` once,
   with the Bash tool's maximum timeout (600000 ms). If it is cut off, run it again: finished parts are skipped.
2. Write job files in the **jobs** folder that doctor printed (`<jobs>/<id>/`), never in the skill folder.
   Installed copies keep jobs and videos in `~/paper2video/`; a development clone keeps them in the repo.

## Input
Only the arXiv link or id is required (`https://arxiv.org/pdf/2610.35607`, `.../abs/...v2`, `2610.35607`).
Anything after it is an override (e.g. `3 min`, `voice am_michael`). Do not ask for more instructions.
Run the whole pipeline below with these defaults:

| Default | Value | User can override with |
|---|---|---|
| Length | 5 min: 290-310 s (4:50-5:10) measured after tts, 10-14 scenes. Reach it with content, never with padding (no added silence, filler sentence or voice speed) | "3 min" → `script.json` `"seconds": [min, max]` |
| Language / voice | **English**, Kokoro `af_heart` | `ko` / `Korean` / `한국어` → Korean (Supertonic 3 voice `F1`); another voice id (Kokoro `am_michael`..., Supertonic `F1`-`F5`, `M1`-`M5`) |
| Verification | step 9 always runs in a **fresh-context subagent**, all 5 layers; equations and derivations (not machine-checkable) are checked by the verifier against paper.txt with the evidence written in VERIFY.md | n/a (never skipped) |
| Second review | step 10: a **different model** reads the verified job against the paper with a short adversarial brief. Who that is comes from `${CLAUDE_SKILL_DIR}/p2v models` (default: a subagent; the user can name a model or another command-line tool) | "reviewer codex", "reviewer agent:<model>", "no second review" → `p2v models reviewer=...` (`off` to skip) |
| Fix loop | fix and re-verify up to 3 rounds, at most 3 review rounds, then stop with BLOCKED and the open items | n/a |
| Visual style | New landscape videos: keep the dark player. Give physical objects and experiments light, dimensional illustrations; keep diagrams and charts dark. Use both only when the drawing explains the task. | "all dark" |
| Templates | if the skill folder is a git clone you can edit, move any new scene that would work for other papers into `engine/templates.js`; otherwise (plugin install, or an unattended run through `p2v run`, which may write only under the jobs folder) keep it in the job's `scenes.js` and list it as a template candidate in the report | n/a |
| Publishing | never upload or post anywhere; the MP4 is the end product | n/a |
| Git | do not commit; leave changes for review | "commit it" |

Only stop to ask the user when blocked (license forbids the planned visuals, the PDF has no text layer,
verification BLOCKED after 3 rounds, a review BLOCKER still open after 3 rounds, or a toolchain step fails twice).

The commands carry the process, so it does not depend on remembering this page: `p2v check`, `p2v verify`, `p2v review` and
`p2v render` each refuse to go on until the step before is done for the files as they are now, and say what to do next.
When unsure where a job stands (a resumed session, a long fix loop): `${CLAUDE_SKILL_DIR}/p2v status <id>`.

## Korean (or another language)
When the overrides ask for Korean:
- `script.json`: `"lang": "ko"`; write subtitles and every on-screen string in natural Korean (plain 해요체 for narration).
  Keep widely used technical terms in English the first time, with a Korean gloss ("BEV(위에서 내려다본 지도)").
- TTS text (2nd element of each sentence): spell out units and abbreviations the way they should be read
  ("142센티미터", "엠에이피", "에이치백"); digits and dates are read correctly by the engine.
- `tts.py` picks Supertonic 3 automatically for non-English `lang` (first run downloads the model).
- `claims.json` quotes stay verbatim English from the paper; claim `text` may be Korean.
- Rendering needs a Korean font (macOS has Apple SD Gothic Neo; on Linux install Noto Sans CJK).

## Final report (always, at the end)
Per step: done / failed + output path · VERIFY.md verdict and open items · REVIEW.md verdict, who reviewed (the `reviewer:` line),
what was changed because of it and every MINOR item left as it is · video path in the videos folder + length ·
new templates added · wall-clock time · anything the user should look at first.
Setup (`${CLAUDE_SKILL_DIR}/p2v setup`) installs Node packages, ffmpeg, Playwright Chromium, a Python 3.10-3.13 venv and the Kokoro voice model
into the tools folder, which survives updates. If the default `python3` is 3.14+, it picks 3.13/3.12, or set `PYTHON=/path/to/python3.12`.

## Pipeline

| # | Step | Command / output |
|---|---|---|
| 1 | Fetch paper + license | `${CLAUDE_SKILL_DIR}/p2v fetch <arxiv id or link>` → `<jobs>/<id>/paper/{meta.json,paper.pdf,paper.txt}` and job skeleton |
| 2 | Read + outline | Read `paper.txt` fully. Read `references/story.md`. Choose one case to follow from problem to payoff to limit. Fill `<jobs>/<id>/BRIEF.md` (license block first, outline that follows the paper's own logic, shot list). For every scene that shows how something works, fill the mechanism row first (`references/mechanism-scenes.md`): the one sentence a viewer can repeat, one concrete case, the change one can see. Numbers go to the results scenes. In the shot list, the column "what moves, per sentence" names each change as a beat and says which beat is the cause of which result (`references/motion.md`, part 1) |
| 3 | Script | `<jobs>/<id>/script.json`: scenes → sentences `[subtitle, tts_text]`. For new long videos, add the top-level `story` object from `references/story.md`. Start with a concrete problem and what changes within 30 seconds, not a list of credits. Read `references/error-types.md` first: how these videos went wrong (facts, types 1-10) and what a first-time viewer stumbled over (types 11-13), as rules with before/after sentences. At most 2 numbers and 28 narration words per sentence, and the whole video at 5 minutes: 290-310 s measured after tts (write about 660-690 narration words; with a user's override, set `"seconds": [min, max]` and that range holds instead). Reach the length with content the paper supports (a skipped step, a condition, a worked number, a stated limit), never with silence, a filler sentence or voice speed. Every acronym, benchmark, metric and baseline name goes into `"terms"` with words that say what it is and what sets it apart (`"common"` when this audience knows it); they are said or, better, drawn (24 px or more) where the term first appears. Names of one kind (the baselines of a chart) share one entry and are shown once |
| 4 | Claims | `<jobs>/<id>/claims.json`: every factual statement and every on-screen number, with source; `used_in` lists every sentence (`<scene id>.<index>`) that says or shows it. Every claim the video uses lists the `conditions` the paper attaches to it (benchmark and split, model and size, setting, baseline, hardware, the tasks a result was measured on; `[]` only when the paper attaches none), a result without a number as much as a number. First, `settings` (the BRIEF's settings table): for every benchmark whose results the video reports, what the paper fixes for all of them, with its words (`p2v check` then asks every result on that benchmark for those conditions) |
| 5 | Mechanical check (script) | Run `${CLAUDE_SKILL_DIR}/p2v story <id>` first. Fix broken references, read the opening and address density notes without losing conditions. Then `${CLAUDE_SKILL_DIR}/p2v check <id>` → must be **FAIL 0, WARN 0** for subtitles, narration and claims (scene numbers are checked again in step 8). It also checks the load of every sentence and that every term is listed, and lists sentences "to rule on" (absolutes, unit phrases, metric directions) in `build/VERIFY_auto.md`: read each against the paper now and fix the ones that say more than the paper |
| 6 | Motion plan, then scenes | (experimental) Read `references/motion.md`. Before any drawing, write `<jobs>/<id>/motion.json` from the shot list (copy `templates/motion/motion.json`): for every sentence the beats the viewer sees, each with a role, and for every result the beat it comes `after`. `${CLAUDE_SKILL_DIR}/p2v motion <id> --plan` must report 0 errors while `scenes.js` is still the starter that `p2v fetch` made (nothing drawn yet); read its notes. Then read `references/scene-authoring.md` and draw every planned beat with `cue(S, '<beat id>', k, a, b)` from `core.js` (it is `fade` and records when the beat shows). If drawing shows the plan was wrong, change the plan and say so in `MOTION.md`, do not leave the two apart. For each new landscape shot choose object, diagram, result or mixed in the BRIEF. Replace the starter in `<jobs>/<id>/scenes.js`. Use `/engine/illustration.mjs` for bounded light artwork where useful, never as a full-frame theme. Keep the same object recognizable when it returns. |
| 7 | Narration + timing | `${CLAUDE_SKILL_DIR}/p2v tts <id>` → `build/narration.wav`, `build/timing.json` |
| 8 | Preview QA + check | Re-run `${CLAUDE_SKILL_DIR}/p2v story <id>` with current TTS timing; watch the first 30 seconds, the return to the case and its limit. Re-synthesize if narration changes. Then `${CLAUDE_SKILL_DIR}/p2v preview <id>` → `build/preview_*.jpg` and `build/onscreen.json` (every string drawn). Look at every sheet (overflow, overlap, blank, legibility, camera inside geometry, contrast on light artwork, charts unobstructed at small size), then `${CLAUDE_SKILL_DIR}/p2v check <id>` again: FAIL 0, WARN 0 now includes numbers drawn by scenes, every condition of a number and every term's gloss (in the sentence, or on screen in its scene), the labels of derived and opinion claims (really drawn where the claim is used), the end card (license, "not affiliated with the authors", narration voice) and the length measured from the narration. Then the motion read (experimental, diagnostic, gates nothing): `${CLAUDE_SKILL_DIR}/p2v render <id> --no-gate --no-publish` makes a draft MP4 (not a finished video), and `${CLAUDE_SKILL_DIR}/p2v motion <id>` writes `build/motion/MOTION_brief.md` and the frame strips. Look at the strips and rule on every candidate in `<jobs>/<id>/MOTION.md`, one line each: `REAL`, `INTENDED` or `FALSE-POSITIVE`, with the reason (with no candidate, `MOTION.md` still gets the counts and the strips you looked at). Fix what is REAL in `scenes.js`, run preview and check again, and make one more draft and read if anything changed (at most 2 rounds of fixes from the read; a draft made again because step 9 or 10 changed a scene is not counted; what is left is listed in `MOTION.md`). Do this before step 9 so the verified files are the final ones; if step 9 or 10 later makes you change what a scene draws, make a new draft and read it again before the verifier's next round. Do not add motion to clear a note and do not edit a sentence for it |
| 9 | Independent verification | `${CLAUDE_SKILL_DIR}/p2v verify <id>` writes `build/VERIFY_brief.md` (every claim next to its sentences, the rows to rule on, the id of the files judged) and stops with exit 5: spawn the verifier it describes, with the prompt it prints and nothing more → `<jobs>/<id>/VERIFY.md`. Run the command again: exit 0 = PASS for these files. Otherwise fix what the report requires, in place (correct the sentence, label or drawing it names; removing the part a fix is about is not a fix, and every added word is checked like the rest), re-run 5-8 for what changed, and run the command again: it rewrites the brief and prints the message to send to the same verifier, which appends a round. At most 3 rounds |
| 10 | Second review | `${CLAUDE_SKILL_DIR}/p2v review <id>` hands a copy of the verified job to another model. A command-line reviewer is run by the command itself; for a subagent it stops with exit 5 and the prompt to spawn it with, then run the command again → `<jobs>/<id>/REVIEW.md`. Exit 0 (`review: OK` or `MINOR`) goes on. Exit 1 (`BLOCKER`): check each BLOCKER against `paper.txt`; if it is right, fix it, re-run 5-8, then 9 and 10 again; if the files already match the paper, say why in `<jobs>/<id>/REVIEW_reply.md` and run 10 again. At most 3 rounds. Details: `references/verification.md` |
| 11 | Render | `${CLAUDE_SKILL_DIR}/p2v render <id>` → `<videos>/<id>_<Short-Title>[_ko].mp4` (shortcut to `build/<id>.mp4`) + `build/contact.jpg` (no Playwright: `render <id> --manual`, open the URL in any browser). It refuses until steps 9 and 10 passed for exactly these files |
| 12 | Final checks | `${CLAUDE_SKILL_DIR}/p2v motion <id>` on the final MP4 and append its counts and a ruling on any new candidate to `MOTION.md`. A new REAL one that a viewer would notice at normal speed is fixed in `scenes.js` and the job goes back to step 5 (it is a change after verification); a tick of a few frames may stay, written as `REAL (left)` with its fix. One that comes from a shared template in `engine/` cannot be fixed in the job: name the template. `${CLAUDE_SKILL_DIR}/p2v check <id>` once more (the render records every frame's text, so it sees more than the preview). Must be FAIL 0, WARN 0. Watch `contact.jpg`; for a closer look at one moment, `${CLAUDE_SKILL_DIR}/p2v frames <id> --at <sec>` (or `--scene <n>`) → `build/frames_extract/` |
| 13 | Report | Final report (below). If `local/*.md` exists in the skill folder, follow those personal add-on steps after this one |

Re-runs: steps 7, 8, 11, 12 are idempotent. Any change to `script.json`, `claims.json` or a scene file after step 9 → re-run 5, 7, 8, then 9 and 10 (both name the files they judged, so the render notices an edit made after them).

## Who writes, who verifies, who reviews
`${CLAUDE_SKILL_DIR}/p2v models` shows the three roles and the tools on this machine that can review; `p2v models reviewer=<spec>`
(or `verifier=`, `writer=`) sets one, in `<work>/p2v.config.json`.
- **Writer**: the session's model (for `p2v run`: `writer=<model>`, or `writer=agy:<model>` for a headless Antigravity session,
  which needs command-line readers). The checks, the generated briefs and the two readers are what keep another writer's
  video correct: in blind comparisons Gemini 4 Neon through Antigravity, verified by `claude:sonnet` and reviewed by
  `agy:gemini-4-carbon-high`, was judged ready to publish on two papers.
- **Verifier**: by default a subagent of the session (it opens the preview sheets). `verifier=agent:<model>` names its model.
- **Reviewer**: `agent` or `agent:<model>` (a subagent), `claude:<model>`, `codex`, `gemini`, `agy`, `grok` (that tool, run
  read-only in a copy of the files), `cmd:<command>` (any other tool; `{dir}`, `{prompt}` and `{out}` are filled in), or `off`.
  The verifier takes the same values except `off`; a command-line verifier is run by `p2v verify` itself, so a writer in any
  harness (Codex, Antigravity, ...) gets the same readers. `p2v bench` compares writer models on one paper this way.
When spawning a reader, pass the model the command names; if the spawn fails with that model, spawn without one and say so in the
report. A reader on the writer's own model still helps (fresh context, a different brief), but less: pick another model where one
is available, and never ask the user to choose mid-run. Name both readers in the final report.

## Multi-paper synthesis

Read `references/synthesis.md`. Run `${CLAUDE_SKILL_DIR}/p2v synthesis <folder> [--json] [--out DIR]` exactly as requested. No network, additional writers or readers are needed to validate. Without an explicit output directory, leave the packet untouched. Report the counts or the failing field, never a verification verdict. An export is a local job for further authoring, not a finished video.

If separately asked to finish it, retain per-paper credits and original visuals, label conceptual lineage versus documented influence, complete the BRIEF, story, terms, settings and conditions, and continue the normal checks and player workflow. Re-run synthesis on the exported folder after preview and render. Do not skip independent verification or review.

## Shorts (`short <job id> --plan`, `short <job id> <slug>`)
A short is a 45-60 s vertical video (1080x1920) on one angle of a job whose `VERIFY.md` ends in `overall: PASS`.
It is re-rendered for a phone, never cropped from the 16:9 video, and it only uses claims the job's `claims.json`
already has. It opens on a picture (a result figure of the paper, or an original animation), not on a number: the
number is the payoff later. Its background is plain black: the frame holds the subject, its labels and the captions,
and only text, numbers and captions have to stay inside the safe area (a picture may run to the edges). Read `references/shorts.md` first: it has the script rules, the frame, the rules for
paper figures and the templates.

| # | Step | Command / output |
|---|---|---|
| 1 | Brief | `${CLAUDE_SKILL_DIR}/p2v short <id> --plan` → claims, registered figures, payoffs already taken, plan schema (exit 4 when there is no plan yet) |
| 2 | Plan | Write `<jobs>/<id>/shorts/plan.json`: one colour for the paper (`accent`, from its figures or its subject, never a brand colour) and 2-3 angles (slug, hook sentence of at most 10 words, what the first two seconds show, payoff sentence and its claims, claim ids, figures, estimated length). An angle may name a paper figure that is not registered yet (`p2v figures <id>` lists the candidates and writes nothing). Write nothing else at this stage |
| 3 | Show | `${CLAUDE_SKILL_DIR}/p2v short <id> --plan` again → checked plan. With `--plan`, stop here and show the angles to the user |
| 4 | One angle | `${CLAUDE_SKILL_DIR}/p2v short <id> <slug>` creates the skeleton (exit 4). Write `shorts/<slug>/script.json` and `scenes.js` (6-9 sentences: picture hook first, the payoff number later, "full video" pointer last). For a paper figure: `${CLAUDE_SKILL_DIR}/p2v figures <id>` lists and extracts the PDF's images (a plot or diagram drawn as vector graphics: `--page N --render`, then `--rect X,Y,W,H`); register the ones used in `<jobs>/<id>/figures.json`, check what else is in each picture and under which terms (simulator, dataset, another model: the `third_party` record, `references/shorts.md` rule 8). `figures.json` is the record of figure use; the build writes the credits to `build/CREDITS.md` |
| 5 | Build | `${CLAUDE_SKILL_DIR}/p2v short <id> <slug>` → check FAIL 0 / WARN 0, narration, 45-60 s, preview sheets, check again. Fix what it reports until it stops with exit 5. Look at every `build/preview_*.jpg` and `preview_safe_*.jpg`: text inside the yellow box, nothing overlaps |
| 6 | Verify | Fresh-context verifier subagent, given only `build/VERIFY_brief.md` to follow → `shorts/<slug>/VERIFY.md` (qualifiers kept, nothing new, hook and payoff, screen, end card, paper figures). Fix, build again and send it back to the same verifier, which appends a round to `VERIFY.md`; at most 3 rounds, then BLOCKED |
| 7 | Render | `${CLAUDE_SKILL_DIR}/p2v short <id> <slug>` → `<videos>/<video name>_short-<slug>.mp4`, `build/contact.jpg`, `build/contact_safe.jpg`. Look at both sheets: text reads, nothing is cut off |
| 8 | Report | Path, length, size and codecs of the MP4, the verifier's verdict, `build/CREDITS.md` (the credit lines for a description), every open third-party item of the paper figures (what was found, what was not), anything the user should look at first |

Build one angle unless the user asks for more; a job has at most 3, and their payoffs must rest on different claims
and numbers. Running a slug again rebuilds only that angle; `"rev": 2` in `short` gives a revised short new file names
and keeps the earlier MP4. Never edit the job's own files for a short (`BRIEF.md` included: it describes the full video); a short only adds
`figures.json` and the extracted images under `paper/figures/` when it shows a paper figure. Never draw a
picture that looks like a model output, and use nothing from a project page.

## Thumbnails (`thumbnail <job id> --plan`, `thumbnail <job id> <slug>`)
A thumbnail is a local 1280x720 JPEG (under 2 MB, with a 320x180 phone copy) for a job that is a verified video as it is
now (the render gate; `--no-gate` does not apply). Its 2-4 words rest on claims the video already verified, the tag names
the paper, and one picture carries the idea, drawn as a vector scene of known primitives (optional local artwork).
Read `references/thumbnails.md` first: it has the word rules, the scene primitives, the layout and the review format.

| # | Step | Command / output |
|---|---|---|
| 1 | Brief | `${CLAUDE_SKILL_DIR}/p2v thumbnail <id> --plan` → usable claims, rules, plan schema (exit 4 when there is no plan yet; writes nothing) |
| 2 | Plan | Write `<jobs>/<id>/thumbnails/plan.json`: the paper's colour and 1-3 concepts (slug, hook, 2-4 word headline, emphasis, claims, source sentence, metaphor) |
| 3 | Show | `${CLAUDE_SKILL_DIR}/p2v thumbnail <id> --plan` again → checked plan. With `--plan`, stop here and show the concepts |
| 4 | Draw | `${CLAUDE_SKILL_DIR}/p2v thumbnail <id> <slug>` creates `thumbnails/<slug>/thumb.json` (exit 4). Draw the metaphor in `scene.items`, write the illustration note |
| 5 | Preview | `${CLAUDE_SKILL_DIR}/p2v thumbnail <id> <slug>` → check FAIL 0, `build/preview-<inputs>.jpg`, `mobile-<inputs>.png`, `safe-<inputs>.jpg`, `review-<inputs>.md`; exit 5. Look at all three images |
| 6 | Review | Fresh-context subagent (or the reviewer model), given only `build/review-<inputs>.md`, writes `thumbnails/<slug>/REVIEW.md` |
| 7 | Candidate | `${CLAUDE_SKILL_DIR}/p2v thumbnail <id> <slug>` → with an approving review of that exact image and a current PASS, `approved/<job>_<slug>-<inputs>.jpg` |
| 8 | Report | The preview path and size, the review output (source copy and attribution), the reviewer's verdict; say "preview" unless step 7 wrote the candidate |

Never call a preview verified or approved, and never upload or set it anywhere. Every file is named by its inputs and
created once: change `thumb.json` to make a new one. Never edit the job's own files for a thumbnail.

## Hard rules
- **License first.** `meta.json.figure_reuse` decides whether paper figures may appear. Default: draw everything yourself; never paste paper figures or dataset camera images unless the license allows it (`references/licensing.md`). No company logos.
- **Spoken numbers count too.** Narration numbers are checked as digits and as English number words. Product or model names read aloud
  (H100 as "H one hundred", SD3.5) need an `allow_numbers` entry with the reason. Leave `tts` in script.json empty unless the user
  asked for a specific voice: the engine follows `lang` (Kokoro for `en`, Supertonic for others).
- **No unsourced numbers.** Every number in subtitles or on-screen strings must be covered by `claims.json`. Rounded numbers must state the exact source value in the claim `text` (e.g. "141.72 → shown as 142").
- **Keep the paper's conditions.** "Best" needs its qualifiers ("among compared methods", "after benchmark-specific fine-tuning", ablation setting, hardware).
- **The condition travels with the claim.** The sentence that says a number or a result ("larger models score higher", "every technique helps") names the slice it comes from (dataset and split, model and size, setting, baseline, the tasks it was measured on), or a label in the same scene does. The claim lists those conditions and `p2v check` looks for each one in every sentence that uses it. This is the most common way these videos went wrong (`references/error-types.md`). What the paper fixes per benchmark (model size, environment variant, difficulty, step budget) sits in the setup section, far from the result: list it once in claims.json `settings` while reading, and every result on that benchmark has to carry it. Reviewers kept finding exactly these missing ("the 12M model", "sticky actions", "hard difficulty"). A cost (GPU days, FLOPs, dollars) carries its unit of count the same way: per game, per seed, per run, or in total, as the paper's table gives it ("16.1 GPU days per ProcGen game", not "ProcGen took 16.1 GPU days").
- **The title card shows the idea.** Next to the title, one drawn picture of the paper's core idea (`titleCard({ art })`): what the method does, seen at a glance, not a pasted figure and not the first explanation (no chart, no numbers, no list).
- **The paper's names.** The title card and every label call the method and the baselines what the paper calls them: the name the abstract introduces ("DreamerV3", not "Dreamer", which is also V1 and V2), or the paper's title.
- **Nothing pops in.** Everything that comes onto the screen mid-scene fades, grows or is drawn along its path (0.2-0.4 s); a shape that waits for its line (`if (g >= 1) ring(...)`) fades in when the line arrives. `p2v preview` finds what appears out of empty background in a single frame and `p2v check` lists it. Viewers took these for glitches.
- **A thing moves like itself, or stays still.** A game, a robot arm or a maze drawn as an example moves the way the real one does (the ball leaves the paddle and breaks a brick; the dot follows the corridors), or it is a still picture. A loop that only sways it (`x + 90 * Math.sin(t)`) reads as broken: viewers called it "weird".
- **Every mark says what it is.** An arrow, a slash, a break in a bar, a tick, an icon: the screen or the sentence says what it means, or it is left out. In an illustration, draw a bar that would not fit to a smaller scale instead of breaking it; a break mark no one explains reads as a stray line.
- **End card.** The last scene shows the paper title, authors (or first author et al.; never "et al." for two authors), arXiv id, the paper license from `meta.json`, "not affiliated with the authors" and the narration voice with its license, alone on screen for at least 3 s. `endCard({ title })` draws all of these itself.
- **A gloss explains.** "RT-2-X, another robot model" names a kind and tells the viewer nothing; `p2v check` refuses it. Say what the paper says sets the thing apart, or show a group of names once with what they have in common. A gloss on screen costs no narration time, and the video still has to fit its length.
- **Label approximations and opinions on screen**, not only in the claims file (`derived` / `opinion` kinds need `on_screen_label`).
- **Show where before how.** Open each mechanism with a location/context cue (what part of the system, where on the car) before the mechanism itself.
- **A mechanism scene has one idea, one concrete case and a change one can see** (`references/mechanism-scenes.md`). It says almost no numbers and at most a name or two: `p2v check` stops a scene that says more than 4 numbers or more than 3 acronyms and names.
- **Narration:** Kokoro (Apache-2.0) is the default and is cleared for public use. Do not swap in voices whose terms for public or commercial use are unchecked.
- **Plain language.** Expand jargon on first use; one concrete number beats three abstract sentences. A viewer hears each sentence once: at most two numbers in it, and no term before someone has said what it is (`"terms"` in script.json; `p2v check` holds both).
- **Frame a result before the number.** What is compared with what, on which task, and which way is better. A chart carries the direction (`better: 'higher' | 'lower'` in `barCompare` and `lineChart`; `lowerBetter` in `groupBars` and `hBars`, whose default note says "higher is better").

## Files
- `engine/` timeline player (`main.js`), 3D/2D primitives (`core.js`), reusable templates (`templates.js`), portrait templates for shorts
  (`templates_vertical.js`), frame format and safe area (`format.mjs`)
- `scripts/` fetch, tts, check_claims, rules (conditions, end card, sentences to rule on), review (verify, second review, models, status, the render gate), bench (writer models compared), remote (steps a sandboxed harness cannot run), check_short, serve/render (frames → MP4 via ffmpeg), short, figures (images of the PDF), frames (stills), clean, check_thumbnail and thumbnail (thumbnail previews; the layout is `engine/thumb_layout.mjs`)
- `p2v` single entry point (setup, doctor, fetch, synthesis, check, status, tts, preview, verify, review, models, render, short, thumbnail, figures, frames, clean, gpus, collect, smoke, test, run, paths; `p2v help` lists the options); `scripts/p2v_paths.py` decides the folders
- `build/frames` (the JPEG frames, ~1.3 GB for 5 min) is deleted after the mux once the MP4's length matches the frame count (±0.2 s);
  otherwise it is kept with a warning. `p2v render <id> --keep-frames` keeps it; `p2v clean` lists leftovers and `p2v clean --yes` deletes them
  (never for a job with no MP4, changed in the last 24 h, or whose MP4 length does not match).
- Stills after the frames are gone: `p2v frames <id> --at <sec>[,<sec>...] | --scene <n|id> | --every <sec> | --all` decodes them from the MP4
  (fast, lossy); add `--exact` to re-render them from the current `scenes.js` as lossless PNG. Output: `build/frames_extract/` (or `--out <dir>`),
  which no cleanup touches
- `templates/job/` skeleton copied into new jobs; `templates/short/` skeleton of a short
- `jobs/2610.30340/` complete worked example (copied into the jobs folder on first use) (Foundation4D, 14 scenes, 66 claims, 4.6 min)
- `jobs/_smoke/` and `jobs/_smoke_ko/` short template-only jobs for testing the toolchain (English / Korean);
  `jobs/_smoke/shorts/demo/` the portrait fixture
- `references/` motion (experimental: planned beats and the motion read), verification (and the second review), error types, mechanism scenes, explanation rubric, scene authoring, shorts, thumbnails, licensing
- `local/` (optional, git-ignored) your own add-on steps, e.g. a publishing checklist

## Smoke test (after setup)
```bash
${CLAUDE_SKILL_DIR}/p2v smoke        # English; stops at the first failing step; render refuses stale narration
${CLAUDE_SKILL_DIR}/p2v smoke --ko   # also tests Korean narration (downloads the Supertonic model on first run)
${CLAUDE_SKILL_DIR}/p2v smoke --short   # also renders the portrait fixture (1080x1920)
```
