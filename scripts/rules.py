#!/usr/bin/env python3
"""The ways these videos went wrong before, as lists a writer and a verifier work through (references/error-types.md).

A second reviewer read about 200 finished videos that the first verifier had passed. Its findings fall into a few
types, and most of them start from a sentence that can be found mechanically. This module finds those sentences:

  conditions   a number or a result said without the condition the paper attaches to it (types 1 and 2). A claim lists
               them in `conditions`; each one has to be in every sentence that uses the claim, or on screen in its scene.
  title        the title card names the method by a name the paper does not give it ("Dreamer" for DreamerV3), or has
               no picture of the paper's idea next to the title (`titleCard({ art })`)
  absolute     best, first, only, beats, state of the art ...: is the paper's qualifier in the same sentence? (type 3)
  unit         "40% better", "3x faster", "succeeded 75%": which kind of number is it? (type 7)
  direction    a lower-is-better metric next to "higher", "gain", "best" ...: does the wording point the right way? (type 8)
  end card     the last scene shows the paper's license, "not affiliated" and the narration voice (type 9)
  load         a sentence with three or more numbers, or a very long one: a viewer hears it once (type 11)
  terms        an acronym or a model name used without saying what it is (type 12). script.json lists them in `terms`
               with the gloss; the gloss has to be said or shown where the term first appears.
  label        the `on_screen_label` of a derived or opinion claim is really on screen where the claim is used
  chart        a chart with no "higher is better" / "lower is better" note (type 13)
  reveal       a label of a picture built step by step that shows up a sentence before the narration names it

`warn_rows` are WARN rows of `p2v check` for jobs whose claims.json says "schema": 2 (every job made from the
current template): the writer fixes them before verification. `rule_rows` never count as FAIL or WARN: they are the
rows R-.... of build/VERIFY_auto.md and of the verifier's brief, and the verifier rules on each one.
"""
import hashlib, json, os, re

from check_claims import nums, spoken_numbers, norm, valid_table_evidence

SCHEMA = 2   # claims.json "schema" of the current job template


def schema_of(C):
    try: return int(C.get('schema', 1))
    except (TypeError, ValueError): return 1


def sentences(script):
    """(key, scene id, subtitle, narration) for every sentence."""
    return [(f"{s['id']}.{k}", s['id'], sub, tts) for s in script.get('scenes', []) for k, (sub, tts) in enumerate(s.get('s', []))]


def onscreen_by_scene(J):
    """{scene id: [strings drawn]} from build/onscreen.json, or None before the first preview."""
    f = os.path.join(J, 'build', 'onscreen.json')
    if not os.path.exists(f): return None
    out = {}
    try: items = json.load(open(f, encoding='utf-8')).get('items', [])
    except (OSError, ValueError): return None
    for it in items: out.setdefault(str(it.get('scene')), []).append(str(it.get('text', '')))
    return out


def small(n): return bool(re.fullmatch(r'\d', n)) or n == '10'


def claim_nums(c):
    # check_claims already marks malformed tables FAIL. Do not iterate invalid cells.
    if c.get('kind') == 'table' and not valid_table_evidence(c): return set()
    ns = set()
    for v in c.get('values', []): ns.update(nums(str(v)))
    for f in ('quote', 'text', 'row', 'derivation'): ns.update(nums(c.get(f, '')))
    return ns


def number_sentences(C, script):
    """{claim id: [sentence keys]}: the sentences in the claim's `used_in` that say or show one of its numbers."""
    by_key = {k: (sub, tts) for k, _, sub, tts in sentences(script)}
    out = {}
    for c in C.get('claims', []):
        ns = {n for n in claim_nums(c) if not small(n)}
        hits = []
        for u in c.get('used_in', []):
            if u not in by_key: continue
            sub, tts = by_key[u]
            said = set(nums(sub)) | set(nums(tts)) | set(spoken_numbers(tts))
            if ns & said: hits.append(u)
        if hits: out[c.get('id')] = hits
    return out


# ---------- conditions ----------
_STOP = set('the a an of on in at to for with and or by from per as is are was were be its their this that these those each than '
            'into over under about only when while which'.split())

def _tokens(s):
    s = norm(s)
    return [t for t in re.findall(r'[a-z\u03b1-\u03c9가-힣]+|\d+(?:\.\d+)?', s) if t not in _STOP and (len(t) >= 2 or t.isdigit() or not t.isascii())]

def _stem(t): return re.sub(r'(?:es|s|ed|ing)$', '', t) if len(t) > 4 and t.isalpha() and t.isascii() else t

def condition_present(cond, text):
    """True when one alternative of `cond` ("zero-shot|without fine-tuning") has all its content words in `text`."""
    hay = norm(text); words = {_stem(t) for t in _tokens(text)}
    for alt in str(cond).split('|'):
        toks = _tokens(alt)
        if not toks: continue
        if norm(alt) in hay or all(_stem(t) in words or t in hay for t in toks): return True
    return False


def conditions_of(c):
    v = c.get('conditions')
    if v is None: return None
    return [str(x) for x in (v if isinstance(v, list) else [v]) if str(x).strip()]


def condition_gaps(J, C, script):
    """(missing, absent, unlisted): claims that say a number and list no `conditions`; (sentence, claim id, condition)
    for every condition that is neither in the sentence nor on screen in its scene; and the other claims the video uses
    that list no `conditions`. A condition travels with the claim, not only with its number: "larger models score
    higher" needs "on Crafter and one DMLab task" as much as "12M to 400M parameters" does, so every claim the video
    uses lists them (`[]` when the paper attaches none) and every sentence in `used_in` is checked. `absent` is None
    before the first preview, when what the scene draws is not known yet."""
    by_key = {k: (sid, sub, tts) for k, sid, sub, tts in sentences(script)}
    on = onscreen_by_scene(J)
    said = number_sentences(C, script)
    missing, absent, unlisted = [], [], []
    for c in C.get('claims', []):
        cid = c.get('id')
        if c.get('kind') == 'opinion': continue
        conds = conditions_of(c)
        if conds is None:
            if cid in said: missing.append(cid)
            elif any(u in by_key for u in c.get('used_in', [])): unlisted.append(cid)
            continue
        for u in dict.fromkeys(c.get('used_in', [])):
            if u not in by_key: continue
            sid, sub, tts = by_key[u]
            text = ' \n '.join([sub, tts] + ((on or {}).get(sid, [])))
            for cond in conds:
                if not condition_present(cond, text): absent.append((u, cid, cond))
    return missing, (absent if on is not None else None), unlisted


# ---------- settings per benchmark ----------
# claims.json "settings": {"Atari": {"aka": ["Atari 200M"], "quote": "We use the sticky action simulator setting",
#                                    "conditions": ["sticky actions", "200M model"]}, ...}
# What the paper fixes for every result on a benchmark (model size, environment variant, difficulty, step budget). Written
# once while reading the paper's setup section, so a claim about that benchmark cannot leave them out: the reviewers
# found exactly these missing ("the 12M model", "sticky actions", "hard difficulty") after the checks had passed.
SETTING_FIELDS = ('text', 'quote', 'table', 'row', 'benchmark')

def settings_of(C):
    s = (C or {}).get('settings')
    return s if isinstance(s, dict) else None

def benchmarks_of(c, settings):
    """The settings keys a claim reports a result on: its `benchmark` field ("Atari", a list, or [] for none), else the one
    or two keys (or "aka" names) its text, quote, table or row names. A claim naming three or more is an overview."""
    if 'benchmark' in c:
        named = c.get('benchmark'); named = [named] if isinstance(named, str) else (named or [])
        return [b for b in named if b in settings]
    hay = ' '.join(norm(str(c.get(f) or '')) for f in SETTING_FIELDS)
    out = []
    for key, v in settings.items():
        names = [key] + ([a for a in (v.get('aka') or []) if isinstance(a, str)] if isinstance(v, dict) else [])
        if any(re.search(r'(?<![a-z0-9])' + re.escape(norm(n)) + r'(?![a-z0-9])', hay) for n in names if n.strip()): out.append(key)
    return out if len(out) <= 2 else []

def setting_gaps(J, C, script):
    """(none, unquoted, left_out): whether the video reports numbers with no "settings" at all; settings whose quote is not
    in paper.txt; and (claim id, benchmark, condition) for every setting a claim about that benchmark does not list."""
    by_key = {k for k, _, _, _ in sentences(script)}
    settings = settings_of(C)
    if settings is None: return bool(number_sentences(C, script)), [], []
    try: paper = norm(open(os.path.join(J, 'paper', 'paper.txt'), encoding='utf-8').read())
    except OSError: paper = ''
    unquoted = []
    for key, v in settings.items():
        qs = (v or {}).get('quote') if isinstance(v, dict) else None
        qs = [qs] if isinstance(qs, str) else (qs or [])
        if not qs or not isinstance(v.get('conditions'), list): unquoted.append((key, 'needs "quote" (the paper\'s words that fix it) and "conditions" (a list)')); continue
        for q in qs:
            if paper and norm(q) not in paper: unquoted.append((key, f'quote "{q[:80]}" is not in paper.txt word for word'))
    # a result: a claim whose sentence says one of its numbers, or one that names its benchmark itself; not the setting's own quote
    said = number_sentences(C, script)
    own = {norm(q) for v in settings.values() if isinstance(v, dict) for q in ([v.get('quote')] if isinstance(v.get('quote'), str) else (v.get('quote') or []))}
    left_out = []
    for c in C.get('claims', []):
        if c.get('kind') == 'opinion' or not any(u in by_key for u in c.get('used_in', [])): continue
        if c.get('id') not in said and 'benchmark' not in c: continue
        if isinstance(c.get('quote'), str) and norm(c['quote']) in own: continue
        mine = ' | '.join(conditions_of(c) or [])
        for b in benchmarks_of(c, settings):
            conds = settings[b].get('conditions') if isinstance(settings[b], dict) else None
            other = c.get('setting_exceptions') if isinstance(c.get('setting_exceptions'), dict) else {}   # {"200M model": "this one is the 12M model"}
            for cond in conds if isinstance(conds, list) else []:
                if str(cond) not in other and not condition_present(cond, mine): left_out.append((c.get('id'), b, str(cond)))
    return False, unquoted, left_out


# ---------- end card ----------
VOICES = ('kokoro', 'supertonic')

def end_card_gaps(J, script):
    """What the last scene does not show: the paper's license, "not affiliated" (English jobs) and the narration voice.
    None before the first preview."""
    on = onscreen_by_scene(J)
    scenes = script.get('scenes', [])
    if on is None or not scenes: return None
    text = norm(' \n '.join(on.get(scenes[-1]['id'], [])))
    try: meta = json.load(open(os.path.join(J, 'paper', 'meta.json'), encoding='utf-8'))
    except (OSError, ValueError): meta = {}
    gaps = []
    lic = norm(str(meta.get('license') or ''))
    if lic and lic not in text and 'license' not in text and 'licence' not in text: gaps.append(f'the paper license ("{meta.get("license")}")')
    elif not lic and 'license' not in text and 'licence' not in text: gaps.append('the paper license')
    if str(script.get('lang', 'en')).lower().startswith('en') and 'not affiliated' not in text: gaps.append('"not affiliated with the authors"')
    if not any(v in text for v in VOICES): gaps.append('the narration voice and its license (e.g. "Narration: Kokoro af_heart (Apache-2.0)")')
    return gaps


# ---------- title card ----------
# "We present DreamerV3", "we introduce a new model called TD-MPC2": the name the abstract gives the paper's method
INTRO = re.compile(r"\b(?:[Ww]e|[Tt]his (?:paper|work))\s+(?:present|introduce|propose|release|develop|describe|call|term)s?\s+"
                   r"(?:a |an |the )?(?:new |novel )?([A-Z][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*(?: [0-9][A-Za-z0-9.]*)?)")
NAMED = re.compile(r"\b(?:called|named|dubbed|termed)\s+([A-Z][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*(?: [0-9][A-Za-z0-9.]*)?)")
TITLE_PX = 80   # a string drawn this large in the first scene is its title (titleCard draws 84 or 120 px)

def name_like(n):
    """A coined name (DreamerV3, MolmoAct, TD-MPC2, Dreamer 4), not a capitalised word ("Visual", "Direct")."""
    return bool(re.search(r'\d|[a-z][A-Z]|^[A-Z]{2,}', n))

def _words(s): return re.findall(r'[a-z0-9α-ω가-힣]+', norm(str(s)))

def _inside(part, whole):
    p, w = _words(part), _words(whole)
    return bool(p) and any(w[i:i + len(p)] == p for i in range(len(w) - len(p) + 1))

def abstract_of(paper):
    """The abstract: from "Abstract" to the introduction, or the first 3500 characters."""
    i = max(paper.find('Abstract'), 0)
    j = re.search(r'\n\s*(?:1\.?\s+|I\.\s+)?Introduction', paper[i:])
    return ' '.join(paper[i:i + (j.start() if j and j.start() < 6000 else 3500)].split())

def title_texts(J, script):
    """The title card's title: `titleCard({ title })` in the job's .js files, or else the strings the first scene draws
    at TITLE_PX or more (known after `p2v preview`)."""
    out = []
    for f in sorted(os.listdir(J)) if os.path.isdir(J) else []:
        if f.endswith('.js'):
            try: src = open(os.path.join(J, f), encoding='utf-8').read()
            except OSError: continue
            out += [m.group(2) for m in re.finditer(r"titleCard\(\{[^}]*?\btitle:\s*(['\"`])((?:\\.|(?!\1).)*)\1", src, re.S)]
    if not out and script.get('scenes'):
        first = script['scenes'][0].get('id')
        out = [t for t, p in onscreen_px(J).get(str(first), {}).items() if p >= TITLE_PX]
    return list(dict.fromkeys(t for t in out if t.strip()))

def _calls(src, name):
    """The argument text of every `name(...)` call in src (brackets matched, strings skipped)."""
    out, i = [], 0
    while True:
        i = src.find(name + '(', i)
        if i < 0: return out
        j, depth, q = i + len(name) + 1, 1, None
        while j < len(src) and depth:
            ch = src[j]
            if q:
                if ch == '\\': j += 1
                elif ch == q: q = None
            elif ch in '\'"`': q = ch
            elif ch in '([{': depth += 1
            elif ch in ')]}': depth -= 1
            j += 1
        out.append(src[i + len(name) + 1:j - 1]); i = j

def title_art_gaps(J):
    """[(file, what)] for a titleCard with no key visual: no `art`, or an `art` that draws nothing."""
    gaps = []
    for f in sorted(os.listdir(J)) if os.path.isdir(J) else []:
        if not f.endswith('.js'): continue
        try: src = open(os.path.join(J, f), encoding='utf-8').read()
        except OSError: continue
        for args in _calls(src, 'titleCard'):
            if not re.search(r'\bart\s*:', args): gaps.append((f, 'has no picture of the paper\'s idea'))
            elif re.search(r'\bart\s*:\s*(?:null|undefined|\([^)]*\)\s*=>\s*\{\s*\})', args): gaps.append((f, 'has an `art` that draws nothing'))
    return gaps

POP_PX = 600       # at least this many pixels (of 1920 x 1080) appear at once: a small mark that pops is not seen as one
POP_FROM_BG = .6   # this share of them was empty background the frame before: something appeared, not a highlight switched

def pop_gaps(J, C):
    """[(scene, [t, ...])]: things that appear out of empty background from one frame to the next, mid-scene, with no
    fade or growth (build/onscreen.json "pops", written by `p2v preview`). A highlight that switches (a border turning
    green, a dim row lighting up) is not listed: the thing was there before. None before the first preview."""
    try: on = json.load(open(os.path.join(J, 'build', 'onscreen.json'), encoding='utf-8'))
    except (OSError, ValueError): return None
    if not isinstance(on, dict) or 'pops' not in on: return None
    allow = (C or {}).get('allow_pop') or {}
    by = {}
    for p in on['pops']:
        if p.get('px', 0) >= POP_PX and p.get('from_bg', 0) >= POP_FROM_BG and p.get('scene') not in allow:
            by.setdefault(p['scene'], []).append(p['t'])
    return sorted(by.items(), key=lambda kv: kv[1][0])

def title_gaps(J, script):
    """[(title, name, the abstract's words)]: a title card that is neither a part of the paper's title nor contains the
    name the abstract gives the method. A shorter name is the family of methods or another paper ("Dreamer" is V1 to V3)."""
    try:
        paper = open(os.path.join(J, 'paper', 'paper.txt'), encoding='utf-8', errors='replace').read()
        meta = json.load(open(os.path.join(J, 'paper', 'meta.json'), encoding='utf-8'))
    except (OSError, ValueError): return []
    ab = abstract_of(paper)
    names = [(m.group(1).rstrip('.'), m.group(0)) for rx in (INTRO, NAMED) for m in rx.finditer(ab) if name_like(m.group(1))]
    if not names: return []
    gaps = []
    for t in title_texts(J, script):
        if _inside(t, meta.get('title', '')) or any(_inside(n, t) for n, _ in names): continue
        gaps.append((t, names[0][0], names[0][1]))
    return gaps


# ---------- reveal order: a label does not get ahead of the narration ----------
REVEAL_SLACK = 0.3   # seconds: a label may come in this much before its sentence starts
REVEAL_PIECE = 3     # labels that come in together, at most, for them to be a piece of a picture built step by step

def _literals(src, name):
    """String literals inside every `name(...)` call: a where strip names the steps on purpose before they are explained."""
    return {m.group(2) for args in _calls(src, name) for m in re.finditer(r"(['\"`])((?:\\.|(?!\1).)*)\1", args)}

def reveal_gaps(J, script):
    """[(scene id, label, drawn in sentence k, first named in sentence m)] with m > k: a short label (1 to 3 words) that
    appears on screen a sentence or more before the narration first names it, in the scene it first shows in ("Encoder"
    and "Decoder" drawn while the narration still says "three networks"). The viewer reads a word nobody has said yet.
    Needs onscreen.json with times (a preview made by this version); the title card, the end card, where strips and
    scene labels are left out. None when the times are not known."""
    try:
        items = json.load(open(os.path.join(J, 'build', 'onscreen.json'), encoding='utf-8')).get('items', [])
        timing = json.load(open(os.path.join(J, 'build', 'timing.json'), encoding='utf-8'))
    except (OSError, ValueError): return None
    if not items or any('t' not in it for it in items) or not isinstance(timing, list): return None
    scenes = script.get('scenes', [])
    if len(scenes) < 3: return []
    skip_scene = {scenes[0].get('id'), scenes[-1].get('id')}
    skip_text = {str(s.get('label', '')).strip() for s in scenes}
    for f in sorted(os.listdir(J)):
        if f.endswith('.js'):
            try: src = open(os.path.join(J, f), encoding='utf-8').read()
            except OSError: continue
            for fn in ('whereStrip', 'seriesStrip'): skip_text |= _literals(src, fn)
    said = {s.get('id'): [' \n '.join(map(str, x)) for x in s.get('s', [])] for s in scenes}
    subs = [str(x[0]).strip() for s in scenes for x in s.get('s', []) if x]   # a caption wraps: its short last line is drawn too
    starts = {t.get('id'): [x.get('start', 0) for x in t.get('sents', [])] for t in timing if isinstance(t, dict)}
    # Only a scene that builds its picture sentence by sentence: there a piece that comes in early stands alone ahead of
    # the narration. A chart or a grid that appears whole and is then walked through is fine, so a piece counts only
    # when at most REVEAL_PIECE labels came in with it.
    labels = {}
    for it in items:
        sid, text, t = str(it.get('scene')), str(it.get('text', '')).strip(), it.get('t')
        if sid in skip_scene or text in skip_text or sid not in said or sid not in starts or not isinstance(t, (int, float)): continue
        if any(u.endswith(text) for u in subs): continue
        words = _words(text)
        if not 1 <= len(words) <= 3 or not any(len(w) >= 3 and w.isalpha() for w in words): continue
        k = max([i for i, s0 in enumerate(starts[sid]) if s0 <= t + REVEAL_SLACK] or [0])
        labels.setdefault(sid, []).append((text, t, k))
    gaps = []
    for sid, ls in labels.items():
        if len({k for _, _, k in ls}) < 2: continue            # everything came in at once
        for text, t, k in ls:
            with_it = sum(1 for _, t2, _ in ls if abs(t2 - t) <= 0.5)
            if with_it > REVEAL_PIECE: continue
            m = next((j for j, s in enumerate(said[sid]) if condition_present(text, s)), None)
            if m is not None and m > k: gaps.append((sid, text, k, m))
    return gaps


# ---------- load: numbers per sentence, sentence length ----------
MAX_NUMBERS, MAX_WORDS = 2, 28    # per sentence: numbers a viewer can hold when hearing it once; narration words
# Per scene (references/mechanism-scenes.md): of the scenes reviewers named a video's strongest, 2% said 5 or more
# numbers and 1% four or more coined names; of the weakest, 40% and 19%.
MAX_SCENE_NUMBERS, MAX_SCENE_TERMS = 4, 3

def load_gaps(C, script):
    """[(sentence key, what is too much)] for sentences that are not excused in claims.json `allow_load`.
    Counts of one digit and 10 ("three tasks") do not count as numbers here."""
    excused = set((C.get('allow_load') or {}).keys())
    out = []
    for key, _, sub, tts in sentences(script):
        if key in excused: continue
        heavy = [n for n in nums(sub) if not small(n)]
        if len(heavy) > MAX_NUMBERS: out.append((key, f'{len(heavy)} numbers in one sentence ({", ".join(heavy)})'))
        words = len(tts.split())
        if words > MAX_WORDS: out.append((key, f'{words} words of narration in one sentence'))
    return out

def scene_gaps(C, script):
    """[(scene id, what is too much)] for scenes (not excused in `allow_load` by their id, and not the end card) whose
    subtitles say too many numbers or too many acronyms and coined names for one scene."""
    excused = set((C.get('allow_load') or {}).keys())
    own = set(TERM.findall(str(script.get('title', '')))) | set(re.findall(r'[A-Za-z0-9\u03c0-]+', str(script.get('title', ''))))
    out = []
    for sc in script.get('scenes', [])[:-1]:
        if sc['id'] in excused: continue
        subs = [x[0] for x in sc.get('s', [])]
        heavy = [n for sub in subs for n in nums(sub) if not small(n)]
        if len(heavy) > MAX_SCENE_NUMBERS: out.append((sc['id'], f'{len(heavy)} numbers said in one scene ({", ".join(heavy)})'))
        names = sorted({t.rstrip('.') for sub in subs for t in TERM.findall(sub)} - COMMON - own)
        names = [t for t in names if t.split('-')[0] not in own and not _NOT_A_TERM.fullmatch(t)]
        if len(names) > MAX_SCENE_TERMS: out.append((sc['id'], f'{len(names)} acronyms and names said in one scene ({", ".join(names)})'))
    return out


# ---------- terms: acronyms and names a viewer may not know ----------
# An acronym (VLA, mIoU, FID), a name with inner capitals (SpatialVLA, LLaVA) or with digits (RT-2-X, GPT-4, π0-FAST).
TERM = re.compile(r"(?<![\w-])(?:[A-Z][A-Z0-9]+s?|[A-Za-z\u03c0]*[a-z0-9\u03c0][A-Z][A-Za-z0-9]*|[A-Za-z\u03c0]+[0-9][A-Za-z0-9.]*)(?:-[A-Za-z0-9.]+)*(?![\w-])")
# What the audience (an engineer or student who knows basic ML, not this subfield) can be assumed to know.
COMMON = set('AI ML GPU GPUs CPU CPUs RAM RGB FPS API APIs PDF URL USA UK EU MIT UC CMU ETH NVIDIA IBM AWS OK TV ID IDs PhD GitHub YouTube arXiv OpenAI DeepMind '
             'PyTorch TensorFlow ImageNet iPhone MacBook LaTeX JSON HTML OS KB MB GB TB Hz kHz MHz GHz RTX CUDA '
             'RL CNN CNNs RNN RNNs LSTM LSTMs MLP MLPs GRU VAE GAN GANs KL SGD ReLU MNIST CIFAR NLP LLM LLMs GPT QA '
             'CC BY SA NC ND NeurIPS ICLR ICML CoRL CVPR ICCV ECCV RSS ICRA IROS AAAI ACL EMNLP FAIR dB '
             'AND OR NOT VS THE WHERE WHY HOW WHAT NEW NO YES IN OUT ON OFF TO OF'.split())
_NOT_A_TERM = re.compile(r'[A-Za-z]?\d+[A-Za-z]?|[IVX]{1,5}')   # v2, 3D, H100-like codes, Roman numerals

def detected_terms(script, on=None):
    """{term: where it first appears} for every acronym or coined name, except the paper's own name (the title).
    Where: a sentence key for a term in a subtitle; "on screen (<scene>)" for one that is only drawn (a chart row, an
    axis label), which is known once `on` (the strings each scene draws) exists. The last scene is the end card: skipped."""
    own = set(TERM.findall(str(script.get('title', '')))) | set(re.findall(r'[A-Za-z0-9\u03c0-]+', str(script.get('title', ''))))
    skip = lambda t: t in COMMON or t in own or t.split('-')[0] in own or (t.endswith('s') and t[:-1] in COMMON) or bool(_NOT_A_TERM.fullmatch(t))   # MolmoAct-7B-D is the paper's own model
    out = {}
    for key, _, sub, _ in sentences(script):
        for t in TERM.findall(sub):
            t = t.rstrip('.')
            if not skip(t): out.setdefault(t, key)
    scenes = script.get('scenes', [])
    for sc in scenes[:-1] if on else []:
        subs = [norm(x[0]) for x in sc.get('s', [])]
        for text in on.get(sc['id'], []):
            if any(norm(text) in sub for sub in subs): continue          # a caption line
            for t in TERM.findall(text):
                t = t.rstrip('.')
                if not skip(t) and t not in out and t.rstrip('s') not in out: out[t] = f"on screen ({sc['id']})"
    return out

def first_use(term, script):
    """The first sentence whose subtitle has the term; for a key of several words ("GR00T N1.5") its first word is enough."""
    for t in dict.fromkeys([term, term.split()[0]]):
        rx = re.compile(r'(?<![\w-])' + re.escape(t) + r'(?![\w-])')
        hit = next((key for key, _, sub, _ in sentences(script) if rx.search(sub)), None)
        if hit: return hit
    return None

def first_drawn(term, script, on):
    """The first scene (not the end card) that draws the term, for a term no subtitle has."""
    rx = re.compile(r'(?<![\w-])' + re.escape(term.split()[0]) + r'(?![\w-])')
    return next((sc['id'] for sc in script.get('scenes', [])[:-1] if any(rx.search(t) for t in (on or {}).get(sc['id'], []))), None)

def onscreen_px(J):
    """{scene id: {string: size in pixels it is drawn at}}; 0 when the preview that wrote onscreen.json did not record sizes."""
    out = {}
    try: items = json.load(open(os.path.join(J, 'build', 'onscreen.json'), encoding='utf-8')).get('items', [])
    except (OSError, ValueError): return out
    for it in items: out.setdefault(str(it.get('scene')), {})[str(it.get('text', ''))] = float(it.get('px') or 0)
    return out

MIN_GLOSS_PX = 24   # a gloss is there to be read: no smaller than the credits of the end card (subtitles are 40)
# Any line of text (4 characters or more; a symbol such as "Q1" or "p" in a diagram may be smaller), at the largest size
# it is drawn at. Of 117 finished videos, 103 drew nothing under 16 px; the verifiers' "unreadable card" findings were all under it.
MIN_TEXT_PX = 16

def small_text(J, script):
    """[(scene id, [(size, text)])]: lines of text drawn smaller than MIN_TEXT_PX, the end card left out. [] before a preview."""
    px, last = onscreen_px(J), (script.get('scenes') or [{}])[-1].get('id')
    out = []
    for s in script.get('scenes', []):
        if s['id'] == last: continue
        tiny = sorted((p, t) for t, p in px.get(s['id'], {}).items() if 0 < p < MIN_TEXT_PX and len(t.strip()) >= 4)
        if tiny: out.append((s['id'], tiny))
    return out

def drawn_size(gloss, strings):
    """The size of the smallest on-screen string that carries part of the gloss (the strings that together hold its
    words, largest first), or None when no size is known."""
    best = None
    for alt in str(gloss).split('|'):
        need = {_stem(t) for t in _tokens(alt)}
        if not need: continue
        picked = []
        for text, px in sorted(strings.items(), key=lambda kv: -kv[1]):
            have = {_stem(t) for t in _tokens(text)} & need
            if have: picked.append(px); need -= have
            if not need: break
        if not need and picked and min(picked) > 0: best = max(best or 0, min(picked))
    return best

# Words that say only what kind of thing a name is. A gloss made of these ("another robot model") passes for an
# explanation and tells the viewer nothing: it has to carry at least two words that are not in this list.
GENERIC = set('another other others earlier prior previous recent new newer old older model models method methods approach approaches system systems '
              'baseline baselines technique techniques thing things kind type variant version one also popular standard common known well existing '
              'different similar related competing compared comparison work works paper papers name named called based uses used using'.split())

def term_entries(script):
    """[(members, gloss)] of script.json "terms". A key may name several things of one kind, separated by commas
    ("RT-2-X, SpatialVLA, OpenVLA": "the robot models it is compared with"): one gloss, shown once."""
    terms = script.get('terms') if isinstance(script.get('terms'), dict) else {}
    return [([m.strip() for m in str(k).split(',') if m.strip()], str(g).strip()) for k, g in terms.items()]

def informative(gloss, members, known):
    """How much a gloss says: its content words that are neither generic nor the term itself; naming another listed term counts double."""
    best = 0
    for alt in gloss.split('|'):
        rest, n = ' ' + norm(alt) + ' ', 0
        for k in sorted(known, key=len, reverse=True):      # "a variant of π0": the other term is named as a whole
            rx = re.compile(r'(?<![\w-])' + re.escape(norm(k)) + r'(?![\w-])')
            if rx.search(rest): n += 2; rest = rx.sub(' ', rest)
        own = {t for m in members for t in _tokens(m)}
        n += sum(1 for t in _tokens(rest) if not t.isdigit() and t not in GENERIC and _stem(t) not in GENERIC and t not in own)
        best = max(best, n)
    return best

def term_gaps(J, C, script):
    """(unlisted, unexplained, weak, small).
    unlisted     terms in the subtitles, or only drawn, that script.json "terms" does not list
    unexplained  (term, where, gloss): the gloss is neither in the sentence of first use, nor in the one before it, nor on
                 screen in that scene. For a group, the first use of any member. None before the first preview.
    weak         (key, gloss, why): a gloss that only names the kind of thing, or the same gloss given to several entries
    small        (key, where, gloss, px): a gloss that is only drawn, in type too small to read
    An entry whose gloss is "common" needs none of this (the verifier is shown those)."""
    entries = term_entries(script)
    listed = {m for members, _ in entries for m in members}
    listed |= {w for m in listed for w in m.split()}     # a key may carry a version or a second word: "GR00T N1.5" lists "GR00T"
    on = onscreen_by_scene(J); px = onscreen_px(J) if on is not None else {}
    unlisted = sorted((t, k) for t, k in detected_terms(script, on).items() if t not in listed and t.rstrip('s') not in listed)
    order = sentences(script); idx = {k: i for i, (k, _, _, _) in enumerate(order)}
    scene_at = {sc['id']: i for i, sc in enumerate(script.get('scenes', []))}; scene_of = {k: sid for k, sid, _, _ in order}
    unexplained, weak, small, seen = [], [], [], {}
    for members, gloss in entries:
        if gloss.lower() == 'common': continue
        key = ', '.join(members)
        known = [m for ms, _ in entries for m in ms if m not in members]
        # one name: what it is and what sets it apart. A group ("the models it is compared with") may name just the kind.
        if informative(gloss, members, known) < (2 if len(members) == 1 else 1):
            weak.append((key, gloss, 'it only names the kind of thing'))
        # a gloss in plain words: one that brings in another name ("pre-trained on the OXE dataset") only moves the question
        borrowed = sorted({t.rstrip('.') for t in TERM.findall(gloss)} - {m for ms, _ in entries for m in ms} - {w for m in members for w in m.split()})
        borrowed = [t for t in borrowed if t not in COMMON and not _NOT_A_TERM.fullmatch(t)]
        if borrowed: weak.append((key, gloss, f'it uses a name that needs explaining itself: {", ".join(borrowed)}. Say it in plain words'))
        if norm(gloss) in seen: weak.append((key, gloss, f'the same gloss as "{seen[norm(gloss)]}"'))
        seen.setdefault(norm(gloss), key)
        said = [u for u in (first_use(m, script) for m in members) if u]
        drawn = [d for d in (first_drawn(m, script, on) for m in members) if d]
        # where a viewer first meets it: the earliest scene that says or draws one of the names
        first_said = min(said, key=lambda u: idx[u]) if said else None
        first_scene = min(drawn, key=lambda d: scene_at[d]) if drawn else None
        if first_said and (first_scene is None or scene_at[scene_of[first_said]] <= scene_at[first_scene]):
            i = idx[first_said]; _, sid, sub, tts = order[i]; where = first_said
            spoken = ' \n '.join([sub, tts, ' '.join(order[i - 1][2:4]) if i else ''])
        elif first_scene:
            sid, where, spoken = first_scene, f'on screen ({first_scene})', ' \n '.join(t for k, s2, sub, tts in order if s2 == first_scene for t in (sub, tts))
        else: continue
        if not condition_present(gloss, ' \n '.join([spoken] + ((on or {}).get(sid, [])))): unexplained.append((key, where, gloss))
        elif on is not None and not condition_present(gloss, spoken):
            size = drawn_size(gloss, px.get(sid, {}))
            if size is not None and size < MIN_GLOSS_PX: small.append((key, where, gloss, size))
    return unlisted, (unexplained if on is not None else None), weak, small


# ---------- length ----------
SECONDS = (290, 310)     # the default length of a full video: 5 minutes, give or take 10 s, both ends included
LEGACY_SECONDS = (240, 300)   # the default before the 5-minute window; still the rule for synthesis jobs
TARGET = 300             # what the script is written for when script.json has no "seconds"
SLACK = 10               # with script.json "seconds": [min, max]: seconds over that maximum that pass (a target to write for, not a line to cut a sentence at)
EST_SLACK = 10           # the word-count estimate is rough: it only warns of a short script this far under the window
WORDS_PER_SECOND = 2.28  # English narration with the default voice, measured over the finished videos
NO_PADDING = 'Change what is said, not the clock: no added silence, no filler sentence, no slower or faster voice.'

def _s(x): return f'{x:.0f}' if abs(x - round(x)) < 0.05 else f'{x:.1f}'

def length_gap(J, script):
    """(status, message) when the video is outside its length, measured from build/timing.json when that is not older
    than script.json, else estimated from the narration words (English only). None when it fits.
    Default (no script.json "seconds"): 290 to 310 s, both included, and a video under or over it is a WARN.
    With script.json "seconds": [min, max] (another length was asked for), and for a synthesis job: only more than
    10 s over max is a WARN. Shorts are measured by check_short.py, not here."""
    lim = script.get('seconds') if isinstance(script.get('seconds'), list) and len(script.get('seconds')) == 2 else None
    if lim is None and os.path.exists(os.path.join(J, 'sources.json')): lim = LEGACY_SECONDS   # a synthesis job (compiled from a manifest) keeps the older rule
    given = lim is not None
    lo, hi, target = (None, float(lim[1]) + SLACK, float(lim[1])) if given else (float(SECONDS[0]), float(SECONDS[1]), float(TARGET))
    words = sum(len(tts.split()) for _, _, _, tts in sentences(script))
    by_scene = {s['id']: sum(len(x[1].split()) for x in s.get('s', [])) for s in script.get('scenes', [])}
    tf, sf = os.path.join(J, 'build', 'timing.json'), os.path.join(J, 'script.json')
    total, secs = None, {k: v / WORDS_PER_SECOND for k, v in by_scene.items()}
    if os.path.exists(tf) and os.path.exists(sf) and os.path.getmtime(tf) >= os.path.getmtime(sf):
        try:
            tm = json.load(open(tf, encoding='utf-8'))
            total = max(float(t.get('start', 0)) + float(t.get('dur', 0)) for t in tm)
            secs = {t.get('id'): float(t.get('dur', 0)) for t in tm}
            if total <= 0: total = None   # an empty timing file measures nothing: fall back to the word estimate
        except (OSError, ValueError, TypeError, AttributeError): total = None
    passes = f'the target is {target:.0f} s and up to {hi:.0f} s passes' + ('' if given else f' (from {lo:.0f} s)') + ' (script.json "seconds")'
    # where to cut: the longest scenes. A fix that added a sentence is paid for in its own scene first.
    scenes = script.get('scenes', [])
    longest = sorted((s['id'] for s in scenes[1:-1] if s['id'] in secs), key=lambda k: -secs[k])[:3]
    where = ' Longest scenes: ' + ', '.join(f'{k} {secs[k]:.0f} s ({by_scene.get(k, 0)} words)' for k in longest) + '. A fix that added words is paid for in its own scene first' if longest else ''
    shortest = sorted((s['id'] for s in scenes[1:-1] if s['id'] in secs), key=lambda k: secs[k])[:3]
    room = ' Shortest scenes: ' + ', '.join(f'{k} {secs[k]:.0f} s ({by_scene.get(k, 0)} words)' for k in shortest) + '.' if shortest else ''
    add = ('a step the script skips, a condition of a result, a worked number, a limit the paper states. Every added sentence needs its claim. ' + NO_PADDING)
    if total is not None:
        # 289.96 s must not print as "290 s" next to "290 to 310 s passes": near a limit, show the hundredths
        shown = _s(total) if all(abs(total - b) >= 0.5 for b in (lo, hi) if b is not None) else f'{total:.2f}'
        if total > hi:
            return ('WARN', f'the video is {shown} s; {passes}. Cut about {max(5, round((total - target) * words / total))} words of narration: '
                            'move glosses and conditions from the sentence to the screen, drop a detail, or drop a scene.' + where + ('' if given else '. ' + NO_PADDING))
        if lo is not None and total < lo:
            return ('WARN', f'the video is {shown} s; the target is {target:.0f} s and {lo:.0f} to {hi:.0f} s passes. Add about {max(5, round((target - total) * words / total))} words of narration that explain something: ' + add + room)
        return None
    if not str(script.get('lang', 'en')).lower().startswith('en') or not words: return None
    est = words / WORDS_PER_SECOND + 5
    if est > hi:
        return ('WARN', f'about {est:.0f} s of narration by word count ({words} words); {passes}. Cut about {round((est - target) * WORDS_PER_SECOND)} words before running tts.' + where)
    if lo is not None and est < lo - EST_SLACK:
        return ('WARN', f'about {est:.0f} s of narration by word count ({words} words): an estimate, and only the measured length counts ({lo:.0f} to {hi:.0f} s, target {target:.0f} s). '
                        f'About {round((target - est) * WORDS_PER_SECOND)} more words would reach the target: ' + add + room)
    return None


# ---------- labels of derived and opinion claims ----------
def label_gaps(J, C, script):
    """[(claim id, label)]: a derived or opinion claim whose `on_screen_label` is in no subtitle and no on-screen
    string of the scenes that use it. A label may describe the tag ("yellow tag 'our view'"): then the quoted words
    are what has to be there. None before the first preview."""
    on = onscreen_by_scene(J)
    if on is None: return None
    by_key = {k: (sid, sub) for k, sid, sub, _ in sentences(script)}
    out = []
    for c in C.get('claims', []):
        lab = str(c.get('on_screen_label') or '')
        if c.get('kind') not in ('derived', 'opinion') or not lab: continue
        used = [by_key[u] for u in c.get('used_in', []) if u in by_key]
        if not used: continue
        text = norm(' \n '.join(t for sid, sub in used for t in [sub] + on.get(sid, [])))
        quoted = [q for q in re.findall(r"'([^']{3,})'|\"([^\"]{3,})\"|\u201c([^\u201d]{3,})\u201d", lab)]
        wanted = [norm(next(x for x in q if x)) for q in quoted] or [norm(lab.strip(' ().'))]
        if not any(w and w in text for w in wanted): out.append((c.get('id'), lab))
    return out


# ---------- charts ----------
CHARTS = ('barCompare', 'lineChart', 'groupBars', 'hBars', 'ablationLadder')
DIRECTION_NOTE = re.compile(r'(higher|lower|more|less|fewer|smaller|larger|faster)\s+(is|=|are)\s+better|better\s*(→|->|↑|↓)|높을수록|낮을수록|작을수록|클수록', re.I)

def chart_scenes(J):
    """{scene id: [chart templates its factory calls]} read from the job's .js files."""
    out = {}
    for f in sorted(os.listdir(J)):
        if not f.endswith('.js'): continue
        try: js = open(os.path.join(J, f), encoding='utf-8').read()
        except OSError: continue
        parts = re.split(r'^export (?:const|function) (\w+)', js, flags=re.M)
        for name, body in zip(parts[1::2], parts[2::2]):
            used = [c for c in CHARTS if re.search(r'\b' + c + r'\s*\(', body)]
            if used: out[name] = used
    return out

def chart_gaps(J, script):
    """[(scene id, templates)]: scenes that draw a chart and show no note on which way is better. None before the first preview."""
    on = onscreen_by_scene(J)
    if on is None: return None
    ids = {s['id'] for s in script.get('scenes', [])}
    return [(sid, used) for sid, used in chart_scenes(J).items() if sid in ids and not any(DIRECTION_NOTE.search(t) for t in on.get(sid, []))]


def warn_rows(J, C, script):
    """WARN rows for a job on the current schema (older jobs are judged by the rules they were made under)."""
    if schema_of(C) < SCHEMA: return []
    rows = []
    for key, what in load_gaps(C, script):
        rows.append(('WARN', key, f'{what}: heard once, that is too much. Split the sentence or leave part of it to the screen '
                                  f'(at most {MAX_NUMBERS} numbers and {MAX_WORDS} words per sentence; a sentence that cannot be split: claims.json "allow_load": {{"{key}": "why"}})'))
    for sid, what in scene_gaps(C, script):
        rows.append(('WARN', sid, f'{what}: the scenes viewers follow say almost none. Split the scene, or leave the numbers to a chart and the names to a legend '
                                  f'(references/mechanism-scenes.md; a scene that cannot be split: claims.json "allow_load": {{"{sid}": "why"}})'))
    unlisted, unexplained, weak, small_type = term_gaps(J, C, script)
    for term, key in unlisted:
        rows.append(('WARN', key, f'"{term}" is not in script.json "terms": add it with the words that say what it is and what sets it apart (they are said or drawn where it first appears), '
                                  'put it in a group entry with other names of its kind, or "common" if this audience knows it'))
    for term, key, gloss in unexplained or []:
        rows.append(('WARN', key, f'"{term}" first appears here, but its gloss "{gloss}" is neither in this sentence, nor in the one before, nor on screen in this scene. '
                                  'Drawing it costs no narration: a chart row\'s `sub`, or glossary(ctx, [[term, gloss]], x, y, a)'))
    for key, gloss, why in weak:
        rows.append(('WARN', 'terms', f'"{key}": the gloss "{gloss}" does not explain it ({why}). Say what sets it apart, in the paper\'s words (who made it, what it is trained on, what it measures). '
                                      'Several names of one kind share one entry and are shown once: "RT-2-X, SpatialVLA, OpenVLA": "robot models it is compared with"'))
    for key, where, gloss, size in small_type:
        rows.append(('WARN', where, f'the gloss of "{key}" ("{gloss}") is drawn at {size:g} px: too small to read. Draw it at {MIN_GLOSS_PX} px or more '
                                    '(glossary() does; in a chart, give the legend its own line instead of squeezing it under a row label)'))
    for sid, tiny in small_text(J, script):
        rows.append(('WARN', f'on screen ({sid})', f'{len(tiny)} line(s) of text drawn under {MIN_TEXT_PX} px, too small to read on a phone: '
                     + '; '.join(f'"{t[:50]}" {p:g} px' for p, t in tiny[:3]) + (' …' if len(tiny) > 3 else '')
                     + f'. Draw them at {MIN_TEXT_PX} px or more: a larger font, fewer words on the line (a maxWidth squeezes the text), or the words to the narration'))
    lg = length_gap(J, script)
    if lg: rows.append((lg[0], 'length', lg[1]))
    for cid, lab in label_gaps(J, C, script) or []:
        rows.append(('WARN', cid, f'on_screen_label "{lab[:80]}" is not on screen (nor in the subtitle) in any scene that uses this claim: draw it, or quote in the label the exact words that are drawn'))
    missing, absent, unlisted = condition_gaps(J, C, script)
    for cid in missing:
        rows.append(('WARN', cid, 'says a number but has no "conditions": list what the paper attaches to it (benchmark and split, model and size, '
                                  'setting, baseline, hardware), or [] when the paper attaches nothing'))
    if unlisted:
        rows.append(('WARN', 'conditions', f'{len(unlisted)} claim(s) the video uses list no "conditions": {", ".join(unlisted[:12])}{" …" if len(unlisted) > 12 else ""}. '
                                           'A result without a number has conditions too ("on 14 tasks", "on Crafter and one DMLab task", "in simulation", '
                                           '"among the compared methods"): read the paper around each quote and list them, or [] for a definition or a '
                                           'description the paper attaches nothing to'))
    for u, cid, cond in absent or []:
        rows.append(('WARN', u, f'condition "{cond}" of {cid} is neither in this sentence nor on screen in its scene: say it, draw it, or correct the condition'))
    none, unquoted, left_out = setting_gaps(J, C, script)
    if none:
        rows.append(('WARN', 'settings', 'claims.json has no "settings". For every benchmark or environment whose results the video reports, read the paper\'s '
                                         'setup (Methods, Experiments, the appendix on benchmarks) and list what it fixes for all results there: model size, '
                                         'environment variant (sticky actions, difficulty, level set), step budget, data. '
                                         '"settings": {"Atari": {"quote": "<the paper\'s words>", "conditions": ["sticky actions", "200M model"]}}; '
                                         '{} when the paper runs one setup and the claims already say it'))
    for key, what in unquoted:
        rows.append(('WARN', 'settings', f'"{key}" {what}'))
    for cid, b, cond in left_out:
        rows.append(('WARN', cid, f'is about {b}, but its "conditions" leave out the {b} setting "{cond}" (claims.json "settings"): add it, so the '
                                  'sentence or the screen says it. A result measured otherwise (another model size) lists its own condition and '
                                  f'"setting_exceptions": {{"{cond}": "why"}}'))
    for g in end_card_gaps(J, script) or []:
        rows.append(('WARN', 'end card', f'the last scene does not show {g}'))
    scenes_done = os.path.exists(os.path.join(J, 'build', 'onscreen.json'))   # the title card is judged once scenes are written (step 8), not on the starter
    for t, name, words in (title_gaps(J, script) if scenes_done else []):
        rows.append(('WARN', 'title card', f'the title card says "{t}", but the abstract names the method "{name}" ("{words}"), and "{t}" is not part '
                                           f'of the paper\'s title either: a shorter name can be a family of methods or another paper. Use "{name}", or the paper\'s title'))
    for f, what in (title_art_gaps(J) if scenes_done else []):
        rows.append(('WARN', 'title card', f'the titleCard in {f} {what}: pass art: (ctx, box, t, a) => ... and draw the paper\'s key visual, one picture of '
                                           'its core idea (the method scene\'s drawing, when there is one). references/scene-authoring.md'))
    for sid, ts in pop_gaps(J, C) or []:
        rows.append(('WARN', f'on screen ({sid})', f'{len(ts)} thing(s) pop up from one frame to the next, at {", ".join(f"{t:g} s" for t in ts[:6])}{" …" if len(ts) > 6 else ""} '
                                                  'into the scene: nothing there, then all of it. Bring each in: fade it (alpha over 0.2-0.4 s), grow it, '
                                                  'or draw it along its path; a shape that is drawn only once its line arrives (`if (g >= 1)`) fades in instead. '
                                                  'A cut that is the point (a counter ticking): claims.json "allow_pop": {"' + sid + '": "why"}'))
    return rows


# ---------- sentences to rule on ----------
ABSOLUTE = re.compile(
    r"(?<!not )(?<!no )(?<!n't )\b(best|worst|the only|never|always(?!-on)|state[- ]of[- ]the[- ]art|sota|beats?|beating|outperform(?:s|ed|ing)?|surpass(?:es|ed|ing)?|"
    r"solves|solved|eliminate[sd]?|guarantee[sd]?|proves?|proven|no other|fastest|slowest|smallest|largest|highest|lowest|"
    r"cheapest|strongest|new record|human[- ]level|superhuman|perfect(?:ly)?|optimal|for the first time|first to|"
    r"the first(?! (?:step|stage|layer|frame|row|column|token|pass|half|term|one|two|three|part|time step|\d)))\b", re.I)
ONLY_NAME = re.compile(r"\b[Oo]nly (?=[A-Z][A-Za-z0-9-]*[A-Z0-9]|[A-Z][a-z]+[A-Z])")   # "only CQL beats ...": only + a method name
ABSOLUTE_KO = re.compile(r'(최고|최초|유일|항상|절대|압도|완벽|가장)')
UNIT = [
    (re.compile(r'\d[\d.,]*\s*(?:%|percent)\s+(?:better|worse|faster|slower|higher|lower|more|less|fewer|cheaper|smaller|larger|gain|improvement|drop|reduction|increase|decrease)', re.I),
     'percent of what: relative change, or percentage points?'),
    (re.compile(r'\d[\d.,]*\s*(?:x|×|times|-fold)\s+(?:faster|slower|smaller|larger|cheaper|more|less|fewer|better)\b', re.I),
     'a ratio: of what to what, under which setting, and is it time or speed?'),
    (re.compile(r'\b(?:succe\w+|solve[sd]?)\b[^.;]{0,40}?\d[\d.,]*\s*(?:%|percent)|\d[\d.,]*\s*(?:%|percent)\s+of the time', re.I),
     'a success rate, or a score / task progress the paper names differently?'),
    (re.compile(r'\bgeometric mean\b', re.I), 'is "geometric mean" the paper\'s own name for this aggregate?'),
    # a cost read as the cost of the whole benchmark when the paper's table gives it per game, per seed, per run (both writers of the
    # same paper did it: "each ProcGen run took 16.1 GPU days", for 16 games at 16.1 each)
    (re.compile(r'\d[\d.,]*\s*(?:(?:[ATHV]\d{2,3}|TPU(?:\s?v\d)?|GPU|accelerator|chip)s?[- ]?)+(?:days?|hours?|hrs?|weeks?|months?|years?)\b'
                r'|\b\d[\d.,]*\s*(?:[ATHV]\d{2,3}\s*)?(?:GPUs?|TPUs?|chips?)\s+(?:for|over|in)\s+(?:about\s+)?\d[\d.,]*\s*(?:days?|hours?|weeks?)\b'
                r'|\d[\d.,]*\s*(?:[kMGTPE]?FLOPs|(?:peta|exa|zetta)flops?|kWh|MWh)\b|\$\s?\d|\b\d[\d.,]*\s*(?:dollars|USD)\b', re.I),
     'a cost: per what (one run, one seed, one task or game, one GPU) or in total, as the paper\'s table gives it? Does the sentence or the screen say so?'),
]
LOWER_BETTER = re.compile(r'\b(error|loss|nll|perplexity|fid|collisions?|latency|wer|cer|rmse|mae|ade|fde|regret|failure rate|cost|violations?)\b', re.I)
DIRECTION = re.compile(r'\b(highest|higher|lowest|lower|best|worst|better|worse|gains?|improv\w+|drop(?:s|ped)?|rises?|rose|increase[sd]?|decrease[sd]?)\b', re.I)


def rule_rows(J, C, script):
    """[{id, rule, where, text, ask}]: the sentences and on-screen strings a verifier rules on, in script order."""
    claims = [c for c in C.get('claims', []) if c.get('id')]
    backing = {}
    for c in claims:
        for u in c.get('used_in', []): backing.setdefault(u, []).append(c)
    out = []
    def add(rule, where, text, ask): out.append({'rule': rule, 'where': where, 'text': ' '.join(str(text).split()), 'ask': ask})
    def scan(where, text, cited, skip=()):
        """Rows for one string; returns the (rule, word) pairs it raised, so an on-screen echo is not listed twice."""
        ko = bool(re.search(r'[\uac00-\ud7a3]', text)); raised = set()
        words = {m.group(0).lower() for m in ABSOLUTE.finditer(text)} | ({m.group(0) for m in ABSOLUTE_KO.finditer(text)} if ko else set())
        if ONLY_NAME.search(text): words.add('only')
        words = sorted(w for w in words if ('absolute', w) not in skip)
        if words:
            src = [c['id'] for c in cited if (c.get('kind') != 'table' or valid_table_evidence(c))
                   and any(w in norm(c.get('quote', '') + ' ' + ' '.join(map(str, c.get('values', [])))) for w in words)]
            add('absolute', where, text, f'"{", ".join(words)}": ' + (f'the word is in the quote of {", ".join(src)}; is the paper\'s qualifier (among which methods, on which benchmark, "to our knowledge") kept here?'
                                                                       if src else 'not a word of any quote cited here. Does the paper say it, with which qualifier, and is the qualifier kept?'))
            raised |= {('absolute', w) for w in words}
        for i, (rx, ask) in enumerate(UNIT):
            if rx.search(text) and ('unit', i) not in skip: add('unit', where, text, ask); raised.add(('unit', i))
        m = LOWER_BETTER.search(text)
        note = DIRECTION_NOTE.search(text)   # a chart note that already says "lower is better" for such a metric is the answer, not a question
        if note and re.match(r'lower|less|fewer|smaller|낮|작', note.group(0), re.I): m = None
        if m and DIRECTION.search(text) and ('direction', m.group(0).lower()) not in skip:
            add('direction', where, text, f'lower is usually better for "{m.group(0).lower()}": does the wording point the way the paper\'s numbers do?')
            raised.add(('direction', m.group(0).lower()))
        return raised
    on = onscreen_by_scene(J) or {}
    for s in script.get('scenes', []):
        raised, subs = set(), [norm(sub) for sub, _ in s.get('s', [])]
        for k, (sub, _) in enumerate(s.get('s', [])):
            key = f"{s['id']}.{k}"
            raised |= scan(key, sub, backing.get(key, []))
        cited = [c for k in range(len(s.get('s', []))) for c in backing.get(f"{s['id']}.{k}", [])]
        seen = set()
        for t in on.get(s['id'], []):
            n = norm(t)
            # a caption line is part of a subtitle, and a label that repeats a word already listed for this scene adds nothing
            if len(n) < 6 or n in seen or any(n in sub for sub in subs): continue
            seen.add(n); raised |= scan(f"on screen ({s['id']})", t, cited, skip=raised)
    if schema_of(C) < SCHEMA:   # jobs made before claims listed their conditions: the verifier lists them itself
        said = number_sentences(C, script)
        n = sum(1 for c in claims if c['id'] in said and conditions_of(c) is None)
        if n: add('conditions', 'claims.json', f'{n} claims back a number and list no conditions',
                  'for each number sentence in the table above: name the conditions the paper attaches and check that the sentence or its scene keeps them')
    for sid, used in chart_gaps(J, script) or []:
        add('chart', f'on screen ({sid})', f'{", ".join(used)} with no note on which way is better',
            'is one direction better here (accuracy, error, time, cost)? Then the chart says so ("higher is better" / "lower is better"); if not, say what the scale is')
    if schema_of(C) < SCHEMA:   # the load and the terms of a job made before these were checked: one row each, for the verifier
        heavy = [k for k, _ in load_gaps(C, script)] + [k for k, _ in scene_gaps(C, script)]
        if heavy: add('load', 'script.json', f'{len(heavy)} sentences carry more than {MAX_NUMBERS} numbers or {MAX_WORDS} words: {", ".join(dict.fromkeys(heavy))}',
                      'heard once, can a viewer hold each of these? Name the ones that have to be split')
        terms = detected_terms(script, on)
        if terms: add('terms', 'script.json', f'{len(terms)} acronyms and names: ' + ', '.join(f'{t} ({k})' for t, k in terms.items()),
                      'which of these does a viewer who knows basic ML, but not this subfield, meet without being told what it is?')
        labs = label_gaps(J, C, script)
        if labs: add('label', 'claims.json', '; '.join(f'{cid}: {lab[:60]}' for cid, lab in labs), 'these labels were not found on screen where the claim is used: is each derived or opinion claim marked as such there?')
    else:
        common = [', '.join(ms) for ms, g in term_entries(script) if g.lower() == 'common']
        if common: add('terms', 'script.json', 'marked "common" (no gloss): ' + ', '.join(common), 'does a viewer who knows basic ML, but not this subfield, know every one of these?')
        glossed = [f'{", ".join(ms)} = {g}' for ms, g in term_entries(script) if g.lower() != 'common']
        if glossed: add('terms', 'script.json', 'glosses: ' + '; '.join(glossed), 'is each gloss true to the paper, and does it tell this viewer what the thing is, not only what kind of thing? Is a group really one kind?')
        if C.get('allow_load'): add('load', 'claims.json', 'excused from the load limit: ' + '; '.join(f'{k} ({v})' for k, v in C['allow_load'].items()), 'can each of these really not be split?')
    for sid, label, k, m in reveal_gaps(J, script) or []:
        add('reveal', f'on screen ({sid}.{k})', label,
            f'drawn during sentence {sid}.{k}, but first said in {sid}.{m}: the viewer reads a word nobody has said yet. Does it come in with '
            f'that sentence (S.P({m}))? Fine only when the picture is meant to be seen whole first (the panels of a comparison).')
    gaps = end_card_gaps(J, script)
    if gaps and schema_of(C) < SCHEMA: add('end card', f"on screen ({script['scenes'][-1]['id']})", 'the last scene', 'it does not show ' + '; '.join(gaps))
    # An id names the rule, the place and the text, so it stays the same from one round of verification to the next
    # and changes when the sentence does: a row written for the old wording does not cover the new one.
    used = set()
    for r in out:
        h = hashlib.sha1(f"{r['rule']}|{r['where']}|{r['text']}".encode()).hexdigest()
        n = 4
        while f'R-{h[:n]}' in used: n += 1
        r['id'] = f'R-{h[:n]}'; used.add(r['id'])
    return out
