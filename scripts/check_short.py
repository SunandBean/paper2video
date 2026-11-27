#!/usr/bin/env python3
"""Checks for shorts (standard library only). A short is one angle on a job that already passed verification:
jobs/<id>/shorts/<slug>/ with its own script.json and scenes.js. It has no claims.json: it may only use claims
of the job's claims.json, so nothing new can be claimed.

    python3 scripts/check_short.py <id>/shorts/<slug> [--strict]   full check (also: p2v check <id>/shorts/<slug>)
    python3 scripts/check_short.py --plan <id>                     check and print shorts/plan.json (writes nothing)
    python3 scripts/check_short.py --brief <id>                    what a planner needs: claims, hooks taken, schema
    python3 scripts/check_short.py --verify-brief <id>/shorts/<slug> <inputs hash>
                                                                   write build/VERIFY_brief.md for the verifier

script.json of a short (on top of the usual title, lang, tts, scenes):
    "format": { "w": 1080, "h": 1920, "fps": 30 },
    "short": { "hook_claims": ["c12"],                                   the claim(s) behind the opening number
               "claims": { "hook.0": ["c12"], "figure.0": ["c12", "c14"] },   claim ids per sentence (<scene id>.<index>)
               "allow_numbers": ["2610.30340"] }                         keys of the job's allow_numbers it shows

Rules (each one is a FAIL):
  * the job's VERIFY.md ends in `overall: PASS`, and the slug is an angle of shorts/plan.json with the same hook_claims
  * 1080x1920 at 30 fps; 6-9 sentences
  * every claim id and every allow_numbers key exists in the job's claims.json
  * every sentence but the last cites at least one claim; the last one (the pointer to the full video) cites none,
    has no number, and in an English short contains "full video"; scenes.js uses shortEndCard
  * the first sentence has a number, and its numbers all come from hook_claims (or are allow_numbers names such as H100)
  * no other short of the job hooks on the same claim (or a claim derived from it) or on the same number
  * the hook is not a stock opener and is not the hook of another job with the numbers swapped
  * at most 3 shorts per job
  * no text outside the safe area (build/onscreen.json "violations", written by preview and render)
Then the claims the short uses go through the same checks as a job (scripts/check_claims.py): quotes and table rows
against paper.txt, and every number in subtitles, narration, scenes.js and on screen covered by one of those claims.
"""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2v_paths import JOBS  # noqa: E402
from check_claims import nums, spoken_numbers, norm, claim_numbers, check, report  # noqa: E402

SLUG = r'[a-z0-9][a-z0-9-]{0,39}'
MIN_SENTENCES, MAX_SENTENCES, MAX_SHORTS = 6, 9, 3
MIN_SECONDS, MAX_SECONDS = 45.0, 60.0
WORDS_PER_SECOND = 2.67   # Kokoro at speed 1.0, measured over the narration of 115 finished jobs (160 words a minute)
# Openers that could sit in front of any paper. A hook has to be about this paper.
STOCK = ['did you know', "you won't believe", 'you wont believe', 'what if i told you', 'this changes everything',
         'game changer', 'game-changer', 'game-changing', 'mind-blowing', 'mind blowing', 'blow your mind', 'scientists just',
         'researchers just', 'nobody is talking about', 'no one is talking about', 'this ai', 'this paper will', 'insane',
         'shocking', 'stop scrolling', 'wait for it', 'here is why', "here's why"]


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError):
        return default

def verify_overall(path):
    """The verdict of a VERIFY.md: its last `overall:` line (earlier rounds may say FIX-AND-RERUN). None if there is none."""
    try:
        with open(path, encoding='utf-8') as f: hits = re.findall(r'(?im)^\s*overall:\s*([A-Za-z-]+)', f.read())
    except OSError:
        return None
    return hits[-1].upper() if hits else None

def sentences(script):
    """[(key, subtitle, tts text)] in script order; key = '<scene id>.<index>'."""
    return [(f"{s['id']}.{k}", pair[0], pair[1]) for s in script.get('scenes', []) for k, pair in enumerate(s.get('s', []))]

def said_numbers(sub, tts):
    return set(nums(sub)) | set(nums(tts)) | set(spoken_numbers(tts))

def closure(ids, by_id):
    """The claims plus everything they are derived from."""
    out, todo = set(), list(ids)
    while todo:
        i = todo.pop()
        if i in out or i not in by_id: continue
        out.add(i); todo += by_id[i].get('from', [])
    return out

def small(n):
    return bool(re.fullmatch(r'\d', n)) or n == '10'   # counts like "two stages": same rule as check_claims

def estimate_seconds(script):
    """Length of a portrait short before the TTS has run: words at the measured rate plus the silences tts.py adds."""
    sc = script.get('scenes', [])
    words = sum(len(pair[1].split()) for s in sc for pair in s.get('s', []))
    gaps = sum(max(0, len(s.get('s', [])) - 1) for s in sc) * 0.35
    edges = 0.9 + max(0, len(sc) - 2) * 0.9 + (2.8 if len(sc) > 1 else 0)   # first scene, middle scenes, last scene
    return words / WORDS_PER_SECOND + gaps + edges

def mask(hook):
    """A hook with its numbers removed, as a word list: two hooks that differ only in their numbers look the same."""
    return re.findall(r"[a-z#']+", re.sub(r'\d[\d.,]*', '#', hook.lower()))

def trigrams(words):
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}

def other_hooks(job):
    """{'<job>/<slug>': hook sentence} of every short in the jobs folder outside this job."""
    out = {}
    try: names = sorted(os.listdir(JOBS))
    except OSError: return out
    for j in names:
        if j == job or j.startswith('.'): continue
        S = os.path.join(JOBS, j, 'shorts')
        if not os.path.isdir(S): continue
        for slug in sorted(os.listdir(S)):
            sent = sentences(read_json(os.path.join(S, slug, 'script.json'), {}) or {})
            if sent: out[f'{j}/{slug}'] = sent[0][1]
    return out

def hook_style(hook, job, tag):
    rows, low = [], hook.lower()
    for p in STOCK:
        if p in low: rows.append(('FAIL', tag, f'hook uses the stock opener "{p}": write one that only fits this paper'))
    mine = trigrams(mask(hook))
    for where, other in other_hooks(job).items():
        theirs = trigrams(mask(other))
        if mine and theirs and len(mine & theirs) / len(mine | theirs) >= 0.6:
            rows.append(('FAIL', tag, f'hook reads like the one of {where} with the numbers swapped ("{other[:70]}")'))
    return rows

def hook_rows(hook_sub, hook_tts, hook_claims, by_id, tag, allowed=()):
    """The opening sentence: a number, vouched for by hook_claims. Names with digits that the job allows
    (allow_numbers: "H100", "SD3.5") may be said as well."""
    rows = []
    shown = nums(hook_sub)
    if not shown: rows.append(('FAIL', tag, 'the first sentence has no number: a short opens with a number hook'))
    if not hook_claims: rows.append(('FAIL', tag, 'hook_claims is empty')); return rows
    vouched = set()
    for i in hook_claims: vouched |= claim_numbers(by_id.get(i, {}))
    for n in sorted(said_numbers(hook_sub, hook_tts)):
        if n not in vouched and n not in allowed and not small(n): rows.append(('FAIL', tag, f'hook number {n} is not in hook_claims {hook_claims}'))
    return rows

def allowed_numbers(doc, keys):
    out = set()
    for k in keys:
        if k in (doc.get('allow_numbers') or {}): out.update(nums(k) or [k])
    return out

def overlap_rows(a_name, a_claims, a_hook, b_name, b_claims, b_hook, by_id, tag):
    """Two hooks may not rest on the same claim (or one derived from it) or on the same number."""
    rows = []
    both = closure(a_claims, by_id) & closure(b_claims, by_id)
    if both: rows.append(('FAIL', tag, f'hook overlaps with {b_name}: both rest on claim {sorted(both)}'))
    same = {n for n in set(nums(a_hook)) & set(nums(b_hook)) if not small(n)}
    if same: rows.append(('FAIL', tag, f'hook overlaps with {b_name}: both open with {sorted(same)}'))
    return rows

def load_job(job):
    P = os.path.join(JOBS, job)
    doc = read_json(os.path.join(P, 'claims.json'))
    if doc is None: sys.exit(f'{job}: no readable claims.json in {P}')
    return P, doc, {c.get('id'): c for c in doc.get('claims', []) if c.get('id')}

def gate_rows(P, job):
    v = verify_overall(os.path.join(P, 'VERIFY.md'))
    return [] if v == 'PASS' else [('FAIL', 'gate', f'{job}/VERIFY.md does not end in "overall: PASS" (found: {v or "no VERIFY.md or no overall line"}); shorts are only made from verified jobs')]


# ---------- a short ----------
def short_rows(job, slug):
    """(rows, subset claims document, script, short folder, parent folder) for the short <job>/shorts/<slug>."""
    P, doc, by_id = load_job(job)
    S = os.path.join(P, 'shorts', slug)
    script = read_json(os.path.join(S, 'script.json'))
    if script is None: sys.exit(f'{job}/shorts/{slug}: no readable script.json')
    short = script.get('short') or {}
    rows = gate_rows(P, job)
    fmt = script.get('format') or {}
    if (fmt.get('w'), fmt.get('h'), fmt.get('fps', 30)) != (1080, 1920, 30):
        rows.append(('FAIL', 'format', f'a short is 1080x1920 at 30 fps; script.json "format" is {json.dumps(fmt)}'))
    sent = sentences(script); keys = [k for k, _, _ in sent]
    if not MIN_SENTENCES <= len(sent) <= MAX_SENTENCES:
        rows.append(('FAIL', 'length', f'{len(sent)} sentences; a short has {MIN_SENTENCES}-{MAX_SENTENCES} (45-60 s)'))
    cmap = short.get('claims') or {}
    for k in cmap:
        if k not in keys: rows.append(('FAIL', k, 'short.claims names a sentence that is not in the script'))
    for k, ids in cmap.items():
        for i in ids:
            if i not in by_id: rows.append(('FAIL', k, f'claim {i} is not in {job}/claims.json: a short only uses claims the job already has'))
    for k, sub, tts in sent[:-1]:
        if not cmap.get(k): rows.append(('FAIL', k, 'sentence cites no claim (short.claims): every statement of a short rests on a claim of the job'))
    if sent:
        k, sub, tts = sent[-1]
        if cmap.get(k): rows.append(('FAIL', k, 'the last sentence points to the full video and cites no claim'))
        if said_numbers(sub, tts): rows.append(('FAIL', k, 'the last sentence points to the full video and has no number'))
        if (script.get('lang') or 'en').lower() == 'en' and 'full video' not in sub.lower():
            rows.append(('FAIL', k, 'the last sentence must point to the full video (say "full video")'))
    js = ''.join(open(os.path.join(S, f), encoding='utf-8').read() for f in sorted(os.listdir(S)) if f.endswith('.js'))
    if 'shortEndCard' not in js: rows.append(('FAIL', 'end card', 'scenes.js does not use shortEndCard for the last scene'))
    hook_claims = list(short.get('hook_claims') or [])
    if sent:
        k0, sub0, tts0 = sent[0]
        rows += hook_rows(sub0, tts0, hook_claims, by_id, k0, allowed_numbers(doc, short.get('allow_numbers') or []))
        for i in hook_claims:
            if i not in (cmap.get(k0) or []): rows.append(('FAIL', k0, f'hook claim {i} is not listed for the first sentence in short.claims'))
        rows += hook_style(sub0, job, k0)
    # the plan this angle came from
    plan = read_json(os.path.join(P, 'shorts', 'plan.json'))
    angle = next((a for a in (plan or {}).get('angles', []) if a.get('slug') == slug), None)
    if angle is None: rows.append(('FAIL', 'plan', f'{slug} is not an angle of shorts/plan.json (run: p2v short {job} --plan)'))
    elif sorted(angle.get('hook_claims') or []) != sorted(hook_claims):
        rows.append(('FAIL', 'plan', f'hook_claims {hook_claims} differ from the plan\'s {angle.get("hook_claims")}'))
    # the other shorts of this job
    others = [d for d in sorted(os.listdir(os.path.join(P, 'shorts'))) if d != slug and os.path.isfile(os.path.join(P, 'shorts', d, 'script.json'))]
    if len(others) + 1 > MAX_SHORTS: rows.append(('FAIL', 'count', f'{job} already has {len(others)} shorts ({", ".join(others)}); the limit is {MAX_SHORTS} per paper'))
    for d in others:
        o = read_json(os.path.join(P, 'shorts', d, 'script.json'), {}) or {}
        osent = sentences(o)
        if sent and osent: rows += overlap_rows(slug, hook_claims, sent[0][1], d, (o.get('short') or {}).get('hook_claims') or [], osent[0][1], by_id, sent[0][0])
    # claims document of the short: the cited claims and what they are derived from, used_in = this script's sentences
    cited = {i for ids in cmap.values() for i in ids if i in by_id}
    used = {}
    for k, ids in cmap.items():
        for i in ids: used.setdefault(i, []).append(k)
    claims = [{**c, 'used_in': [k for k in used.get(c['id'], []) if k in keys]} for c in doc.get('claims', []) if c.get('id') in closure(cited, by_id)]
    allow = {}
    for key in short.get('allow_numbers') or []:
        if key in (doc.get('allow_numbers') or {}): allow[key] = doc['allow_numbers'][key]
        else: rows.append(('FAIL', 'allow', f'allow_numbers "{key}" is not in {job}/claims.json'))
    # the text audit of the last preview or render
    on = read_json(os.path.join(S, 'build', 'onscreen.json'), {}) or {}
    for v in on.get('violations') or []:
        rows.append(('FAIL', 'safe area', f'"{v.get("text", "")[:50]}" ({v.get("scene")}) is drawn {v.get("over")} px outside the safe area'))
    shown = norm(' '.join(it.get('text', '') for it in on.get('items', [])))
    for c in claims:
        lab = c.get('on_screen_label')
        if c.get('kind') in ('derived', 'opinion') and lab and c['used_in'] and on.get('items') and norm(lab) not in shown:
            rows.append(('REVIEW', c['id'], f'{c["kind"]} claim: its label "{lab}" is not on screen word for word; the verifier checks that it is marked'))
    est = estimate_seconds(script)
    rows.append(('INFO', 'length', f'{len(sent)} sentences, about {est:.0f} s before TTS (the build measures the real length: {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f} s)'))
    return rows, {'paper': doc.get('paper', ''), 'claims': claims, 'allow_numbers': allow}, script, S, P

def check_ref(ref, strict=False):
    m = re.fullmatch(rf'([A-Za-z0-9_][A-Za-z0-9_.-]*)/shorts/({SLUG})', ref)
    if not m: sys.exit(f'not a short: {ref} (expected <id>/shorts/<slug>)')
    job, slug = m.groups()
    rows, C, script, S, P = short_rows(job, slug)
    paper_raw = open(os.path.join(P, 'paper', 'paper.txt'), encoding='utf-8').read()
    rows += check(S, paper_raw, C, script)
    return report(ref, S, rows, len(C['claims']), strict)


# ---------- the plan ----------
def plan_rows(job):
    P, doc, by_id = load_job(job)
    rows = gate_rows(P, job)
    plan = read_json(os.path.join(P, 'shorts', 'plan.json'))
    if plan is None: return rows + [('FAIL', 'plan', f'no readable {job}/shorts/plan.json')], []
    angles = plan.get('angles') or []
    if not 2 <= len(angles) <= 3: rows.append(('FAIL', 'plan', f'{len(angles)} angles; a plan offers 2-3'))
    seen = set()
    for a in angles:
        slug = str(a.get('slug', '')); tag = slug or '?'
        if not re.fullmatch(SLUG, slug): rows.append(('FAIL', tag, 'slug must be lowercase letters, digits and dashes (at most 40)'))
        if slug in seen: rows.append(('FAIL', tag, 'slug is used twice'))
        seen.add(slug)
        ids, hc, hook = list(a.get('claims') or []), list(a.get('hook_claims') or []), str(a.get('hook', ''))
        for i in ids + hc:
            if i not in by_id: rows.append(('FAIL', tag, f'claim {i} is not in {job}/claims.json'))
        for i in hc:
            if i not in ids: rows.append(('FAIL', tag, f'hook claim {i} is not in the angle\'s claims'))
        rows += hook_rows(hook, hook, hc, by_id, tag, allowed_numbers(doc, list(doc.get('allow_numbers') or {}))) + hook_style(hook, job, tag)
        est = a.get('est_seconds')
        if not isinstance(est, (int, float)) or not MIN_SECONDS <= est <= MAX_SECONDS:
            rows.append(('FAIL', tag, f'est_seconds {est!r} is outside {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f}'))
    for i, a in enumerate(angles):
        for b in angles[i + 1:]:
            rows += overlap_rows(a.get('slug'), a.get('hook_claims') or [], str(a.get('hook', '')), b.get('slug'), b.get('hook_claims') or [], str(b.get('hook', '')), by_id, str(a.get('slug')))
    return rows, angles

def cmd_plan(job):
    rows, angles = plan_rows(job)
    for a in angles:
        print(f"{a.get('slug')}\n  hook    {a.get('hook')}\n  hook claims  {', '.join(a.get('hook_claims') or [])}\n  claims  {', '.join(a.get('claims') or [])}"
              f"\n  length  about {a.get('est_seconds')} s" + (f"\n  why     {a.get('why')}" if a.get('why') else '') + '\n')
    for r in rows: print(f'{r[0]:6} {r[1]:10} {r[2]}')
    n = sum(r[0] == 'FAIL' for r in rows)
    print(f'plan: {len(angles)} angles, FAIL {n}' + ('' if n else f'. Build one with: p2v short {job} <slug>'))
    return 1 if n else 0

def cmd_brief(job):
    P, doc, by_id = load_job(job)
    for r in gate_rows(P, job): print(f'{r[0]:6} {r[1]:10} {r[2]}')
    parent = read_json(os.path.join(P, 'script.json'), {}) or {}
    print(f'# Planning brief for shorts of {job}: {parent.get("title", "")}\n')
    print('Write shorts/plan.json with 2-3 angles. One angle = one short: a number hook, 6-9 sentences, 45-60 s,')
    print('only claims from the list below (no new numbers, no new claims), the last sentence points to the full video.')
    print('Hooks of different angles must rest on different claims and different numbers, and must only fit this paper.\n')
    print('{ "job": "%s", "angles": [ { "slug": "lowercase-dashes", "hook": "First sentence, with its number.",' % job)
    print('    "hook_claims": ["c12"], "claims": ["c12", "c14"], "est_seconds": 52, "why": "one line" } ] }\n')
    print(f'est_seconds = narration words / {WORDS_PER_SECOND} + about 6 s of pauses.\n')
    taken = []
    S = os.path.join(P, 'shorts')
    for d in sorted(os.listdir(S)) if os.path.isdir(S) else []:
        o = read_json(os.path.join(S, d, 'script.json'))
        if o and sentences(o): taken.append((d, (o.get('short') or {}).get('hook_claims') or [], sentences(o)[0][1]))
    print('## Hooks already taken' + ('' if taken else ': none'))
    for d, hc, hook in taken: print(f'- {d}: {", ".join(hc)}: {hook}')
    print(f'\n## Claims ({len(doc.get("claims", []))})\nid | kind | numbers | text | used in the full video')
    for c in doc.get('claims', []):
        ns = sorted(n for n in claim_numbers(c) if not small(n))
        extra = f' [label: {c["on_screen_label"]}]' if c.get('on_screen_label') else ''
        print(f'{c.get("id")} | {c.get("kind")} | {" ".join(ns[:8])} | {str(c.get("text", ""))[:140]}{extra} | {" ".join(c.get("used_in", [])[:4])}')
    allow = doc.get('allow_numbers') or {}
    if allow: print('\n## allow_numbers of the job (a short may list these keys)\n' + '\n'.join(f'- {k}: {v}' for k, v in allow.items()))
    return 0

def cmd_verify_brief(ref, digest):
    job, slug = re.fullmatch(rf'(.+)/shorts/({SLUG})', ref).groups()
    rows, C, script, S, P = short_rows(job, slug)
    parent = read_json(os.path.join(P, 'script.json'), {}) or {}
    psent = {k: sub for k, sub, _ in sentences(parent)}
    by_parent = {c['id']: c for c in (read_json(os.path.join(P, 'claims.json'), {}) or {}).get('claims', []) if c.get('id')}
    sent = sentences(script)
    cell = lambda s: str(s).replace('|', '/').replace('\n', ' ')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = [f'# Verification brief: {ref}', '',
           'You are the verifier of a short. You did not write it. Follow the "Shorts" section of references/verification.md.',
           'Read only these files:', f'- {P}/paper/paper.txt and {P}/paper/meta.json', f'- {P}/claims.json and {P}/script.json (the verified full video)',
           f'- {S}/script.json and {S}/scenes.js', f'- {S}/build/VERIFY_auto.md, {S}/build/onscreen.json,', f'  {S}/build/preview_*.jpg and {S}/build/preview_safe_*.jpg (look at every sheet)',
           f'- {root}/references/verification.md', '', f'Write {S}/VERIFY.md and change nothing else. It must contain this line exactly, so the build knows which files you checked:', '',
           f'    inputs: {digest}', '', 'and end with `overall: PASS`, `overall: FIX-AND-RERUN` or `overall: BLOCKED (needs user)`.', '',
           '## The short, sentence by sentence', '', '| sentence | claims | subtitle |', '|---|---|---|']
    cmap = (script.get('short') or {}).get('claims') or {}
    for k, sub, _ in sent: out.append(f'| {k} | {", ".join(cmap.get(k, [])) or "none"} | {cell(sub)} |')
    out += ['', '## What the shortening kept, claim by claim', '',
            'For each claim: the paper\'s own words, how the verified full video said it, and how the short says it.',
            'Check every condition the paper attaches (benchmark, split, metric direction, comparison set, training condition,',
            'hardware, "up to", "on average") against the short\'s wording and its on-screen text.', '']
    for c in C['claims']:
        full = by_parent.get(c['id'], c)
        src = (f'quote: "{full.get("quote", "")}"' if c.get('kind') == 'quote' else f'{full.get("table")}, row "{full.get("row")}", values {full.get("values")}' if c.get('kind') == 'table'
               else f'derived from {full.get("from")}: {full.get("derivation")}' if c.get('kind') == 'derived' else 'opinion')
        out += [f'### {c["id"]} ({c.get("kind")})' + ('' if c['used_in'] else ' (not cited directly: a source of a derived claim)'), f'- paper: {cell(src)}', f'- claim text: {cell(full.get("text", ""))}']
        if full.get('on_screen_label'): out.append(f'- must be marked on screen as: {cell(full["on_screen_label"])}')
        for k in full.get('used_in', []): out.append(f'- full video {k}: {cell(psent.get(k, "(sentence not found)"))}')
        for k in c['used_in']: out.append(f'- short {k}: {cell(next((s for kk, s, _ in sent if kk == k), ""))}')
        out.append('')
    os.makedirs(os.path.join(S, 'build'), exist_ok=True)
    path = os.path.join(S, 'build', 'VERIFY_brief.md')
    with open(path, 'w', encoding='utf-8') as f: f.write('\n'.join(out) + '\n')
    print(path)
    return 0

def main():
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == '--plan': sys.exit(cmd_plan(a[1]))
    if len(a) == 2 and a[0] == '--brief': sys.exit(cmd_brief(a[1]))
    if len(a) == 3 and a[0] == '--verify-brief': sys.exit(cmd_verify_brief(a[1], a[2]))
    args = [x for x in a if x != '--strict']
    if len(args) != 1 or args[0].startswith('-'): sys.exit(__doc__)
    sys.exit(check_ref(args[0], strict='--strict' in a))

if __name__ == '__main__':
    main()
