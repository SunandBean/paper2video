# Start with the decision, end with its boundary

Use this on **new full-length explainers**. Older videos and shorts need no migration. This is an editing aid, not a new verification gate or a prediction of viewer behavior. The writer and independent readers still have to check the paper.

## Before drafting

Pick a person, input or decision the paper actually helps explain. In the opening picture show a specific obstacle. Within 30 seconds say what changes and in which setting. Keep the title, attribution and credits on screen where required; do not spend the opening reading the author list. A negative result or a bound is a valid payoff. If no deployment was studied, do not invent one.

Use the same case in three places. For a robot, open on the cup and the goal image. Show how the planner compares possible moves to that goal. When showing the result, return to the cup and show which intermediate goals the researchers supplied. For a theory paper, the recurring case can be a toy input, with the theorem's assumptions and an example outside them. Distinguish a drawing made to teach the idea from evidence that the system succeeded.

Speak one comparison and its meaning at a time. Put the other values in a legible, sourced chart with units, slice, baseline and metric direction. Never move a condition away from its claim to save time. If a chart still needs a long recital, split it or narrow the claim. See [mechanism scenes](mechanism-scenes.md).

## Mark the actual sentences

Add `story` at the top level of `script.json` alongside `scenes`, **before** verification. Example structure only; replace every reference with the job's own zero-based sentence IDs and cite its own claims:

```json
{
  "story": {
    "case": "Choosing a move toward the cup in the goal image",
    "problem": "open.0", "payoff": "open.1", "payoff_claim": "c02",
    "mechanism": "plan.0", "application": "test.1", "application_claim": "c21",
    "basis": "demonstrated", "limit": "scope.0"
  }
}
```

Each reference must be listed in `used_in` in `claims.json`. The payoff needs a source quote or table row. Table claims need a nonblank table label, row and a nonempty list of values (nonblank strings or finite numbers, including zero). The basis applies to the application, not to the entire video:

- `demonstrated`: a quote or table row documenting what was tested. State the setup. A simulation is a simulation; an author estimate is not a measurement.
- `proposed`: a direct quote where the authors propose the use. Attribute the idea and say what was not tested. Do not present the proposal as a measured result.
- `illustrative`: a hypothetical use introduced by the explainer. Say that it is hypothetical, use an `opinion` claim with `on_screen_label`, and draw that label in the scene. Ground the underlying mechanism separately. Do not invent performance numbers. If even the example would be misleading, explain the actual analytical task instead.

## Run it twice

`p2v story <job>` needs only Python and job files. It does not edit a job, call a model, upload anything or award a PASS. Use `--json` for local tooling. Exit 2 means invalid input or broken anchors; 0 means a report was produced, even with editorial notes. Fix broken references and weigh the notes. Do not add dummy claims or relabel evidence to silence them.

1. After the script and claims: review the opening and read the five cited sentences back to back. Do they describe the same case? Does the picture show the change? Are we attributing the application accurately? The report names the selected payoff and application claims separately from other links. It shows the TTS text when it differs from the subtitle. JSON includes `selected_claim` on those two beats and `tts_text` on every beat and opening line. The tool checks links and evidence types, not their meaning or truth.
2. After `p2v tts`: check the actual sentence end times. A line starting at 29 seconds but finishing at 35 is late. Missing English timing uses 150 words/minute plus rough pauses; other languages require TTS. An existing null timing file is invalid, not missing. A stale timeline, overlapping scenes or a sentence outside its scene requires a TTS rerun. Number cues count digits and English spoken numbers, including standalone zero and one, repeats and some model names. They are review prompts, not a count of measured results.

Then follow normal preview, `p2v check`, independent verification, review and render. Any change to `script.json`, including its story annotations, changes the verified inputs. Never annotate an already verified production job in place just to obtain a report.
