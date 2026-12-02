# How these videos go wrong

A second reviewer read about 200 finished videos that the first verifier had passed, and found something to change in
most of them. 504 findings, 99 of them serious, fall into the types below (most common first). The writer applies them
as rules while writing; the verifier and the reviewer use them as the list of what to look for. Each example is a
sentence from a real video, before and after the fix.

**1. Scope drift: a true number tied to the wrong slice** (35 of the 99 serious findings). The sentence that says a
number names the slice it comes from, in that same sentence: dataset or split, model and size, protocol, budget, one
factor or the whole change, one scene or the full benchmark. Two table rows are never stacked into one range, and
"that yields" never points at the previous sentence's denominator.
- "audio used complex-valued states." → "only the YouTubeMix audio run used complex-valued states."
- "hybrid linear attention cuts the temporal cache by over 97%." → "cuts each linear layer's temporal cache by over 97% versus a softmax KV cache."

**2. Missing condition: the number is right, a qualifier that changes its meaning is gone** (9). Baseline, model,
batch size, date, budget, "simulated", "zero-shot", "after fine-tuning", hardware and input size. The condition
travels with the number: said in the sentence, or drawn on screen in the same scene (a chart heading, a footnote, a
label), and again in any title or description that repeats the number. It need not be said when the scene shows it.
- "Cerebras needs 22.89% of an H100's time per token." → "At low batch, Cerebras needs 22.89% of an H100's time per token."
- "One analytic example bounds MinionS at 4.75 times the cloud-only latency." → "One analytic example, a small local model with a large server model over one round, bounds MinionS at 4.75 times the cloud-only latency."

**3. Overclaim: an absolute stronger than the paper** (14). best, first, only, never, always, beats, fixes, solves,
state of the art, and a dropped hedge. The word stays only with the paper's hedge or comparison set in the same
sentence; "to our knowledge", "among", "often" and "arguably" are part of the claim.
- "That 56.9% on GSM8K was a new state of the art, from prompting alone." → "That 56.9% on GSM8K beat the prior best of 55%, a finetuned model, from prompting alone."
- "on human demos, only CQL beats behavior cloning" → "on human demos, CQL beats behavior cloning"

**4. Mechanism mismatch: how it works is told as a shorter, different story** (14). Inputs, outputs, the formula, the
threshold and the cause are the paper's. A training-only step is not shown as test-time. "Fixes" is wrong where the
paper says "mitigates" or "approximates". A formula on screen is a formula of the paper.
- "The critic used eta = 0.5, so each update aims to close about half of the current TD error." → "The critic used eta = 0.5 with traces, so each update spreads an intended change of about half the TD error over recent predictions."
- "A new knee reward steers it: too tall, bending is rewarded; too low, straightening is." → "A new knee reward steers the torso toward the commanded height: down when too tall, up when too low."

**5. Wrong subject: the credit goes to the wrong thing** (13). The model, module, baseline, person or institution in
the sentence is the one the paper names for that result. A prior method is not labelled as this paper's.
- "Starting from the pretrained model beats training from scratch: 59.4 versus 46.9 percent." → "For the 86M base predictor, starting from pretraining beats training from scratch: 59.4 versus 46.9 percent."
- "the paper fought them with a KL penalty and a pretraining mix." → "the paper reduced them by mixing in pretraining updates; its KL penalty guards against reward over-optimization."

**6. Chart or label mismatch** (6, two of them false alarms). Every drawn label and value is one cell of the cited
table. A footnote applies only to the bars it is true of. A schematic is marked as a schematic. "Second best" on a bar
is a claim and needs the same support as a sentence.
- bar label "RT-2-X (second best)" → "RT-2-X" (the table's own column ranks another method second).

**7. Unit and kind of number** (4). Percent versus percentage points, success rate versus task progress, a time
reduction versus a speedup, "within" / "over" / "about", and the paper's own name for an aggregate. A cost (GPU days,
FLOPs, dollars) says what it is per: one run, one seed, one task or game, or the whole benchmark. A table of a benchmark
suite usually gives it per agent, so "ProcGen took 16.1 GPU days" reads as the suite and is 16 times too small.
- "Drawing a path succeeded 75% of the time, over 15 trials." → "Drawing a path reached about 75% average task progress, over 15 trials."
- "33% better" → "33 points higher"
- "Each ProcGen run (16 games) took 16.1 GPU days" → "Each of the 16 ProcGen games took 16.1 GPU days on one A100" (two writers of DreamerV3, both caught by the reviewer)

**8. Direction: which way is better is reversed** (2). An accuracy read out as an error count; "highest" on a
lower-is-better metric; a "gain" where the metric got worse.
- "The supervised model paraphrases, but often wrongly: 8 and 19 of 30." → "…but is accurate on only 8 of 30 TL;DR posts and 19 of 30 news articles."

**9. End card and credits** (1). The last scene shows the paper's license, "not affiliated with the authors" and the
narration voice with its license. Narration that says the authors are on screen is true only when their names are
drawn there. A two-author paper is not credited "et al.".

**10. Stale frames** (1). A preview or contact sheet that still shows a sentence the script no longer has: every sheet
a reader is given comes from the current files (`p2v check` warns when `onscreen.json` is older than the script).

Also seen, never serious: typos and cut-off strings on screen (13), an opinion of the video not marked as one (4).

## What a first-time viewer stumbles over

Two models scored how well 147 of the videos explain their paper to someone who knows basic ML but not the subfield
and watches once. Of nine things scored, two were weakest in almost every video, and a third decides the results scenes
(the scene most often named the weakest of a video was `results`).

**11. Load: more in a sentence than a listener can hold** (the main issue in 115 of the 147; median 8 sentences per
video). A sentence carries at most two numbers; a third goes to the chart or the next sentence. One sentence, one
point. `p2v check` counts both (more than 2 numbers, more than 28 narration words).
- "Fine-tuned it reaches 59.4, against 46.9 from scratch and 49.4 with frozen blocks, on PushT." → "Fine-tuned, it
  reaches 59.4 on PushT. From scratch: 46.9." (the frozen-blocks bar is on the chart)

**12. Terms nobody explained** (median 10 per video). Every acronym, benchmark, metric and baseline name gets a few
words that say what it is, in the sentence where it first appears or on screen in that scene: "LIBERO, a benchmark of
simulated kitchen tasks". A gloss says what sets the thing apart, in the paper's words: who made it, what it is trained
on, what it measures. "RT-2-X, another robot model" names a kind and explains nothing, and four of those in a row make
a scene tedious. Names of one kind (the baselines of a chart) are shown once, as a group, on screen: a legend
("compared with: robot models trained on large multi-robot datasets"), a chart row's second line. Drawing a gloss costs
no narration time; saying it does, and the video has a length to keep. The same goes for subfield words without capitals (policy, rollout, value function,
perplexity): `p2v check` finds the acronyms and coined names; these the writer and the verifier have to notice.

**13. A result without its frame** (66 of the 147). Before the number: what is compared with what, on which task, and
which way is better. A chart says "higher is better" or "lower is better" (`better: 'higher' | 'lower'` in the chart
templates); a baseline is introduced before it is beaten.

False alarms happen too: 3 of the 99 serious findings pointed at a chart or a formula that already matched the paper.
A finding is acted on after it has been checked against `paper.txt`, not before.
