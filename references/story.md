# The story of a video

Every check before this one judges a sentence against the paper. A script can pass all of them and still sound like
bullet points read aloud: each scene a new heading, each sentence one more fact, and nothing that says why the viewer
should care about the next one. Viewers called such videos "disjointed": they came away with a list of parts and no idea
how they fit. This page is how to write a story instead, and what the story reader (`p2v story`) looks for.

## The plan comes before the script

A video answers **one question**, the one a viewer would ask about the paper ("How can one network replace four that
each re-read the same video?"), and its **answer** is one sentence the viewer can repeat after watching. Both go in
`script.json`:

```json
"story": { "question": "How can one model replace the four networks a self-driving car runs on the same video?",
           "answer": "It shares one backbone across all four tasks and makes attention cheap enough for long multi-camera video." }
```

Every scene but the end card answers **the question the viewer has as it starts**, and that question is the one the
scene before left open. Write it as `"q"` on the scene:

| scene | q (what the viewer is wondering) | the scene answers, and leaves |
|---|---|---|
| problem | Why would anyone want one model for all of this? | four networks re-read the same video → *so what goes in?* |
| input | What does the one model see? | six cameras, short windows, each frame with its own time → *that is a lot of tokens: how is it affordable?* |
| attention | How can it look at all of that without the cost exploding? | split attention by camera and by time → *now the model knows what it sees; where are the cameras?* |

`BRIEF.md` section 3 is where the chain is written first, before a single sentence. If the "leaves" column of a scene
does not lead to the "q" of the next one, the order is wrong or a scene is missing, and that is far cheaper to fix in
the table than in a recorded video.

`p2v check` WARNs when the plan is missing, still the template's placeholder, not a question, or when two scenes answer
the same question (that is one scene, or one of them has no job).

## Explains, or lists

**A scene explains** when its sentences build one idea, each one following from the one before, with the reason said.
**A scene lists** when its sentences are points side by side: a tour of parts, or a string of facts and numbers with
nothing tying them together. The test: could the sentences be read in another order without anyone noticing? Then it
is a list.

Before (a list: three facts, any order):
> Occupancy fills the space around the car with small blocks. The model uses a bird's-eye-view map. Beyond 50 meters,
> accuracy drops sharply.

After (one idea, each sentence because of the one before):
> The detector finds cars, but not the curb or a fallen branch, so the model also fills the space around the car with
> small blocks. Done naively, that is millions of cells, so it works on a flat map seen from above and only expands it
> into height at the end. The price: beyond 50 meters, the blocks get coarse and accuracy drops sharply.

What changed: the scene opens on the question the last one left (what about everything that is not a car?), and each
sentence carries a "so" or a "but" from the one before. No fact was added: the reason was already in the paper.

## Follows, or jumps

**A scene follows** when the viewer knows, as it begins, why it comes next. **It jumps** when it starts over, or only
follows the paper's table of contents ("Next, tracking.", "④ 3D Detection"). Numbered chapter labels are fine on
screen; they are not a reason to go on. The first sentence of a scene carries the link:

- the question the scene before left: "So far, every frame is handled on its own. But a car that drives behind a truck
  must still be the same car a second later."
- or the end of the scene before sets it up: "... and now the model knows where every pixel is. What it does not know
  yet is which of them belong to an object."

## Make the viewer want the next scene

- **Problem before solution.** A mechanism is the answer to a difficulty: say the difficulty first ("attending to every
  patch costs the square of the token count"), then the mechanism resolves it.
- **Results answer the question of the video.** The results scene says what the numbers mean for the question from the
  start, not only which bar is taller.
- **The end closes the question.** The last content scene comes back to the story's question and gives the answer in
  the words of `story.answer`; limits say where that answer stops holding.
- **Cut what serves no question.** A fact that does not help answer any scene's `q` is a detail: leave it on screen or
  out. The time goes to the scenes that carry the paper's main idea.

## The story reader

`p2v story <job>` runs after `p2v check` is clean and before the narration is recorded, because a story is cheapest to
fix while it is only text. The reader is a fresh subagent (or a command-line tool, `p2v models story=...`) that gets:

- `transcript.md`: the scene titles and subtitles in order, nothing else. It reads this first, as a viewer, and writes
  down how it would retell the video before it reads anything else.
- `abstract.txt`: to judge whether what a viewer keeps is the paper's main idea (`core: landed | missed`).
- `plan.md`: the questions the writer meant each scene to answer. It reads this last: it judges what the transcript
  does, not what the plan says it does.
- `hints.md`: scenes that a word count flagged as list-like or as a jump (`scripts/story.py`; also in the "Story hints"
  section of `build/VERIFY_auto.md`). It rules on each.

It does not get the paper or the claims, and it does not check facts: the verifier and the second reviewer do that.

One row per scene: `link` (start / follows / jump), `shape` (explains / lists), a note with the sentence ids, and for
a `jump` or a `lists` one concrete direction to fix it. `p2v story` reads the rows: any `jump`, any `lists`, a
`core: missed`, or a scene without a row is `story: FIX`, whatever the reader's last line says.

On FIX: rewrite what it lists, run `p2v check` again (a new sentence is a new claim like any other), and run
`p2v story` again. The next round goes to a fresh reader with the earlier report, and it reads the whole transcript
again from the start (a fix in one scene can break the link into the next). A finding you think is wrong: say why in
`STORY_reply.md` and run it again; the reader judges the reply on the transcript. At most 3 rounds, then BLOCKED.

The verdict is recorded in `STORY.md` with the script it judged (`inputs:` names the plan and every subtitle). Any later
change to a subtitle or to the plan, a fact fix after verification included, makes it stale: `p2v verify` and
`p2v render` wait until the story read passes again. Scene code and claims are not part of it, so a fix to a drawing
does not send the job back.

Jobs whose `script.json` has no `"story"` were made before this step and are not held to it.
