# Mechanism scenes

A video has two kinds of scene. Title, results, limits and the end card are templates and look alike on purpose. The
scenes in between show how the paper's idea works, and those are drawn for the paper: they are what makes one video
different from the next, and where a viewer either gets the idea or does not.

Two models named the strongest and the weakest scene of 147 finished videos and said why. Among the scenes drawn for
the paper, 180 were named strongest and 156 weakest. The code of the two groups looks the same (about 45 lines, a beat
for nearly every sentence, as many labels). What differs is what the scene was asked to do:

| | strongest scenes | weakest scenes |
|---|---|---|
| numbers said in the scene (median) | 0 | 4 |
| scenes that say 3 or more numbers | 9% | 66% |
| acronyms and coined names said (median) | 0 | 2 |
| scenes that say 3 or more of them | 7% | 32% |

Why the strongest were strong, in the reviewers' words (share of the 180): a concrete case came first (49%), the idea
was a change or a contrast one can see (44%), little jargon and few numbers (41%), the picture matched the words (36%),
one scene had one idea (25%), it was built up step by step (17%). Why the weakest were weak (share of the 156): numbers
stacked (76%), terms nobody explained (51%), a result with no frame (29%), several things in one scene (28%), an abrupt
jump (10%). (Shares are from a keyword count over the reasons: read them as an order, not as measurements.)

## The method, for each mechanism scene

Do this in BRIEF.md (the shot list) before writing the script, because it decides the sentences as much as the drawing.

1. **One sentence the viewer can repeat.** "After this scene the viewer can say: ...". If it needs an "and", it is two
   scenes. A scene that does this in three or four short sentences is long enough.
2. **One concrete case.** Not the general formula: one input going through. One image, one sentence being tokenized,
   one robot arm and one bowl, a 4x4 grid with small values. Take it from the paper's own example when it has one; make
   one up when it has not, and tag it `illustration`. The general statement comes after the case, in one sentence, or
   not at all.
3. **The change one can see.** What is different on screen after the mechanism has acted: something grows, shrinks,
   moves, splits, lights up, snaps into place; or two outcomes stand side by side (without it, with it). That change is
   the scene. If nothing would look different, the scene is a list, and a list is a `bulletCards`, not a mechanism.
4. **Sentence by sentence.** For each sentence, what appears or changes while it is said (`S.P(k)`, `fade(S, k)`). The
   labels on screen use the sentence's own nouns. The first sentence already has a picture: the scene does not open on
   an empty stage with a heading.
5. **Where before how.** One cue for where in the system this happens (`whereStrip`, or the part highlighted in a
   small overview) before the mechanism itself.
6. **Keep numbers and names out.** A mechanism scene says at most two numbers, the ones the mechanism turns on (a
   threshold, a count of steps). Results belong to the results scene, where a chart carries them. A name that needs a
   gloss is introduced in the scene that is about it, one or two per scene.
7. **Then the code.** 2D unless depth is the point. Shapes from `core.js` (`dot`, `line`, `ring`, `cross`, `check`,
   `person`, `carTop`, `axes`, `grid`), `labelBox`, `arrow`, `chip`; a new helper only for what these do not draw.

## What it looks like when it works

From the scenes named strongest:
- A log-probability reward that explodes for an over-confident prediction, "drawn as a shrinking spike, so the naive
  fix fails for a reason the viewer can repeat."
- A gridworld with a start, a hallway, a goal and one penalty cell, "giving immediate spatial intuition for why the
  optimal path detours, before any notation."
- Phrases of a caption ("man jumping over fire hydrant") turning one by one into coloured objects, attributes and
  relations, then into the merged graph.
- A finger pushing on a robot hand: the knuckle yields, the middle joint holds, which is the reason for the two kinds
  of actuator the next scene names.

And from the weakest:
- "The first sentence defines a ray per pixel, then the scene stacks six channels, a signed log, an 8x shrink and
  4-frame stacking, so the camera idea disappears into tensor layout."
- "Three distinct benchmarks in four utterances", each with its own numbers.
- "The paper's actual trick is one stacked sentence of unexplained jargon, and the picture arrives only after it."

## What is checked

`p2v check` (jobs on the current schema): a scene whose subtitles say more than 4 numbers, or more than 3 acronyms and
coined names, is a WARN ("split it, or move the numbers to a chart"); `claims.json` `"allow_load"` may excuse a scene by
its id with a reason. The rest of this page is the verifier's `viewer` row: for each scene that explains a mechanism,
is there one idea, a concrete case, and a change one can see?
