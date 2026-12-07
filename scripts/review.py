#!/usr/bin/env python3
"""Verification and second review of a full video, as commands that stop where a reader has to act.

    p2v story <job> [--again]      the story read: a reader who hears the script once judges whether it explains or lists -> STORY.md
    p2v verify <job>               write build/VERIFY_brief.md; exit 0 once VERIFY.md passes for the files as they are
    p2v review <job> [--again]     second review by another model: build the packet, run the reviewer, file REVIEW.md
    p2v models [role=spec ...]     show or set who reads (roles: story, verifier, reviewer, writer)
    p2v status <job>               which step of the pipeline the job is at, and the next command
    (p2v render calls `gate`)      a job on the current schema renders only after both passed for exactly these files

The writer of a video does not grade it. Three readers do, one after the other:
  story     before the narration is recorded: a reader who gets only the subtitles in order (and the abstract), like a
            viewer hearing the video once, says per scene whether it follows from the one before and whether it explains
            or lists (scripts/story.py, references/story.md) -> STORY.md. Jobs whose script.json has a "story" plan.
  verifier  a fresh subagent of the session. It follows build/VERIFY_brief.md (all five layers of
            references/verification.md, every claim next to the sentences that use it, and the rows R-.... of sentences
            it has to rule on) and writes VERIFY.md.
  reviewer  a different model, with a short adversarial brief and a copy of the files (build/review/r<N>/). Either a
            subagent of the session ("agent", "agent:<model>") or another command-line tool that p2v runs itself
            ("claude:<model>", "codex", "gemini", "grok", or "cmd:<command>"). p2v checks the report's format, looks up
            every passage it quotes in paper.txt, and files it in REVIEW.md.

Exit codes: 0 passed · 1 something to fix (the output says what) · 2 usage, or an earlier step is not done ·
3 the reviewer tool produced no usable report · 5 a reader has to act (the output says who and with which brief).
"""
import datetime, hashlib, json, os, re, shlex, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from p2v_paths import JOBS, ROOT, VIDEOS, WORK  # noqa: E402
import check_claims  # noqa: E402
import rules  # noqa: E402
import story  # noqa: E402

MAX_VERIFY_ROUNDS, MAX_REVIEW_ROUNDS = 3, 3   # review: the report, the check of the fixes, and one more when those fixes were themselves incomplete
BAD_VERDICTS = ('missing-qualifier', 'misleading', 'wrong', 'unclear')
FIXED_ROWS = ('flow', 'viewer', 'screen', 'licensing')
P2V = os.path.join(ROOT, 'p2v')


def read(f, default=''):
    try: return open(f, encoding='utf-8').read()
    except OSError: return default

def read_json(f, default=None):
    try: return json.load(open(f, encoding='utf-8'))
    except (OSError, ValueError): return default

def last(pattern, text):
    hits = re.findall(pattern, text, re.I | re.M)
    return hits[-1] if hits else None

def cell(s): return ' '.join(str(s).replace('|', '/').split())

def job_dir(job):
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', job or ''): sys.exit(f'p2v: "{job}" is not a job id (a short has its own verification: p2v short <job> <slug>)')
    J = os.path.join(JOBS, job)
    if not os.path.isdir(J): sys.exit(f'p2v: no job "{job}" in {JOBS}')
    return J


# ---------- the files a reader judged ----------
def source_files(J):
    return [f for f in ['script.json', 'claims.json'] + sorted(f for f in os.listdir(J) if f.endswith('.js')) if os.path.isfile(os.path.join(J, f))]

def digest(J):
    """12 hex characters naming script.json, claims.json and the job's .js files as they are now."""
    h = hashlib.sha256()
    for f in source_files(J):
        h.update((f + '\n').encode()); h.update(open(os.path.join(J, f), 'rb').read())
    return h.hexdigest()[:12]


# ---------- who reads: <work>/p2v.config.json, or P2V_VERIFIER / P2V_REVIEWER / P2V_WRITER ----------
CONFIG = os.path.join(WORK, 'p2v.config.json')
ROLES = {'story': 'agent', 'verifier': 'agent', 'reviewer': 'agent', 'writer': ''}
KICK = ('You are the second reviewer of one explainer video. Follow PROMPT.md in the current folder exactly: read only the '
        'files in this folder, create or edit nothing. Your final answer is the report itself, ending with the review: line.')
# Headless agy refuses any shell command it has no rule for and then returns nothing (a model that starts with `ls` ends there):
# allow the commands that only read.
AGY_READ = json.dumps({'permissions': {'allow': [f'command({c})' for c in 'ls cat head tail grep wc find sort uniq cut tr pwd echo file stat'.split()]}})
# How each tool is run without a terminal, in the packet folder, reading only. {out} is a file the tool writes its last message to.
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')

def claude_model(m):
    """The claude CLI's --model and --effort flags for a model name that may end in an effort, as Antigravity's names do:
    'claude-opus-5-5-high' -> ['--model', 'claude-opus-5-5', '--effort', 'high']; 'sonnet' -> ['--model', 'sonnet']."""
    base, _, effort = (m or '').rpartition('-')
    if base and effort in EFFORTS: return ['--model', base, '--effort', effort]
    return ['--model', m] if m else []

PRESETS = {
    'claude': lambda m, k: ['claude', '-p', k, '--permission-mode', 'dontAsk', '--strict-mcp-config', '--output-format', 'text'] + claude_model(m) + ['--tools', 'Read,Glob,Grep'],
    'codex':  lambda m, k: ['codex', 'exec', '--sandbox', 'read-only', '--skip-git-repo-check', '-C', '{dir}', '-o', '{out}'] + (['-m', m] if m else []) + [k],
    'gemini': lambda m, k: ['gemini', '-p', k, '-o', 'text', '--skip-trust'] + (['-m', m] if m else []),
    'agy':    lambda m, k: ['agy', '--print', k, '--mode', 'plan', '--settings', AGY_READ, '--output-format', 'text'] + (['--model', m] if m else []),
    'grok':   lambda m, k: ['grok', '--prompt-file', '{prompt}', '--cwd', '{dir}', '--permission-mode', 'dontAsk', '--no-subagents', '--disable-web-search', '--output-format', 'plain'] + (['-m', m] if m else []),
}
VERIFY_KICK = ('You are the verifier of one explainer video. You did not write it. Follow build/VERIFY_brief.md in the current folder exactly: read only the '
               'files it lists, create or edit nothing. Your final answer is the report itself in the format the brief gives, in English, ending with the overall: line. '
               'Do not add a verifier: or inputs: line; p2v adds them.')

def parse_spec(s):
    """'agent' | 'agent:<model>' | 'off' | '<tool>' | '<tool>:<model>' | 'cmd:<command line with {dir} {prompt} {out}>'."""
    s = (s or '').strip()
    if s.lower() in ('off', 'none', 'no'): return {'via': 'off', 'spec': 'off'}
    if s.startswith('cmd:'): return {'via': 'cmd', 'cmd': s[4:].strip(), 'spec': s}
    name, _, model = s.partition(':')
    name = name.lower() or 'agent'
    if name == 'agent': return {'via': 'agent', 'model': model.strip(), 'spec': 'agent' + (':' + model.strip() if model.strip() else '')}
    if name in PRESETS: return {'via': 'cli', 'name': name, 'model': model.strip(), 'spec': name + (':' + model.strip() if model.strip() else '')}
    return None

def role_spec(role):
    env = os.environ.get('P2V_' + role.upper())
    raw = env if env is not None else (read_json(CONFIG, {}) or {}).get(role, ROLES[role])
    if role == 'writer': return {'via': 'model', 'model': str(raw or ''), 'spec': str(raw or '')}
    return parse_spec(str(raw)) or sys.exit(f'p2v: {role} "{raw}" is not understood (agent, agent:<model>, off, {", ".join(PRESETS)}, <tool>:<model>, cmd:<command>)')

def cmd_models(args):
    if args:
        doc = read_json(CONFIG, {}) or {}
        for a in args:
            role, eq, val = a.partition('=')
            if not eq or role not in ROLES: sys.exit(f'usage: p2v models [story=<spec>] [verifier=<spec>] [reviewer=<spec>] [writer=<model>]   (got "{a}")')
            if role == 'verifier' and (not parse_spec(val) or parse_spec(val)['via'] == 'off'): sys.exit(f'verifier "{val}" is not understood (agent, agent:<model>, {", ".join(PRESETS)}, <tool>:<model>, cmd:<command>); verification is never off')
            if role == 'verifier' and parse_spec(val)['via'] == 'cli' and not shutil.which(parse_spec(val)['name']): sys.exit(f'"{parse_spec(val)["name"]}" is not on PATH')
            if role in ('reviewer', 'story') and not parse_spec(val): sys.exit(f'{role} "{val}" is not understood (agent, agent:<model>, off, {", ".join(PRESETS)}, <tool>:<model>, cmd:<command>)')
            if role in ('reviewer', 'story') and parse_spec(val)['via'] == 'cli' and not shutil.which(parse_spec(val)['name']): sys.exit(f'"{parse_spec(val)["name"]}" is not on PATH')
            doc[role] = val.strip()
        os.makedirs(WORK, exist_ok=True)
        with open(CONFIG, 'w', encoding='utf-8') as f: json.dump(doc, f, indent=1); f.write('\n')
    v, r, w, sr = role_spec('verifier'), role_spec('reviewer'), role_spec('writer'), role_spec('story')
    print('writer    ' + (w['spec'] + '   (used by `p2v run`)' if w['spec'] else "the session's model   (`p2v run` passes no --model; set writer=<model>, or writer=agy:<model> for a headless Antigravity session)"))
    print(f'story     {sr["spec"]}' + ('' if sr['via'] != 'agent' or sr.get('model') else '   (a subagent; it reads only the subtitles and the abstract, like a viewer)'))
    print(f'verifier  {v["spec"]}' + ('' if v['via'] != 'agent' or v.get('model') else '   (a subagent; pick another model than the writer where the session offers one)'))
    print(f'reviewer  {r["spec"]}' + ('' if r['via'] != 'agent' or r.get('model') else '   (a subagent; pick another model than the writer and the verifier where the session offers one)'))
    found = [n for n in PRESETS if shutil.which(n)]
    print(f'\ntools on this machine that can review: {", ".join(found) or "none"}')
    print(f'set with: p2v models reviewer=<agent[:model] | {"|".join(PRESETS)}[:model] | cmd:<command> | off>   story=<the same>   verifier=<the same, never off>   writer=<[harness:]model>'
          '\n  a claude model may end in an effort (low, medium, high, xhigh, max), e.g. reviewer=claude:claude-opus-5-5-high')
    print(f'file: {CONFIG}' + ('' if os.path.exists(CONFIG) else ' (not written yet: defaults)') + '. P2V_STORY, P2V_REVIEWER, P2V_VERIFIER and P2V_WRITER override it for one run.')
    print('A reviewer earns its cost by being a different model from the writer and the verifier: a second pass by the same model mostly agrees with the first.')
    return 0


# ---------- rows of a report ----------
def table_rows(text):
    """Cells of every table row that is not a header or a separator."""
    out = []
    for line in text.splitlines():
        if not line.lstrip().startswith('|'): continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if all(re.fullmatch(r':?-{2,}:?', c or '--') for c in cells): continue
        out.append(cells)
    return out

def last_round(text):
    marks = [m.start() for m in re.finditer(r'^## Round \d+', text, re.M)]
    return text[marks[-1]:] if marks else text


# ---------- verification ----------
def check_rows(job, J):
    paper = read(os.path.join(J, 'paper', 'paper.txt')); C = read_json(os.path.join(J, 'claims.json')); script = read_json(os.path.join(J, 'script.json'))
    if not paper or C is None or script is None:
        for f in ('claims.json', 'script.json'):   # a file that is there but does not parse: say where, so it is fixed, not rewritten
            p = os.path.join(J, f)
            if os.path.exists(p):
                try: json.load(open(p, encoding='utf-8'))
                except ValueError as e: sys.exit(f'p2v: {job}/{f} is not valid JSON: {e}. Fix that spot (often a trailing comma or a missing quote) and run the command again')
        sys.exit(f'p2v: {job} needs paper/paper.txt, claims.json and script.json first')
    rows = check_claims.check(J, paper, C, script) + rules.warn_rows(J, C, script)
    return rows, C, script, paper

def required_rows(C, script, rule_rows):
    said = rules.number_sentences(C, script)
    ids = [c['id'] for c in C.get('claims', []) if c.get('id') and (c['id'] in said or c.get('kind') in ('derived', 'opinion'))]
    return ids + [r['id'] for r in rule_rows] + list(FIXED_ROWS)

def brief_ids(J, d):
    """{'all': ids the brief for inputs `d` asked a row for, 'round': those it asked for in that round}, or {} when not on record."""
    doc = read_json(os.path.join(J, 'build', 'VERIFY_ids.json'), {})
    v = doc.get(d or '') if isinstance(doc, dict) else None
    return v if isinstance(v, dict) else {}

def verify_state(job, J, C=None, script=None):
    """{'status': none | legacy | pass | stale | fix | blocked | incomplete | inconsistent, 'why': ..., 'digest', 'rounds'}"""
    C = C if C is not None else (read_json(os.path.join(J, 'claims.json'), {}) or {}); script = script if script is not None else (read_json(os.path.join(J, 'script.json'), {}) or {})
    d = digest(J); text = read(os.path.join(J, 'VERIFY.md'))
    st = {'digest': d, 'rounds': (1 + len(re.findall(r'^## Round \d+', text, re.M))) if re.search(r'^\s*overall:', text, re.M | re.I) else 0}
    verdicts = [v.upper() for v in re.findall(r'^\s*overall:\s*([A-Za-z-]+)', text, re.I | re.M)]
    st['open'] = next((i for i, v in enumerate(reversed(verdicts)) if v == 'PASS'), len(verdicts))   # rounds since the last PASS: a change after a PASS starts a new count
    verdict = (last(r'^\s*overall:\s*([A-Za-z-]+)', text) or '').upper(); seen = last(r'^\s*inputs:\s*([0-9a-f]{12})\b', text)
    if not text or not verdict: return {**st, 'status': 'none', 'why': 'there is no VERIFY.md with an overall: line yet'}
    if not seen:
        if rules.schema_of(C) < rules.SCHEMA and verdict == 'PASS': return {**st, 'status': 'legacy', 'why': 'VERIFY.md says overall: PASS (verified before reports named their inputs)'}
        if verdict != 'PASS': return {**st, 'status': 'blocked' if verdict == 'BLOCKED' else 'fix', 'why': f'VERIFY.md says overall: {verdict}'}
        return {**st, 'status': 'stale', 'why': 'VERIFY.md has no `inputs:` line, so it does not say which files were judged'}
    if seen != d: return {**st, 'status': 'stale', 'why': f'VERIFY.md covers inputs {seen}, the files are now {d} (something changed after verification)'}
    if verdict != 'PASS': return {**st, 'status': 'blocked' if verdict == 'BLOCKED' else 'fix', 'why': f'VERIFY.md says overall: {verdict}'}
    # the ids the verifier was asked for, as the brief for these files listed them (a later render draws more strings,
    # which would number the R rows differently: the report is held to the list it was given)
    need = brief_ids(J, d)
    ids_of = lambda t: {x for c in table_rows(t) for x in re.split(r'[\s,;()]+', c[0]) if x}
    have, have_last = ids_of(text), ids_of(last_round(text))
    # every id has a row somewhere in the file, and what changed since the round before has one in the last round
    missing = [i for i in need.get('all', []) if i not in have] + [i for i in need.get('round', []) if i in have and i not in have_last]
    if missing: return {**st, 'status': 'incomplete', 'why': f'VERIFY.md says PASS but has no row for: {", ".join(missing[:25])}' + (' …' if len(missing) > 25 else '')}
    bad = [c[0] for c in table_rows(last_round(text)) if len(c) > 2 and any(v in c[2].lower() for v in BAD_VERDICTS)]
    if bad: return {**st, 'status': 'inconsistent', 'why': f'VERIFY.md says PASS but its last round still has a failing verdict for: {", ".join(bad[:10])}'}
    return {**st, 'status': 'pass', 'why': f'VERIFY.md: overall PASS for inputs {d}'}

def verify_brief(job, J, C, script, rule_rows, d, st, layer1, tool=False):
    """tool: the verifier is a command-line tool that p2v runs: it reads only, and its answer is the report."""
    R = os.path.join(J, 'build', 'refs'); os.makedirs(R, exist_ok=True)     # the references, where a reader confined to the job folder can open them
    for f in ('verification.md', 'error-types.md', 'mechanism-scenes.md'): shutil.copy(os.path.join(ROOT, 'references', f), R)
    said = rules.number_sentences(C, script)
    by_key = {k: sub for k, _, sub, _ in rules.sentences(script)}
    need = required_rows(C, script, rule_rows)
    first = st['rounds'] == 0
    seen = last(r'^\s*inputs:\s*([0-9a-f]{12})\b', read(os.path.join(J, 'VERIFY.md')))
    this_round = list(need) if first else round_ids(J, C, script, need, seen)
    out = [f'# Verification brief: {job}', '',
           'You are the independent verifier of an explainer video. You did not write it, and its writer does not grade it.',
           f'Follow {R}/verification.md (layers 1 to 5) and use {R}/error-types.md as the list of what goes wrong.',
           'Read only these files:', f'- {J}/paper/paper.txt and {J}/paper/meta.json', f'- {J}/script.json, {J}/claims.json and the scene files ({", ".join(f for f in source_files(J) if f.endswith(".js")) or "none yet"})',
           f'- {J}/BRIEF.md (section 0, the license block, only)', f'- {J}/build/VERIFY_auto.md, {J}/build/onscreen.json, {J}/build/timing.json', f'- every {J}/build/preview_*.jpg (open each sheet)',
           f'- {R}/verification.md, {R}/error-types.md and {R}/mechanism-scenes.md (read them before you start)', '',
           f'Layer 1 (`p2v check {job}`) was run when this brief was written: {layer1}. Its rows are in build/VERIFY_auto.md.',
           'Read and search these files with any tool; run nothing that changes a file' + ('. Create or edit no file: your final answer is the report.' if tool else f', and edit no file but {J}/VERIFY.md.'), '']
    if first: out += ['Your final answer is the report, in the format at the end of this brief.' if tool else f'Write {J}/VERIFY.md in the format at the end of this brief.']
    else:
        out += [f'This is round {st["rounds"] + 1}. {J}/VERIFY.md holds the earlier round(s): read them. ' + (f'Your final answer is the `## Round {st["rounds"] + 1}` section only.' if tool else f'Keep them and append a `## Round {st["rounds"] + 1}` section.'),
                'Confirm every fix the last round required, and rule again on every claim, sentence and scene that changed since then.',
                'Rows of an earlier round stand for what did not change: this round needs a row only for what changed and for every fix it confirms.']
        ch = changed_since(J, C, script, seen)
        if ch: out += ['Changed since the files the last round judged (compared mechanically):'] + ch
        out += [f'This round needs a row for each of these ids, on top of a row for every fix you confirm: {", ".join(this_round) or "none"}']
    out += ['Your section must contain this line exactly, so the build knows which files you judged:', '', f'    inputs: {d}', '',
            '## How to judge', '',
            '- A verdict rests on the paper, not on claims.json: for every row, find the passage in paper.txt and read the sentences around it.',
            '- For every claim that backs a number (table below): write down the conditions the paper attaches to that number (what exactly was',
            '  measured, benchmark and split, model and size, setting, comparison set, tuning, seeds, hardware), then check that the sentence which',
            '  says the number, or a label on screen in the same scene, keeps each one that changes how the number reads.',
            '- claims.json "settings" lists what the paper fixes per benchmark (model size, environment variant, difficulty, step budget), and',
            '  `p2v check` makes every result on that benchmark carry it. Read the paper\'s setup section and appendix: a setting that changes',
            '  how a result reads and is missing from "settings" (or wrong there) is a NO on the claims that report that benchmark.',
            '- A result without a number has conditions too (column "other sentences"): "every technique helps" may hold "on 14 tasks", "larger',
            '  models score higher" "on two tasks". Check those sentences the same way.',
            '- A number can be exact and still be about the wrong thing (another row, another model size, a subset stated as the whole). Check which.',
            '- The row `screen` also covers the title card: next to the title, one drawn picture of the paper\'s core idea, true to the paper',
            '  (what the method does, not a generic picture), with no explanation yet (no chart, numbers or list).',
            '- The row `screen` covers names as well as layout: the title card and every label call the method, its parts and the baselines what',
            '  the paper calls them (the name the abstract introduces, not its family or an older version: "DreamerV3", not "Dreamer").',
            '- The row `screen` also covers marks: every arrow, slash, break in a bar, tick or icon on the sheets is explained by a label or the',
            '  sentence. A mark a first-time viewer cannot read (two diagonal strokes across a bar, an unlabelled arrow) is a NO.',
            '- Recompute every `derived` claim. Check that every `opinion` is marked as the video\'s view on screen.',
            '- The row `viewer`: go through the script as someone who knows basic ML but not this subfield, and who hears every sentence once',
            '  without pausing. Note (a) every term used before anyone says what it is, (b) every sentence that carries more than a listener can',
            '  hold, (c) every result that does not say what is compared with what, or which way is better. The verdict is `unclear` when one of',
            '  these stands between that viewer and the paper\'s main claim or its headline result; otherwise `ok`, with the rest as a note.',
            f'  For each scene that shows how something works ({R}/mechanism-scenes.md): one idea, a concrete case, and a change',
            '  one can see on the preview sheets? Name the scenes where the idea is a list of terms or of numbers.',
            '- PASS only when layer 1 is FAIL 0 WARN 0 and no row is `missing-qualifier`, `misleading`, `wrong` or `unclear`. When unsure, it is not `ok`.', '',
            '## Claims and the sentences that use them', '',
            '| claim | kind | the paper (quote, or table row and values) | conditions the writer recorded | says a number in | other sentences |', '|---|---|---|---|---|---|']
    for c in C.get('claims', []):
        cid = c.get('id'); src = c.get('quote') or (f'{c.get("table", "")} · {c.get("row", "")} · {", ".join(map(str, c.get("values", [])))}' if c.get('kind') == 'table' else c.get('derivation') or c.get('text', ''))
        conds = rules.conditions_of(c)
        num = '; '.join(f'{u}: "{by_key.get(u, "?")}"' for u in said.get(cid, []))
        rest = ', '.join(u for u in c.get('used_in', []) if u not in said.get(cid, []))
        out.append(f'| {cid} | {c.get("kind")} | {cell(src)[:260]} | {cell("; ".join(conds)) if conds else ("none recorded" if conds is None else "none (the writer says the paper attaches none)")} | {cell(num) or "-"} | {rest or "-"} |')
    out += ['', '## Sentences to rule on', '',
            'Found mechanically: each is a place where these videos have gone wrong before. Most are fine; say which are not. One row of VERIFY.md per id.', '',
            '| id | type | where | text | the question |', '|---|---|---|---|---|']
    out += [f'| {r["id"]} | {r["rule"]} | {r["where"]} | {cell(r["text"])[:220]} | {cell(r["ask"])} |' for r in rule_rows] or ['| - | - | - | none found | - |']
    out += ['', '## Format of VERIFY.md', '', '```', f'# Verification: {job}', 'verifier: <model>, <date>', f'inputs: {d}', f'layer1: {layer1}', '',
            '| item | layer | verdict | note (the paper passage you checked it against) | fix |', '|---|---|---|---|---|',
            '| c12 | 2 | ok / missing-qualifier / misleading / wrong | conditions the paper attaches, and where the video keeps them | none, or what to change |',
            '| R-3fa9 | 2 | ok / ... | ... | ... |', '| flow | 3 | ... |', '| viewer | 3 | ok / unclear | undefined terms, overloaded sentences, results without a comparison or a direction | ... |', '| screen | 4 | ... |', '| licensing | 5 | ... |', '',
            'Required fixes: numbered list (file, sentence or scene, what to change), or "none".', '', 'overall: PASS | FIX-AND-RERUN | BLOCKED (needs user)', '```', '',
            f'The first cell of a row is one id, or several separated by commas (no ranges). These {len(need)} ids each need a row, or the report is not accepted:', '',
            ', '.join(need), '',
            'Reply with the overall line and, for anything that is not ok, the fix you require.']
    os.makedirs(os.path.join(J, 'build'), exist_ok=True)
    f = os.path.join(J, 'build', 'VERIFY_brief.md')
    with open(f, 'w', encoding='utf-8') as fh: fh.write('\n'.join(out) + '\n')
    ids = read_json(os.path.join(J, 'build', 'VERIFY_ids.json'), {})
    ids = ids if isinstance(ids, dict) else {}
    ids[d] = {'all': need, 'round': this_round}
    with open(os.path.join(J, 'build', 'VERIFY_ids.json'), 'w', encoding='utf-8') as fh: json.dump(ids, fh)
    snaps = read_json(os.path.join(J, 'build', 'VERIFY_snap.json'), {}) or {}
    snaps[d] = snapshot(J, C, script)
    with open(os.path.join(J, 'build', 'VERIFY_snap.json'), 'w', encoding='utf-8') as fh: json.dump(snaps, fh)
    return f

def round_ids(J, C, script, need, seen):
    """The ids a later round has to rule on again: claims that changed or whose number sentences changed, and rows to
    rule on that the round before did not have (their ids name the text). Everything, when the earlier round is not on record."""
    old = (read_json(os.path.join(J, 'build', 'VERIFY_snap.json'), {}) or {}).get(seen or '')
    before = brief_ids(J, seen).get('all')
    if not old or before is None: return list(need)
    new = snapshot(J, C, script); said = rules.number_sentences(C, script)
    moved = {k for k in set(old['sentences']) | set(new['sentences']) if old['sentences'].get(k) != new['sentences'].get(k)}
    out = []
    for i in need:
        if i in FIXED_ROWS: continue
        if i.startswith('R-'): changed = i not in before
        else: changed = old['claims'].get(i) != new['claims'].get(i) or bool(moved & set(said.get(i, [])))
        if changed: out.append(i)
    if old['files'] != new['files']: out.append('screen')
    return out

def snapshot(J, C, script):
    """What a round judged, small enough to keep: every subtitle, every claim, and a hash of each scene file."""
    return {'sentences': {k: sub for k, _, sub, _ in rules.sentences(script)},
            'claims': {c['id']: hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()[:8] for c in C.get('claims', []) if c.get('id')},
            'files': {f: hashlib.sha256(open(os.path.join(J, f), 'rb').read()).hexdigest()[:8] for f in source_files(J) if f.endswith('.js')}}

def changed_since(J, C, script, seen):
    """Lines for the brief of a later round: what differs from the files the last round judged (None when that is not on record)."""
    old = (read_json(os.path.join(J, 'build', 'VERIFY_snap.json'), {}) or {}).get(seen or '')
    if not old: return None
    new = snapshot(J, C, script)
    diff = lambda a, b: sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    sent, claims, files = diff(old['sentences'], new['sentences']), diff(old['claims'], new['claims']), diff(old['files'], new['files'])
    return [f'- sentences: {", ".join(sent) or "none"}', f'- claims: {", ".join(claims) or "none"}',
            f'- scene files: {", ".join(files) or "none"}' + (' (compare the preview sheets of the scenes the fixes touched)' if files else '')]

def ready_for_readers(job, J):
    """Rows, claims, script and paper when the job is ready to be read: check clean and a current preview. Exits otherwise."""
    rows, C, script, paper = check_rows(job, J)
    nf = sum(r[0] == 'FAIL' for r in rows); nw = sum(r[0] == 'WARN' for r in rows)
    if nf or nw:
        for r in rows:
            if r[0] in ('FAIL', 'WARN'): print(f'{r[0]:6} {r[1]:10} {r[2]}')
        print(f'\nnot ready: `p2v check {job}` is FAIL {nf} WARN {nw}. A reader starts from FAIL 0 WARN 0.'); sys.exit(1)
    B = os.path.join(J, 'build')
    if not os.path.exists(os.path.join(B, 'onscreen.json')) or not any(re.fullmatch(r'preview_\d+\.jpg', f) for f in (os.listdir(B) if os.path.isdir(B) else [])):
        print(f'not ready: no preview yet. Run: p2v tts {job} && p2v preview {job}'); sys.exit(1)
    return rows, C, script, paper

def fix_note(J, used):
    """What the writer does after FIX-AND-RERUN. In the bench, the last round's new findings were mostly made by the
    fixes: a part deleted to clear a finding, a new footnote that was wrong, a card squeezed to fit added words."""
    left = MAX_VERIFY_ROUNDS - used
    return (f'Apply the required fixes of {J}/VERIFY.md ({used} of {MAX_VERIFY_ROUNDS} rounds used, {left} left' + ('; the next one is the last' if left == 1 else '') + ').\n'
            '- Fix each one where it is: change the sentence, number, label or drawing it names. Taking out the part a fix is about is not\n'
            '  a fix unless the fix says so: the verifier checks that the story still holds.\n'
            '- Every new word is a new claim: a sentence, footnote or label you add is checked against the paper like the rest. Prefer\n'
            '  correcting what is there to adding.\n'
            '- Words added are paid for in the same scene: keep the video inside its length and the text on screen at its size.\n'
            '- Then re-run the steps they touch (check, tts, preview), open the preview sheets of the scenes you changed, and run this again.')

def cmd_verify(args):
    job = args[0] if args else sys.exit('usage: p2v verify <job>')
    J = job_dir(job)
    why = story_block(job, J, read_json(os.path.join(J, 'script.json'), {}) or {})   # first: the story is read before narration and preview
    if why: print(f'not verified: the story read comes first ({why}). Run: p2v story {job}'); return 2
    rows, C, script, _ = ready_for_readers(job, J)
    st = verify_state(job, J, C, script)
    if st['status'] in ('pass', 'legacy') and '--again' not in args:
        print(st['why'] + '.' + (f' Next: p2v review {job}' if role_spec('reviewer')['via'] != 'off' else f' Next: p2v render {job}')); return 0
    rr = rules.rule_rows(J, C, script); v = role_spec('verifier')
    layer1 = f'FAIL 0 WARN 0, PASS {sum(r[0] == "PASS" for r in rows)}, REVIEW {sum(r[0] == "REVIEW" for r in rows)}'
    check_claims.report(job, J, rows, len(C.get('claims', [])), to_rule=rr, quiet=True)   # the VERIFY_auto.md the brief points to is this run's
    tool = v['via'] in ('cli', 'cmd')
    brief = verify_brief(job, J, C, script, rr, st['digest'], st, layer1, tool=tool)
    print(f'not verified: {st["why"]}.')
    if st['status'] in ('fix', 'blocked', 'stale') and st['open'] >= MAX_VERIFY_ROUNDS:
        print(f'{st["open"]} rounds without a PASS are used up: stop and report BLOCKED with the open items of VERIFY.md.'); return 1
    if st['status'] == 'blocked': print('The verifier needs the user: stop and report the open items of VERIFY.md.'); return 1
    if st['status'] == 'fix': print(fix_note(J, st['open'])); return 1
    if tool:   # a command-line verifier: run it now, file its report, and say where the job stands
        n = st['rounds'] + 1
        report = run_tool(v, J, kick=VERIFY_KICK, prompt=os.path.join('build', 'VERIFY_brief.md'), who='verifier', extract=extract_verdict, log=os.path.join(J, 'build'))
        if not report: print(f'Run `p2v verify {job}` once more. If it fails again, use a subagent for this job: P2V_VERIFIER=agent p2v verify {job}'); return 3
        if n > 1 and st['status'] in ('incomplete', 'inconsistent'):   # the round that was not accepted is replaced, not counted twice
            old = read(os.path.join(J, 'VERIFY.md')); marks = [m.start() for m in re.finditer(r'^## Round \d+', old, re.M)]
            open(os.path.join(J, 'VERIFY.md'), 'w', encoding='utf-8').write(old[:marks[-1]].rstrip() + '\n' if marks else ''); n = (len(marks) or 1)
        file_verify_round(job, J, report, st['digest'], n, v['spec'])
        st2 = verify_state(job, J, C, script)
        print(f'verification round {n} by {v["spec"]}: {st2["why"]}')
        if st2['status'] == 'pass': print(f'Next: p2v review {job}' if role_spec('reviewer')['via'] != 'off' else f'Next: p2v render {job}'); return 0
        if st2['status'] in ('incomplete', 'inconsistent'): print(f'The report is not accepted. Run `p2v verify {job}` again for a new one.'); return 3
        if st2['status'] == 'blocked': print('The verifier needs the user: stop and report the open items of VERIFY.md.'); return 1
        print(fix_note(J, st2['open'])); return 1
    again = bool(st['rounds']) and st['status'] in ('stale', 'incomplete', 'inconsistent')
    if again: print('Send this to the same verifier as before, which knows what it asked for (if it is gone, a fresh subagent: the earlier rounds are in VERIFY.md):\n')
    else: print('Hand it to a fresh subagent that did not write this job' + (f', model "{v["model"]}"' if v.get('model') else ', on another model than the writer if the session offers one') + ', with this and nothing more:\n')
    if again:
        n = st['rounds'] + (0 if st['status'] in ('incomplete', 'inconsistent') else 1)
        what = (f'Your report is not accepted yet: {st["why"]}. Correct {J}/VERIFY.md (the brief lists every id that needs a row).' if st['status'] in ('incomplete', 'inconsistent')
                else f'Round {n} of your verification. The writer changed the job after your last round, and the brief was rewritten for the files as\n  they are now: read {brief} again from the top, read the changed files again, and append a `## Round {n}` section to\n  {J}/VERIFY.md with the new `inputs:` line.')
        print(f'  {what}\n  Reply with the overall line and, for anything that is not ok, the fix you require.\n')
    else:
        print(f'  You are the verifier of an explainer video. You did not write it. Follow {brief} exactly: read only the files it\n'
              f'  lists, and write only {J}/VERIFY.md in the format it gives. Reply with the overall line and, for anything that is not ok,\n  the fix you require.\n')
    print(f'Then run: p2v verify {job}')
    return 5


# ---------- second review ----------
REVIEW_PROMPT = '''You are a second, independent reviewer of ONE explainer video about an arXiv paper ({job}), before it is rendered.
A first verifier already passed it. Do not assume it was right: read the paper and check the work yourself.
Everything you need is in this folder (a copy; the job itself is elsewhere):
- paper.txt (the paper, the only source of truth) and meta.json (title, authors, license)
- script.json (scenes -> sentences: [subtitle, narration text]) and claims.json (every claim with its paper quote or table row)
- onscreen.json (every string the video draws, with its scene id)
- preview_*.jpg (sheets of frames; look at them if you can view images){extra}

Check, in this order:
1. Numbers: every number in narration, subtitles and on-screen strings{public} matches the paper, WITH its conditions
   (dataset or benchmark and split, model and size, setting, baseline, units, the rounding stated in claims.json).
   Open the paper at each number: is it the row, the model and the setting the sentence says it is?
   A condition is kept when it is said in the sentence OR drawn on screen in the same scene (onscreen.json lists what
   each scene draws: a chart heading, a footnote, a label). The video is watched, not only heard, so do not ask for a
   condition to be repeated in the narration when the scene shows it. It is missing when it is in neither.
2. Claims: no overclaim. "best", "first", "only", "beats", "state of the art" need the paper's qualifiers (among which
   methods, on which benchmark, under which setting). Mechanism explanations must match the paper.
3. Opinions ("our take", practitioner angle) are labelled as the video's view on screen.
4. Licensing: paper figures only if meta.json allows reuse; the end card shows the license, "not affiliated with the
   authors" and the narration voice credit.
5. On-screen text: typos, cut-off strings, wrong terms, and names: the title card and every label call the method, its
   parts and the baselines what the paper calls them (the abstract's name for the method, not its family or an older version);
   and marks: an arrow, slash, break in a bar or icon that no label or sentence explains reads as a stray line.{public_item}
Do not report style preferences. Do not rewrite the script.

{types}

Do not run shell commands and do not search the web. Create or edit no file{report_file}.
Write the report in English, whatever language you usually answer in; quote the paper and the video as they are written.
{round_note}
The report, in exactly this format:

# Review {job}
| # | severity | where (file + scene id.sentence index) | problem | paper evidence (verbatim quote in "double quotes" + section or table) | suggested fix |
|---|---|---|---|---|---|
| 1 | BLOCKER | ... | ... | "..." (Sec. 4.2) | ... |
review: BLOCKER

severity: BLOCKER = factually wrong, misleading, a missing qualifier that changes the meaning, or a license problem.
MINOR = wording, a typo, a small clarity issue. Every row quotes the paper passage it rests on, copied character for
character (the quotes are looked up in paper.txt; a finding whose quote is not there counts for less).
If there are no issues write "No issues found." instead of the table.
The LAST line is exactly one of: `review: OK`, `review: MINOR`, `review: BLOCKER`.
'''

def error_types():
    t = read(os.path.join(ROOT, 'references', 'error-types.md'))
    return ('For orientation, the ways earlier videos of this kind went wrong:\n\n' + t.split('\n', 1)[1].strip()) if t else ''

def review_text(J):
    return read(os.path.join(J, 'REVIEW.md'))

def review_state(job, J, d):
    text = review_text(J)
    rounds = len(re.findall(r'^## Round \d+', text, re.M))
    verdict = (last(r'^review:\s*(OK|MINOR|BLOCKER)\b', text) or '').upper(); seen = last(r'^inputs:\s*([0-9a-f]{12})\b', text)
    st = {'rounds': rounds, 'verdict': verdict, 'seen': seen}
    if not rounds or not verdict: return {**st, 'status': 'none', 'why': 'there is no REVIEW.md yet'}
    reply = os.path.join(J, 'REVIEW_reply.md')
    answered = os.path.exists(reply) and os.path.getmtime(reply) > os.path.getmtime(os.path.join(J, 'REVIEW.md'))
    if seen != d: return {**st, 'status': 'stale', 'why': f'REVIEW.md covers inputs {seen}, the files are now {d}'}
    if verdict == 'BLOCKER': return {**st, 'status': 'answered' if answered else 'blocker', 'why': 'REVIEW.md ends in review: BLOCKER' + (' and REVIEW_reply.md answers it' if answered else '')}
    return {**st, 'status': 'pass', 'why': f'REVIEW.md: review {verdict} for inputs {d}'}

def changed_sentences(prev_script, script):
    a = {k: sub for k, _, sub, _ in rules.sentences(prev_script or {})}; b = {k: sub for k, _, sub, _ in rules.sentences(script)}
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))

def build_packet(job, J, script, d, n, agent):
    P = os.path.join(J, 'build', 'review', f'r{n}')
    shutil.rmtree(P, ignore_errors=True); os.makedirs(P)
    B = os.path.join(J, 'build')
    for src in [os.path.join(J, 'paper', 'paper.txt'), os.path.join(J, 'paper', 'meta.json'), os.path.join(J, 'script.json'), os.path.join(J, 'claims.json'), os.path.join(B, 'onscreen.json')]:
        shutil.copy(src, P)
    for f in sorted(os.listdir(B)):
        if re.fullmatch(r'preview_\d+\.jpg', f): shutil.copy(os.path.join(B, f), P)
    public = [f for f in ('UPLOAD.md', 'upload.json') if os.path.isfile(os.path.join(J, f))]   # a publishing add-on's title and description
    for f in public: shutil.copy(os.path.join(J, f), P)
    note = ''
    if n > 1:
        prev = last_round(review_text(J))
        changed = changed_sentences(read_json(os.path.join(J, 'build', 'review', f'r{n - 1}', 'script.json')), script)
        reply = read(os.path.join(J, 'REVIEW_reply.md')).strip()
        note = (f'\nThis is round {n}. Your earlier report is below. For each BLOCKER say whether the files now fix it; withdraw one only if the\n'
                'paper shows it was a false alarm' + (' (the writer\'s reply is below: judge it against the paper, not on its word)' if reply else '') + '.\n'
                f'Then check the sentences that changed since then ({", ".join(changed) or "none"}) the same way as before. Do not repeat or add\n'
                'MINOR items: in this round, report a new item only if it is a BLOCKER.\n\n--- earlier report ---\n' + prev.strip() + '\n--- end ---\n'
                + (f'\n--- the writer\'s reply ---\n{reply}\n--- end ---\n' if reply else ''))
    prompt = REVIEW_PROMPT.format(job=job, types=error_types(), round_note=note,
                                  extra=''.join(f'\n- {f} (public text: title, description, chapters)' for f in public),
                                  public=', title and description' if public else '',
                                  public_item='\n6. Public text (title, description): not misleading, numbers and conditions the same as in the video.' if public else '',
                                  report_file=' except REPORT.md, which holds your report and nothing else' if agent else '')
    with open(os.path.join(P, 'PROMPT.md'), 'w', encoding='utf-8') as f: f.write(prompt)
    with open(os.path.join(P, 'inputs'), 'w') as f: f.write(d + '\n')
    return P

def extract_report(text):
    """The report inside a tool's output: from the last '# Review' heading to the last `review:` line."""
    i = text.rfind('# Review ')
    body = text[i:] if i >= 0 else text
    m = list(re.finditer(r'^review:\s*(OK|MINOR|BLOCKER)\b.*$', body, re.M | re.I))
    if i < 0 or not m: return None
    return body[:m[-1].end()].strip()

def evidence(report, paper):
    """Per finding row: (number, severity, 'found' | 'not found' | 'no quote'). A quote counts when every part of it
    (parts are separated by an ellipsis) is in paper.txt, compared the way claims are."""
    P = check_claims.norm(paper); out = []
    for c in table_rows(report):
        if len(c) < 5 or not re.fullmatch(r'\d+', c[0]): continue
        sev = 'BLOCKER' if 'BLOCKER' in c[1].upper() else 'MINOR'
        quotes = [a or b for a, b in re.findall(r'"([^"]{15,})"|“([^”]{15,})”', c[4])]
        ok = False
        for q in quotes:
            parts = [check_claims.norm(p).strip(' .,;:') for p in re.split(r'\s*(?:…|\.\.\.|\[\.\.\.\])\s*', q)]
            parts = [p for p in parts if len(p) >= 12]
            if parts and all(p in P for p in parts): ok = True
        out.append((c[0], sev, 'found' if ok else ('not found' if quotes else 'no quote')))
    return out

def file_round(job, J, report, d, n, spec, paper):
    ev = evidence(report, paper)
    nb = sum(e[1] == 'BLOCKER' for e in ev); nm = sum(e[1] == 'MINOR' for e in ev)
    said = (last(r'^review:\s*(OK|MINOR|BLOCKER)\b', report) or '').upper()
    verdict = 'BLOCKER' if nb else ('MINOR' if nm else (said if said in ('OK', 'MINOR') else 'OK'))
    weak = [f'#{e[0]} ({e[1]}, {e[2]})' for e in ev if e[2] != 'found']
    body = re.sub(r'^review:\s*(OK|MINOR|BLOCKER)\b.*$', '', report, flags=re.M | re.I).strip()
    sec = [f'## Round {n}', f'reviewer: {spec}, {datetime.date.today().isoformat()}', f'inputs: {d}',
           f'findings: {nb} BLOCKER, {nm} MINOR' + (f' · paper evidence found for {len(ev) - len(weak)} of {len(ev)}' if ev else ''),
           *([f'quote not found in paper.txt (check these against the paper before acting): {", ".join(weak)}'] if weak else []),
           *([f'(the reviewer\'s own last line said {said}; the rows decide)'] if said and said != verdict else []), '', body, '', f'review: {verdict}', '']
    f = os.path.join(J, 'REVIEW.md'); old = read(f)
    with open(f, 'w', encoding='utf-8') as fh: fh.write((old.rstrip() + '\n\n' if old.strip() else f'# Review: {job}\n\n') + '\n'.join(sec))
    return verdict, nb, nm, weak

def run_tool(spec, P, kick=KICK, prompt='PROMPT.md', who='reviewer', extract=None, log=None):
    """Run a reader that is another command-line tool, in folder P, reading only; returns its report or None."""
    extract = extract or extract_report; log = log or P
    out = os.path.join(log, f'{who}_last_message.txt')
    if os.path.exists(out): os.remove(out)
    argv = PRESETS[spec['name']](spec.get('model'), kick) if spec['via'] == 'cli' else shlex.split(spec['cmd'])
    argv = [a.replace('{dir}', P).replace('{out}', out).replace('{prompt}', os.path.join(P, prompt)).replace('{kick}', kick) for a in argv]
    if not shutil.which(argv[0]): print(f'the {who} tool "{argv[0]}" is not on PATH'); return None
    timeout = int(os.environ.get('P2V_REVIEW_TIMEOUT', '1500'))
    print(f'running the {who} ({spec["spec"]}); this takes a few minutes ...', flush=True)
    try: r = subprocess.run(argv, cwd=P, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired: print(f'the {who} did not finish in {timeout} s (P2V_REVIEW_TIMEOUT)'); return None
    with open(os.path.join(log, f'{who}_session.txt'), 'w', encoding='utf-8') as f: f.write((r.stdout or '') + ('\n--- stderr ---\n' + r.stderr if r.stderr else ''))
    text = read(out) or r.stdout or ''
    rep = extract(text) or extract(r.stdout or '')
    if not rep:
        err = [l.strip() for l in (r.stderr or '').splitlines() if l.strip()]
        print(f'the {who} returned no report in the required format (exit {r.returncode}; its output: {os.path.join(log, who + "_session.txt")})'
              + (f'\n  it said: {err[0][:300]}' if err else ''))
    return rep

def extract_verdict(text):
    """A verifier's report inside a tool's output: from its last heading ("# Verification", "## Round") to the last overall: line."""
    i = max(text.rfind('# Verification'), text.rfind('## Round '))
    body = text[i:] if i >= 0 else text
    m = list(re.finditer(r'^\s*overall:\s*(PASS|FIX-AND-RERUN|BLOCKED)\b.*$', body, re.M | re.I))
    if not m or not table_rows(body): return None
    return body[:m[-1].end()].strip()

def file_verify_round(job, J, report, d, n, spec):
    """Append a round a command-line verifier reported to VERIFY.md, stamped with the files it was given."""
    body = re.sub(r'^\s*inputs:.*$\n?', '', report, flags=re.M | re.I)
    body = re.sub(r'^(# Verification[^\n]*|## Round[^\n]*)\n', '', body, count=1).strip()
    head = f'# Verification: {job}' if n == 1 else f'## Round {n}'
    f = os.path.join(J, 'VERIFY.md'); old = read(f) if n > 1 else ''
    with open(f, 'w', encoding='utf-8') as fh: fh.write((old.rstrip() + '\n\n' if old.strip() else '') + f'{head}\nverifier: {spec}, {datetime.date.today().isoformat()}\ninputs: {d}\n{body}\n')

def cmd_review(args):
    flags = [a for a in args if a.startswith('--')]; pos = [a for a in args if not a.startswith('--')]
    job = pos[0] if pos else sys.exit('usage: p2v review <job> [--again]')
    J = job_dir(job)
    spec = role_spec('reviewer')
    if spec['via'] == 'off': print(f'the second review is off (p2v models reviewer=...). Next: p2v render {job}'); return 0
    rows, C, script, paper = ready_for_readers(job, J)
    v = verify_state(job, J, C, script)
    if v['status'] not in ('pass', 'legacy'): print(f'not reviewed: verification comes first ({v["why"]}). Run: p2v verify {job}'); return 2
    d = v['digest']; st = review_state(job, J, d)
    if st['status'] == 'pass' and '--again' not in flags:
        print(st['why'] + f'. MINOR items are listed in {J}/REVIEW.md for the final report. Next: p2v render {job}'); return 0
    if st['status'] == 'blocker':
        print(f'{st["why"]}. For each BLOCKER of the last round in {J}/REVIEW.md: open paper.txt at the quoted passage and check the finding.\n'
              f'- it is right: fix the job files, re-run check / tts / preview for what changed, then `p2v verify {job}` and `p2v review {job}` again;\n'
              f'- it is a false alarm (the files already match the paper): say why, with the paper passage, in {J}/REVIEW_reply.md, then run this again.'); return 1
    n = st['rounds'] + 1
    if st['rounds'] >= MAX_REVIEW_ROUNDS and st['verdict'] == 'BLOCKER' and '--again' not in flags:
        print(f'{st["rounds"]} review rounds are used up and the last one still ends in BLOCKER: stop and report BLOCKED (needs user) with the open items of {J}/REVIEW.md.\n'
              f'(After the user decided: p2v review {job} --again)'); return 1
    P = os.path.join(J, 'build', 'review', f'r{n}'); agent = spec['via'] == 'agent'
    report = None
    if agent and os.path.isfile(os.path.join(P, 'REPORT.md')) and read(os.path.join(P, 'inputs')).strip() == d:
        report = extract_report(read(os.path.join(P, 'REPORT.md')))
        if not report:
            print(f'{P}/REPORT.md is not in the required format (a "# Review {job}" heading, the table or "No issues found.", and a last line `review: OK|MINOR|BLOCKER`).\n'
                  'Send it back to the same reviewer to rewrite, then run this again.'); return 5
    else:
        P = build_packet(job, J, script, d, n, agent)
        if agent:
            print(f'needs the reviewer (round {n}). Spawn a fresh subagent that neither wrote nor verified this job' + (f', model "{spec["model"]}"' if spec.get('model') else ', on another model than the writer and the verifier if the session offers one') + ',\nwith this and nothing more:\n')
            print(f'  You are the second reviewer of an explainer video. You did not write or verify it. Work only inside\n  {P}\n'
                  '  Follow PROMPT.md there exactly: read only the files in that folder, and write your report to REPORT.md in that\n  folder (create that one file, change nothing else). Reply with the review: line; if you cannot write the file,\n  reply with the whole report instead.\n')
            print(f'If the reply carries the report instead of the file, save it unchanged as {P}/REPORT.md.\nThen run: p2v review {job}')
            return 5
        report = run_tool(spec, P)   # in the packet folder, with its PROMPT.md
        if not report:
            print(f'Run `p2v review {job}` once more. If it fails again, use a subagent for this job: P2V_REVIEWER=agent p2v review {job}'); return 3
    verdict, nb, nm, weak = file_round(job, J, report, d, n, spec['spec'], paper)
    print(f'review round {n} by {spec["spec"]}: {verdict} ({nb} BLOCKER, {nm} MINOR) -> {J}/REVIEW.md')
    if weak: print(f'quotes not found in paper.txt: {", ".join(weak)} (check those findings against the paper before acting)')
    if verdict == 'BLOCKER':
        print(f'Check every BLOCKER against paper.txt. Right: fix, re-run check / tts / preview, then `p2v verify {job}` and `p2v review {job}`.\n'
              f'False alarm: explain with the paper passage in {J}/REVIEW_reply.md and run `p2v review {job}` again.'); return 1
    print(f'Next: p2v render {job}' + (' (carry the MINOR items into the final report; fix them only together with another change)' if nm else ''))
    return 0


# ---------- the story read ----------
def story_block(job, J, script):
    """None when the story read does not hold the job back (passed, off, or a job made before story plans), else why it does."""
    if not story.applies(script) or role_spec('story')['via'] == 'off': return None
    st = story.state(J, script)
    return None if st['status'] == 'pass' else st['why']

def story_fix_note(J, used):
    left = story.MAX_ROUNDS - used
    return (f'Rewrite what {J}/STORY.md lists under "to fix" ({used} of {story.MAX_ROUNDS} rounds used, {left} left' + ('; the next one is the last' if left == 1 else '') + '),\n'
            'with the reader\'s fix column as the direction (references/story.md has before/after examples):\n'
            '- a `jump`: open the scene on the question the scene before left (and write that question in its "q"), or end the scene before\n'
            '  on what it leaves open. Moving a scene is a fix too.\n'
            '- a `lists`: one idea per scene, each sentence following from the one before; say the "because" and the "so". Facts that do\n'
            '  not serve the scene\'s question go to the screen or out.\n'
            '- `core: missed`: the scenes that carry the paper\'s main idea get the time; side details get less.\n'
            '- The facts stay as the paper has them: a new sentence is a new claim (claims.json "used_in"), checked like the rest.\n'
            f'Then `p2v check` again, and run `p2v story` again. A finding you think is wrong: say why in {J}/STORY_reply.md, then run it again.')

def cmd_story(args):
    flags = [a for a in args if a.startswith('--')]; pos = [a for a in args if not a.startswith('--')]
    job = pos[0] if pos else sys.exit('usage: p2v story <job> [--again]')
    J = job_dir(job)
    script = read_json(os.path.join(J, 'script.json'))
    if script is None: sys.exit(f'p2v: {job} needs script.json first')
    if not story.applies(script):
        print(f'{job} has no story plan (script.json "story"): it was made before the story step and is not held to it. '
              'To read it anyway, add the plan (references/story.md) and run this again.'); return 0
    spec = role_spec('story')
    if spec['via'] == 'off': print(f'the story read is off (p2v models story=...). Next: p2v tts {job}'); return 0
    rows, C, script, paper = check_rows(job, J)
    rows = [r for r in rows if r[1] != 'onscreen']   # the story is text: a preview older than the script does not hold it back
    nf = sum(r[0] == 'FAIL' for r in rows); nw = sum(r[0] == 'WARN' for r in rows)
    if nf or nw:
        for r in rows:
            if r[0] in ('FAIL', 'WARN'): print(f'{r[0]:6} {r[1]:10} {r[2]}')
        print(f'\nnot ready: `p2v check {job}` is FAIL {nf} WARN {nw}. The story reader starts from FAIL 0 WARN 0.'); return 1
    st = story.state(J, script)
    nxt = 'Next: write the scenes, then p2v tts ' + job if not any(f.endswith('.js') and read(os.path.join(J, f)).strip() != read(os.path.join(ROOT, 'templates', 'job', f)).strip() for f in os.listdir(J)) else f'Next: p2v tts {job} && p2v preview {job}'
    if st['status'] == 'pass' and '--again' not in flags: print(f'{st["why"]}. {nxt}'); return 0
    if st['status'] in ('fix', 'stale') and st['open'] >= story.MAX_ROUNDS and '--again' not in flags:
        print(f'{st["open"]} story rounds without a PASS are used up: stop and report BLOCKED (needs user) with the open items of {J}/STORY.md.\n'
              f'(After the user decided: p2v story {job} --again)'); return 1
    if st['status'] == 'fix': print(f'{st["why"]}.'); print(story_fix_note(J, st['open'])); return 1
    n = st['rounds'] + 1
    P = os.path.join(J, 'build', 'story', f'r{n}'); agent = spec['via'] == 'agent'
    report = None
    if agent and os.path.isfile(os.path.join(P, 'REPORT.md')) and read(os.path.join(P, 'inputs')).strip() == st['digest']:
        report = story.extract(read(os.path.join(P, 'REPORT.md')))
        if not report:
            print(f'{P}/REPORT.md is not in the required format (a "# Story {job}" heading, a table with a row per scene, a core: line and a last line\n'
                  '`story: PASS|FIX`). Send it back to the same reader to rewrite, then run this again.'); return 5
    else:
        shutil.rmtree(P, ignore_errors=True)
        prev = story.last_round(read(os.path.join(J, 'STORY.md'))) if n > 1 else ''
        old = read_json(os.path.join(J, 'build', 'story', f'r{n - 1}', 'script.json')) if n > 1 else None
        reply = read(os.path.join(J, 'STORY_reply.md')) if st['status'] == 'answered' else ''
        story.write_packet(P, job, script, rules.abstract_of(paper), prev_report=prev, changed=story.changed_scenes(old, script) if old else None, reply=reply, agent=agent)
        shutil.copy(os.path.join(J, 'script.json'), P)   # kept so the next round can say which scenes changed (not named in the prompt)
        if agent:
            print(f'needs the story reader (round {n}). Spawn a fresh subagent that did not write this job' + (f', model "{spec["model"]}"' if spec.get('model') else '') + ',\nwith this and nothing more:\n')
            print(f'  You are the story reader of an explainer video. You did not write it. Work only inside\n  {P}\n'
                  '  Follow PROMPT.md there exactly: read only transcript.md, abstract.txt, plan.md and hints.md, in the order it gives,\n'
                  '  and write your report to REPORT.md in that folder (create that one file, change nothing else). Reply with the story:\n'
                  '  line; if you cannot write the file, reply with the whole report instead.\n')
            print(f'If the reply carries the report instead of the file, save it unchanged as {P}/REPORT.md.\nThen run: p2v story {job}')
            return 5
        report = run_tool(spec, P, kick=story.KICK, who='story reader', extract=story.extract)
        if not report:
            print(f'Run `p2v story {job}` once more. If it fails again, use a subagent for this job: P2V_STORY=agent p2v story {job}'); return 3
    verdict, probs = story.file_round(J, job, report, script, n, spec['spec'])
    print(f'story round {n} by {spec["spec"]}: {verdict} -> {J}/STORY.md' + (''.join(f'\n  - {p}' for p in probs) if probs else ''))
    if verdict == 'PASS': print(nxt); return 0
    print(story_fix_note(J, story.state(J, script)['open'])); return 1


# ---------- the gate of `p2v render`, and the status board ----------
def gate_reason(job, J):
    """None when the job may be rendered, else why not."""
    C = read_json(os.path.join(J, 'claims.json'))
    if C is None: return None                      # a toolchain fixture (no claims): nothing to verify
    script = read_json(os.path.join(J, 'script.json'), {}) or {}
    why = story_block(job, J, script)
    if why: return f'{why}. The story read comes before verification and the render. Run: p2v story {job}'
    v = verify_state(job, J, C, script)
    if v['status'] not in ('pass', 'legacy'): return f'{v["why"]}. Only a verified job is rendered. Run: p2v verify {job}'
    if rules.schema_of(C) < rules.SCHEMA or role_spec('reviewer')['via'] == 'off': return None
    r = review_state(job, J, v['digest'])
    if r['status'] != 'pass': return f'{r["why"]}. The second review comes before the render. Run: p2v review {job}'
    return None

def cmd_gate(args):
    job = args[0] if args else ''
    if '/shorts/' in job or '--preview' in args: return 0          # a short has its own gate (p2v short); a preview is how readers get their sheets
    if '--no-gate' in args or os.environ.get('P2V_GATE', '').lower() in ('off', '0', 'no'): return 0
    J = os.path.join(JOBS, job)
    why = gate_reason(job, J) if os.path.isdir(J) else None
    if why:
        print(f'p2v render: not rendered. {why}\n(To render anyway, for a look at the motion: p2v render {job} --no-gate. Such a render is not a finished video.)'); return 2
    return 0

def cmd_status(args):
    job = args[0] if args else sys.exit('usage: p2v status <job>')
    J = job_dir(job); B = os.path.join(J, 'build'); T = os.path.join(ROOT, 'templates', 'job')
    mt = lambda f: os.path.getmtime(f) if os.path.exists(f) else 0
    differs = lambda f: os.path.isfile(os.path.join(J, f)) and read(os.path.join(J, f)).strip() != read(os.path.join(T, f)).strip()
    src = max([mt(os.path.join(J, f)) for f in source_files(J)] or [0])
    steps = []   # (name, done, what to do)
    steps.append(('1 fetch', os.path.isfile(os.path.join(J, 'paper', 'paper.txt')), f'p2v fetch {job}'))
    steps.append(('2 outline', differs('BRIEF.md'), f'read paper/paper.txt fully, fill {J}/BRIEF.md'))
    steps.append(('3 script', differs('script.json'), f'write {J}/script.json (references/error-types.md)'))
    steps.append(('4 claims', differs('claims.json'), f'write {J}/claims.json (every number and factual statement, with its conditions)'))
    clean = None
    if all(s[1] for s in steps):
        rows, C, script, _ = check_rows(job, J)
        clean = not any(r[0] in ('FAIL', 'WARN') for r in rows)
    steps.append(('5 check', bool(clean), f'p2v check {job}   (until FAIL 0, WARN 0)'))
    sc = read_json(os.path.join(J, 'script.json'), {}) or {}
    if story.applies(sc) and role_spec('story')['via'] != 'off':
        ss = story.state(J, sc) if clean else {'status': 'none', 'why': ''}
        steps.append(('5b story', ss['status'] == 'pass', f'p2v story {job}' + (f'   ({ss["why"]})' if ss.get('why') else '')))
    steps.append(('6 scenes', differs('scenes.js'), f'write {J}/scenes.js (references/scene-authoring.md)'))
    steps.append(('7 narration', mt(os.path.join(B, 'timing.json')) >= mt(os.path.join(J, 'script.json')) > 0, f'p2v tts {job}'))
    prev = mt(os.path.join(B, 'onscreen.json')) >= src > 0 and any(re.fullmatch(r'preview_\d+\.jpg', f) for f in (os.listdir(B) if os.path.isdir(B) else []))
    steps.append(('8 preview', bool(prev and clean), f'p2v preview {job}, look at every build/preview_*.jpg, then p2v check {job} again'))
    done_so_far = all(s[1] for s in steps)
    v = verify_state(job, J) if done_so_far else {'status': 'none', 'why': '', 'digest': ''}
    steps.append(('9 verify', v['status'] in ('pass', 'legacy'), f'p2v verify {job}' + (f'   ({v["why"]})' if v.get('why') else '')))
    rv = role_spec('reviewer')
    if rv['via'] == 'off': steps.append(('10 review', True, 'off'))
    else:
        r = review_state(job, J, v['digest']) if steps[-1][1] else {'status': 'none', 'why': ''}
        legacy = v['status'] == 'legacy' and r['status'] == 'none'
        steps.append(('10 review', r['status'] == 'pass' or legacy, f'p2v review {job}' + (f'   ({r["why"]})' if r.get('why') else '')))
    mp4 = os.path.join(B, f'{job}.mp4')
    steps.append(('11 render', mt(mp4) >= src > 0, f'p2v render {job}'))
    steps.append(('12 final check', False, f'p2v check {job} once more, look at build/contact.jpg, then the final report'))
    nxt = next((s for s in steps if not s[1]), None)
    for name, ok, _ in steps[:-1]: print(f'{"ok" if ok else "--":3} {name}')
    print(f'\nreaders: story {role_spec("story")["spec"]}, verifier {role_spec("verifier")["spec"]}, reviewer {rv["spec"]}')
    print(f'next: {nxt[2]}' if nxt else 'done')
    return 0


def main(argv):
    if not argv: sys.exit(__doc__)
    cmd, args = argv[0], argv[1:]
    fn = {'story': cmd_story, 'verify': cmd_verify, 'review': cmd_review, 'models': cmd_models, 'status': cmd_status, 'gate': cmd_gate}.get(cmd)
    if not fn: sys.exit(__doc__)
    return fn(args)

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
