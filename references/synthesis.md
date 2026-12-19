# Multi-paper synthesis (v0.8)

`p2v synthesis <folder> [--json] [--out DIR]` validates a **written storyboard** against local paper texts. It does not fetch papers, write narration for you, call a model, require an API key, execute scene code, synthesize speech, render or publish. Python's standard library is enough. Without `--out` it is read-only. A valid packet returns 0, a data or export error 1, incorrect CLI usage 2. `--json` prints one report (`ok`, counts and `verified: false`, or `ok: false` with `error`). Validation is not a verification verdict.

Try the [complete fictional example](../templates/synthesis/synthesis.json) from a development clone:

```sh
./p2v synthesis templates/synthesis --json
./p2v synthesis templates/synthesis --out jobs/sensor-demo
./p2v synthesis jobs/sensor-demo --json
```

The two tiny text files are **invented test data**, not accounts of the real papers at those IDs. Never publish this example. For a real storyboard, copy the template elsewhere and replace every field and both texts. Keep one concrete question through the story. Don't imply that a conceptual lineage means the same weights, dataset or experiment.

## `synthesis.json` schema 1

UTF-8 JSON. Use the example's exact field names. Unknown fields, duplicate JSON keys and duplicate IDs are errors. Paper, claim and relation IDs share one namespace. Scene IDs must be unique among scenes. IDs use letters, digits, `_` or `-`, not a leading dash. `ILLUSTRATION` and `SYNTHESIS` are reserved evidence markers.

- **Header:** `schema: 1`, `title`, lowercase `lang` (for example `en`), `tts` (use `{}` for the engine defaults; optional `engine`, `voice`, positive `speed`).
- **`papers`**: at least two different arXiv works, not two versions of one paper. Give each `id`, pinned `version` (e.g. `2401.00002v2`, never `latest`), relative `path` to its local UTF-8 extraction, lowercase `sha256` of the exact bytes (`shasum -a 256 FILE`), `title`, corrected `byline`, `license` and `license_url` from the fetcher's license list. Optional `note` for credit details and `aliases` for literal model names containing digits. The extractor must preserve the `arXiv:<version>` stamp. No absolute paths, parent traversal or symlinks. Copy the pinned texts into this folder, not just links to mutable jobs. Check the official version, authors and rights yourself; a matching local hash cannot authenticate a paper or grant rights.
- **`claims`**: `{id, paper, from, to, quote, claim}` plus optional `numbers` and `conditions` string arrays. `paper` is the short paper ID. `from` and `to` are **1-based inclusive LF lines**, and `quote` is exactly those lines joined with LF, preserving spaces, page markers and interleaved columns. `claim` is your paraphrase. Keep ranges tight: for a table result, isolate the row, identify the metric, column and conditions and cite surrounding claims separately. `numbers` lists numeric strings in this quote you actually intend to use, e.g. `["60%", "10"]`. `60`, `60%`, `-60%` and `60.1%` are different. There is no global measurement whitelist. Do not carry a result from one setup into another. Write the paper's conditions explicitly; `[]` means none, not unknown.
- **`relations`**: give `id`, `kind`, paper IDs `from` and `to`, `text` and `refs` citing claims from **both** endpoints, no other papers or relation chains. `synthesis` is your comparison; `lineage` is your conceptual ordering. Neither is evidence of influence. `documented` additionally requires `evidence` (one of those claims from the target paper) and `phrase` (the exact passage within that claim where the target describes the link). A mention alone does not show reuse or causality. The checker verifies the excerpt, not its interpretation. Label the distinction for viewers as well.
- **`scenes`**: `{id, s, visual}`. Each `s` item is `{sub, voice, refs}`: the subtitle, TTS reading and nonempty list of claim or relation IDs. Use `ILLUSTRATION` for an invented analogy (may stand alone); use `SYNTHESIS` alongside evidence for your interpretation. A relation expands to its endpoint claims. At least one sentence must use a relation, and every paper must contribute to narration. State limitations in the script, not just in this ledger.
- **`visual`**: `{kind: "original", description, onscreen, refs}`. Describe your own drawing, list the intended screen strings (`[]` if none) and cite the evidence for this visual. No paper figures, screenshots, table images or copied art in this mode, regardless of license. Follow [licensing](licensing.md). Distinguish a schematic from real model output on screen.

Digit checks use **only the cited evidence** for each claim, relation, sentence, visual description and label. The title uses narration evidence. Model aliases are paper-scoped, not free-form number exceptions. For English speech write measured quantities in digits in `sub`, with natural words in `voice`. The spoken-number pass is heuristic; small descriptive counts, non-English words, unusual readings, unit semantics, target columns, calculations and the truth of a paraphrase still need a reader. Do not present a calculated gain as a result quoted from the paper. This format is for directly supported numbers, not new arithmetic.

## Export and finish

`--out` accepts only a new or empty directory. No files are overwritten. Use a normal job ID under the jobs folder printed by `p2v paths`. The export includes:

- `script.json` with standard `[subtitle, voice]` pairs. `sources.json` records each `ref` (`scene.0`, `scene.1`, ...), `sub`, `voice`, `refs`. `credits.json` and `CREDITS.md` preserve every byline, source version, license and credit note.
- A portable `synthesis.json`, exact `paper/source-N.txt` copies, `paper/meta.json` and a source-delimited `paper/paper.txt` for the normal readers. Line numbers refer to the **individual** texts, not the concatenation. Keep these local, not in a public download.
- A schema-2 `claims.json` with quote claims, expanded `used_in` and the source, relation and visual ledger inside the normal review digest. No approvals, grade overrides or fabricated conditions. A fresh export is an **unfinished job**, not a claims-free test render.

### Evidence and timing boundaries

- Keep benchmark names distinct by paper. In `claims.json`, use a settings key like `A: bench`, a matching `"paper": "A"`, and a quote (or list of quotes) copied verbatim from A, with conditions. Set `"benchmark": "A: bench"` on the result. Do not use B's setup for A even if both papers run the same test. For example:

```json
{"A: bench": {"paper":"A", "quote":"The sensor detected 60% of signals on the test bench.", "conditions":["bench"]}}
```

- The compiler emits quote claims, not derived results or opinion entries. Use the standard story annotations for a demonstrated or proposed application with direct evidence. A teaching example can accompany it, but a standalone illustrative application requiring an opinion claim is not supported here. The standard 310-second ceiling applies; there is no duration override in this format.
- Use original drawings. Credit **every paper in the final scene**, whether narrated or silent. Its visual refs must cover every paper. Draw one line per paper: `A. Example / 2301.00001v1 / CC BY 4.0`. Use the exact byline, or, for three or more comma-separated names, the first author (full first name or first initial and period) plus `et al.`. For the arXiv non-exclusive license write `arXiv non-exclusive license`. Also draw the narration engine and license, the word “License” and a non-affiliation statement. Keep titles and full author credits available in the accompanying notes.
- For sparse sources the export generates only the missing non-data credit literals (pinned revisions, license labels, voice engine metadata) in the standard checker's `allow_numbers` field. Do not edit it. These strings do not authorize measurements in the storyboard or in captured labels. The synthesis preflight also checks static JS strings for numbers that would otherwise borrow those credits. It is not a complete JS parser. Inspect dynamic labels visually.

### Complete the job

1. Complete the regular BRIEF and story, `script.json` terms/story and `claims.json` benchmark settings, benchmarks and any omitted conditions. Check the original papers independently. Follow [the pipeline](../SKILL.md#pipeline) from the script check. Fix all warnings, not just failures. For evidence, narration or scene-plan changes, edit the source packet and export to a fresh directory.
2. Write the job's original `scenes.js` using [the normal player](scene-authoring.md) and matching scene IDs. No executable input is imported. Draw all paper credits, licenses, non-affiliation and voice/license on the end card; use custom credit lines, not a single-paper default. Keep labels and captions within their visual evidence scope.
3. For an export at `jobs/my-story` in a development clone, with tools and voices already installed:

```sh
./p2v story my-story
./p2v check my-story --strict
./p2v tts my-story
./p2v preview my-story
./p2v synthesis jobs/my-story --json
./p2v check my-story --strict
```

Rechecking the **export** compares its script, citations, credits, gate evidence and corpus with the packet, and checks `build/onscreen.json` if present against each scene's visual refs. `captured: 0` means no player capture was checked. Preview sampling and the player's first-occurrence text deduplication can miss later uses. Inspect the sheets and final frames, including chart scales, citations, pictures, credits, conditions and relation labels. The check cannot establish the meaning of a graphic, licensing rights or sentence entailment.

4. Use the unmodified `p2v verify`, `p2v review` and `p2v render` workflow only after regular checks pass. Readers are separate steps and may use configured models; the compiler never starts them. Both reader packets use the complete texts in the combined paper.txt, separated by `=== SOURCE ... ===` headers. Check each passage within the correct source section. The original line ranges in the packet refer to the separate extracts. Re-run both synthesis and strict checks after rendering. Never treat a preview or successful compile as permission to publish.

### Silent closing credits

For a separate landscape credit slate, append a final scene with `id: "credits"`, `s: []` and `hold_seconds: 9` (3 to 30 seconds). Its original visual must cite a claim from every source paper. Export the matching credits function from scenes.js. TTS keeps one second after the last spoken sentence, then adds silent audio for the slate. Preview samples the slate as well as the narration. Check all credit lines on screen. The hold is optional; without it, the standard narration timing is unchanged.

The synthesis preflight runs before verification, review and the standard render gate. Keep the packet and every source file with the export. A successful check does not grant permission to reuse figures.
