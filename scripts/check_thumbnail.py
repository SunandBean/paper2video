#!/usr/bin/env python3
"""Checks for thumbnails (standard library only). A thumbnail is a 1280x720 still for a job whose video is verified:
2-4 words resting on claims the video already said, the paper's tag, and one picture drawn locally from a vector scene
(and optional local artwork). It may state nothing the job did not source.

    python3 scripts/check_thumbnail.py --brief <id>                    the planning brief: verified claims, rules, schema
    python3 scripts/check_thumbnail.py --plan <id>                     check and print thumbnails/plan.json (writes nothing)
    python3 scripts/check_thumbnail.py --new <id> <slug>               create thumbnails/<slug>/thumb.json from the plan (never overwrites)
    python3 scripts/check_thumbnail.py --check <id> <slug> [--emit]    check thumb.json; --emit: the report goes to stderr and
                                                                       the checked render input to stdout, as JSON
    python3 scripts/check_thumbnail.py --review <id> <slug> <preview>  write build/review-<inputs>.md (what a reviewer reads) and
                                                                       say whether REVIEW.md approves exactly this image

jobs/<id>/thumbnails/plan.json         1-3 concepts: { slug, hook, headline, emphasis, claims, source, metaphor, why } + accent
jobs/<id>/thumbnails/<slug>/thumb.json the thumbnail: tag, headline, claims, source, accent, metaphor, illustration, scene, art, brand
jobs/<id>/thumbnails/<slug>/REVIEW.md  written by a reviewer who did not make it: inputs:, image:, rows, thumbnail: APPROVED

Rules (each one is a FAIL unless it says REVIEW):
  * the job passes the render gate as it is now (scripts/review.py gate_reason: VERIFY.md PASS for these files, and the
    second review where the job's schema asks for one). There is no option to skip it. A job verified before VERIFY.md
    named its inputs ("legacy") makes previews; an approved thumbnail needs a current PASS
  * the thumbnail names its job: "job", "slug" and "arxiv" match the folder, script.json and claims.json; the tag
    holds the arXiv id and a name the paper uses
  * 2-4 words. Every number in the words comes from a cited claim; a claim's "up to", "on average" or "at most" stays
    with its number; absolutes and hype words ("best", "first", "beats", "insane") are refused unless a cited claim's
    own words say them (then REVIEW)
  * every cited claim exists, is not an opinion, and is said in the verified video; "source" is a sentence of the
    video that one of them is used in
  * the picture is data: a scene of known primitives with checked fields, optional PNG/JPEG artwork inside the
    thumbnail's folder (credit and license given), and nothing else. Unknown keys fail
Exit codes: 0 fine · 1 a check failed · 2 usage, or the job may not have thumbnails · 4 write something first ·
5 a reviewer has to act (preview only, nothing approved).
"""
import hashlib, json, os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from p2v_paths import JOBS, ROOT, WORK  # noqa: E402
from check_claims import NUM, nums, spoken_numbers, norm, claim_numbers  # noqa: E402
import rules  # noqa: E402
import review  # noqa: E402
from check_short import accent_rows  # noqa: E402

JOB_RE = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*')
SLUG_RE = re.compile(r'[a-z0-9][a-z0-9-]{0,39}')
MIN_WORDS, MAX_WORDS, MAX_CONCEPTS, MAX_CLAIMS = 2, 4, 3, 4
MAX_ITEMS, MAX_POINTS, MAX_CELLS = 300, 200, 400
MAX_ART_BYTES, MIN_ART_PX, MAX_ART_PX = 10 * 1024 * 1024, 256, 8192
ART_ENLARGE = 1.5            # artwork drawn larger than this many times its stored size looks soft: REVIEW
MAX_TAG = 60
ART_BOX = 640                # engine/thumb_layout.mjs ART (a square)
RENDERER = ['scripts/thumbnail.mjs', 'engine/thumbnail.html', 'engine/thumbnail.js', 'engine/thumb_layout.mjs',
            'engine/fonts/LiberationSans-Bold.ttf', 'engine/fonts/LiberationSans-Regular.ttf']
PALETTE = {'accent', 'bg', 'white', 'gray', 'dim', 'cyan', 'orange', 'pink', 'purple', 'yellow', 'red'}
REVIEW_ITEMS = ('identity', 'headline', 'source', 'numbers', 'qualifiers', 'picture', 'rights', 'mobile', 'badge')
# Words a thumbnail uses to promise more than a paper says. Refused unless a cited claim says them itself.
HYPE = re.compile(r"\b(insane|insanely|shocking|secret|destroys?|kills?|crush(?:es|ed)?|revolution(?:ary|izes?)?|breakthrough|"
                  r"game[- ]?changer|game[- ]?changing|unbelievable|mind[- ]?blowing|agi|magic(?:al)?|instant(?:ly)?|forever|"
                  r"everyone|nobody|no one|everything|impossible|genius|dead|obsolete|replaces?|end of)\b", re.I)
# A qualifier the paper puts in front of a number. The strong ones change what the number is (a maximum, a mean),
# so dropping them misleads: FAIL. The others make it approximate: REVIEW.
HEDGE_STRONG = ('up to', 'as much as', 'as many as', 'at most', 'on average', 'an average of', 'average', 'median', 'mean', 'peak', 'best case')
HEDGE_SOFT = ('about', 'around', 'roughly', 'approximately', 'nearly', 'almost', 'over', 'more than', 'less than', 'under', 'at least', '~', '≈')
HEDGE_GROUPS = (('up to', 'as much as', 'as many as', 'at most'), ('on average', 'an average of', 'average', 'mean'))
HEDGE_WORDS = re.compile(r'(?<!\w)(' + '|'.join(map(re.escape, HEDGE_STRONG + HEDGE_SOFT)) + r')(?!\w)|[~≈]')
HEADLINE_CHARS = re.compile(r"[\w\s%×.,'’!?&+:/-]+")

TOP_KEYS = {'job', 'arxiv', 'slug', 'tag', 'headline', 'emphasis', 'claims', 'source', 'accent', 'metaphor', 'illustration', 'brand', 'art', 'scene', 'note'}
STYLE = {'fill', 'stroke', 'width', 'alpha', 'dash', 'cap'}
ITEM = {   # type: (required number fields, optional fields)
    'rect': (('x', 'y', 'w', 'h'), {'r', 'rotate'}),
    'circle': (('cx', 'cy', 'r'), set()),
    'ellipse': (('cx', 'cy', 'rx', 'ry'), {'rotate'}),
    'arc': (('cx', 'cy', 'r', 'from', 'to'), set()),
    'line': (('x1', 'y1', 'x2', 'y2'), set()),
    'arrow': (('x1', 'y1', 'x2', 'y2'), {'head'}),
    'poly': ((), {'points', 'closed'}),
    'grid': (('x', 'y', 'cols', 'rows', 'w', 'h'), {'gap', 'r', 'on', 'onFill'}),
}
SIZE_FIELDS = {'w', 'h', 'r', 'rx', 'ry', 'head', 'gap'}
STROKED = {'line', 'arrow', 'arc'}   # drawn with a stroke even when none is named (white)


def read(f, default=''):
    try:
        with open(f, encoding='utf-8') as fh: return fh.read()
    except OSError: return default

def read_json(f, default=None):
    try:
        with open(f, encoding='utf-8') as fh: return json.load(fh)
    except (OSError, ValueError): return default

def say(rows, out=sys.stdout):
    for r in rows: print(f'{r[0]:6} {r[1]:12} {r[2]}', file=out)

def fails(rows): return [r for r in rows if r[0] == 'FAIL']

def under(path, base):
    path, base = os.path.realpath(path), os.path.realpath(base)
    return path == base or path.startswith(base + os.sep)

def is_num(v): return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float('inf')

def brand_dir():
    v = os.environ.get('P2V_BRAND')
    return os.path.abspath(os.path.expanduser(v)) if v else os.path.join(WORK, 'brand')


# ---------- the job and its gate ----------
def job_dir(job):
    if not isinstance(job, str) or not JOB_RE.fullmatch(job): die(f'"{job}" is not a job id (letters, digits, . _ - only; a short has no thumbnails of its own)')
    J = os.path.join(JOBS, job)
    if not os.path.isdir(J): die(f'no job "{job}" in {JOBS}')
    if os.path.islink(J) or not under(J, JOBS): die(f'{job}: the job folder must be inside the jobs directory, not a link')
    return J

def require_local(*paths):
    for path in paths:
        if os.path.islink(path): die(f'{path} is a symbolic link, not a local thumbnail input or output', 1)

def die(msg, code=2):
    print(f'p2v thumbnail: {msg}', file=sys.stderr); sys.exit(code)

def load(job):
    """(J, claims doc, {id: claim}, script, verification state). Exits 2 when the job may not have thumbnails: the gate is
    the one `p2v render` uses (review.gate_reason), without its --no-gate and P2V_GATE escape."""
    J = job_dir(job)
    require_local(*(os.path.join(J, f) for f in ('claims.json', 'script.json', 'VERIFY.md', 'REVIEW.md', 'thumbnails', 'thumbnails/plan.json')))
    if not os.path.isfile(os.path.join(J, 'claims.json')): die(f'{job} has no claims.json: a thumbnail rests on the claims of a verified video')
    C = read_json(os.path.join(J, 'claims.json')); script = read_json(os.path.join(J, 'script.json'))
    if not isinstance(C, dict) or not isinstance(script, dict): die(f'{job}: claims.json and script.json must both be valid JSON objects')
    why = review.gate_reason(job, J)
    if why: die(f'{job} is not a verified video as it is now: {why}')
    v = review.verify_state(job, J, C, script)
    if v['status'] not in ('pass', 'legacy'): die(f'{job}: {v["why"]}')
    # The render gate allows an opt-out. Thumbnail approval never does.
    if rules.schema_of(C) >= rules.SCHEMA:
        second = review.review_state(job, J, v['digest'])
        if second['status'] != 'pass': die(f'{job} needs a second review: {second["why"]}')
    return J, C, {c.get('id'): c for c in C.get('claims', []) if isinstance(c, dict) and c.get('id')}, script, v

def thumb_dir(J, slug):
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug): die(f'"{slug}" is not a slug (lowercase letters, digits and dashes, 1-40)')
    T = os.path.join(J, 'thumbnails', slug)
    # a folder that is a link to somewhere else would carry the job's outputs out of it
    for d in (os.path.join(J, 'thumbnails'), T):
        if os.path.lexists(d) and (os.path.islink(d) or not under(d, J)): die(f'{d} is a link or lies outside the job folder: thumbnails are written inside the job only')
    require_local(*(os.path.join(T, f) for f in ('thumb.json', 'build', 'approved')))
    return T

def sentence_keys(script): return {k: sub for k, _, sub, _ in rules.sentences(script)}

def verification_rows(v):
    if v['status'] == 'legacy':
        return [('REVIEW', 'gate', f'{v["why"]}: this PASS does not say which files it judged, so it does not show that the job is unchanged. '
                 'Previews are made; an approved thumbnail needs a current PASS (p2v verify <job> --again)')]
    return [('PASS', 'gate', v['why'])]


# ---------- words ----------
def source_copy(c):
    if c.get('kind') == 'table':
        return f'{c.get("table")}, row {c.get("row")}: {", ".join(map(str, c.get("values", [])))}'
    if c.get('kind') == 'derived':
        return f'{c.get("on_screen_label")}: {c.get("derivation")} (from {", ".join(c.get("from", []))})'
    return str(c.get('quote') or c.get('text') or '')

def evidence_numbers(c):
    # A table label (e.g. Table 9) identifies the evidence; it is not itself a result.
    return claim_numbers({**c, 'table': ''})

def vouched(ids, by_id):
    out = set()
    for i in ids: out |= evidence_numbers(by_id.get(i, {}))
    return out

def claim_words(ids, by_id):
    return ' '.join(norm(str(by_id.get(i, {}).get(f, ''))) for i in ids for f in ('quote', 'text', 'row'))

def said(text):
    return set(nums(text)) | set(spoken_numbers(text.lower()))

def number_context(n, text):
    """Use the job checker's normalized values; never match 3 inside 3.5 or borrow another number's hedge."""
    t = norm(text); hedges, units = set(), set(); previous = 0
    for m in NUM.finditer(t):
        if n in nums(m.group()):
            before = ' '.join(t[previous:m.start()].split()[-4:])
            hedges.update(h.group() for h in HEDGE_WORDS.finditer(before))
            after = t[m.end():].lstrip()
            if re.match(r'(?:%|percent\b)', after): units.add('%')
            if re.match(r'(?:×|x\b|times\b)', after): units.add('x')
            if re.match(r'(?:(?:×|%|x\b|times\b|percent\b)\s*)?(?:[a-z]+\s+){0,2}on average\b', after):
                hedges.add('on average')
        previous = m.end()
    return hedges, units

def headline_rows(text, ids, by_id, emphasis, tag='headline'):
    rows = []
    if not isinstance(text, str) or not text.strip(): return [('FAIL', tag, 'the headline is missing: 2-4 words')]
    ws = text.split()
    if not MIN_WORDS <= len(ws) <= MAX_WORDS: rows.append(('FAIL', tag, f'"{text}" has {len(ws)} word(s); a headline has {MIN_WORDS}-{MAX_WORDS}: what one glance takes in'))
    if not HEADLINE_CHARS.fullmatch(text): rows.append(('FAIL', tag, f'"{text}" has characters the bundled font may not draw (emoji, symbols): letters, digits and % × . , \' ! ? & + : / - only'))
    if emphasis is not None and (not isinstance(emphasis, int) or isinstance(emphasis, bool) or not 0 <= emphasis < len(ws)):
        rows.append(('FAIL', tag, f'emphasis is {json.dumps(emphasis)}: the index of one word (0-{len(ws) - 1}) drawn in the accent colour, or null'))
    ok, src = vouched(ids, by_id), claim_words(ids, by_id)
    for n in sorted(said(text)):
        if n not in ok:
            rows.append(('FAIL', tag, f'number {n} in "{text}" is not in the claims cited for it {list(ids)}: a thumbnail states only what a cited claim says'))
            continue
        shown, units = number_context(n, text)
        supported_units, supported_hedges = set(), set()
        for i in ids:
            c = by_id.get(i, {})
            hs = set()
            evidence = [c.get(field) or '' for field in ('quote', 'text', 'row', 'derivation')]
            for part in evidence + [str(value) for value in c.get('values', [])]:
                qualifiers, source_units = number_context(n, part)
                hs.update(qualifiers); supported_units.update(source_units)
            supported_hedges.update(hs)
            for group in HEDGE_GROUPS:
                if hs.intersection(group): supported_hedges.update(group)
                if shown.intersection(group): hs.difference_update(group)
            hs.difference_update(shown)
            if not hs: continue
            strong = sorted(h for h in hs if h in HEDGE_STRONG)
            if strong: rows.append(('FAIL', tag, f'{i} says "{strong[0]} {n}"; "{text}" drops "{strong[0]}" and states a maximum or an average as the result: keep it'))
            else: rows.append(('REVIEW', tag, f'{i} says "{sorted(hs)[0]} {n}"; "{text}" states the number without it: does it read as exact?'))
        for hedge in sorted(shown.intersection(HEDGE_STRONG) - supported_hedges):
            rows.append(('FAIL', tag, f'"{hedge}" for {n} is not supported by the cited claims'))
        for unit in sorted(units - supported_units):
            rows.append(('FAIL', tag, f'{n}{unit} in "{text}" is not supported with that unit in the cited claims'))
    for pat in (rules.ABSOLUTE, rules.ONLY_NAME, rules.ABSOLUTE_KO, HYPE):
        for m in pat.finditer(text):
            w = (m.group(1) if m.groups() else m.group(0)) or m.group(0)
            if norm(w.strip()) and norm(w.strip()) in src: rows.append(('REVIEW', tag, f'"{w.strip()}" stands in the cited claims: does the headline keep their condition (among which methods, on which benchmark)?'))
            else: rows.append(('FAIL', tag, f'"{w.strip()}" in "{text}" says more than the cited claims do: a thumbnail promises nothing the paper does not say'))
    for pat, ask in rules.UNIT:
        if pat.search(text): rows.append(('REVIEW', tag, f'"{text}": {ask}'))
    return rows

def tag_rows(tag_text, job, arxiv, names):
    rows = []
    if not isinstance(tag_text, str) or not tag_text.strip(): return [('FAIL', 'tag', 'the tag is missing: the paper\'s short name and its arXiv id ("FlashAttention · arXiv 2205.14135")')]
    if len(tag_text) > MAX_TAG: rows.append(('FAIL', 'tag', f'the tag has {len(tag_text)} characters; at most {MAX_TAG}'))
    if arxiv and arxiv not in tag_text: rows.append(('FAIL', 'tag', f'the tag "{tag_text}" does not hold the arXiv id {arxiv}: it names the paper the video is about'))
    name = re.split(r'\s+[·|•-]\s+|\s+arxiv\b', tag_text, maxsplit=1, flags=re.I)[0].strip()
    if not name or norm(name) not in names: rows.append(('FAIL', 'tag', f'"{name}" is not a name the paper (its title or text), the video or its claims use: the tag names this paper'))
    ok = set(nums(arxiv or '')) | set(nums(name))
    for n in sorted(set(nums(tag_text)) - ok): rows.append(('FAIL', 'tag', f'number {n} in the tag is neither the arXiv id nor part of the paper\'s name'))
    for pat in (rules.ABSOLUTE, HYPE):
        for m in pat.finditer(tag_text): rows.append(('FAIL', 'tag', f'"{m.group(0)}" in the tag: the tag only names the paper'))
    return rows

def claim_rows(ids, source, by_id, keys, tag='claims'):
    rows = []
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        return [('FAIL', tag, 'claims must list the ids (from claims.json) the words rest on: at least one')]
    if len(ids) > MAX_CLAIMS: rows.append(('FAIL', tag, f'{len(ids)} claims; 2-4 words rest on at most {MAX_CLAIMS}'))
    for i in ids:
        c = by_id.get(i)
        if not c: rows.append(('FAIL', tag, f'claim {i} is not in the job\'s claims.json')); continue
        if c.get('kind') == 'opinion': rows.append(('FAIL', tag, f'claim {i} is an opinion: a thumbnail has no room to mark it as the video\'s view'))
        if not set(c.get('used_in') or []) & set(keys): rows.append(('FAIL', tag, f'claim {i} is not used in any sentence of the verified video: its verifier never ruled on it there'))
    if not isinstance(source, str) or source not in keys:
        rows.append(('FAIL', tag, f'source {json.dumps(source)} is not a sentence of the video (<scene id>.<index>): name the sentence the words come from'))
    elif not any(source in (by_id.get(i, {}).get('used_in') or []) for i in ids):
        rows.append(('FAIL', tag, f'none of the cited claims {ids} is used in {source}: the source sentence and the claims belong together'))
    return rows

def names_of(J, script, C):
    meta = read_json(os.path.join(J, 'paper', 'meta.json'), {}) or {}
    parts = [str(meta.get('title', '')), str(script.get('title', ''))] + [s for _, _, s, _ in rules.sentences(script)]
    parts += [str(c.get(f, '')) for c in C.get('claims', []) if isinstance(c, dict) for f in ('quote', 'text')]
    # the paper's own text counts too: a paper with no method name is named by what it is about, in its own words
    try:
        with open(os.path.join(J, 'paper', 'paper.txt'), encoding='utf-8', errors='replace') as fh: parts.append(fh.read())
    except OSError: pass
    return norm(' '.join(parts))

def arxiv_of(script, C):
    a = str(script.get('arxiv') or '').strip(); p = str(C.get('paper') or '').strip().split()
    return a, (p[0] if p else '')

def identity_rows(doc, job, slug, script, C):
    rows = []
    a, p = arxiv_of(script, C)
    if doc.get('job') != job: rows.append(('FAIL', 'identity', f'"job" is {json.dumps(doc.get("job"))}, the folder is {job}: a thumbnail moved from another job is not this job\'s'))
    if slug is not None and doc.get('slug') != slug: rows.append(('FAIL', 'identity', f'"slug" is {json.dumps(doc.get("slug"))}, the folder is {slug}'))
    if not (a or p): rows.append(('FAIL', 'identity', 'the verified job has no paper id in script.json or claims.json'))
    if a and p and a != p: rows.append(('FAIL', 'identity', f'script.json says arXiv {a}, claims.json says {p}: the job does not name one paper'))
    if (a or p) and str(doc.get('arxiv') or '') != (a or p): rows.append(('FAIL', 'identity', f'"arxiv" is {json.dumps(doc.get("arxiv"))}, the job is about {a or p}'))
    return rows


# ---------- the picture ----------
def color_ok(v): return isinstance(v, str) and (v in PALETTE or re.fullmatch(r'#[0-9a-fA-F]{6}', v) is not None)

def item_rows(k, it):
    tag = f'scene[{k}]'
    if not isinstance(it, dict): return [('FAIL', tag, 'an item is an object such as {"type": "rect", "x": 100, "y": 100, "w": 300, "h": 200, "fill": "accent"}')]
    t = it.get('type')
    if not isinstance(t, str) or t not in ITEM: return [('FAIL', tag, f'type {json.dumps(t)} is not one of {", ".join(sorted(ITEM))}')]
    need, opt = ITEM[t]; rows = []
    extra = set(it) - {'type'} - set(need) - opt - STYLE
    if extra: rows.append(('FAIL', tag, f'{t}: unknown field(s) {sorted(extra)}: a scene is data with known fields, nothing else'))
    for f in need:
        if f not in it: rows.append(('FAIL', tag, f'{t} needs "{f}"'))
    for f, v in it.items():
        if f in ('type', 'points', 'closed', 'on', 'onFill', 'fill', 'stroke', 'dash', 'cap'): continue
        if not is_num(v): rows.append(('FAIL', tag, f'{t}.{f} is {json.dumps(v)}, not a number')); continue
        if f in ('cols', 'rows') and (not isinstance(v, int) or not 1 <= v <= 40): rows.append(('FAIL', tag, f'{t}.{f} is {v}: a whole number 1-40'))
        elif f == 'alpha' and not 0 <= v <= 1: rows.append(('FAIL', tag, f'{t}.alpha is {v}: 0 to 1'))
        elif f == 'width' and not 0 < v <= 200: rows.append(('FAIL', tag, f'{t}.width is {v}: more than 0, at most 200 units'))
        elif f in SIZE_FIELDS and not 0 <= v <= 2000: rows.append(('FAIL', tag, f'{t}.{f} is {v}: 0 to 2000 units'))
        elif f in ('rotate', 'from', 'to') and not -720 <= v <= 720: rows.append(('FAIL', tag, f'{t}.{f} is {v} degrees: -720 to 720'))
        elif not -1000 <= v <= 2000: rows.append(('FAIL', tag, f'{t}.{f} is {v}: the scene is 1000 x 1000 units (-1000 to 2000 allowed, for parts that run off the edge)'))
    for f in ('fill', 'stroke', 'onFill'):
        if f in it and it[f] is not None and not color_ok(it[f]): rows.append(('FAIL', tag, f'{t}.{f} is {json.dumps(it[f])}: "#rrggbb" or one of {", ".join(sorted(PALETTE))}'))
    if 'cap' in it and it['cap'] not in ('round', 'butt', 'square'): rows.append(('FAIL', tag, f'{t}.cap is {json.dumps(it["cap"])}: round, butt or square'))
    if 'dash' in it and not (isinstance(it['dash'], list) and 1 <= len(it['dash']) <= 4 and all(is_num(d) and 0 <= d <= 500 for d in it['dash'])):
        rows.append(('FAIL', tag, f'{t}.dash is {json.dumps(it["dash"])}: a list of 1-4 lengths, 0-500 units'))
    if 'closed' in it and not isinstance(it['closed'], bool): rows.append(('FAIL', tag, f'{t}.closed is {json.dumps(it["closed"])}: true or false'))
    if t == 'poly':
        p = it.get('points')
        if not (isinstance(p, list) and 2 <= len(p) <= MAX_POINTS and all(isinstance(q, list) and len(q) == 2 and all(is_num(v) and -1000 <= v <= 2000 for v in q) for q in p)):
            rows.append(('FAIL', tag, f'poly.points: 2-{MAX_POINTS} pairs [x, y] of numbers, -1000 to 2000'))
    if t == 'grid' and is_num(it.get('cols')) and is_num(it.get('rows')):
        if it['cols'] * it['rows'] > MAX_CELLS: rows.append(('FAIL', tag, f'grid has {it["cols"] * it["rows"]} cells; at most {MAX_CELLS}'))
        on = it.get('on', [])
        if not (isinstance(on, list) and all(isinstance(q, list) and len(q) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in q)
                                             and 0 <= q[0] < it['cols'] and 0 <= q[1] < it['rows'] for q in on)):
            rows.append(('FAIL', tag, 'grid.on: a list of [column, row] cells inside the grid'))
    if t not in STROKED and not it.get('fill') and not it.get('stroke') and not (t == 'grid' and it.get('on')):
        rows.append(('FAIL', tag, f'{t} has neither fill nor stroke: it would not be seen'))
    return rows

def scene_rows(scene, has_art):
    if scene is None: scene = {}
    if not isinstance(scene, dict): return [('FAIL', 'scene', 'scene is an object: { "bg": null, "items": [ ... ] }')]
    rows = []
    extra = set(scene) - {'bg', 'items'}
    if extra: rows.append(('FAIL', 'scene', f'unknown field(s) {sorted(extra)}: a scene has "bg" and "items"'))
    if scene.get('bg') is not None and not color_ok(scene['bg']): rows.append(('FAIL', 'scene', f'scene.bg is {json.dumps(scene["bg"])}: "#rrggbb", a palette name, or null'))
    items = scene.get('items', [])
    if not isinstance(items, list): return rows + [('FAIL', 'scene', 'scene.items is a list of primitives')]
    if len(items) > MAX_ITEMS: rows.append(('FAIL', 'scene', f'{len(items)} items; at most {MAX_ITEMS}: one picture, not a diagram of everything'))
    if not items and not has_art: rows.append(('FAIL', 'scene', 'the picture is empty: draw the metaphor in scene.items (or give local artwork in "art")'))
    for k, it in enumerate(items[:MAX_ITEMS]): rows += item_rows(k, it)
    return rows

def image_info(f):
    """(kind, width, height) of a PNG or JPEG file from its header, or None."""
    try:
        with open(f, 'rb') as fh: b = fh.read(min(os.path.getsize(f), 2 * 1024 * 1024))
    except OSError: return None
    if len(b) >= 24 and b[:8] == b'\x89PNG\r\n\x1a\n' and b[12:16] == b'IHDR': return ('png',) + struct.unpack('>II', b[16:24])
    if b[:3] == b'\xff\xd8\xff':
        i = 2
        while i + 9 < len(b):
            if b[i] != 0xFF: i += 1; continue
            m = b[i + 1]
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7: i += 2; continue
            size = struct.unpack('>H', b[i + 2:i + 4])[0]
            if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack('>HH', b[i + 5:i + 9]); return ('jpeg', w, h)
            i += 2 + size
    return None

ART_PATH = re.compile(r'(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/){0,3}[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:png|jpe?g)', re.I)
ART_KEYS = {'file', 'fit', 'credit', 'license', 'generated', 'tool', 'note'}

def safe_file(base, rel, pattern, what):
    """The real path of `rel` inside `base`, or (None, why). No absolute paths, no '..', no link out of `base`."""
    if not isinstance(rel, str) or not pattern.fullmatch(rel) or '..' in rel.split('/'):
        return None, f'{what} {json.dumps(rel)} is not a plain relative path to a .png or .jpg file inside {base}'
    p = os.path.join(base, rel)
    if not os.path.isfile(p): return None, f'{what} {rel} does not exist in {base}'
    if not under(p, base): return None, f'{what} {rel} is a link to a file outside {base}'
    if os.path.getsize(p) > MAX_ART_BYTES: return None, f'{what} {rel} is {os.path.getsize(p) // 1024} KB; at most {MAX_ART_BYTES // 1024 // 1024} MB'
    info = image_info(p)
    ext = 'png' if rel.lower().endswith('.png') else 'jpeg'
    if not info or info[0] != ext: return None, f'{what} {rel} is not a readable {ext.upper()} file (its first bytes say otherwise)'
    if not (1 <= info[1] <= MAX_ART_PX and 1 <= info[2] <= MAX_ART_PX): return None, f'{what} {rel} is {info[1]}x{info[2]}; at most {MAX_ART_PX} px a side'
    return os.path.realpath(p), info

def art_rows(T, art):
    if art is None: return [], None
    if not isinstance(art, dict): return [('FAIL', 'art', 'art is null or { "file": "art/picture.png", "credit": "...", "license": "...", "generated": false }')], None
    rows = []
    extra = set(art) - ART_KEYS
    if extra: rows.append(('FAIL', 'art', f'unknown field(s) {sorted(extra)}'))
    path, info = safe_file(T, art.get('file'), ART_PATH, 'art')
    if not path: return rows + [('FAIL', 'art', info)], None
    if art.get('fit', 'contain') not in ('contain', 'cover'): rows.append(('FAIL', 'art', 'art.fit is contain (the whole picture) or cover (fills the box, edges cut)'))
    for f in ('credit', 'license'):
        if not isinstance(art.get(f), str) or len(art[f].split()) < 2: rows.append(('FAIL', 'art', f'art.{f} is missing: say who made the picture and under which terms it may be shown (a few words)'))
    if not isinstance(art.get('generated'), bool): rows.append(('FAIL', 'art', 'art.generated is true or false: was the picture made by an image model?'))
    elif art['generated'] and (not isinstance(art.get('tool'), str) or not art['tool'].strip()): rows.append(('FAIL', 'art', 'a generated picture names its tool in art.tool'))
    if min(info[1], info[2]) < MIN_ART_PX: rows.append(('FAIL', 'art', f'art is {info[1]}x{info[2]}; at least {MIN_ART_PX} px a side'))
    k = (max if art.get('fit') == 'cover' else min)(ART_BOX / info[1], ART_BOX / info[2])
    if k > ART_ENLARGE: rows.append(('REVIEW', 'art', f'art {info[1]}x{info[2]} is drawn {k:.1f} times its size: does it look soft in preview?'))
    return rows, {'path': path, 'fit': art.get('fit', 'contain'), 'width': info[1], 'height': info[2], 'scale': round(k, 3)}

LOGO_PATH = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:png|jpe?g)', re.I)

def brand_rows(want):
    if want in (None, False): return [], None
    if want is not True: return [('FAIL', 'brand', 'brand is true (draw the channel\'s mark from brand/brand.json) or false')], None
    D = brand_dir(); doc = read_json(os.path.join(D, 'brand.json'))
    if not isinstance(doc, dict): return [('FAIL', 'brand', f'brand is true but {D}/brand.json is missing or not JSON: {{ "name": "...", "logo": "logo.png" }}')], None
    name = doc.get('name'); out = {'name': None, 'logo': None, 'doc': doc}
    if name is not None:
        if not isinstance(name, str) or not 0 < len(name) <= 40: return [('FAIL', 'brand', 'brand.json "name" is 1-40 characters')], None
        out['name'] = name
    if doc.get('logo'):
        path, info = safe_file(D, doc['logo'], LOGO_PATH, 'logo')
        if not path: return [('FAIL', 'brand', info)], None
        out['logo'] = path
    if not out['name'] and not out['logo']: return [('FAIL', 'brand', 'brand.json has neither "name" nor "logo"')], None
    return [], out


# ---------- the plan ----------
def usable(C, keys):
    """Claims a thumbnail may rest on: not an opinion, and said in the verified video."""
    return [c for c in C.get('claims', []) if isinstance(c, dict) and c.get('id') and c.get('kind') != 'opinion' and set(c.get('used_in') or []) & set(keys)]

def concept_rows(c, by_id, keys, n):
    tag = f'concept {n}'
    if not isinstance(c, dict): return [('FAIL', tag, 'a concept is an object: { slug, hook, headline, emphasis, claims, source, metaphor, why }')]
    tag = f'{c.get("slug") or tag}'
    rows = []
    extra = set(c) - {'slug', 'hook', 'headline', 'emphasis', 'claims', 'source', 'metaphor', 'why'}
    if extra: rows.append(('FAIL', tag, f'unknown field(s) {sorted(extra)}'))
    if not isinstance(c.get('slug'), str) or not SLUG_RE.fullmatch(c['slug']): rows.append(('FAIL', tag, f'slug {json.dumps(c.get("slug"))}: lowercase letters, digits and dashes'))
    for f, what in (('hook', 'the angle: why someone who sees it in a feed would click (a few words)'), ('metaphor', 'the one picture that carries the idea (a few words)')):
        if not isinstance(c.get(f), str) or len(c[f].split()) < 3: rows.append(('FAIL', tag, f'"{f}" is missing: {what}'))
    ids = c.get('claims') if isinstance(c.get('claims'), list) else []
    rows += claim_rows(c.get('claims'), c.get('source'), by_id, keys, tag)
    rows += headline_rows(c.get('headline'), [i for i in ids if isinstance(i, str)], by_id, c.get('emphasis'), tag)
    return rows

def plan_rows(job, J, C, by_id, script):
    P = read_json(os.path.join(J, 'thumbnails', 'plan.json'))
    if not isinstance(P, dict): return [('FAIL', 'plan', f'{job}/thumbnails/plan.json is not a JSON object')], None
    rows, keys = [], sentence_keys(script)
    if P.get('job') != job: rows.append(('FAIL', 'plan', f'plan.json "job" is {json.dumps(P.get("job"))}, not {job}'))
    rows += accent_rows(P.get('accent'), P.get('accent_why', ''), 'accent')
    cs = P.get('concepts')
    if not isinstance(cs, list) or not 1 <= len(cs) <= MAX_CONCEPTS: return rows + [('FAIL', 'plan', f'"concepts" is a list of 1-{MAX_CONCEPTS} (YouTube compares at most three thumbnails of one video)')], P
    slugs = [c['slug'] for c in cs if isinstance(c, dict) and isinstance(c.get('slug'), str)]
    for s in sorted({s for s in slugs if slugs.count(s) > 1}, key=str): rows.append(('FAIL', 'plan', f'slug {s} is used twice'))
    heads = [norm(str(c.get('headline', ''))) for c in cs if isinstance(c, dict)]
    for h in sorted({h for h in heads if h and heads.count(h) > 1}): rows.append(('FAIL', 'plan', f'two concepts have the headline "{h}": alternatives differ'))
    for n, c in enumerate(cs, 1): rows += concept_rows(c, by_id, keys, n)
    return rows, P

def cmd_brief(job):
    J, C, by_id, script, v = load(job)
    keys = sentence_keys(script)
    shorts = read_json(os.path.join(J, 'shorts', 'plan.json'), {}) or {}
    print(f'# Thumbnail brief: {job}\n\n{script.get("title", "")}\nverification: {v["why"]}' + (' (legacy: previews only until a current PASS)' if v['status'] == 'legacy' else ''))
    print(f'paper colour: {shorts.get("accent")} (from shorts/plan.json: use it, one colour per paper)' if shorts.get('accent') else 'paper colour: not chosen yet (references/shorts.md, "The colour")')
    print('\n## Claims the words may rest on (said in the verified video; opinions left out)\n')
    for c in usable(C, keys):
        used = [u for u in c.get('used_in', []) if u in keys]
        ns = sorted(evidence_numbers(c))
        print(f'- {c["id"]} ({c.get("kind")}){" numbers " + ", ".join(ns[:8]) if ns else ""}: {source_copy(c)[:220]}')
        print(f'    said in {used[0]}: "{keys[used[0]][:140]}"' + (f' (+{len(used) - 1} more)' if len(used) > 1 else ''))
        if rules.conditions_of(c): print(f'    conditions: {"; ".join(rules.conditions_of(c))}')
    print(f'''
## Rules
- 2-4 words a glance takes in, resting on 1-{MAX_CLAIMS} of these claims; "source" is the sentence of the video they come from.
- A number only from a cited claim, with its "up to" / "on average" / "at most"; no best, first, beats, SOTA, insane,
  breakthrough unless a cited claim says it. The words promise what the video delivers, no more.
- One picture: a single strong visual metaphor of the paper's idea, drawn as a vector scene (scene.items) and/or local
  artwork. Not a screenshot of the video, not a chart of results, nothing that looks like model output or data.
- The tag names the paper (short name + arXiv id); the words are separate from it. Branding is optional.

## plan.json ({J}/thumbnails/plan.json, the only file planning writes)

{{ "job": "{job}", "accent": "#rrggbb", "accent_why": "where the colour comes from",
  "concepts": [ {{ "slug": "short-slug", "hook": "why someone who sees it in a feed would click",
      "headline": "TWO TO FOUR WORDS", "emphasis": 3, "claims": ["<claim id>"], "source": "<scene id>.<n>",
      "metaphor": "the one picture that carries the idea", "why": "optional" }} ] }}

1-{MAX_CONCEPTS} concepts (YouTube's Test & Compare takes up to three for one video). Then: p2v thumbnail {job} --plan''')
    return 4

def cmd_plan(job):
    J, C, by_id, script, v = load(job)
    f = os.path.join(J, 'thumbnails', 'plan.json')
    if not os.path.exists(f):
        cmd_brief(job); print(f'\nNo plan yet. Write {f}, then run: p2v thumbnail {job} --plan'); return 4
    rows, P = plan_rows(job, J, C, by_id, script)
    rows = verification_rows(v) + rows
    say(rows)
    if fails(rows): print(f'\nplan: FAIL {len(fails(rows))}'); return 1
    keys = sentence_keys(script)
    print(f'\nplan: {len(P["concepts"])} concept(s), accent {P["accent"]}')
    for c in P['concepts']:
        print(f'\n[{c["slug"]}] {c["headline"]}\n  hook:     {c["hook"]}\n  metaphor: {c["metaphor"]}\n  source:   {c["source"]} "{keys[c["source"]][:120]}"')
        for i in c['claims']: print(f'  {i}: {source_copy(by_id[i])[:160]}')
    print(f'\nBuild one: p2v thumbnail {job} <slug>')
    return 0


# ---------- one thumbnail ----------
def cmd_new(job, slug):
    J, C, by_id, script, v = load(job); T = thumb_dir(J, slug)
    if not os.path.isfile(os.path.join(J, 'thumbnails', 'plan.json')): die(f'no {job}/thumbnails/plan.json. Run: p2v thumbnail {job} --plan')
    rows, P = plan_rows(job, J, C, by_id, script)
    if fails(rows): say(fails(rows)); die(f'the plan does not pass its check: p2v thumbnail {job} --plan', 1)
    c = next((c for c in P.get('concepts', []) if isinstance(c, dict) and c.get('slug') == slug), None)
    if not c: die(f'"{slug}" is not a concept of {job}/thumbnails/plan.json')
    a, p = arxiv_of(script, C)
    name = str(script.get('title', '') or job).split(':')[0].strip()[:40]
    doc = {'job': job, 'arxiv': a or p, 'slug': slug, 'tag': f'{name} · arXiv {a or p}' if (a or p) else name,
           'headline': c.get('headline', ''), 'emphasis': c.get('emphasis'), 'claims': c.get('claims', []), 'source': c.get('source', ''),
           'accent': P.get('accent', ''), 'metaphor': c.get('metaphor', ''),
           'illustration': 'say what the picture shows, and that it is an illustration, not paper data',
           'brand': False, 'art': None, 'scene': {'bg': None, 'items': []}}
    os.makedirs(T, exist_ok=True)
    f = os.path.join(T, 'thumb.json')
    try:
        with open(f, 'x', encoding='utf-8') as fh: json.dump(doc, fh, indent=1, ensure_ascii=False); fh.write('\n')
    except FileExistsError: die(f'{f} exists already: it is not overwritten', 1)
    print(f'created {f} from the plan.\nDraw the picture ({c.get("metaphor", "the metaphor")}) as scene.items (references/thumbnails.md) or give local artwork in "art";\n'
          f'check the tag and the illustration note, then run: p2v thumbnail {job} {slug}')
    return 4

def check(job, slug):
    """(rows, render input or None)."""
    J, C, by_id, script, v = load(job); T = thumb_dir(J, slug)
    doc = read_json(os.path.join(T, 'thumb.json'))
    if not isinstance(doc, dict): return [('FAIL', 'thumb.json', f'{T}/thumb.json is missing or not a JSON object')], None
    rows = verification_rows(v)
    plan_checks, P = plan_rows(job, J, C, by_id, script)
    if fails(plan_checks): return rows + plan_checks, None
    if not any(isinstance(c, dict) and c.get('slug') == slug for c in P.get('concepts', [])): rows.append(('FAIL', 'plan', f'"{slug}" is not a concept of {job}/thumbnails/plan.json'))
    extra = set(doc) - TOP_KEYS
    if extra: rows.append(('FAIL', 'thumb.json', f'unknown field(s) {sorted(extra)}: thumb.json is data with known fields (references/thumbnails.md)'))
    keys = sentence_keys(script); a, p = arxiv_of(script, C)
    ids = [i for i in doc.get('claims', []) if isinstance(i, str)] if isinstance(doc.get('claims'), list) else []
    rows += identity_rows(doc, job, slug, script, C)
    rows += tag_rows(doc.get('tag'), job, a or p, names_of(J, script, C))
    rows += claim_rows(doc.get('claims'), doc.get('source'), by_id, keys)
    rows += headline_rows(doc.get('headline'), ids, by_id, doc.get('emphasis'))
    rows += accent_rows(doc.get('accent'), None, 'accent')
    if P.get('accent') and doc.get('accent') != P.get('accent'): rows.append(('FAIL', 'accent', f'accent {doc.get("accent")} is not the plan\'s {P.get("accent")}: one colour per paper'))
    for f in ('metaphor', 'illustration'):
        if not isinstance(doc.get(f), str) or len(doc[f].split()) < 3 or doc[f].startswith('say what the picture'): rows.append(('FAIL', f, f'"{f}" is missing: a few words for the reviewer' + (' (what the picture shows; "illustration, not paper data")' if f == 'illustration' else '')))
    ar, art = art_rows(T, doc.get('art')); rows += ar
    rows += scene_rows(doc.get('scene'), art is not None)
    br, brand = brand_rows(doc.get('brand')); rows += br
    if fails(rows): return rows, None
    h = inputs_hash(J, T, doc, by_id, art, brand)
    spec = {'job': job, 'slug': slug, 'hash': h, 'verification': v['status'], 'tag': doc['tag'], 'headline': ' '.join(doc['headline'].split()),
            'emphasis': doc.get('emphasis'), 'accent': doc['accent'].lower(), 'scene': {'bg': (doc.get('scene') or {}).get('bg'), 'items': (doc.get('scene') or {}).get('items', [])},
            'art': {k: art[k] for k in ('path', 'fit')} if art else None, 'brand': {'name': brand['name'], 'logo': brand['logo']} if brand else None}
    return rows, spec

def inputs_hash(J, T, doc, by_id, art, brand):
    """12 hex characters naming what a reviewer judged: thumb.json, the cited claims, the job's files as verified
    (review.digest), the artwork, the channel's mark when it is drawn, and the renderer (layout, fonts)."""
    hs = hashlib.sha256()
    def add(name, data): hs.update(name.encode() + b'\n'); hs.update(data if isinstance(data, bytes) else data.encode())
    add('thumb.json', open(os.path.join(T, 'thumb.json'), 'rb').read())
    for i in sorted(set(doc.get('claims', []))): add(f'claim {i}', json.dumps(by_id.get(i), sort_keys=True))
    add('job', review.digest(J))
    # An old preview or approval cannot become current just because verification was renewed.
    for name in ('VERIFY.md', 'REVIEW.md'):
        path = os.path.join(J, name)
        if os.path.isfile(path):
            with open(path, 'rb') as fh: add(name, fh.read())
    if art: add('art', open(art['path'], 'rb').read())
    if brand:
        add('brand.json', json.dumps({k: brand['doc'].get(k) for k in ('name', 'logo')}, sort_keys=True))
        if brand['logo']: add('logo', open(brand['logo'], 'rb').read())
    for f in RENDERER: add(f, open(os.path.join(ROOT, f), 'rb').read())
    return hs.hexdigest()[:12]

def cmd_check(job, slug, emit=False):
    rows, spec = check(job, slug)
    out = sys.stderr if emit else sys.stdout
    say(rows, out)
    nf = len(fails(rows))
    print(f'\n{job}/thumbnails/{slug}: FAIL {nf}, REVIEW {sum(r[0] == "REVIEW" for r in rows)}' + (f', inputs {spec["hash"]}' if spec else ''), file=out)
    if nf: return 1
    if emit: print(json.dumps(spec))
    return 0


# ---------- review ----------
def sha12(f):
    with open(f, 'rb') as fh: return hashlib.sha256(fh.read()).hexdigest()[:12]

def review_state(T, h, image, v):
    """{'status': none | stale | incomplete | changes | rejected | legacy | approved, 'why'}"""
    path = os.path.join(T, 'REVIEW.md')
    if os.path.islink(path): return {'status': 'incomplete', 'why': 'REVIEW.md must be a regular file, not a link'}
    text = review.last_round(read(path))
    # Do not inherit any field from an earlier round, join lines across an empty field,
    # or interpret the template's list of possible decisions as an approval.
    fields = {}
    for line in text.splitlines():
        key, sep, value = line.partition(':')
        key = key.strip().lower()
        if not sep or key not in ('thumbnail', 'reviewer', 'inputs', 'image'): continue
        if key in fields: return {'status': 'incomplete', 'why': f'REVIEW.md repeats {key}: in one round'}
        fields[key] = value.strip()
    verdict = fields.get('thumbnail', '').upper()
    if not verdict: return {'status': 'none', 'why': 'no thumbnail: decision in the latest round of REVIEW.md'}
    if verdict not in ('APPROVED', 'CHANGES', 'REJECTED'):
        return {'status': 'incomplete', 'why': 'choose exactly one thumbnail: decision'}
    seen, img = fields.get('inputs'), fields.get('image')
    if seen != h: return {'status': 'stale', 'why': f'REVIEW.md covers inputs {seen}, the thumbnail is now {h} (words, claims, picture, layout or the job changed)'}
    if img != image: return {'status': 'stale', 'why': f'REVIEW.md covers image {img}, the preview is {image}'}
    if not fields.get('reviewer') or fields['reviewer'].startswith('<'):
        return {'status': 'incomplete', 'why': 'REVIEW.md needs a named reviewer: in this round'}
    if verdict == 'CHANGES': return {'status': 'changes', 'why': 'REVIEW.md asks for changes'}
    if verdict == 'REJECTED': return {'status': 'rejected', 'why': 'REVIEW.md rejects this thumbnail'}
    rows = {}
    for row in review.table_rows(text):
        key = row[0].lower()
        if key not in REVIEW_ITEMS: continue
        if key in rows: return {'status': 'incomplete', 'why': f'REVIEW.md has duplicate rows for {key}'}
        rows[key] = row
    missing = [i for i in REVIEW_ITEMS if i not in rows]
    if missing: return {'status': 'incomplete', 'why': f'REVIEW.md says APPROVED but has no row for: {", ".join(missing)}'}
    bad = [i for i in REVIEW_ITEMS if len(rows[i]) < 2 or rows[i][1].strip().lower() != 'ok']
    if bad: return {'status': 'incomplete', 'why': f'REVIEW.md says APPROVED but these rows are not "ok": {", ".join(bad)}'}
    if v['status'] != 'pass': return {'status': 'legacy', 'why': f'REVIEW.md approves this image, but the job\'s verification is {v["status"]} ({v["why"]}): an approved thumbnail needs a current PASS'}
    return {'status': 'approved', 'why': f'REVIEW.md: APPROVED for inputs {h}, image {image}'}

def attribution(doc, spec, art_rows_):
    lines = [f'- metaphor: {doc.get("metaphor")}', f'- illustration note: {doc.get("illustration")}',
             f'- vector scene: {len((doc.get("scene") or {}).get("items", []))} primitive(s) from thumb.json, drawn locally for this paper (no remote assets, no model)']
    art = doc.get('art')
    if art: lines.append(f'- artwork: {art.get("file")} ({art.get("fit", "contain")}), credit: {art.get("credit")}; license: {art.get("license")}; '
                         + (f'generated with {art.get("tool")}' if art.get('generated') else 'not generated by a model'))
    else: lines.append('- artwork: none')
    lines.append(f'- channel mark: {spec["brand"]["name"] or "logo only"}' if spec.get('brand') else '- channel mark: none')
    return lines

def cmd_review(job, slug, preview, expected_image=None):
    J, C, by_id, script, v = load(job); T = thumb_dir(J, slug)
    rows, spec = check(job, slug)
    if not spec: say(rows); return 1
    h = spec['hash']; B = os.path.join(T, 'build')
    require_local(preview, os.path.join(B, f'preview-{h}.jpg'), os.path.join(B, f'layout-{h}.json'), os.path.join(B, f'review-{h}.md'))
    if os.path.realpath(preview) != os.path.realpath(os.path.join(B, f'preview-{h}.jpg')) or not os.path.isfile(preview):
        die(f'{preview} is not the preview of inputs {h}', 1)
    image = sha12(preview); doc = read_json(os.path.join(T, 'thumb.json'))
    if expected_image is not None and image != expected_image: die('preview changed during review, not approved', 1)
    layout = read_json(os.path.join(B, f'layout-{h}.json'), {}) or {}
    keys = sentence_keys(script)
    src = [f'| {i} | {by_id[i].get("kind")} | {review.cell(source_copy(by_id[i]))} | '
           f'{review.cell("; ".join(rules.conditions_of(by_id[i]) or [])) or "-"} | {", ".join(u for u in by_id[i].get("used_in", []) if u in keys)} |' for i in doc['claims']]
    att = attribution(doc, spec, rows)
    hl = layout.get('headline', {})
    brief = [f'# Thumbnail review brief: {job}/thumbnails/{slug}', '',
             'PREVIEW ONLY. This brief is not an approval, and nothing is uploaded or published by p2v.', '',
             'You review a thumbnail you did not make. Read only the files below and write only ' + os.path.join(T, 'REVIEW.md') + '.', '',
             '## Look at', '',
             f'- {B}/preview-{h}.jpg: 1280x720, the file an approval releases (image {image})',
             f'- {B}/mobile-{h}.png: 320x180, its size in a phone\'s feed',
             f'- {B}/safe-{h}.jpg: cyan = the picture, yellow = text boxes, red = the duration badge zone (a badge and a progress bar drawn as YouTube does)',
             f'- {B}/layout-{h}.json: every string drawn, its size and box',
             f'- {T}/thumb.json, {J}/claims.json, {J}/script.json' + (f', {J}/paper/paper.txt' if os.path.exists(os.path.join(J, 'paper', 'paper.txt')) else ''), '',
             '## The job', '', f'- {review.cell(script.get("title", ""))}', f'- verification: {v["why"]}' + (' (legacy: this PASS does not name its inputs; approval waits for a current PASS)' if v['status'] == 'legacy' else ''), '',
             '## Words', '', f'- tag: "{doc["tag"]}"', f'- headline: "{spec["headline"]}"' + (f' (accent on "{spec["headline"].split()[spec["emphasis"]]}")' if spec['emphasis'] is not None else ''),
             f'- drawn at {hl.get("size", "?")} px on lines "{" / ".join(hl.get("lines", []))}" ({hl.get("mobile_px", "?")} px on the 320 px copy)', '',
             '## Source copy (what the words rest on)', '', '| claim | kind | source or calculation | conditions | said in |', '|---|---|---|---|---|', *src, '',
             f'- source sentence {doc["source"]}: "{review.cell(keys.get(doc["source"], ""))}"', '',
             '## Picture and attribution', '', *att, '',
             '## Rows found mechanically (rule on them in the rows below)', '', *([f'- {r[1]}: {r[2]}' for r in rows if r[0] == 'REVIEW'] or ['- none']), '',
             '## Rows of REVIEW.md (one each; "ok" or what to fix)', '',
             '| item | the question |', '|---|---|',
             '| identity | the tag names this paper (its name and arXiv id), and nothing names another |',
             '| headline | the words say what the cited claims say and no more: no stronger verb, no lost condition, no result the paper does not report |',
             '| source | each cited claim backs the words, and the source sentence is where the video says them |',
             '| numbers | every number is a cited claim\'s, unrounded and with its unit; no ratio or difference the paper does not give |',
             '| qualifiers | no absolute, superlative or hype word, unless it is the paper\'s own and keeps its condition |',
             '| picture | one strong metaphor of the idea; it does not read as a result, a chart, a screenshot or model output |',
             '| rights | artwork credit and license allow a public thumbnail; a generated picture names its tool; no third-party logo or likeness |',
             '| mobile | in the 320x180 copy the words read at a glance and the picture still says something |',
             '| badge | nothing to read under the red zone; the progress bar hides nothing needed |', '',
             '## Format of REVIEW.md', '', '```', f'# Thumbnail review: {job}/thumbnails/{slug}', 'reviewer: <model or name>, <date>', f'inputs: {h}', f'image: {image}', '',
             '| item | verdict | note |', '|---|---|---|', *[f'| {i} | ok / fix | ... |' for i in REVIEW_ITEMS], '',
             'thumbnail: APPROVED | CHANGES | REJECTED', '```', '',
             'Replace the placeholders and choose exactly one decision. APPROVED needs every row "ok".',
             'A later round appends "## Round N" with its own reviewer:, inputs:, image:, rows and thumbnail: decision.']
    os.makedirs(B, exist_ok=True)
    f = os.path.join(B, f'review-{h}.md')
    if not os.path.exists(f):
        with open(f, 'x', encoding='utf-8') as fh: fh.write('\n'.join(brief) + '\n')
    st = review_state(T, h, image, v)
    print('\n== review output (source copy and attribution)')
    print(f'words: tag "{doc["tag"]}", headline "{spec["headline"]}"')
    for i in doc['claims']: print(f'  {i}: "{review.cell(source_copy(by_id[i]))[:200]}"')
    print(f'  said in {doc["source"]}: "{keys.get(doc["source"], "")[:160]}"')
    for a in att: print(' ' + a)
    print(f'review brief: {f}')
    if st['status'] == 'approved': print(st['why']); return 0
    print(f'PREVIEW ONLY, not approved: {st["why"]}.')
    if st['status'] == 'legacy': return 5
    print(f'A reviewer who did not make it follows {f} and writes {T}/REVIEW.md with the lines\n  inputs: {h}\n  image: {image}\n  thumbnail: APPROVED\n'
          f'Then run: p2v thumbnail {job} {slug}')
    return 5


def main(a):
    usage = __doc__.split('\n\n')[1]
    if len(a) == 2 and a[0] == '--brief': return cmd_brief(a[1])
    if len(a) == 2 and a[0] == '--plan': return cmd_plan(a[1])
    if len(a) == 3 and a[0] == '--new': return cmd_new(a[1], a[2])
    if len(a) in (3, 4) and a[0] == '--check' and a[3:] in ([], ['--emit']): return cmd_check(a[1], a[2], emit=a[3:] == ['--emit'])
    if len(a) in (4, 5) and a[0] == '--review': return cmd_review(*a[1:])
    print(usage, file=sys.stderr); return 2

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
