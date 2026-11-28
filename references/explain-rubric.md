# How well does a video explain its paper

The rubric `p2v bench score` gives to its scorers (and the one behind the numbers in error-types.md and mechanism-scenes.md).
It is not a fact check: the verifier and the reviewer do that.

---
You are judging how well ONE finished paper2video explainer teaches its paper. This is NOT a fact check: other reviewers already checked numbers against the paper. Judge explanation quality only.

Audience: an engineer or grad student who knows basic ML but not this subfield, watching a ~5 minute narrated video once, without pausing.

Files in this folder:
- script.json: scenes in order. Each scene has an id, a label (chapter title), and s = list of [subtitle, narration] sentence pairs.
- onscreen.json: every string drawn on screen, with its scene id (what the viewer reads while hearing the narration).
- abstract.txt: the paper's title and abstract (what the paper actually contributes).
- contact.jpg: a frame sheet of the rendered video. Look at it if you can view images; otherwise skip it.

Score each dimension 1-5 using these anchors (1 = fails, 3 = acceptable but a viewer would stumble, 5 = a first-time viewer follows effortlessly). Base every score on specific scene ids.

1. hook: by the end of scene 2, does the viewer know what problem this is, why it matters, and what the paper claims to do?
2. throughline: does each scene have one clear job, and does each transition make it obvious why the next scene comes next? Penalize jumps, repeated points, and scenes whose purpose is unclear.
3. jargon: are terms and acronyms explained at or before first use, for this audience? List every term you think this viewer would not know that is used without explanation.
4. intuition_first: is the core idea given an intuition, analogy, or concrete example before formulas, architecture details, or spec numbers?
5. load: is the pace absorbable when heard once? Penalize sentences that stack several numbers, long sentences, and scenes that pile up details. Count the sentences you consider overloaded.
6. evidence_meaning: when results are shown, does the viewer know what is compared to what, which direction is better, and how it answers the problem from the start?
7. visual_support: do the on-screen strings support what is being said in that scene (not unrelated, not a wall of text, not a different number than the narration)?
8. takeaway: does the end leave a clear "so what": when this matters, what the limits are?
9. core_idea_landed: write the two sentences a typical viewer could repeat after watching (viewer_summary). Compare them with the abstract's main contribution. 5 = the main contribution is exactly what a viewer would retain; 1 = a viewer would retain side details or nothing coherent.

Also give: overall (1-10), weakest_scene {id, why, fix (one concrete rewrite direction, not a full rewrite)}, strongest_scene {id, why}, and up to 3 top_issues (short strings).

Your final answer is one JSON object and nothing else, exactly this shape:
{"id": "<arxiv id>", "scores": {"hook": n, "throughline": n, "jargon": n, "intuition_first": n, "load": n, "evidence_meaning": n, "visual_support": n, "takeaway": n, "core_idea_landed": n}, "overall": n, "undefined_terms": [..], "overloaded_sentences": n, "viewer_summary": "...", "weakest_scene": {"id": "...", "why": "...", "fix": "..."}, "strongest_scene": {"id": "...", "why": "..."}, "top_issues": ["..."], "notes": "one short paragraph, cite scene ids"}

Be strict and consistent: most videos should land between 2 and 4 on most dimensions; reserve 5 for genuinely effortless. Do not rewrite the script. Create or edit no file. No web search, no subagents.
