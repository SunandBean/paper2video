#!/usr/bin/env python3
"""Checks for shorts (standard library only; pypdf for paper figures). A short is one angle on a job that already
passed verification: jobs/<id>/shorts/<slug>/ with its own script.json and scenes.js. It has no claims.json: it may
only use claims of the job's claims.json, and paper figures registered in the job's figures.json.

    python3 scripts/check_short.py <id>/shorts/<slug> [--strict]   full check (also: p2v check <id>/shorts/<slug>)
    python3 scripts/check_short.py --plan <id>                     check and print shorts/plan.json (writes nothing)
    python3 scripts/check_short.py --brief <id>                    what a planner needs: claims, figures, payoffs taken, schema
    python3 scripts/check_short.py --credits <id>/shorts/<slug>      write build/CREDITS.md (what a description must credit)
    python3 scripts/check_short.py --verify-brief <id>/shorts/<slug> <inputs hash>
                                                                   write build/VERIFY_brief.md for the verifier

script.json of a short (on top of the usual title, lang, tts, scenes):
    "format": { "w": 1080, "h": 1920, "fps": 30 },
    "short": { "rev": 2,                                                 optional: the MP4 is named ...-r2 (keeps the earlier one)
               "payoff": "reward.0", "payoff_claims": ["c12"],           the sentence with the headline number, and its claims
               "claims": { "hook.0": ["c01"], "reward.0": ["c12", "c14"] },   claim ids per sentence (<scene id>.<index>)
               "figures": { "hook.0": ["stop-base", "stop-ours"] },      paper figures per sentence (ids of figures.json)
               "allow_numbers": ["2610.30340"] }                         keys of the job's allow_numbers it shows

figures.json of the job (written when a short reuses a paper figure; `p2v figures <id>` takes the images out):
    { "paper": "2610.35607", "credit": "K. Kim, arXiv 2610.35607",
      "figures": [ { "id": "stop-base", "figure": "Fig. 1", "page": 1, "object": 2231, "file": "paper/figures/p01_obj2231.jpg",
                     "flip": "v", "panel": "where in the figure", "caption": "verbatim quote from paper.txt",
                     "shows": "what the image shows", "selected": true, "changes": "cropped", "note": "optional" } ] }

Rules (each one is a FAIL):
  * the job's VERIFY.md ends in `overall: PASS`, and the slug is an angle of shorts/plan.json with the same payoff_claims
  * 1080x1920 at 30 fps; 6-9 sentences; "rev", when given, is an integer >= 2
  * every claim id and every allow_numbers key exists in the job's claims.json; every figure id in its figures.json
  * every sentence but the last cites at least one claim or figure; the last one (the pointer to the full video) cites
    no claim, has no number, and contains the pointer phrase of its language ("full video"; Korean: "전체 영상",
    "풀영상" or "본편"); scenes.js uses shortEndCard
  * the hook: the first sentence has at most 10 words (the first two seconds belong to the picture), cites a claim or
    a figure, and any number in it comes from its own claims. It needs no number: the number is the payoff
  * the payoff: `short.payoff` names a sentence that is neither the first nor the last; it has a number, and its
    numbers all come from payoff_claims (or are allow_numbers names such as H100), which are listed for that sentence
  * no other short of the job pays off with the same claim (or a claim derived from it) or the same number, or opens
    on the same figure
  * the hook is not a stock opener and is not the hook of another job with the numbers swapped
  * at most 3 shorts per job
  * paper figures: paper/meta.json allows figure reuse; the file holds exactly the image object of paper.pdf it names
    (a WARN if pypdf is missing); its caption quote is in paper.txt; scenes.js loads no image that is not a cited
    figure; and the scene that shows a figure also shows "paper Fig. N", "selected example" (unless "selected": false),
    the license and the change ("cropped")
  * every figure records what else is in the picture and under which terms (third_party); an open item is listed
    for the user, it does not fail
  * no text outside the safe area, and no empty frame above or below it (build/onscreen.json "violations" and "fill",
    written by preview and render): backgrounds, figures and animation fill the frame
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
KO_CHARS_PER_SECOND = 6.4 # Supertonic Korean at speed 1.0: characters without spaces, measured on the Korean fixtures (a small sample)
# What the last sentence must contain, by language: the pointer to the full video. Other languages are left to the verifier.
POINTER = {'en': ('full video',), 'ko': ('전체 영상', '풀영상', '풀 영상', '본편')}
LETTER_WEIGHT = 0.5       # a letter read on its own ("D P O", "G P T four") takes about half a word longer than a word
WORDS_PER_SECOND = 2.98   # Kokoro at speed 1.0 on short scripts: four shorts estimated at 2.67 (the long videos' rate) came out 5-12% shorter
MAX_HOOK_WORDS = 10       # about 3.5 s of speech: the first sentence rides on the picture, it does not explain
MIN_HOOK_DETAIL = 0.2     # share of frame 0 with clear local contrast: hook pictures measured 0.27-0.61, a backdrop with a few labels 0.08-0.12
MAX_FIRST_WORDS = 30      # words drawn in frame 0: more than this and the still of a feed is a page of text, not a picture
MAX_ENLARGE = 4.0         # a paper image drawn wider than this many times its stored width looks soft on a phone
MIN_FILL = 0.5            # smallest share of non-background pixels allowed above and below the safe area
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
    # " | " in a subtitle forces a caption break in a portrait job (engine/main.js); it is not part of the sentence
    return [(f"{s['id']}.{k}", re.sub(r'\s*\|\s*', ' ', pair[0]).strip(), pair[1]) for s in script.get('scenes', []) for k, pair in enumerate(s.get('s', []))]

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
    letters = sum(len(re.findall(r'(?<![A-Za-z])[A-Z](?![A-Za-z])', pair[1])) for s in sc for pair in s.get('s', []))
    speech = (words + LETTER_WEIGHT * letters) / WORDS_PER_SECOND
    if (script.get('lang') or 'en').lower() == 'ko':   # Korean is counted in characters: its words are too uneven in length
        speech = sum(len(re.sub(r'\s', '', pair[1])) for s in sc for pair in s.get('s', [])) / KO_CHARS_PER_SECOND
    gaps = sum(max(0, len(s.get('s', [])) - 1) for s in sc) * 0.35
    hold = (script.get('short') or {}).get('end_hold')
    hold = min(5.0, max(1.5, float(hold))) if isinstance(hold, (int, float)) and not isinstance(hold, bool) else 2.5
    edges = 0.9 + max(0, len(sc) - 2) * 0.9 + (0.3 + hold if len(sc) > 1 else 0)   # first scene, middle scenes, last scene
    return speech + gaps + edges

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

def vouched(ids, by_id):
    out = set()
    for i in ids: out |= claim_numbers(by_id.get(i, {}))
    return out

def hook_rows(hook_sub, hook_tts, claims, figures, by_id, tag, allowed=()):
    """The opening sentence: short, resting on a claim or a paper figure. It needs no number (the number is the
    payoff); one it does say comes from its own claims. Names with digits that the job allows may be said as well."""
    rows = []
    n = len(hook_sub.split())
    if not n: rows.append(('FAIL', tag, 'the first sentence is empty'))
    if n > MAX_HOOK_WORDS: rows.append(('FAIL', tag, f'the first sentence has {n} words; the hook is at most {MAX_HOOK_WORDS} (the first two seconds belong to the picture)'))
    if not claims and not figures: rows.append(('FAIL', tag, 'the first sentence cites no claim and no figure'))
    ok = vouched(claims, by_id)
    for x in sorted(said_numbers(hook_sub, hook_tts)):
        if x not in ok and x not in allowed and not small(x): rows.append(('FAIL', tag, f'hook number {x} is not in the claims cited for it {list(claims)}'))
    return rows

def payoff_rows(sub, tts, payoff_claims, by_id, tag, allowed=()):
    """The sentence that pays the hook off: it states a number, and payoff_claims vouch for every number in it."""
    rows = []
    if not [x for x in nums(sub) if not small(x)]: rows.append(('FAIL', tag, 'the payoff sentence has no number: it is the sentence that states the headline number'))
    if not payoff_claims: rows.append(('FAIL', tag, 'payoff_claims is empty')); return rows
    ok = vouched(payoff_claims, by_id)
    for x in sorted(said_numbers(sub, tts)):
        if x not in ok and x not in allowed and not small(x): rows.append(('FAIL', tag, f'payoff number {x} is not in payoff_claims {list(payoff_claims)}'))
    return rows

def allowed_numbers(doc, keys):
    out = set()
    for k in keys:
        if k in (doc.get('allow_numbers') or {}): out.update(nums(k) or [k])
    return out

def overlap_rows(a, b, by_id, tag):
    """a, b: {'name', 'claims' (payoff claims), 'payoff' (sentence), 'figures' (of the first sentence)}. Two shorts may
    not pay off with the same claim (or one derived from it) or the same number, or open on the same figure."""
    rows = []
    both = closure(a['claims'], by_id) & closure(b['claims'], by_id)
    if both: rows.append(('FAIL', tag, f'payoff overlaps with {b["name"]}: both rest on claim {sorted(both)}'))
    same = {n for n in set(nums(a['payoff'])) & set(nums(b['payoff'])) if not small(n)}
    if same: rows.append(('FAIL', tag, f'payoff overlaps with {b["name"]}: both state {sorted(same)}'))
    figs = set(a['figures']) & set(b['figures'])
    if figs: rows.append(('FAIL', tag, f'hook overlaps with {b["name"]}: both open on figure {sorted(figs)}'))
    return rows

def hook_of(name, script):
    """What overlap_rows needs from a short's script.json."""
    short, sent = script.get('short') or {}, sentences(script)
    by_key = {k: sub for k, sub, _ in sent}
    return {'name': name, 'claims': list(short.get('payoff_claims') or []), 'payoff': by_key.get(short.get('payoff'), ''),
            'figures': list((short.get('figures') or {}).get(sent[0][0], [])) if sent else []}

# ---------- the accent colour ----------
BG = (0x0b, 0x0f, 0x14)   # C.bg of engine/core.js
def _lum(rgb):
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(v / 255) for v in rgb); return 0.2126 * r + 0.7152 * g + 0.0722 * b

def accent_rows(value, why, tag):
    """One colour is chosen for the paper and written into the plan ("accent", with "accent_why") and into every short
    of it ("short": { "accent" }). It tints the backdrop and draws the paper's own bars and the payoff number, so it
    has to be a colour, readable on the dark background, and chosen: not the engine's default green, which is a
    company's brand colour and made every short look like that company's."""
    v = str(value or '').strip().lower()
    if not re.fullmatch(r'#[0-9a-f]{6}', v):
        return [('FAIL', tag, f'accent is {json.dumps(value)}; choose one colour for this paper as "#rrggbb" (from its own figures or its subject: references/shorts.md, "The colour")')]
    rgb = tuple(int(v[i:i + 2], 16) for i in (1, 3, 5)); rows = []
    contrast = (max(_lum(rgb), _lum(BG)) + 0.05) / (min(_lum(rgb), _lum(BG)) + 0.05)
    if contrast < 4.5: rows.append(('FAIL', tag, f'accent {v} is too dark: the payoff number is drawn in it on the dark background (contrast {contrast:.1f}, at least 4.5)'))
    if max(rgb) - min(rgb) < 70: rows.append(('FAIL', tag, f'accent {v} is nearly gray: it tints the backdrop and marks the paper\'s own bars, so it has to be a colour'))
    if max(abs(a - b) for a, b in zip(rgb, (0x76, 0xb9, 0x00))) <= 28: rows.append(('FAIL', tag, f'accent {v} is the engine\'s default green, a company\'s brand colour: choose a colour for this paper'))
    if why is not None and len(str(why).split()) < 3: rows.append(('FAIL', tag, '"accent_why" is missing: say in a few words where the colour comes from (the paper\'s figures, its subject)'))
    return rows


def load_job(job):
    P = os.path.join(JOBS, job)
    doc = read_json(os.path.join(P, 'claims.json'))
    if doc is None: sys.exit(f'{job}: no readable claims.json in {P}')
    return P, doc, {c.get('id'): c for c in doc.get('claims', []) if c.get('id')}

def gate_rows(P, job):
    v = verify_overall(os.path.join(P, 'VERIFY.md'))
    return [] if v == 'PASS' else [('FAIL', 'gate', f'{job}/VERIFY.md does not end in "overall: PASS" (found: {v or "no VERIFY.md or no overall line"}); shorts are only made from verified jobs')]


# ---------- paper figures ----------
def load_figures(P):
    """(figures.json document or None, {id: entry})."""
    doc = read_json(os.path.join(P, 'figures.json'))
    return doc, {f.get('id'): f for f in (doc or {}).get('figures', []) if isinstance(f, dict) and f.get('id')}

def reuse_rows(P, job, tag='figures'):
    meta = read_json(os.path.join(P, 'paper', 'meta.json'), {}) or {}
    reuse = str(meta.get('figure_reuse', ''))
    if reuse.startswith('allowed'): return []
    return [('FAIL', tag, f'{job}/paper/meta.json does not allow figure reuse (license: {meta.get("license", "unknown")}; figure_reuse: {reuse or "not recorded"}): draw your own visuals')]

IMAGE_LITERAL = re.compile(r"""(['"`])([^'"`\n]*\.(?:jpe?g|png))\1""", re.I)
def image_urls(js):
    """String literals in scenes code that name an image file (line comments are skipped)."""
    js = re.sub(r'(?m)(^|\s)//[^\n]*', r'\1', js)
    return sorted({m.group(2) for m in IMAGE_LITERAL.finditer(js)})

# License names a short has to show (the paper's, the narration voice's): the version in them is not a number of the paper.
LICENSE_NAME = re.compile(r'\b(?:Apache-2\.0|CC0 1\.0|CC BY(?:-(?:SA|NC|ND))* [1-4]\.0|MPL-2\.0|(?:A|L)?GPL-[23]\.0)(?![\w.])')

def on_screen_needs(fig, license_name):
    """What the scene that shows a figure must also show: its source, the license, the change, and the selection note."""
    return [f'paper {fig.get("figure", "")}', license_name, str(fig.get('changes') or 'cropped')] + ([] if fig.get('selected') is False else ['selected example'])

def third_party_rows(f, tag):
    """What else is in the picture. A paper's license covers what its authors made; a frame rendered in someone's
    simulator, an image from a dataset or the output of another model carries that party's terms too. Every figure
    records the answer in "third_party": { "status": "none" | "cleared" | "open", "what", "terms", "sources": [urls],
    "checked": "YYYY-MM-DD", "credit": the line that names the third party wherever the short is described,
    "open": what is still unverified }. "open" does not stop the build (nothing is published
    by it), but it is shown to the verifier and printed when the short is done: the user decides before publishing."""
    tp = f.get('third_party')
    if not isinstance(tp, dict) or tp.get('status') not in ('none', 'cleared', 'open'):
        return [('FAIL', tag, 'figures.json entry needs "third_party": { "status": "none" | "cleared" | "open", ... }: say what else is in the picture '
                 '(a simulator scene, a dataset image, another model\'s output) and what its terms are (references/shorts.md, "Paper figures")')]
    if tp['status'] == 'none':
        return [] if str(tp.get('what', '')).strip() else [('FAIL', tag, 'third_party status "none" needs "what": one line saying why nothing in the picture is someone else\'s')]
    miss = [k for k in ('what', 'terms', 'checked', 'credit') if not str(tp.get(k, '')).strip()] + ([] if isinstance(tp.get('sources'), list) and tp['sources'] else ['sources'])
    if tp['status'] == 'open' and not str(tp.get('open', '')).strip(): miss.append('open')
    if miss: return [('FAIL', tag, f'third_party (status "{tp["status"]}") needs {miss}')]
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(tp['checked'])): return [('FAIL', tag, 'third_party "checked" must be a date (YYYY-MM-DD)')]
    if tp['status'] == 'open': return [('REVIEW', tag, f'third-party content not cleared, tell the user before this short is published: {str(tp["open"])[:200]}')]
    return []

def figure_rows(P, job, S, script, on):
    """(rows, allow_numbers) for the paper figures a short cites. The numbers of their labels ("Fig. 11") and of the
    license name ("CC BY 4.0") are allowed, because the scene has to show both."""
    short, sent = script.get('short') or {}, sentences(script)
    keys = [k for k, _, _ in sent]
    fmap = short.get('figures') or {}
    rows, allow = [], {}
    doc, by_id = load_figures(P)
    for k in fmap:
        if k not in keys: rows.append(('FAIL', k, 'short.figures names a sentence that is not in the script'))
    cited = sorted({i for ids in fmap.values() for i in ids})
    known = {i: by_id[i] for i in cited if i in by_id}
    files = {str(f.get('file', '')) for f in known.values()}
    js = ''.join(open(os.path.join(S, f), encoding='utf-8').read() for f in sorted(os.listdir(S)) if f.endswith('.js'))
    for u in image_urls(js):
        if u.startswith('/jobs/'): ok = u.startswith(f'/jobs/{job}/') and u[len(f'/jobs/{job}/'):] in files
        else: ok = '/' not in u and u in {os.path.basename(f) for f in files}   # a file name joined to a base folder
        if not ok: rows.append(('FAIL', 'figures', f'scenes.js loads "{u}", which is not the file of a figure this short cites (register it in {job}/figures.json and cite it in short.figures)'))
    if not cited: return rows, allow
    rows += reuse_rows(P, job)
    meta = read_json(os.path.join(P, 'paper', 'meta.json'), {}) or {}
    for n in nums(str(meta.get('license', ''))): allow[n] = 'license name, required on screen with a paper figure'
    txt = os.path.join(P, 'paper', 'paper.txt')
    paper = norm(open(txt, encoding='utf-8').read()) if os.path.isfile(txt) else ''
    reader, figtool, why = None, None, ''
    try:
        import figures as figtool
        reader = figtool.open_pdf(os.path.join(P, 'paper', 'paper.pdf'))
    except ImportError: why = 'pypdf is not installed (run: p2v setup)'
    except Exception as e: why = f'cannot read {job}/paper/paper.pdf ({e})'   # noqa: BLE001  missing or broken PDF
    if why: rows.append(('WARN' if 'pypdf' in why else 'FAIL', 'figures', f'figure files were not compared with the PDF: {why}'))
    for i in cited:
        tag, f = f'fig {i}', by_id.get(i)
        if f is None:
            rows.append(('FAIL', tag, f'figure {i} is not in {job}/figures.json' if doc is not None else f'figure {i} is cited but {job}/figures.json does not exist')); continue
        vector = f.get('rect') is not None and f.get('object') is None   # a region of the page rendered by poppler, not a stored image
        miss = [x for x in ('figure', 'page', 'rect' if vector else 'object', 'file', 'caption', 'shows') if f.get(x) in (None, '')]
        if miss: rows.append(('FAIL', tag, f'figures.json entry needs {miss}')); continue
        rows += third_party_rows(f, tag)
        for n in nums(str(f['figure'])): allow[n] = 'paper figure number'
        rel = str(f['file']); path = os.path.normpath(os.path.join(P, rel))
        if os.path.isabs(rel) or not path.startswith(os.path.join(os.path.normpath(P), '')): rows.append(('FAIL', tag, f'file "{rel}" is outside the job folder')); continue
        if not os.path.isfile(path): rows.append(('FAIL', tag, f'file {rel} does not exist (run: p2v figures {job} --page {f["page"]})')); continue
        # scenes use a figure by its id (loadFigures() of engine/templates_vertical.js) or load its file by name
        if os.path.basename(rel) not in js and not re.search(rf'''['"`]{re.escape(i)}['"`]''', js):
            rows.append(('FAIL', tag, f'cited, but scenes.js does not use it (loadFigures()["{i}"], or its file {os.path.basename(rel)})'))
        if vector and figtool is not None:
            # the same region rendered again: equal pixels with the same poppler; another version may anti-alias
            # differently, so then the verifier compares the picture with the PDF page (verification.md S7)
            data, ver = figtool.rect_bytes(os.path.join(P, 'paper', 'paper.pdf'), f['page'], f['rect'], f.get('dpi', 300))
            with open(path, 'rb') as fh: have = fh.read()
            where = f'region {f["rect"]} of page {f["page"]} of paper.pdf at {f.get("dpi", 300)} dpi'
            if data is None: rows.append(('REVIEW', tag, f'{rel} was not compared with the PDF ({ver}): the verifier compares it with page {f["page"]}'))
            elif figtool.same_image(have, data): rows.append(('PASS', tag, f'{rel} is {where}, unchanged'))
            elif str(f.get('poppler', '')) == ver: rows.append(('FAIL', tag, f'{rel} differs from {where} rendered again with the same poppler ({ver}): a short shows the paper\'s figure as the PDF draws it'))
            else: rows.append(('REVIEW', tag, f'{rel} differs from {where} as poppler {ver} renders it (the entry says poppler "{f.get("poppler", "")}"): the verifier compares it with page {f["page"]}'))
        elif reader is not None:
            data, ext = figtool.image_bytes(reader, f['page'], f['object'])
            with open(path, 'rb') as fh: have = fh.read()
            if data is None: rows.append(('FAIL', tag, ext))
            elif figtool.same_image(have, data): rows.append(('PASS', tag, f'{rel} is image object {f["object"]} on page {f["page"]} of paper.pdf, unchanged'))
            else: rows.append(('FAIL', tag, f'{rel} differs from image object {f["object"]} on page {f["page"]} of paper.pdf: a short shows the paper\'s image as stored (crop and zoom happen on screen)'))
        q = norm(str(f['caption']))
        if len(q) < 8 or q not in paper: rows.append(('FAIL', tag, f'caption quote NOT found in paper.txt: "{str(f["caption"])[:90]}"'))
    # the scene that shows a figure also shows where it is from
    scene_text = on.get('scene_text')
    if isinstance(scene_text, dict):
        scene = lambda k: k.rsplit('.', 1)[0]
        for sid in dict.fromkeys(scene(k) for k in keys if fmap.get(k)):
            text = norm(' '.join(str(x) for x in scene_text.get(sid, [])))
            for i in sorted({i for k in keys if scene(k) == sid for i in fmap.get(k, []) if i in known}):
                miss = [x for x in on_screen_needs(known[i], str(meta.get('license', ''))) if not x.strip() or norm(x) not in text]
                if miss: rows.append(('FAIL', f'fig {i}', f'scene "{sid}" shows this figure without {miss} on screen (its source, the license, the change, and that the example was selected)'))
    # a small panel blown up to the frame width is soft: the verifier judges on the sheet whether it still reads
    for i, v in sorted((on.get('figure_scale') or {}).items()):
        if i in known and isinstance(v, dict) and isinstance(v.get('scale'), (int, float)) and v['scale'] > MAX_ENLARGE:
            rows.append(('REVIEW', f'fig {i}', f'drawn {v["scale"]:.1f} times its stored size ({v.get("stored")} px wide in the PDF, {v.get("drawn")} px on screen; over {MAX_ENLARGE:.0f} times looks soft on a phone): '
                         'prefer a larger panel of the paper or a lower zoom, or let the verifier confirm on the sheet that it still reads'))
    # a figure that opens the short: frame 0 is the still a feed shows, so it already carries the source and the license
    first = on.get('first_frame')
    if isinstance(first, list) and keys and fmap.get(keys[0]):
        text = norm(' '.join(str(x) for x in first))
        for i in sorted(i for i in fmap[keys[0]] if i in known):
            miss = [x for x in on_screen_needs(known[i], str(meta.get('license', ''))) if x.strip() and norm(x) not in text]
            if miss: rows.append(('FAIL', f'fig {i}', f'the first frame shows this figure without {miss}: a feed shows frame 0 as the still, so the note and the credit are drawn at full strength from the start (no fade-in)'))
            else: rows.append(('PASS', f'fig {i}', 'the first frame carries its source, license, change and selection note'))
    return rows, allow

def fill_rows(on, ref=''):
    """The full-bleed audit of the last preview or render: no empty band above or below the safe area."""
    rows, fill = [], on.get('fill')
    if not isinstance(fill, dict): return rows
    when = f' Measured by the {on.get("mode", "preview")} of {str(on.get("at", ""))[:16].replace("T", " ")} UTC; `p2v preview {ref}` measures again.' if ref else ''
    for region, where in (('top', 'above the safe area (y < 288)'), ('bottom', 'below the safe area (y > 1440)')):
        r = fill.get(region) or {}
        if isinstance(r.get('min'), (int, float)) and r['min'] < MIN_FILL:
            rows.append(('FAIL', 'full bleed', f'the frame {where} is only {r["min"] * 100:.0f}% filled at {r.get("at", "?")} s (minimum {MIN_FILL * 100:.0f}%): '
                         'the rest is the flat background colour with no picture on it. Backgrounds, figures and animation must fill the frame '
                         '(a paper image drawn with place() counts in full, however dark); only text stays in the safe area.' + when))
    return rows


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
    rev = short.get('rev')
    if rev is not None and not (isinstance(rev, int) and not isinstance(rev, bool) and rev >= 2):
        rows.append(('FAIL', 'rev', f'short.rev is {json.dumps(rev)}; a revision is an integer >= 2 (leave it out for the first version)'))
    hold = short.get('end_hold')
    if hold is not None and not (isinstance(hold, (int, float)) and not isinstance(hold, bool) and 1.5 <= hold <= 5):
        rows.append(('FAIL', 'end card', f'short.end_hold is {json.dumps(hold)}; it is the seconds the end card stays after the last word, 1.5 to 5 (default 2.5)'))
    cover = short.get('cover')
    if cover is not None and not (isinstance(cover, (int, float)) and not isinstance(cover, bool) and 0 <= cover < MAX_SECONDS):
        rows.append(('FAIL', 'cover', f'short.cover is {json.dumps(cover)}; it is the time in seconds of the frame written to build/cover.jpg (default 0)'))
    sent = sentences(script); keys = [k for k, _, _ in sent]
    if not MIN_SENTENCES <= len(sent) <= MAX_SENTENCES:
        rows.append(('FAIL', 'length', f'{len(sent)} sentences; a short has {MIN_SENTENCES}-{MAX_SENTENCES} (45-60 s)'))
    cmap, fmap = short.get('claims') or {}, short.get('figures') or {}
    for k in cmap:
        if k not in keys: rows.append(('FAIL', k, 'short.claims names a sentence that is not in the script'))
    for k, ids in cmap.items():
        for i in ids:
            if i not in by_id: rows.append(('FAIL', k, f'claim {i} is not in {job}/claims.json: a short only uses claims the job already has'))
    for k, sub, tts in sent[:-1]:
        if not cmap.get(k) and not fmap.get(k): rows.append(('FAIL', k, 'sentence cites no claim (short.claims) and no figure (short.figures): every statement of a short rests on a claim of the job or on a paper figure'))
    if sent:
        k, sub, tts = sent[-1]
        if cmap.get(k): rows.append(('FAIL', k, 'the last sentence points to the full video and cites no claim'))
        if said_numbers(sub, tts): rows.append(('FAIL', k, 'the last sentence points to the full video and has no number'))
        want = POINTER.get((script.get('lang') or 'en').lower())
        if want and not any(w in sub.lower() for w in want):
            rows.append(('FAIL', k, 'the last sentence must point to the full video (say ' + ' or '.join(f'"{w}"' for w in want) + ')'))
        elif not want: rows.append(('INFO', k, f'no pointer phrase is known for lang "{script.get("lang")}": the verifier checks that the last sentence points to the full video'))
    js = ''.join(open(os.path.join(S, f), encoding='utf-8').read() for f in sorted(os.listdir(S)) if f.endswith('.js'))
    if 'shortEndCard' not in js: rows.append(('FAIL', 'end card', 'scenes.js does not use shortEndCard for the last scene'))
    allowed = allowed_numbers(doc, short.get('allow_numbers') or [])
    # the hook (first sentence) and the payoff (the sentence with the number)
    if sent:
        k0, sub0, tts0 = sent[0]
        rows += hook_rows(sub0, tts0, [i for i in cmap.get(k0, []) if i in by_id], fmap.get(k0, []), by_id, k0, allowed)
        rows += hook_style(sub0, job, k0)
    payoff, payoff_claims = short.get('payoff'), list(short.get('payoff_claims') or [])
    if payoff not in keys: rows.append(('FAIL', 'payoff', f'short.payoff is {json.dumps(payoff)}; it names the sentence that states the headline number (one of {keys[1:-1]})'))
    elif payoff in (keys[0], keys[-1]): rows.append(('FAIL', 'payoff', f'short.payoff is the {"first" if payoff == keys[0] else "last"} sentence; the number comes after the hook and before the pointer to the full video'))
    else:
        _, psub, ptts = next(x for x in sent if x[0] == payoff)
        rows += payoff_rows(psub, ptts, payoff_claims, by_id, payoff, allowed)
        for i in payoff_claims:
            if i not in (cmap.get(payoff) or []): rows.append(('FAIL', payoff, f'payoff claim {i} is not listed for {payoff} in short.claims'))
    # the plan this angle came from
    plan = read_json(os.path.join(P, 'shorts', 'plan.json'))
    angle = next((a for a in (plan or {}).get('angles', []) if a.get('slug') == slug), None)
    if angle is None: rows.append(('FAIL', 'plan', f'{slug} is not an angle of shorts/plan.json (run: p2v short {job} --plan)'))
    elif sorted(angle.get('payoff_claims') or []) != sorted(payoff_claims):
        rows.append(('FAIL', 'plan', f'payoff_claims {payoff_claims} differ from the plan\'s {angle.get("payoff_claims")}'))
    # the paper's colour: chosen in the plan, the same in every short of the job
    arows = accent_rows(short.get('accent'), None, 'accent'); rows += arows
    if not arows and plan and str(plan.get('accent', '')).strip().lower() != str(short.get('accent')).strip().lower():
        rows.append(('FAIL', 'accent', f'short.accent {short.get("accent")} differs from the plan\'s {plan.get("accent")}: the shorts of one paper share its colour'))
    # the other shorts of this job
    others = [d for d in sorted(os.listdir(os.path.join(P, 'shorts'))) if d != slug and os.path.isfile(os.path.join(P, 'shorts', d, 'script.json'))]
    if len(others) + 1 > MAX_SHORTS: rows.append(('FAIL', 'count', f'{job} already has {len(others)} shorts ({", ".join(others)}); the limit is {MAX_SHORTS} per paper'))
    for d in others:
        o = read_json(os.path.join(P, 'shorts', d, 'script.json'), {}) or {}
        if sent and sentences(o): rows += overlap_rows(hook_of(slug, script), hook_of(d, o), by_id, payoff if payoff in keys else 'payoff')
    # the text and full-bleed audits of the last preview or render, and the paper figures
    on = read_json(os.path.join(S, 'build', 'onscreen.json'), {}) or {}
    frows, fallow = figure_rows(P, job, S, script, on)
    rows += frows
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
    for n, why in fallow.items(): allow.setdefault(n, why)
    for name in sorted(set(LICENSE_NAME.findall(js))):
        for n in nums(name): allow.setdefault(n, f'license name "{name}" in scenes.js')
    # A name with a digit in it (T4, A100, GPT-2) that the short uses and that stands word for word in the source of a
    # claim it cites is that claim's own wording, not a new number.
    said = ' '.join(f'{sub} {tts}' for _, sub, tts in sent) + ' ' + js
    for c in claims:
        for tok in set(re.findall(r'\b[A-Za-z]+-?\d+(?:\.\d+)?\b', f'{c.get("quote", "")} {c.get("text", "")} {c.get("row", "")}')):
            if c['used_in'] and re.search(rf'(?<![A-Za-z0-9]){re.escape(tok)}(?![A-Za-z0-9])', said):
                # the written name is no number for the check, but its spoken form is ("T four", "A one hundred")
                for n in re.findall(r'\d+(?:\.\d+)?', tok): allow.setdefault(n, f'name "{tok}" in the source of {c["id"]}')
    for v in on.get('violations') or []:
        rows.append(('FAIL', 'safe area', f'"{v.get("text", "")[:50]}" ({v.get("scene")}) is drawn {v.get("over")} px outside the safe area'))
    rows += fill_rows(on, f'{job}/shorts/{slug}')
    d0 = (on.get('fill') or {}).get('detail0') if isinstance(on.get('fill'), dict) else None
    opens_on_figure = bool(sent and fmap.get(keys[0]))   # a paper figure in frame 0 is the picture; a plot on a calm plate measures low
    if isinstance(d0, (int, float)) and d0 < MIN_HOOK_DETAIL and not opens_on_figure:
        rows.append(('REVIEW', 'hook', f'frame 0 has little to look at: {d0 * 100:.0f}% of it shows any detail (hook pictures measure {MIN_HOOK_DETAIL * 100:.0f}% or more; a backdrop with a few labels about 10%). '
                     'The hook picture is on screen from the first frame; the verifier judges the first tile of the sheet'))
    if isinstance(on.get('first_frame'), list):
        n = sum(len(str(x).split()) for x in on['first_frame'])
        if n > MAX_FIRST_WORDS: rows.append(('REVIEW', 'hook', f'frame 0 draws {n} words (more than {MAX_FIRST_WORDS}): the still a feed shows should be a picture with a few labels, not text to read. The verifier judges it on the first tile of the sheet'))
    shown = norm(' '.join(it.get('text', '') for it in on.get('items', [])))
    for c in claims:
        lab = c.get('on_screen_label')
        if c.get('kind') in ('derived', 'opinion') and lab and c['used_in'] and on.get('items') and norm(lab) not in shown:
            rows.append(('REVIEW', c['id'], f'{c["kind"]} claim: its label "{lab}" is not on screen word for word; the verifier checks that it is marked'))
    est = estimate_seconds(script)
    rows.append(('INFO', 'length', f'{len(sent)} sentences; a rough estimate is {est:.0f} s (five shorts came out within 6% of it). Only the measured length counts ({MIN_SECONDS:.0f}-{MAX_SECONDS:.0f} s): aim the estimate at 50-56 s, run the build, then trim or add'))
    # one PASS row per rule of this file that held, so VERIFY_auto.md shows what was checked (verification.md, S1)
    bad = {r[1] for r in rows if r[0] == 'FAIL'}
    def held(tag, text, also=()):
        if tag not in bad and not bad & set(also): rows.append(('PASS', tag, text))
    held('gate', f'{job}/VERIFY.md ends in overall: PASS')
    held('format', '1080x1920 at 30 fps')
    held('length', f'{len(sent)} sentences ({MIN_SENTENCES}-{MAX_SENTENCES})')
    if sent:
        held(keys[0], f'first sentence: {len(sent[0][1].split())} words (at most {MAX_HOOK_WORDS}), cites a claim or figure, no stock opener')
        held('citations', 'every sentence but the last cites a claim or a figure; every cited id exists', also=keys[1:-1])
        held(keys[-1], 'last sentence: points to the full video, no claim, no number', also=('end card',))
    if payoff in keys: held(payoff, f'payoff sentence: its numbers come from payoff_claims {payoff_claims}; no other short of the job shares them or the opening figure', also=('payoff', 'plan', 'count'))
    if 'violations' in on: held('safe area', 'no text outside the safe area')
    if isinstance(on.get('fill'), dict): held('full bleed', f'frame filled above and below the safe area (lowest: top {on["fill"].get("top", {}).get("min")}, bottom {on["fill"].get("bottom", {}).get("min")}; minimum {MIN_FILL})')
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
    rows += accent_rows(plan.get('accent'), plan.get('accent_why', ''), 'accent')
    _, figs = load_figures(P)
    allowed = allowed_numbers(doc, list(doc.get('allow_numbers') or {}))
    seen, reuse_checked = set(), False
    for a in angles:
        slug = str(a.get('slug', '')); tag = slug or '?'
        if not re.fullmatch(SLUG, slug): rows.append(('FAIL', tag, 'slug must be lowercase letters, digits and dashes (at most 40)'))
        if slug in seen: rows.append(('FAIL', tag, 'slug is used twice'))
        seen.add(slug)
        ids, pc, hook, payoff = list(a.get('claims') or []), list(a.get('payoff_claims') or []), str(a.get('hook', '')), str(a.get('payoff', ''))
        afigs = list(a.get('figures') or [])
        for i in dict.fromkeys(ids + pc):
            if i not in by_id: rows.append(('FAIL', tag, f'claim {i} is not in {job}/claims.json'))
        for i in pc:
            if i not in ids: rows.append(('FAIL', tag, f'payoff claim {i} is not in the angle\'s claims'))
        for i in afigs:   # an angle may name a figure before it is registered: only the angle that gets built needs the entry
            if i not in figs: rows.append(('INFO', tag, f'figure {i} is not in {job}/figures.json yet: register it (with its third-party record) before building this angle'))
        if afigs and not reuse_checked: rows += reuse_rows(P, job, tag); reuse_checked = True
        if not str(a.get('visual', '')).strip(): rows.append(('FAIL', tag, '"visual" is empty: say what the first two seconds show (a paper figure with real results, or an original animation)'))
        rows += hook_rows(hook, hook, [i for i in ids if i in by_id], afigs, by_id, tag, allowed) + hook_style(hook, job, tag)
        rows += payoff_rows(payoff, payoff, pc, by_id, tag, allowed)
        est = a.get('est_seconds')
        if not isinstance(est, (int, float)) or not MIN_SECONDS <= est <= MAX_SECONDS:
            rows.append(('FAIL', tag, f'est_seconds {est!r} is outside {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f}'))
    side = lambda a: {'name': a.get('slug'), 'claims': a.get('payoff_claims') or [], 'payoff': str(a.get('payoff', '')), 'figures': a.get('figures') or []}
    for i, a in enumerate(angles):
        for b in angles[i + 1:]: rows += overlap_rows(side(a), side(b), by_id, str(a.get('slug')))
    return rows, angles

def cmd_plan(job):
    rows, angles = plan_rows(job)
    plan = read_json(os.path.join(JOBS, job, 'shorts', 'plan.json'), {}) or {}
    if plan.get('accent'): print(f"accent  {plan.get('accent')}  ({plan.get('accent_why', '')})\n")
    for a in angles:
        print(f"{a.get('slug')}\n  hook    {a.get('hook')}\n  visual  {a.get('visual')}" + (f"\n  figures {', '.join(a.get('figures') or [])}" if a.get('figures') else '')
              + f"\n  payoff  {a.get('payoff')}\n  payoff claims  {', '.join(a.get('payoff_claims') or [])}\n  claims  {', '.join(a.get('claims') or [])}"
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
    print('Write shorts/plan.json with 2-3 angles. One angle = one short: 6-9 sentences, 45-60 s, only claims from the list')
    print('below (no new numbers, no new claims), the last sentence points to the full video.')
    print('The hook is a picture, not a number: the first two seconds show a paper figure with real results or an original')
    print(f'animation, under a first sentence of at most {MAX_HOOK_WORDS} words (a question works). The number is the payoff: a later')
    print('sentence states it, backed by payoff_claims. Payoffs of different angles must rest on different claims and')
    print('different numbers, angles may not open on the same figure, and a hook must only fit this paper.\n')
    print('Choose one colour for this paper ("accent"): from its own figures (the colour its plots give its method) or from its')
    print('subject, bright enough to read on the dark background, and not a company\'s brand colour. Every short of the job uses it.\n')
    print('{ "job": "%s", "accent": "#rrggbb", "accent_why": "where the colour comes from",' % job)
    print('  "angles": [ { "slug": "lowercase-dashes", "hook": "First sentence, ten words at most?",')
    print('    "visual": "what the first two seconds show", "figures": ["figure ids the hook shows, if any"],')
    print('    "payoff": "The sentence that states the number.", "payoff_claims": ["c12"], "claims": ["c12", "c14"],')
    print('    "est_seconds": 52, "why": "one line" } ] }\n')
    print(f'est_seconds = narration words / {WORDS_PER_SECOND} + about 6 s of pauses (a rough guide; the build measures the real length).\n')
    taken = []
    S = os.path.join(P, 'shorts')
    for d in sorted(os.listdir(S)) if os.path.isdir(S) else []:
        o = read_json(os.path.join(S, d, 'script.json'))
        if o and sentences(o): taken.append((hook_of(d, o), sentences(o)[0][1]))
    print('## Hooks and payoffs already taken' + ('' if taken else ': none'))
    for h, hook in taken:
        print(f'- {h["name"]}: hook: {hook}' + (f' (figures: {", ".join(h["figures"])})' if h['figures'] else '') + f' | payoff {", ".join(h["claims"])}: {h["payoff"]}')
    print(f'\n## Claims ({len(doc.get("claims", []))})\nid | kind | numbers | text | used in the full video')
    for c in doc.get('claims', []):
        ns = sorted(n for n in claim_numbers(c) if not small(n))
        extra = f' [label: {c["on_screen_label"]}]' if c.get('on_screen_label') else ''
        print(f'{c.get("id")} | {c.get("kind")} | {" ".join(ns[:8])} | {str(c.get("text", ""))[:140]}{extra} | {" ".join(c.get("used_in", [])[:4])}')
    allow = doc.get('allow_numbers') or {}
    if allow: print('\n## allow_numbers of the job (a short may list these keys)\n' + '\n'.join(f'- {k}: {v}' for k, v in allow.items()))
    meta = read_json(os.path.join(P, 'paper', 'meta.json'), {}) or {}
    _, figs = load_figures(P)
    print(f'\n## Paper figures (license: {meta.get("license", "unknown")}; figure reuse: {meta.get("figure_reuse", "not recorded")})')
    if not str(meta.get('figure_reuse', '')).startswith('allowed'):
        print('Not available for this paper: open on an original animation instead.')
    else:
        for i, f in figs.items(): print(f'- {i}: {f.get("figure")}, page {f.get("page")}, {f.get("file")}: {str(f.get("shows", ""))[:120]}')
        print(('No figure is registered yet. ' if not figs else '') + f'`p2v figures {job}` lists the images stored in paper.pdf and `p2v figures {job} --page N` takes them out;')
        print(f'a plot or diagram the PDF draws as vector graphics is not in that list: `p2v figures {job} --page N --render`, then `--rect X,Y,W,H`;')
        print(f'register the ones a short shows in {job}/figures.json (schema in references/shorts.md). Show model outputs only as')
        print('the paper prints them, with "selected example (paper Fig. N)", the source, the license and the change on screen.')
    return 0

def credits_text(ref):
    """What a description of the short has to credit: the paper, the paper figures it shows, and whoever else made
    something in those figures. Written to build/CREDITS.md with the verification brief and again when the short is
    done, so the credit does not depend on anyone remembering it at upload time."""
    job, slug = re.fullmatch(rf'(.+)/shorts/({SLUG})', ref).groups()
    P = os.path.join(JOBS, job)
    script = read_json(os.path.join(P, 'shorts', slug, 'script.json'), {}) or {}
    meta = read_json(os.path.join(P, 'paper', 'meta.json'), {}) or {}
    _, figs = load_figures(P)
    cited = [figs[i] for i in sorted({i for ids in ((script.get('short') or {}).get('figures') or {}).values() for i in ids}) if i in figs]
    authors = ', '.join(' '.join(reversed([p.strip() for p in a.split(',', 1)])) for a in meta.get('authors') or [])
    lic = str(meta.get('license', 'unknown')) + (f' ({meta["license_url"]})' if meta.get('license_url') else '')
    out = [f'# Credits: {ref}', '', '## For the description', '', 'Copy these lines into the description wherever this short is posted.', '',
           f'Paper: "{meta.get("title") or script.get("title", "")}"' + (f', {authors}' if authors else '') + '.',
           f'{meta.get("abs_url", "")} · License: {lic}'.strip(' ·'), 'Not affiliated with the author.' if len(meta.get('authors') or []) == 1 else 'Not affiliated with the authors.']
    opens = []
    if cited:
        labels = ', '.join(dict.fromkeys(str(f.get('figure', '')) for f in cited))
        changes = ', '.join(dict.fromkeys(str(f.get('changes') or 'cropped') for f in cited))
        picked = '' if all(f.get('selected') is False for f in cited) else '; selected examples'   # a whole plot or table is not a selection
        out += ['', f'Paper figures shown: {labels} ({changes}{picked}), from the paper under {meta.get("license", "its license")}.']
        tps = [f['third_party'] for f in cited if isinstance(f.get('third_party'), dict)]
        for c in dict.fromkeys(str(tp.get('credit', '')).strip() for tp in tps if tp.get('status') in ('cleared', 'open')):
            if c: out.append(c)
        opens = [o for o in dict.fromkeys(str(tp.get('open', '')).strip() for tp in tps if tp.get('status') == 'open') if o]
    out += ['', '## For the user (not part of the description)', '']
    out += ['Third-party content that is not cleared. Decide before this short is published:'] + [f'- {o}' for o in opens] if opens else ['Nothing is open: every paper figure shown is cleared or has no third-party content.' if cited else 'This short shows no paper figure.']
    read = [tp for tp in (tps if cited else []) if tp.get('status') in ('cleared', 'open')]
    if read:
        out += ['', 'Third-party terms as the writer of the short recorded them in figures.json (the verifier checks that record against',
                'the pictures and for consistency; it does not open the sources again). Open them yourself before publishing:']
        for tp in read:
            line = f'- checked {tp.get("checked", "?")}: {str(tp.get("terms", "")).strip()} ({", ".join(str(u) for u in tp.get("sources") or [])})'
            if line not in out: out.append(line)
    B = os.path.join(P, 'shorts', slug, 'build'); os.makedirs(B, exist_ok=True)
    path = os.path.join(B, 'CREDITS.md')
    with open(path, 'w', encoding='utf-8') as f: f.write('\n'.join(out) + '\n')
    return path

def cmd_verify_brief(ref, digest):
    job, slug = re.fullmatch(rf'(.+)/shorts/({SLUG})', ref).groups()
    rows, C, script, S, P = short_rows(job, slug)
    parent = read_json(os.path.join(P, 'script.json'), {}) or {}
    psent = {k: sub for k, sub, _ in sentences(parent)}
    by_parent = {c['id']: c for c in (read_json(os.path.join(P, 'claims.json'), {}) or {}).get('claims', []) if c.get('id')}
    sent = sentences(script); by_key = {k: sub for k, sub, _ in sent}
    short = script.get('short') or {}
    cmap, fmap = short.get('claims') or {}, short.get('figures') or {}
    _, figs = load_figures(P)
    cited_figs = sorted({i for ids in fmap.values() for i in ids})
    meta = read_json(os.path.join(P, 'paper', 'meta.json'), {}) or {}
    plan = read_json(os.path.join(P, 'shorts', 'plan.json'), {}) or {}
    angle = next((a for a in plan.get('angles', []) if a.get('slug') == slug), {})
    on = read_json(os.path.join(S, 'build', 'onscreen.json'), {}) or {}
    cell = lambda s: str(s).replace('|', '/').replace('\n', ' ')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = [f'# Verification brief: {ref}', '',
           'You are the verifier of a short. You did not write it. Follow the "Shorts" section of references/verification.md.',
           'Read only these files:', f'- {P}/paper/paper.txt and {P}/paper/meta.json', f'- {P}/claims.json and {P}/script.json (the verified full video)']
    if cited_figs: out += [f'- {P}/paper/paper.pdf (only the pages named under "Paper figures") and {P}/figures.json', '- the figure files listed under "Paper figures"']
    out += [f'- {P}/BRIEF.md (the License section: the paper\'s license as the job recorded it. It describes the full video; figure use by this short is in figures.json and CREDITS.md)',
            f'- {S}/script.json and {S}/scenes.js', f'- {S}/build/VERIFY_auto.md, {S}/build/onscreen.json, {S}/build/CREDITS.md,', f'  {S}/build/preview_*.jpg and {S}/build/preview_safe_*.jpg (look at every sheet)',
            f'- {root}/references/verification.md', '', f'Write {S}/VERIFY.md and change nothing else. If the file already holds an earlier round, keep it and append a',
            '"## Round N" section. Your section must contain this line exactly, so the build knows which files you checked:', '',
            f'    inputs: {digest}', '', 'and end with `overall: PASS`, `overall: FIX-AND-RERUN` or `overall: BLOCKED (needs user)` (the last `overall:` line of the file counts).', '',
            '## The short, sentence by sentence', '', '| sentence | claims | figures | subtitle |', '|---|---|---|---|']
    for k, sub, _ in sent: out.append(f'| {k} | {", ".join(cmap.get(k, [])) or "none"} | {", ".join(fmap.get(k, [])) or "none"} | {cell(sub)} |')
    payoff = short.get('payoff')
    timing = read_json(os.path.join(S, 'build', 'timing.json'), []) or []
    if timing:
        total = max(t.get('start', 0) + t.get('dur', 0) for t in timing); last = timing[-1]
        said = max((x.get('start', 0) + x.get('dur', 0) for x in last.get('sents', [])), default=0)
        out += ['', '## Timing (measured after TTS; you need not open timing.json)', '',
                f'- length: {total:.1f} s (a short is {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f} s)',
                '- scenes: ' + ', '.join(f'{t.get("id")} {t.get("start", 0):.1f}-{t.get("start", 0) + t.get("dur", 0):.1f} s' for t in timing),
                f'- the last scene ("{last.get("id")}", the end card) is on screen for {last.get("dur", 0):.1f} s, {last.get("dur", 0) - said:.1f} s of it after its last word']
    caps = on.get('captions') if isinstance(on.get('captions'), dict) else {}
    if caps:
        out += ['', '## Caption chunks (a sentence longer than two lines is shown in parts; S5: no part reads as a different claim on its own)', '']
        out += [f'- {k}: ' + '  /  '.join(str(c) for c in caps.get(k, [])) for k, _, _ in sent if len(caps.get(k, [])) > 1] or ['- every sentence fits in one caption']
    out += ['', '## The hook', '',
            'The first two seconds are a picture (a paper figure with real results, or an original animation) under a short first',
            'sentence; the number comes later, as the payoff. Check the first frame on the first preview sheet against this.',
            f'- first sentence ({sent[0][0] if sent else "?"}): {cell(sent[0][1]) if sent else ""}',
            f'- what the plan says the first two seconds show: {cell(angle.get("visual") or "(the plan gives no visual)")}',
            f'- payoff sentence ({payoff}): {cell(by_key.get(payoff, "(not found)"))}',
            f'- payoff claims: {", ".join(short.get("payoff_claims") or []) or "none"}', '']
    if cited_figs:
        out += ['## Paper figures', '',
                f'The paper\'s license is {meta.get("license", "unknown")} (figure reuse: {meta.get("figure_reuse", "not recorded")}). Each file below is the image as',
                'paper.pdf stores it (the mechanical check compared the bytes) or, where a region "rect" is given, that region of the page',
                'as poppler renders it (the check rendered it again and compared). For each figure, open paper.pdf at the page given, find',
                'the panel, and compare it with the file and with what the preview sheets show: the same image, only cropped, scaled or',
                'moved; nothing drawn over it that reads as part of the result; labels, marks and every statement about it match what the',
                'paper prints for that panel.', '']
        for i in cited_figs:
            f = figs.get(i)
            if f is None: out += [f'### {i}', '- NOT in figures.json', '']; continue
            out += [f'### {i} ({f.get("figure")}, page {f.get("page")}, ' + (f'region rect {f.get("rect")} in points from the top-left corner, rendered at {f.get("dpi", 300)} dpi' if f.get('object') is None and f.get('rect') is not None else f'PDF object {f.get("object")}') + ')',
                    f'- file: {os.path.normpath(os.path.join(P, str(f.get("file", ""))))}' + (' (stored upside down in the PDF, "flip": "v": the short draws it flipped back)' if f.get('flip') else ''),
                    f'- panel: {cell(f.get("panel") or "(not given)")}', f'- caption quote: "{cell(f.get("caption", ""))}"', f'- shows: {cell(f.get("shows", ""))}']
            if f.get('note'): out.append(f'- note: {cell(f["note"])}')
            tp = f.get('third_party') if isinstance(f.get('third_party'), dict) else {}
            out.append(f'- third-party content ({tp.get("status", "not recorded")}): {cell(tp.get("what", ""))}')
            if tp.get('terms'): out.append(f'  - terms found: {cell(tp["terms"])} (checked {tp.get("checked", "?")}; sources: {", ".join(map(str, tp.get("sources") or []))})')
            if tp.get('open'): out.append(f'  - still open, for the user: {cell(tp["open"])}')
            for k in [x[0] for x in sent if i in fmap.get(x[0], [])]: out.append(f'- short {k}: {cell(by_key.get(k, ""))}')
            out += ['- must be on screen in the same scene: ' + ', '.join(f'"{x}"' for x in on_screen_needs(f, str(meta.get('license', '')))), '']
    fill = on.get('fill') if isinstance(on.get('fill'), dict) else None
    out += ['## Full bleed', '',
            'Only text, numbers and captions stay inside the safe area (the yellow box). Backgrounds, figures and animation fill the',
            'whole 1080x1920 frame: on every preview_safe sheet the frame is filled outside the yellow box, with no large empty',
            'band, and no text or number sits outside it.']
    if fill:
        for region in ('top', 'bottom'):
            r = fill.get(region) or {}
            if isinstance(r.get('min'), (int, float)): out.append(f'- {region}: at least {r["min"] * 100:.0f}% filled in every sampled frame (lowest at {r.get("at", "?")} s; the check fails under {MIN_FILL * 100:.0f}%)')
    else: out.append('- no fill measurement in build/onscreen.json: judge from the sheets.')
    out += ['', '## What the shortening kept, claim by claim', '',
            'For each claim: the paper\'s own words, how the verified full video said it, and how the short says it.',
            'Check every condition the paper attaches (what exactly was measured: which pass, which part of the model, which step',
            'of the pipeline; benchmark, split, metric direction, comparison set, training condition, hardware, "up to",',
            '"on average") against the short\'s wording and its on-screen text.', '']
    for c in C['claims']:
        full = by_parent.get(c['id'], c)
        src = (f'quote: "{full.get("quote", "")}"' if c.get('kind') == 'quote' else f'{full.get("table")}, row "{full.get("row")}", values {full.get("values")}' if c.get('kind') == 'table'
               else f'derived from {full.get("from")}: {full.get("derivation")}' if c.get('kind') == 'derived' else 'opinion')
        out += [f'### {c["id"]} ({c.get("kind")})' + ('' if c['used_in'] else ' (not cited directly: a source of a derived claim)'), f'- paper: {cell(src)}', f'- claim text: {cell(full.get("text", ""))}']
        if full.get('on_screen_label'): out.append(f'- must be marked on screen as: {cell(full["on_screen_label"])}')
        for k in full.get('used_in', []): out.append(f'- full video {k}: {cell(psent.get(k, "(sentence not found)"))}')
        for k in c['used_in']: out.append(f'- short {k}: {cell(by_key.get(k, ""))}')
        out.append('')
    out += ['', '## Credits', '', f'{credits_text(ref)} is what a description of this short has to carry (check S6): the paper, the figures shown,',
            'and every third party whose work is in those figures. Check that nobody is missing and that open items are listed.']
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
    if len(a) == 2 and a[0] == '--credits': print(credits_text(a[1])); sys.exit(0)
    args = [x for x in a if x != '--strict']
    if len(args) != 1 or args[0].startswith('-'): sys.exit(__doc__)
    sys.exit(check_ref(args[0], strict='--strict' in a))

if __name__ == '__main__':
    main()
