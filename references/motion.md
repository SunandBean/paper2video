# Motion and visual storytelling (experimental)

Two questions the other checks do not ask, kept apart on purpose:

- **Motion Quality**: how a change happens. Does anything jump in one frame, flicker, blank and redraw, or move
  without saying anything?
- **Visual Storytelling**: what the viewer is shown when. Does the cause come before the result? Does the picture
  change with the sentence that needs it, or does the narration carry a still picture alone?

A scene can do one well and the other badly. This pass is a diagnosis: it never passes or fails a job, has no score,
and does not count motion as a good thing. `p2v check`, `p2v verify`, `p2v review` and the render gate are unchanged.

## 1. Plan the beats (with the shot list in BRIEF.md)

The shot list column "what moves, per sentence" becomes `<job>/motion.json` (template: `templates/motion/motion.json`).
A beat is one change the viewer sees, tied to the sentence it belongs to:

    { "id": "dip", "at": "case.1", "role": "cause", "change": "the candidate panel fades through a black frame" }
    { "id": "verdict", "at": "case.2", "role": "result", "after": ["dip"], "change": "the badge turns to FAIL", "text": ["FAIL"] }

- `role`: `context` (where we are), `cause` (what produces something), `result` (what it produces), `emphasis`
  (a highlight on something already drawn), `hold` (nothing moves, on purpose: time to read, a result that should sit).
- `after`: the beats a result comes after. A result names its cause, or the scene says `"order": "result_first"` with a
  `"why"` (the result is the hook and the explanation follows at once). Result-first is a choice, not a fault.
- `text`: an on-screen string that marks the beat (its first appearance is the beat's time). A beat with no text is
  drawn with `cue()` (below), or it cannot be measured.
- A sentence with no beat is a sentence the picture sits still through. Plan a change or plan a hold.

`p2v motion <job> --plan` lints the plan against script.json before anything is drawn. It is editorial: a plan is
optional, and a job without one is read in legacy mode.

## 2. Draw the beats (scenes.js)

- Draw a planned beat with `cue(S, id, k, a, b)` from `core.js`: it is `fade(S, k, a, b)`, and the player records when
  the beat first shows. `k` is the sentence, `a`..`b` the part of its window (0..1), so one sentence can carry
  several steps: `cue(S, 'dip', 1, .35, .6)` starts a third of the way in.
- A template draws inside itself, so its beats are named by an option instead: `titleCard({ cue: 'title-card' })` and
  `endCard({ cue: 'credits' })` (the card arriving), `groupBars({ cue: 'chart', groupCues: ['hard', 'medium', null] })`
  (the chart arriving, then each group when its first bar starts to grow). The title card's picture gets the scene state
  as a fifth argument, `art(ctx, box, t, a, S)`, so it can draw its own beats with `cue(S, ...)`.
- The cause is on screen before its result. If the sentence says "A, so B", A arrives on the first clause and B on
  the second, not both with the first word.
- One change at a time. Several panels that fade in together are one beat the eye cannot follow.
- A block of text that arrives whole is read, not watched: the viewer reads ahead of the voice. Bring pieces in as
  they are named, or let the panel stand and move a highlight to the part being said.
- Motion means something or it stops. A loop that runs under four sentences is decoration; a still picture that lets
  a result sit is not a fault. Do not add motion to fill time.
- Everything else in `references/scene-authoring.md` still holds (nothing pops in, 0.2-0.4 s fades).

## 3. Read the finished video (`p2v motion <job>`)

Reads every frame of the MP4 with `build/timing.json` and `build/onscreen.json` and writes, under `build/motion/`:

- `MOTION_brief.md`: the candidates, each with scene, time, the measurement behind it, a question and a direction for
  the fix, then every scene as a table of sentences (what the picture did while each was said).
- `strip_NN_<scene>.jpg`: three frames per sentence in time order, stamped with their times. `cand_<id>.jpg`: six
  frames around a candidate (a one-frame change is cropped to its box and enlarged).
- `motion.json`: the same as data.

A reviewer (the verifier, the second reader, or you) rules on each candidate in `MOTION.md`:
`REAL`, `INTENDED` or `FALSE-POSITIVE`, one line each. The strips are the evidence, not the numbers.

| candidate | dimension | what was measured |
|---|---|---|
| `snap` / `cut` | Motion Quality | pixels that are still, change in one frame and are still again (`p2v check` lists the ones the engine saw as pops; those are notes here) |
| `abrupt` | Motion Quality | a change of 1.5% of the picture or more that takes under 0.17 s |
| `blank` | Motion Quality | the picture empties and is back within 1.5 s |
| `loop` | Motion Quality | something moves for 6 s or more and the picture ends as it began |
| `hold` | Visual Storytelling | no build and no new text for 8 s or more of narration, with the picture unchanged for 7 s or more of it (a note if it still moves slowly; not on the title and end scenes, not on a planned hold) |
| `block` | Visual Storytelling | 30 words or more of new text within half a second, then a picture that does not change for 4 s or more |
| `order` | Visual Storytelling | with a plan: a beat shows before the beat it comes after |
| `drift`, `missing`, `moving_hold` | Visual Storytelling | with a plan: a beat shows in another sentence, does not show, or a planned hold moves |

The brief also describes how the picture keeps time with the voice (in how many sentences the picture is final
within 1.5 s and then still, how long it has been final when a sentence ends). That is a description for the reviewer.
It is not a target: a video is not better for more steps or shorter holds.

## What it cannot see

- Meaning. It measures change, not whether the picture explains the sentence.
- Cause and result without a plan. In legacy mode nothing is flagged for order; outcome-like badges (pass, fail)
  are listed as places to look, and most of them are ordinary labels.
- Small marks with no text (a tick, a thin highlight) and very slow changes of thin shapes.
- Word times inside a sentence (estimated only; it works per sentence).
- Portrait jobs (shorts): not supported yet.
