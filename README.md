# paper2video

A Claude Code plugin (one skill, `/paper2video`): arXiv paper in, narrated and fact-checked explainer video out.

```
/paper2video https://arxiv.org/abs/2610.30340
```

![paper2video demo: depth to 3D points, query-based detection, BEV occupancy](docs/demo.gif)

*Clips from the bundled example: a 4.5-minute explainer of NVIDIA's [Foundation4D](https://arxiv.org/abs/2610.30340) (CC BY 4.0), made end to end by this skill.
All visuals are generated; every on-screen number traces back to a quote or table row in the paper.*

<details>
<summary>All 14 scenes (contact sheet)</summary>

![Foundation4D explainer contact sheet](docs/example-contact.jpg)

</details>

- **Scenes:** Three.js (3D) + canvas (2D), timed to the narration; reusable templates plus custom scenes per paper
- **Narration:** English by default (Kokoro, local, Apache-2.0); Korean and 30 other languages with `ko`, `ja`, ... (Supertonic 3, local, OpenRAIL-M). No API keys
- **Cross-check:** every number and claim is tied to a quote or table row in the paper and checked mechanically against the paper text and against every string the renderer actually drew (`scripts/check_claims.py`), then by an independent verifier subagent, then by a second reviewer on a different model that reads the verified job against the paper (`references/verification.md`). Which model reviews is your choice: a subagent, or another command-line tool you already use (`p2v models reviewer=codex`)
- **Output:** 1080p30 MP4, contact sheet, verification report. It never uploads or posts anything.
- **Multi-paper synthesis:** validate a local storyboard against pinned arXiv texts and export a reviewable job. No API key or model required for this step ([guide](references/synthesis.md)).
- **Shorts:** 45-60 s vertical videos (1080x1920) on one angle of a finished video, re-rendered for a phone: full-bleed pictures with the text inside the platforms' safe area, a picture hook (the paper's own result figures when its license allows, with source and "selected example" on screen) and the number as the payoff, using only claims the full video already verified (`references/shorts.md`)
- **Thumbnails:** local previews (1280x720 JPEG under 2 MB, plus a 320x180 phone copy) for a verified video: 2-4 words tied to the exact claims they rest on, the paper's tag, and one picture of its idea drawn from a vector scene. A preview is never an approval: a separate review of that exact image releases a candidate, and nothing is uploaded (`references/thumbnails.md`)

## Install

Interactive runs were built and tested with Claude Opus 5.5 at medium effort. Unattended runs can be written by another model, checked by the same two readers: see [Which models](#which-models).

Requires Claude Code, git, Node 18+, Python 3.10-3.13 and about 1 GB of disk (Option B also uses curl). macOS or Linux; Korean videos on Linux need Noto Sans CJK.

**Option A: plugin (recommended).** In any Claude Code session:

```
/plugin marketplace add SunandBean/paper2video
/plugin install paper2video@sunandbean
```

That's it. The first `/paper2video` run installs the tools (Node packages, ffmpeg, headless Chromium, Python venv, voice model; a few minutes, once).
Updates: `/plugin marketplace update sunandbean`, or turn on auto-update for the marketplace in `/plugin` → Marketplaces.

**Option B: one-line script.** In a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/SunandBean/paper2video/main/install.sh | bash
```

This clones into `~/.claude/skills/paper2video` and installs the tools right away. Run the same line again to update.

Either way, your jobs and finished videos live in `~/paper2video/` and survive updates. The tools live separately
(plugin data folder for A, `.tools/` inside the clone for B), so updating never re-downloads the 1 GB toolchain.

## Use

In any Claude Code session:

```
/paper2video <arxiv link or id> [overrides]
/paper2video 2610.35607 3 min, voice am_michael
/paper2video 2610.35607 한국어
/paper2video synthesis <folder> --json        # validate a written multi-paper storyboard
/paper2video short 2610.35607 --plan           # 2-3 candidate angles for a vertical short of a finished job
/paper2video short 2610.35607 fast-guidance    # build one of them
/paper2video thumbnail 2610.35607 --plan       # 1-3 thumbnail concepts for a verified job
/paper2video thumbnail 2610.35607 <slug>       # preview one of them
```

The skill only runs when you call it (`disable-model-invocation: true`); pasting a paper link in a normal chat does nothing special.

Finished videos appear in `~/paper2video/videos/` with readable names (e.g. `2610.30340_Foundation4D.mp4`); working files stay in `~/paper2video/jobs/<id>/`.
Override with `P2V_HOME` (both), `P2V_OUT` (videos) or `P2V_JOBS` (jobs).

Everything the skill does is also a terminal command, `p2v` in the skill folder:

```bash
p2v doctor                 # folders and what is installed
p2v smoke [--ko] [--short] # toolchain test, should end with ALL PASS (--short also renders a portrait fixture)
p2v test                   # fast regression tests for the checker, the local server, frames, clean, shorts, thumbnails and motion
p2v run <arxiv link> [--writer agy:gemini-4-neon-high]
                           # unattended run (for cron or another bot): `claude -p`, or a headless Antigravity session
p2v run short <job id>     # unattended vertical short of a finished job
p2v run --selftest [--writer ...]  # check that an unattended session writes under the jobs folder and nowhere in the skill
p2v synthesis <folder> [--json] [--out DIR]  # local validation or export into a new or empty job directory
p2v story <job> [--json]  # read the first 30 seconds, trace a use case to claims and flag number-heavy narration
p2v motion <job> --plan   # (experimental) check motion.json, the planned visual beats, against the script before anything is drawn
p2v motion <job>          # (experimental) read the finished MP4 frame by frame: one-frame changes, a still picture under the
                           # narration, planned beats that are missing or out of order (a diagnosis, not a score)
p2v status <job>           # which step a job is at, and the next command
p2v models                 # who writes, verifies and reviews, and which tools on this machine can review
p2v models reviewer=codex  # the second reviewer: agent[:model] (a subagent), claude[:model], codex, gemini, agy[:model],
                           # grok, cmd:<command>, or off; also verifier=<the same> and writer=<model> | agy:<model> (for `p2v run`)
p2v verify <job>           # verifier brief, then accepts VERIFY.md only for the files as they are now
p2v review <job>           # second review by the chosen model -> jobs/<job>/REVIEW.md (OK, MINOR or BLOCKER)
p2v bench run <arxiv id> --writers claude:sonnet,codex:gpt-6-luna,agy:gemini-4-neon-high
                           # the same paper made by each writer model (any harness), same verifier and reviewer
p2v bench score <dir>; p2v bench report <dir>   # grade every video blind, then one table: cost, rounds, checks, scores
# a channel mark on shorts: <work folder>/brand/brand.json { "name", "logo", "position" } + the logo file (references/shorts.md)
p2v render <job> [--workers N] [--gpu auto|cpu]   # GPU (Metal on macOS, Vulkan on Linux) and parallel pages by default
                           # build/frames is deleted once the MP4 checks out; --keep-frames keeps it
p2v frames <job> --at 42.5         # still from the MP4 -> jobs/<job>/build/frames_extract/
p2v frames <job> --scene 3 --exact # lossless PNG re-rendered from the scenes (also --every <sec>, --all, --out <dir>)
p2v clean [--yes]          # list leftover build/frames and their size; --yes deletes them
p2v short <job> --plan     # shorts: check and show the angles in jobs/<job>/shorts/plan.json (a brief if there is none)
p2v short <job> <slug>     # shorts: checks, narration, preview, then render once the angle's VERIFY.md passes
                           # -> videos/<video name>_short-<slug>.mp4 (1080x1920, 30 fps, H.264 + AAC, 45-60 s)
p2v thumbnail <job> --plan # thumbnails: check and show the concepts in jobs/<job>/thumbnails/plan.json (a brief if there is none)
p2v thumbnail <job> <slug> # thumbnails: checks, then a local preview (exit 5, not approved); with a REVIEW.md that approves
                           # that exact image -> jobs/<job>/thumbnails/<slug>/approved/ (1280x720 JPEG < 2 MB; never uploaded)
p2v figures <job> [--page N]   # list the images inside paper.pdf, or write those of one page to jobs/<job>/paper/figures/
p2v gpus                   # Linux: list GPUs; pick one with --gpu-device <n> (or P2V_GPU_DEVICE)
p2v help                   # every command and option (fetch, check, tts, preview, collect, setup, paths, ...)
```

## Multi-paper synthesis

Run `./p2v synthesis templates/synthesis --json` on the fictional two-paper example. For your own [storyboard](references/synthesis.md), cite exact lines from each version, label interpretations separately from documented links and attach evidence to every sentence and visual. Add `--out jobs/my-story` to export the normal script, sources, credits and schema-2 gate inputs. You still author the artwork and complete the usual TTS, preview, verification and review workflow. No automatic publishing or model calls by the compiler.

## From problem to application

New full-length scripts follow a concrete case from the opening through the mechanism and back to a practical limit. The writer distinguishes a demonstrated result, an author's proposal and an illustrative use. Run `p2v story <job>` before and after narration. It prints an editorial report, not a retention prediction or a verification verdict. Older scripts need no migration. See [the story guide](references/story.md).

## Motion and visual storytelling (experimental)

Before drawing, the writer plans what the viewer sees change with each sentence in `motion.json`: every beat has a role, and a result names the beat that causes it. `p2v motion <job> --plan` checks the plan against the script. After a draft render, `p2v motion <job>` reads every frame of the MP4 with the narration timing and lists places to look at: a change that happens in one frame, a picture that stands still while the narration goes on, a block of text that arrives at once, a planned beat that is missing, late or shown before its cause. Each candidate comes with a strip of frames and the writer rules on it in `MOTION.md`. It is a diagnosis for a reader, not a score: more motion earns nothing, a planned hold is not a fault, and it does not gate check, verify, review or render. Jobs without a plan are read in legacy mode. See [the motion guide](references/motion.md).

## Which models

Three roles, and each can be a different model: the **writer** reads the paper and makes the video, the **verifier**
checks every claim against the paper, the **reviewer** reads the verified job once more, adversarially. `p2v models`
shows who does what; the readers can be a subagent or another command-line tool on your machine.

- `/paper2video` in Claude Code writes with the session's model.
- `p2v run` writes without anyone watching: `--writer claude:<model>` (or a bare model) runs `claude -p`;
  `--writer agy:<model>` runs the unmodified Antigravity CLI headless (`agy -p`), in the jobs folder, reading the skill
  and denied every other write (`p2v run --selftest --writer agy:<model>` checks that). Its readers have to be
  command-line tools, since such a session has no subagents to hand them to.

What the checks and the readers are for is that the writer matters less. In blind comparisons on two papers (DreamerV3
and DPO), the videos written by Gemini 4 Neon through Antigravity, verified by Claude Sonnet and reviewed by Gemini 4
Carbon were judged ready to publish and ranked first, ahead of videos of the same papers made with earlier versions of
this skill. That setup:

```bash
p2v models writer=agy:gemini-4-neon-high verifier=claude:sonnet reviewer=agy:gemini-4-carbon-high
p2v run https://arxiv.org/abs/2305.18290
```

- Antigravity's quota is per account: two videos at once used it up in about an hour, and Claude models inside
  Antigravity draw on a smaller separate quota. A run that hits it stops; the same command carries on after the reset,
  as it does after Ctrl-C. A server too busy for the model ("no capacity") is waited out, up to about 25 minutes.
  To keep the quota for writing, read with Claude instead:
  `reviewer=claude:claude-opus-5-5-high` (a claude model may end in an effort, which becomes `--effort`).
- A run takes about an hour. On a Mac it keeps the machine awake (`caffeinate`), but a closed lid may still put it to
  sleep, which stalls everything: keep it open.
- `p2v bench run <arxiv id> --writers ...` makes the same paper with several writers under the same readers, to try
  another model.

## What's inside

- `SKILL.md` workflow and defaults the agent follows
- `engine/` timeline player, 3D/2D primitives, templates
- `p2v` single command for every step; `scripts/` fetch (with license detection), TTS, claims check, render/mux
- `.claude-plugin/` plugin and marketplace manifests; `install.sh` for the git-clone route
- `references/` verification layers and the second review, error types (how earlier videos went wrong), scene authoring, shorts, thumbnails, licensing
- `local/` optional, git-ignored: put your own extra steps here (e.g. a publishing checklist); the skill runs them after its final report
- `jobs/2610.30340/` worked example (Foundation4D, NVIDIA, CC BY 4.0), `jobs/_smoke/`, `jobs/_smoke_ko/` toolchain tests

License: MIT (see LICENSE). The example job includes text from the Foundation4D paper (arXiv 2610.30340, NVIDIA, CC BY 4.0).

Third-party: three.js (MIT), ffmpeg-static (downloads a GPL-3.0 FFmpeg build at install), kokoro-onnx (MIT) and Kokoro-82M weights (Apache-2.0), supertonic (MIT code, Supertonic 3 weights under OpenRAIL-M), Playwright (Apache-2.0), pypdf (BSD-3-Clause).
Optional and not installed by `p2v setup`: poppler (GPL-2.0-or-later), run as separate programs when present: `pdftotext` for the paper's text and `pdftoppm` for taking a vector figure out of the PDF for a short.
Korean subtitles need a Korean font (built into macOS; on Linux install Noto Sans CJK).

If paper2video helped you, a ⭐ on this repo or subscribing to [@paper2videoai](https://www.youtube.com/@paper2videoai) means a lot.
