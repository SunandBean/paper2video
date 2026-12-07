#!/usr/bin/env python3
"""Mechanical cross-check (layer 1 of references/verification.md).

    python3 scripts/check_claims.py <job> [--strict]

A short (<id>/shorts/<slug>) is handed to scripts/check_short.py, which adds the rules for shorts and then
runs the same checks on the claims the short uses. --strict: exit code 1 on a WARN too.

Checks jobs/<job>/claims.json against paper/paper.txt and the script/scenes:
  * kind=quote   the quote appears verbatim (whitespace/hyphenation-insensitive) in the paper text
  * kind=table   a table line contains the row label and every listed value; the table caption exists
  * kind=derived needs `from` (existing claim ids), `derivation`, and `on_screen_label`
  * kind=opinion needs `on_screen_label` (how the video marks it as interpretation)
  * coverage     every number in subtitles, narration text, string literals in the job's .js files, and
                 build/onscreen.json (every string the player actually drew; written by `p2v preview`
                 and `p2v render`) is covered by some claim (values / quote / text) or by `allow_numbers`
  * conditions   ("schema": 2 in claims.json, as in the job template) a claim that backs a spoken or shown number
                 lists the `conditions` the paper attaches to it, and each one is in the sentence that says the
                 number or on screen in its scene; the last scene shows license, "not affiliated", narration voice
  * to rule on   absolutes, unit phrases and metric directions are listed for the writer and the verifier
                 (scripts/rules.py, references/error-types.md); they never count as FAIL or WARN
Writes build/VERIFY_auto.md. Exit code 1 if anything FAILs. WARNs go to the verifier for judgment.
"""
import bisect, difflib, json, os, re, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2v_paths import JOBS  # noqa: E402

def norm(s):
    s = unicodedata.normalize('NFKC', s)
    s = s.replace('\u2212', '-').replace('\u2013', '-').replace('\u2014', '-').replace('\u00ad', '')
    s = re.sub(r'-\s*\n\s*', '', s)            # de-hyphenate line breaks
    s = re.sub(r'\s+', ' ', s)
    return s.lower().strip()

# A shown number keeps its sign, exponent and power, so "-3" is not covered by "3", nor "1e-3" by "1" and "3".
# A minus counts as a sign only when it does not follow a word character ("2-3" is a range: 2 and 3).
NUM = re.compile(r'(?<![\w.])([-+]?)(\d+(?:[.,]\d+)*)((?:[eE][-+]?\d+)|(?:\^\{?[-+]?\d+\}?))?')
def nums(s):
    s = re.sub(r'[\u2460-\u24ff\u2776-\u2793]', ' ', s)   # circled step numbers (①, ⑪) are labels, not data
    s = unicodedata.normalize('NFKC', s).replace('\u2212', '-')
    out = []
    for m in NUM.finditer(s):
        if re.match(r'-?D(?![A-Za-z])', s[m.end():]) and not m.group(3): continue   # "3D", "4D", "1-D": names, not data
        sign, v, ex = m.group(1), m.group(2), m.group(3) or ''
        v = v.replace(',', '') if re.fullmatch(r'\d{1,3}(,\d{3})+', v) else v
        ex = ex.replace('{', '').replace('}', '').replace('E', 'e')
        v = v.rstrip('.')
        # 67.0 and 67 are the same value; "1.000" may be a European thousand, so it is left as written
        if '.' in v and ',' not in v and not re.fullmatch(r'\d{1,3}\.\d{3}', v): v = v.rstrip('0').rstrip('.')
        out.append(('-' if sign == '-' else '') + v + ex)
    return out

# Numbers spoken as English words in TTS text ("sixty point nine", "forty-seven", "two hundred and twelve").
# A lone "one" or "zero" is skipped ("one model", "measure-zero"); punctuation ends a number ("three, one hundred").
_UNITS = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen '
                                      'fifteen sixteen seventeen eighteen nineteen'.split())}
_TENS = {w: 10 * i for i, w in enumerate('_ _ twenty thirty forty fifty sixty seventy eighty ninety'.split()) if i >= 2}
_SCALE = {'hundred': 100, 'thousand': 1000, 'million': 10 ** 6, 'billion': 10 ** 9}
def spoken_numbers(s):
    toks = re.findall(r"[a-z]+|[,.;:!?]", s.lower().replace('-', ' '))
    out, i = [], 0
    while i < len(toks):
        if toks[i] == 'point' and i + 1 < len(toks) and (toks[i + 1] == 'oh' or toks[i + 1] in _UNITS and _UNITS[toks[i + 1]] < 10) \
                and not (i and (toks[i - 1] in _UNITS or toks[i - 1] in _TENS)):        # "point five" = 0.5
            j, d = i + 1, ''
            while j < len(toks) and (toks[j] == 'oh' or toks[j] in _UNITS and _UNITS[toks[j]] < 10): d += str(_UNITS.get(toks[j], 0)); j += 1
            out.append(('0.' + d).rstrip('0').rstrip('.') or '0'); i = j; continue
        if toks[i] not in _UNITS and toks[i] not in _TENS and not (toks[i] == 'a' and i + 1 < len(toks) and toks[i + 1] in _SCALE):
            i += 1; continue
        j, total, cur, words = i, 0, 0, 0
        while j < len(toks):
            t = toks[j]
            if 10 <= cur <= 99 and not total and words in (1, 2) and t == 'oh' and j + 1 < len(toks) \
                    and toks[j + 1] in _UNITS and 0 < _UNITS[toks[j + 1]] < 10:          # "nineteen oh five" = 1905
                cur = cur * 100 + _UNITS[toks[j + 1]]; j += 2; words += 2; break
            two_digit_next = (t in _TENS) or (t in _UNITS and _UNITS[t] >= 10)
            if 10 <= cur <= 99 and not total and two_digit_next and words in (1, 2):
                # year reading: "nineteen ninety" = 1990, "twenty twenty six" = 2026
                nxt = _TENS.get(t, _UNITS.get(t, 0)); j += 1; words += 1
                if t in _TENS and j < len(toks) and toks[j] in _UNITS and 0 < _UNITS[toks[j]] < 10: nxt += _UNITS[toks[j]]; j += 1; words += 1
                cur = cur * 100 + nxt; break
            if t in _UNITS:
                if cur % 10 or 10 <= cur % 100 < 20: break          # "three one" / "twelve three" are two numbers
                cur += _UNITS[t]
            elif t in _TENS:
                if cur % 100: break
                cur += _TENS[t]
            elif t == 'a' and j + 1 < len(toks) and toks[j + 1] in _SCALE: cur += 1
            elif t in _SCALE and (cur or total):
                if _SCALE[t] == 100: cur *= 100
                else: total += cur * _SCALE[t]; cur = 0
            elif t == 'and' and words and j + 1 < len(toks) and (toks[j + 1] in _UNITS or toks[j + 1] in _TENS): pass
            elif t == ',' and j and toks[j - 1] in ('thousand', 'million', 'billion') and j + 1 < len(toks) \
                    and (toks[j + 1] in _UNITS or toks[j + 1] in _TENS): pass      # "one thousand, one hundred"
            else: break
            words += 1; j += 1
        val = str(total + cur)
        if j < len(toks) and toks[j] == 'point' and j + 1 < len(toks) and (toks[j + 1] in _UNITS or toks[j + 1] == 'oh'):
            d = ''; j += 1
            while j < len(toks) and (toks[j] == 'oh' or toks[j] in _UNITS and _UNITS[toks[j]] < 10): d += str(_UNITS.get(toks[j], 0)); j += 1
            val = (val + '.' + d).rstrip('0').rstrip('.'); words += 2
        if not (words == 1 and toks[i] in ('one', 'zero')):
            out.append(val)
        i = max(j, i + 1)
    return out

# what may follow "Table N" in a caption: ':' or '.', or one non-word glyph such as '⋃︀' or '|' (not ',' ';' '(' or a word)
CAPSEP = r'\s*(?::|\.(?:\s|$)|[^\w\s.,;:()\[\]])'

def string_literals(js):
    js = re.sub(r'//[^\n]*', '', js)
    lits = re.findall(r"'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`|\"((?:[^\"\\\n]|\\.)*)\"", js)
    for parts in lits:
        s = next(p for p in parts if p is not None) if any(parts) else ''
        s = re.sub(r'\$\{[^}]*\}', ' ', s)
        if not re.search(r'\d', s) or not re.search(r'[A-Za-z\uac00-\ud7a3%×≈]', s): continue
        if re.search(r'[;{}]', s): continue  # shader / code strings
        if re.match(r'^\s*(#|rgba?\(|hsla?\(|/|\.|[\d.]+\s*(px|em|%)?\s*$)', s) or 'px ' in s or 'http' in s: continue
        yield s

MIN_QUOTE = 8   # characters after normalising: shorter than this, a match proves nothing

class Passages:
    """The paper's words with their line numbers, to name the passage closest to a quote that is not in the paper.
    A word broken at a line end ("experi-\\nmentation") is one word, as norm() reads it."""
    def __init__(self, raw):
        raw = unicodedata.normalize('NFKC', raw).replace('−', '-').replace('–', '-').replace('—', '-').replace('­', '')
        nl = [m.start() for m in re.finditer('\n', raw)]
        self.words, self.keys, self.line, self.at = [], [], [], {}
        toks = list(re.finditer(r'\S+', raw))
        i = 0
        while i < len(toks):
            m, w = toks[i], toks[i].group()
            while w.endswith('-') and i + 1 < len(toks) and '\n' in raw[toks[i].end():toks[i + 1].start()]:
                i += 1; w = w[:-1] + toks[i].group()
            k = key(w)
            if k:
                self.at.setdefault(k, []).append(len(self.keys))
                self.words.append(w); self.keys.append(k); self.line.append(1 + bisect.bisect_left(nl, m.start()))
            i += 1

    def closest(self, text):
        """(line, share alike 0-1, the paper's words, where they first differ in words) or None."""
        mine_words = [w for w in text.split() if key(w)]; q = [key(w) for w in mine_words]
        if not q: return None
        votes = {}
        for i, w in enumerate(q):
            hits = self.at.get(w, [])
            if len(hits) > 150: continue       # "the", "of": no help in finding the place
            for p in hits: votes[p - i] = votes.get(p - i, 0) + 1 / (1 + len(hits) ** .5)
        if not votes: return None
        best = None
        for s0 in sorted(votes, key=votes.get, reverse=True)[:5]:
            for s in range(max(0, s0 - 3), s0 + 4):
                for n in range(max(1, len(q) - 3), len(q) + 4):
                    win = self.keys[s:s + n]
                    if not win: continue
                    r = difflib.SequenceMatcher(None, ' '.join(q), ' '.join(win), autojunk=False).ratio()
                    if not best or r > best[0]: best = (r, s, n)
        r, s, n = best
        diff = None
        for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, q, self.keys[s:s + n], autojunk=False).get_opcodes():
            if op != 'equal':
                mine, theirs = ' '.join(mine_words[a0:a1][:3]),' '.join(self.words[s + b0:s + b1][:3])
                diff = (f'"{mine}" is not in the paper\'s words' if op == 'delete' else f'the paper has "{theirs}" there, which the quote leaves out' if op == 'insert'
                        else f'"{mine}" where the paper has "{theirs}"'); break
        return self.line[s], r, ' '.join(self.words[s:s + n]), diff

def key(w): return re.sub(r'[^\w]', '', w.lower())

def quote_row(c, paper, passages):
    """(status, detail) for a kind=quote claim: found, or what is wrong and what to put there instead."""
    raw = c.get('quote', '')
    if not isinstance(raw, str) or not raw.strip():
        said = c.get('text') if isinstance(c.get('text'), str) else ''
        where = ''
        if said and len(norm(said)) >= MIN_QUOTE and norm(said) in paper:
            where = ' Its "text" is in paper.txt word for word: copy it into "quote" (and let "text" say what the video says).'
        elif said:
            near = passages.closest(said)
            if near and near[1] >= .5: where = f' The paper passage closest to its "text" is at paper.txt line {near[0]}: "{near[2][:160]}". Copy the words that back the claim from there.'
        return 'FAIL', ('kind "quote" has no "quote": put the paper\'s own words there, copied from paper.txt ("text" is what the video says, in its own words).' + where)
    q = norm(raw)
    if len(q) < MIN_QUOTE:
        return 'FAIL', f'quote "{raw}" is {len(q)} characters: too short to prove anything. Copy at least {MIN_QUOTE} characters from paper.txt, a phrase or the sentence that says it'
    if q in paper: return 'PASS', 'quote found'
    near = passages.closest(raw)
    if not near or near[1] < .5:
        return 'FAIL', (f'quote NOT found: "{raw[:90]}". Nothing in paper.txt is close: a quote is the paper\'s own words, not a paraphrase. '
                        'Search paper.txt for the sentence that says it and copy it (math glyphs often differ: quote the prose around them)')
    line, r, words, diff = near
    d = f' First difference: {diff}.' if diff else ''
    return 'FAIL', (f'quote NOT found: "{raw[:90]}". Closest is paper.txt line {line} ({r:.0%} alike): "{words[:200]}".{d} '
                    'Copy the paper\'s words exactly (a shorter piece of them is fine)')

def claim_numbers(c):
    """Every number a claim vouches for (values, and the numbers in its quote, text, row, derivation and table)."""
    ns = set()
    for v in c.get('values', []): ns.update(nums(str(v)))
    for f in ('quote', 'text', 'row', 'derivation', 'table'): ns.update(nums(c.get(f, '')))
    return ns

def check(J, paper_raw, C, script):
    """Rows (status, id, detail) for the job folder J: claims document C against the paper text, then number
    coverage of the script, the .js files in J and J/build/onscreen.json."""
    paper = norm(paper_raw)
    lines = [norm(l) for l in paper_raw.splitlines()]
    claims = C.get('claims', [])
    sent_keys = {f"{s['id']}.{k}" for s in script['scenes'] for k in range(len(s['s']))}
    rows = []  # (status, id, detail)
    seen_ids = set()
    for i, c in enumerate(claims):
        if not c.get('id'): rows.append(('FAIL', f'#{i}', 'claim has no id')); c['id'] = f'#{i}'
        elif c['id'] in seen_ids: rows.append(('FAIL', c['id'], 'duplicate claim id'))
        seen_ids.add(c['id'])
    ids = {c['id'] for c in claims}
    passages = None
    for c in claims:
        k, cid = c.get('kind'), c.get('id')
        bad_refs = [u for u in c.get('used_in', []) if u not in sent_keys]
        if bad_refs:
            scenes = {s['id']: len(s['s']) for s in script['scenes']}
            hint = '; '.join(f'{u}: scene "{u.rsplit(".", 1)[0]}" has sentences 0-{scenes[u.rsplit(".", 1)[0]] - 1}' if u.rsplit('.', 1)[0] in scenes
                             else f'{u}: no scene "{u.rsplit(".", 1)[0]}"' for u in bad_refs[:3])
            rows.append(('WARN', cid, f'used_in refers to unknown sentence(s) {bad_refs} ({hint}). A key is <scene id>.<sentence index from 0> of script.json: point it at the sentence that says this'))
        if k == 'quote':
            passages = passages or Passages(paper_raw)
            st, detail = quote_row(c, paper, passages)
            rows.append((st, cid, detail))
        elif k == 'table':
            cap = norm(c.get('table', ''))
            # "Table 2:" (most styles), "Table 2." (CVPR), a glyph separator ("Table 2 ⋃︀ ...", some LaTeX classes)
            # or "Table 2 Results ..." at a line start (no separator)
            is_cap = lambda l: re.match(re.escape(cap) + CAPSEP, l) or re.match(re.escape(cap) + r' [a-z]', l)
            if not cap or not re.search(re.escape(cap) + CAPSEP, paper) and not any(is_cap(l) for l in lines):
                have = sorted({m.group(1) for l in lines for m in [re.match(r'(table [0-9ivxlc]+(?:\.[0-9]+)*)(?:' + CAPSEP + r'| [a-z])', l)] if m},
                              key=lambda t: (len(t), t))
                rows.append(('FAIL', cid, f'caption "{c.get("table", "")}" not found. "table" is the caption\'s label as paper.txt writes it'
                                          + (f'; paper.txt has: {", ".join(have[:12])}' if have else '; paper.txt has no "Table N" caption: use kind "quote" with the sentence that gives the number'))); continue
            row, vals = norm(c.get('row', '')), [norm(str(v)) for v in c.get('values', [])]
            if not row or not vals:
                rows.append(('FAIL', cid, f'table claim needs "table", "row" and "values" (missing: {", ".join(f for f, v in (("row", row), ("values", vals)) if not v)})')); continue
            # search only the cited table: between the previous and the next table caption around it
            # (captions sit above or below their table depending on the template)
            # every caption line (Arabic or Roman numbering, any repeat such as a list of tables) is a boundary;
            # each occurrence of the cited caption gets its own scope and any of them may hold the row
            bounds = [i for i, l in enumerate(lines) if re.match(r'table [0-9ivxlc]+(?:\.[0-9]+)*(?:' + CAPSEP + r'| [a-z])', l)]
            capl = [i for i, l in enumerate(lines) if is_cap(l)]
            scopes = []
            for c0 in capl:
                lo = max([i for i in bounds if i < c0], default=-1) + 1
                hi = min([i for i in bounds if i > c0], default=len(lines))
                scopes.append(lines[lo:hi])
            scope = [l for sc in scopes for l in sc] if scopes else lines
            # a value must stand alone: "60" must not match inside "60.9" or "160"
            has = lambda l, v: re.search(r'(?<![\d.])' + re.escape(v) + r'(?![\d]|\.\d)', l)
            hit = [l for l in scope if row in l and all(has(l, v) for v in vals)]
            detail = f'{c.get("table")} row "{c.get("row")}" = {c.get("values")}'
            if not hit:
                with_row = [l for l in scope if row in l]
                if with_row:
                    l = max(with_row, key=lambda l: sum(bool(has(l, v)) for v in vals))
                    miss = [v for v in vals if not has(l, v)]
                    detail += (f'  NOT matched on one line. The line with "{c.get("row")}" in {c.get("table")} reads: "{l[:160]}"; it lacks {miss}. '
                               'Put in "values" only numbers of that line, as written there (a row split over two lines: quote it instead)')
                else:
                    detail += (f'  NOT matched: no line of {c.get("table")} has "{c.get("row")}". "row" is the row label as paper.txt writes it '
                               '(often abbreviated); search the table in paper.txt and copy it')
            rows.append(('PASS' if hit else 'FAIL', cid, detail))
        elif k == 'derived':
            miss = [f for f in ('from', 'derivation', 'on_screen_label') if not c.get(f)]
            unk = [f for f in c.get('from', []) if f not in ids]
            st = 'WARN' if (miss or unk) else 'REVIEW'
            rows.append((st, cid, f'derived: {c.get("derivation", "")[:80]}' + (f'  missing {miss}: "from" lists the claim ids it is computed from, "derivation" the arithmetic, '
                                                                                 '"on_screen_label" the words the screen shows to mark it as computed (e.g. "our estimate")' if miss else '')
                                                                             + (f'  unknown ids {unk}: "from" takes ids of claims in this file' if unk else '')))
        elif k == 'opinion':
            rows.append(('REVIEW' if c.get('on_screen_label') else 'WARN', cid, 'opinion' + ('' if c.get('on_screen_label') else
                         ': no "on_screen_label". Add the words the screen shows to mark it as the video\'s view (e.g. "our view"), and draw them in the scene')))
        else:
            rows.append(('FAIL', cid, f'unknown kind {k!r}: kind is one of "quote" (the paper\'s words), "table" (a value of a table row), '
                                      '"derived" (computed from other claims), "opinion" (the video\'s view)'))
    # coverage
    allowed = set()
    for k in C.get('allow_numbers', {}):
        allowed.update(nums(k) or [k])
    covered = set(allowed)
    failed = {r[1] for r in rows if r[0] == 'FAIL'}   # a failed claim cannot vouch for a number
    for c in claims:
        if c['id'] in failed: continue
        for v in c.get('values', []): covered.update(nums(str(v)))
        for f in ('quote', 'text', 'row', 'derivation', 'table'): covered.update(nums(c.get(f, '')))
    # numbers each sentence's own claims vouch for (claims list the sentences they back in `used_in`)
    by_sent = {}
    for c in claims:
        if c['id'] in failed: continue
        ns = set()
        for v in c.get('values', []): ns.update(nums(str(v)))
        for f in ('quote', 'text', 'row', 'derivation', 'table'): ns.update(nums(c.get(f, '')))
        for u in c.get('used_in', []): by_sent.setdefault(u, set()).update(ns)
    shown = []
    for s in script['scenes']:
        for kk, (sub, tts) in enumerate(s['s']):
            key = f'{s["id"]}.{kk}'
            shown += [(n, f'{key} subtitle') for n in nums(sub)]
            spoken = nums(tts) + spoken_numbers(tts)
            shown += [(n, f'{key} narration') for n in spoken]
            for n in sorted(set(nums(sub)) | set(spoken)):
                small = re.fullmatch(r'\d', n) or n == '10'   # small counts ("four views", "two stages") need no used_in link
                if n in covered and n not in allowed and not small and n not in by_sent.get(key, set()):
                    owners = [c['id'] for c in claims if c['id'] not in failed and n in claim_numbers(c)]
                    rows.append(('WARN', key, f'{n} is covered by a claim, but not by one whose used_in lists {key}. If it is the same quantity, add "{key}" to '
                                              f'"used_in" of {", ".join(owners[:3]) or "that claim"}; if it is another one, add a claim for it'))

    onscreen = os.path.join(J, 'build', 'onscreen.json')
    if os.path.exists(onscreen):
        newest = max(os.path.getmtime(os.path.join(J, f)) for f in os.listdir(J) if f.endswith('.js') or f == 'script.json')
        if os.path.getmtime(onscreen) < newest:
            rows.append(('WARN', 'onscreen', 'build/onscreen.json is older than script.json/scenes: run `p2v preview` (or render) again'))
        for it in json.load(open(onscreen, encoding='utf-8')).get('items', []):
            shown += [(n, f'on screen ({it.get("scene")}): "{it.get("text", "")[:50]}"') for n in nums(it.get('text', ''))]
    elif any(f.endswith('.js') for f in os.listdir(J)):
        rows.append(('INFO', 'onscreen', 'no build/onscreen.json yet: numbers drawn from JS values are checked after `p2v preview`'))
    for f in sorted(os.listdir(J)):
        if f.endswith('.js'):
            for lit in string_literals(open(os.path.join(J, f), encoding='utf-8').read()):
                shown += [(n, f'{f}: "{lit.strip()[:50]}"') for n in nums(lit)]
    unc = {}
    for n, where in shown:
        if n not in covered: unc.setdefault(n, []).append(where)
    for n, w in sorted(unc.items(), key=lambda x: x[0]):
        rows.append(('WARN', f'num {n}', f'not covered by any claim; shown at {w[:3]}' + (' …' if len(w) > 3 else '')
                     + '. A number from the paper: a claim whose quote, row or values hold it. Not data (a year, a step label, an axis tick): '
                       f'claims.json "allow_numbers": {{"{n}": "why"}}. A typo: correct it where it is shown'))
    return rows

def report(job, J, rows, n_claims, strict=False, to_rule=None, quiet=False, story_hints=None):
    """Write J/build/VERIFY_auto.md, print the rows that are not PASS, and return the exit code.
    `to_rule` (scripts/rules.py): sentences where videos went wrong before. They are listed, never counted."""
    n_fail = sum(r[0] == 'FAIL' for r in rows); n_warn = sum(r[0] == 'WARN' for r in rows)
    os.makedirs(os.path.join(J, 'build'), exist_ok=True)
    cell = lambda s: ' '.join(str(s).replace('|', '/').split())
    with open(os.path.join(J, 'build', 'VERIFY_auto.md'), 'w', encoding='utf-8') as f:
        f.write(f'# Mechanical cross-check: {job}\n\nFAIL {n_fail} · WARN {n_warn} · claims {n_claims}\n\n| status | id | detail |\n|---|---|---|\n')
        for r in rows: f.write(f'| {r[0]} | {r[1]} | {r[2].replace("|", "/")} |\n')
        if to_rule:
            f.write('\n## To rule on\n\nPlaces where earlier videos went wrong (references/error-types.md). Most are fine. The writer reads each one against the\n'
                    'paper and fixes the sentence or leaves it; the verifier gives every id a verdict.\n\n| id | type | where | text | the question |\n|---|---|---|---|---|\n')
            for r in to_rule: f.write(f'| {r["id"]} | {r["rule"]} | {r["where"]} | {cell(r["text"])[:220]} | {cell(r["ask"])} |\n')
        if story_hints:
            f.write('\n## Story hints\n\nScenes that read like a list, and scene openings that start over (scripts/story.py, found by counting words).\n'
                    'Not counted. The writer reads each and rewrites what is a real list or jump; the story reader (`p2v story`) rules on each.\n\n'
                    '| scene | kind | the question |\n|---|---|---|\n')
            for where, kind, text in story_hints: f.write(f'| {where} | {kind} | {cell(text)} |\n')
    if quiet: return 1 if n_fail or (strict and n_warn) else 0
    for r in rows:
        if r[0] != 'PASS': print(f'{r[0]:6} {r[1]:10} {r[2]}')
    if to_rule:
        kinds = {}
        for r in to_rule: kinds[r['rule']] = kinds.get(r['rule'], 0) + 1
        print(f'to rule on: {len(to_rule)} ({", ".join(f"{n} {k}" for k, n in kinds.items())}): section "To rule on" of build/VERIFY_auto.md')
    if story_hints:
        print(f'story hints: {len(story_hints)} ({", ".join(f"{w} {k}" for w, k, _ in story_hints)}): section "Story hints" of build/VERIFY_auto.md')
    print(f'\nFAIL {n_fail}  WARN {n_warn}  PASS {sum(r[0] == "PASS" for r in rows)}  -> {os.path.join(J, "build", "VERIFY_auto.md")}')
    return 1 if n_fail or (strict and n_warn) else 0

def main():
    args = [a for a in sys.argv[1:] if a != '--strict']; strict = '--strict' in sys.argv[1:]
    if not args: sys.exit(__doc__)
    job = args[0]; J = os.path.join(JOBS, job)
    if '/shorts/' in job:
        import check_short
        sys.exit(check_short.check_ref(job, strict=strict))
    paper_raw = open(os.path.join(J, 'paper', 'paper.txt'), encoding='utf-8').read()
    def load(f):   # a file that does not parse: where, in one line, so the spot is fixed and the file is not rewritten
        try: return json.load(open(os.path.join(J, f), encoding='utf-8'))
        except ValueError as e: sys.exit(f'FAIL   {f} is not valid JSON: {e}. Fix that spot (often a trailing comma or a missing quote) and run p2v check again')
    C = load('claims.json'); script = load('script.json')
    import rules   # the conditions and end-card rules of the current schema, and the sentences to rule on
    rows = check(J, paper_raw, C, script) + rules.warn_rows(J, C, script)
    hs = rules.story.hints(script) if rules.story.applies(script) else []
    sys.exit(report(job, J, rows, len(C.get('claims', [])), strict, to_rule=rules.rule_rows(J, C, script), story_hints=hs))

if __name__ == '__main__':
    main()
