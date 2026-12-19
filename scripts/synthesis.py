#!/usr/bin/env python3
"""Compile a local, version-pinned multi-paper storyboard. No reader or media tools."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

from check_claims import _SCALE, _TENS, _UNITS, spoken_numbers, nums, claim_numbers, string_literals
from rules import benchmarks_of
from fetch_paper import LICENSES


MARKERS = {'ILLUSTRATION', 'SYNTHESIS'}
VERSION = r'(\d{4}\.\d{4,5}|[a-z][a-z-]*(?:\.[A-Z]{2})?/\d{7})v[1-9]\d*'
# Keep signs, precision, exponents and %: a different unit is not the same observation.
# Keep ASCII model identifiers intact, but allow unspaced text such as 약99% or 達到99%.
_LITERAL = (r'(?:(?<![A-Za-z_\d])|(?<=[A-Za-z_])(?=\d+(?:\.\d+)?(?:\s*%|\s+per\s*cent\b)))'
            r'[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?|(?<!\.)\.\d+)')
NUM = re.compile(_LITERAL + r'(?:[ \t]*%)?')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value, where):
    require(isinstance(value, str) and value.strip() and '\0' not in value, f'{where}: expected nonblank text')
    value.encode('utf-8')
    return value


def fields(obj, where, required, optional=''):
    require(isinstance(obj, dict), f'{where}: expected an object')
    missing = set(required.split()) - obj.keys()
    unknown = obj.keys() - set((required+' '+optional).split())
    require(not missing, f'{where}: missing {sorted(missing)}')
    require(not unknown, f'{where}: unexpected {sorted(unknown)}')


def strings(values, where, *, empty=False):
    require(isinstance(values, list) and (empty or values), f'{where}: expected a list of strings')
    for v in values:
        text(v, where)
    return values


def index(items, where, taken):
    require(isinstance(items, list) and items, f'{where}: need a nonempty array')
    out = {}
    for i, item in enumerate(items):
        key = item.get('id') if isinstance(item, dict) else None
        require(isinstance(key, str) and re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_-]*', key), f'{where}[{i}]: invalid id')
        require(key not in taken, f'{where}: duplicate or reserved id {key}')
        taken.add(key)
        out[key] = item
    return out


def local(root, name):
    rel = Path(text(name, 'path'))
    require(not rel.is_absolute() and '..' not in rel.parts, f'{name}: need a local relative path')
    path = root
    for part in rel.parts:
        path /= part
        require(not path.is_symlink(), f'{name}: symbolic links are not inputs')
    require(path.is_file(), f'{name}: missing local file')
    return path.read_bytes()


def read_json(root, name):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), f'{name}: duplicate JSON field')
        return obj
    return json.loads(local(root, name).decode('utf-8'), object_pairs_hook=unique)


def digits(s):
    return {re.sub(r'[, \t]', '', m.group()) for m in NUM.finditer(_normalized(s))}


def _normalized(s):
    return unicodedata.normalize('NFKC', s).replace('−', '-')


def without_names(s, aliases):
    for name in sorted(aliases, key=len, reverse=True):
        s = re.sub(r'(?<!\w)' + re.escape(name) + r'(?!\w|\.\d|\s*(?:%|per\s*cent\b))', ' ', s, flags=re.I)
    return s


# Parse only the phrase attached to the unit. Looking back through the whole
# sentence loses signs and picks an unrelated number for "one percent".
_SIGNS = {'minus': '-', 'negative': '-', 'plus': '+', 'positive': '+', 'not': 'not '}
_WORD = '(?:' + '|'.join([*_UNITS, *_TENS, *_SCALE, 'point', 'oh', rf'a(?=\s+(?:{"|".join(_SCALE)})\b)']) + ')'
_AMOUNT = (rf'(?:(\b(?:{"|".join(_SIGNS)})\b|(?<!\w)[+-])(?:-(?=[a-z])|\s*))?'
           rf'({_LITERAL}|\b{_WORD}(?:[\s-]+(?:and\s+)?{_WORD})*)')
# "sixty to seventy percent" supplies two measurements, just like "60% to 70%".
_PERCENT = re.compile(rf'(?:{_AMOUNT}\s+to\s+)?{_AMOUNT}(?:\s*%|[\s-]+per\s*cent\b)', re.I)


def _percent_value(sign, value):
    prefix = _SIGNS.get((sign or '').lower(), sign or '')
    if NUM.fullmatch(value):
        return prefix + value.replace(',', '') + '%', True
    value = value.lower()
    nums = [str(_UNITS[value])] if value in _UNITS else spoken_numbers(value)
    require(len(nums) == 1, f'unsupported spoken percentage: {value}')
    return prefix + nums[0] + '%', False


def _split_percentages(s):
    # Remove the measured phrases before the general (unsigned) word check.
    found = []

    def collect(match):
        first_sign, first, sign, value = match.groups()
        if first:
            found.append(_percent_value(first_sign, first))
        found.append(_percent_value(sign, value))
        return ', '

    rest = _PERCENT.sub(collect, _normalized(s))
    return found, rest


def _spoken_value(n):
    # Keep exact digit evidence, but 60.0% is naturally read as "sixty percent".
    if n.endswith('%') and '.' in n and 'e' not in n.lower():
        n = re.sub(r'^([+-]?)\.', r'\g<1>0.', n)
        n = n[:-1].rstrip('0').rstrip('.') + '%'
    return n


def check_numbers(s, allowed, aliases, where, *, speech=False):
    clean = without_names(_normalized(text(s, where)), aliases)
    measured, rest = _split_percentages(clean)
    missing = digits(rest) - allowed
    readings = {_spoken_value(n) for n in allowed}
    for n, literal in measured:
        supported = n in allowed if literal and not speech else _spoken_value(n) in readings
        if not supported:
            missing.add(n)
    if not speech:
        values = {n.rstrip('%') for n in allowed}
        missing.update(n for n in spoken_numbers(rest) if n.isdigit() and len(n) > 1 and n not in values)
    require(not missing, f'{where}: unsupported number(s) {sorted(missing)}; cite the exact claim and unit')


def check_spoken(sub, voice, allowed, where):
    displayed, sub_rest = _split_percentages(sub)
    spoken, voice_rest = _split_percentages(voice)
    require([_spoken_value(n) for n, _ in displayed] == [_spoken_value(n) for n, _ in spoken],
            f'{where}: spoken percentage differs from subtitle')
    # Model pronunciations may spell out their version. Counts below ten also
    # occur in analogies ("two jobs"); measured percentages are never exempt.
    words = set(spoken_numbers(voice_rest)) | set(spoken_numbers(sub_rest))
    values = {n.rstrip('%') for n in allowed}
    names = digits(sub)
    for n in words:
        if re.fullmatch('[0-9]', n) or n in names or n in values:
            continue
        raise ValueError(f'{where}: unsupported spoken number {n}')


def read_papers(root, papers):
    require(len(papers) >= 2, 'need at least two papers')
    seen, sources, credits = set(), {}, []
    for key, p in papers.items():
        fields(p, key, 'id version path sha256 title byline license license_url', 'aliases note')
        version = text(p['version'], key)
        match = re.fullmatch(VERSION, version)
        require(match and match[1] not in seen, f'{key}: need a distinct, pinned arXiv version')
        seen.add(match[1])
        data = local(root, p['path'])
        require(hashlib.sha256(data).hexdigest() == p['sha256'], f'{key}: sha256 mismatch')
        raw = data.decode('utf-8')
        stamp = re.search(r'(?i:arxiv):\s*(' + VERSION + r')\b', raw)
        require(stamp and stamp[1] == version, f'{key}: arXiv version mismatch or missing stamp')
        sources[key] = raw
        for field in ('title', 'byline', 'license', 'license_url'):
            text(p[field], f'{key}.{field}')
        url = p['license_url']
        require(re.fullmatch(r'https?://\S+', url) and LICENSES.get(url.partition('://')[2].rstrip('/')) == p['license'],
                f'{key}: unknown or inconsistent license and license_url')
        compact = re.sub(r'[-\s]', '', raw.lower())
        for name in strings(p.get('aliases', []), key+'.aliases', empty=True):
            require(re.fullmatch(r'[A-Za-z][\w .+\-/]*', name) and name == name.strip()
                    and re.sub(r'[-\s]', '', name.lower()) in compact,
                    f'{key}: alias must be a model name in the paper: {name}')
        credit = f"{p['byline']}. {p['title']}. arXiv:{version}. {p['license']} ({url})."
        credits.append(dict(byline=p['byline'], creditLine=credit, note=text(p.get('note', 'Original artwork only.'), key)))
    return sources, credits


def scaled_values(quote):
    factors = {'thousand': 1000, 'million': 10**6, 'billion': 10**9}
    return {str(int(n) * factors[unit.lower()]) for n, unit in
            re.findall(r'(?<![\w.,+\-])(\d+)\s+(thousand|million|billion)\b', quote, re.I)}


def check_claims(claims, papers, sources):
    lines = {key: s.split('\n') for key, s in sources.items()}
    amounts = {}
    for key, c in claims.items():
        fields(c, key, 'id paper from to quote claim', 'numbers conditions')
        paper = text(c['paper'], key)
        require(paper in papers, f'{key}: unknown paper {paper}')
        a, b = c['from'], c['to']
        require(type(a) is int and type(b) is int and 1 <= a <= b <= len(lines[paper]), f'{key}: invalid line range')
        quote = text(c['quote'], key)
        require(quote == '\n'.join(lines[paper][a-1:b]), f'{key}: quote mismatch in {paper} lines {a}-{b}')
        strings(c.get('conditions', []), key+'.conditions', empty=True)
        values = set()
        evidence = digits(quote)
        for token in strings(c.get('numbers', []), key+'.numbers', empty=True):
            require(NUM.fullmatch(token) and digits(token) <= evidence, f'{key}: number {token!r} not in quoted lines')
            values.update(digits(token))
        aliases = papers[paper].get('aliases', [])
        # A spoken scale can be grounded by the literal "1 million" in a passage.
        values.update(scaled_values(quote))
        check_numbers(c['claim'], values, aliases, key+'.claim')
        amounts[key] = values
    return amounts


def resolve(refs, claims, relations, where):
    ids = set(strings(refs, where+'.refs'))
    require(len(ids) == len(refs), f'{where}: duplicate refs')
    unknown = ids - claims.keys() - relations.keys() - MARKERS
    require(not unknown, f'{where}: unknown refs {sorted(unknown)}')
    found = ids & claims.keys()
    for key in ids & relations.keys():
        found.update(relations[key]['refs'])
    require(found or ids == {'ILLUSTRATION'}, f'{where}: synthesis needs evidence')
    return found


def support(ids, claims, papers, amounts):
    numbers = {n for cid in ids for n in amounts[cid]}
    aliases = {a for cid in ids for a in papers[claims[cid]['paper']].get('aliases', [])}
    return numbers, aliases


def check_relations(relations, claims, papers, amounts):
    for key, r in relations.items():
        require(r.get('kind') in ('documented', 'synthesis', 'lineage'), f'{key}: invalid relation kind')
        direct = r['kind'] == 'documented'
        fields(r, key, 'id kind from to text refs' + (' evidence phrase' if direct else ''))
        refs = strings(r['refs'], key+'.refs')
        require(len(set(refs)) == len(refs) and set(refs) <= claims.keys(), f'{key}: cite claim ids only')
        ends = {text(r['from'], key), text(r['to'], key)}
        require(len(ends) == 2 and ends == {claims[c]['paper'] for c in refs}, f'{key}: cite both distinct endpoint papers')
        if direct:
            cid = text(r['evidence'], key)
            require(cid in refs and claims[cid]['paper'] == r['to'], f'{key}: need evidence from target paper')
            phrase = text(r['phrase'], key)
            require(len(phrase.strip()) >= 8 and phrase in claims[cid]['quote'], f'{key}: linking phrase not in target evidence')
        check_numbers(r['text'], *support(refs, claims, papers, amounts), key+'.text')


def storyboard(m, papers, claims, relations, amounts):
    title, lang = text(m['title'], 'title'), text(m['lang'], 'lang')
    require(re.fullmatch('[a-z]{2,3}', lang), 'lang: need a lowercase language code')
    tts = m['tts']
    fields(tts, 'tts', '', 'engine speed voice')
    engine = tts.get('engine', 'kokoro' if lang == 'en' else 'supertonic')
    require(engine in ('kokoro', 'supertonic', 'silent') and (lang == 'en' or engine != 'kokoro'), 'invalid tts.engine for lang')
    speed = tts.get('speed', 1)
    require(type(speed) in (int, float) and 0 < speed < float('inf'), 'invalid tts.speed')
    if 'voice' in tts:
        require(re.fullmatch(r'[\w-]+', text(tts['voice'], 'tts.voice')), 'invalid tts.voice')
    script = dict(title=title, lang=lang, tts=tts, scenes=[])
    sources, uses, spoken, linked = [], {c: [] for c in claims}, set(), set()
    screen = {}
    for sid, sc in index(m['scenes'], 'scenes', set()).items():
        fields(sc, sid, 'id s visual', 'hold_seconds')
        hold = sc.get('hold_seconds')
        if 'hold_seconds' in sc:
            require(sid == 'credits' and sc is m['scenes'][-1] and sc['s'] == [] and
                    type(hold) in (int, float) and 3 <= hold <= 30, 'only a final silent credits scene can hold for 3-30 seconds')
        else:
            require(isinstance(sc['s'], list) and sc['s'], f'{sid}: missing sentences')
        pairs = []
        for i, row in enumerate(sc['s']):
            key = f'{sid}.{i}'
            fields(row, key, 'sub voice refs')
            ids = resolve(row['refs'], claims, relations, key)
            linked.update(relations.keys() & set(row['refs']))
            for cid in ids:
                uses[cid].append(key)
                spoken.add(claims[cid]['paper'])
            numbers, aliases = support(ids, claims, papers, amounts)
            sub, voice = row['sub'], row['voice']
            check_numbers(sub, numbers, aliases, key+'.sub')
            check_numbers(voice, numbers, aliases, key+'.voice', speech=True)
            if lang == 'en':
                check_spoken(sub, voice, numbers, key)
            pairs.append([sub, voice])
            sources.append(dict(ref=key, **row))
        script['scenes'].append(dict(id=sid, s=pairs))
        visual = sc['visual']
        fields(visual, sid+'.visual', 'kind description onscreen refs')
        require(visual['kind'] == 'original', f'{sid}: only original artwork is supported')
        ids = resolve(visual['refs'], claims, relations, sid+'.visual')
        final = sc is m['scenes'][-1]
        if final:
            require({claims[c]['paper'] for c in ids} == papers.keys(), 'credits must cite every paper')
        if hold is not None:
            script['scenes'][-1]['hold_seconds'] = hold
        numbers, aliases = support(ids, claims, papers, amounts)
        # Credit strings are literal metadata, never bare numeric exemptions.
        if final:
            aliases.update(credit_literals(m))
        screen[sid] = numbers, aliases
        check_numbers(visual['description'], *screen[sid], sid+'.description')
        for label in strings(visual['onscreen'], sid+'.onscreen', empty=True):
            check_numbers(label, *screen[sid], sid+'.onscreen')
    require(linked, 'a sentence must reference a cross-paper relation')
    require(spoken == papers.keys(), f'papers absent from narration: {sorted(papers.keys() - spoken)}')
    check_numbers(title, *support({k for k, v in uses.items() if v}, claims, papers, amounts), 'title')
    return script, sources, uses, screen


def credit_literals(m):
    literals = {p[k] for p in m['papers'] for k in ('version', 'license')}
    engine = m['tts'].get('engine', 'kokoro' if m['lang'] == 'en' else 'supertonic')
    if engine == 'kokoro':
        literals.add('Apache-2.0')
    elif engine == 'supertonic':
        literals.add('Supertonic 3')
    return literals


def credit_line(p):
    # Use exact lines so a swapped pair of names cannot share a version or license.
    authors = p['byline'].split(', ')
    names = [p['byline']]
    if len(authors) >= 3:
        first = authors[0].split()
        names.append(authors[0]+' et al.')
        if len(first) > 1:
            names.append(first[0][0]+'. '+' '.join(first[1:])+' et al.')
    license_text = p['license'].replace(' (no reuse grant)', ' license')
    return {' '.join(f"{name} / {p['version']} / {license_text}".split()) for name in names}


def check_settings(actual, files):
    settings = actual.get('settings', {})
    require(isinstance(settings, dict), 'settings: expected an object')
    owners = {p['id']: files[p['path']] for p in files['paper/meta.json']['papers']}
    for key, entry in settings.items():
        fields(entry, key, 'paper quote conditions', 'aka')
        owner = text(entry['paper'], key)
        require(owner in owners and key.startswith(owner+': '), key+': prefix benchmark with paper id and colon')
        quotes = entry['quote']
        for q in strings([quotes] if isinstance(quotes, str) else quotes, key+'.quote'):
            require(q in owners[owner], key+': settings quote not in owning paper')
        strings(entry['conditions'], key+'.conditions', empty=True)
        strings(entry.get('aka', []), key+'.aka', empty=True)
    for row in actual.get('claims', []):
        require(isinstance(row, dict), 'invalid claim')
        named = row.get('benchmark', [])
        named = strings([named] if isinstance(named, str) else named, 'benchmark', empty=True)
        for key in set(named + benchmarks_of(row, settings)):
            require(key in settings and settings[key]['paper'] == row.get('paper'),
                    key+': benchmark must belong to the claim paper')


def outputs(m, raw, credits, script, sources, uses):
    # Never let a real job look like a claims-free smoke fixture to the render gate.
    # Preserve the packet and the exact per-paper files for an independent recheck.
    files, papers, corpus = {}, [], []
    for i, p in enumerate(m['papers'], 1):
        name = f'paper/source-{i}.txt'
        files[name] = raw[p['id']]
        papers.append(dict(p, path=name))
        corpus.append(f"=== SOURCE {p['id']} arXiv:{p['version']} ===\n" + raw[p['id']])
    packet = dict(m, papers=papers)
    rows = []
    for c in m['claims']:
        row = dict(c, kind='quote', text=c['claim'], used_in=uses[c['id']])
        del row['claim']
        # Preserve exact integer scale conversions for the standard spoken-number checker.
        scaled = sorted(scaled_values(c['quote']))
        if scaled:
            row['values'] = scaled
        rows.append(row)
    # Carry refs, art instructions, hashes and attribution inside the normal gate digest.
    gate = dict(schema=2, claims=rows, synthesis=dict(papers=papers, relations=m['relations'], sources=sources,
                visuals={scene['id']: scene['visual'] for scene in m['scenes']}))
    # Bridge the ordinary checker only for non-data strings that it otherwise
    # mistakes for measurements. Never add these to support() or sentence refs.
    covered = set().union(*(claim_numbers(r) for r in rows))
    labels = {s: 'End-card attribution only: '+s for s in sorted(credit_literals(m)) if set(nums(s)) - covered}
    if labels:
        # The legacy scanner has no concept of scene-local metadata. Reject
        # anything that would gain narration coverage solely from credits,
        # including small counts normally left to that scanner.
        extra = set().union(*(set(nums(label)) for label in labels)) - covered
        for row in sources:
            for key in ('sub', 'voice'):
                used = set(nums(row[key]) + spoken_numbers(row[key]))
                require(not extra.intersection(used), row['ref']+': unsupported attribution number in '+key)
        gate['allow_numbers'] = labels
    files.update({'claims.json': gate, 'paper/paper.txt': '\n\n'.join(corpus),
                  'paper/meta.json': dict(title=m['title'], papers=papers), 'synthesis.json': packet,
                  'script.json': script, 'sources.json': sources, 'credits.json': credits,
                  'CREDITS.md': '# Paper credits\n\n' + '\n\n'.join(
                      f"{c['creditLine']}\n\nhttps://arxiv.org/abs/{p['version']}\n\n{c['note']}"
                      for p, c in zip(papers, credits)) + '\n\nOriginal artwork. Not affiliated with the authors.\n'})
    return files


def audit_job(root, files, screen):
    # An export can acquire normal writer annotations, not a different narration,
    # evidence map or byline. New evidence requires a new, empty export.
    for name in ('script.json', 'sources.json', 'credits.json', 'claims.json', 'paper/meta.json'):
        actual = read_json(root, name)
        if name == 'script.json' and isinstance(actual, dict):
            actual = {k: v for k, v in actual.items() if k not in ('terms', 'story')}
        if name == 'claims.json' and isinstance(actual, dict):
            fixed = {r['id'] for r in files[name]['claims'] if 'conditions' in r}
            check_settings(actual, files)
            actual.pop('settings', None)
            if isinstance(actual.get('claims'), list):
                for c in actual['claims']:
                    if isinstance(c, dict):
                        c.pop('benchmark', None)
                        if isinstance(c.get('id'), str) and c['id'] not in fixed:
                            c.pop('conditions', None)
        require(actual == files[name], f'{name}: stale or changed export')
    for name in ('paper/paper.txt', 'CREDITS.md'):
        require(local(root, name) == files[name].encode(), f'{name}: stale or changed export')
    # The standard checker uses global numeric coverage. Recheck JS literals
    # so a bare value cannot borrow a newly covered license or version number.
    gate = files['claims.json']
    extra = set().union(*(set(nums(s)) for s in gate.get('allow_numbers', {})))
    extra -= set().union(*(claim_numbers(c) for c in gate['claims']))
    if extra:
        for js in root.glob('*.js'):
            source = local(root, js.name).decode('utf-8')
            # Include plain double-quoted strings and templates as well as
            # the ordinary checker’s string candidates. Dynamic output still
            # needs player capture and the two readers.
            candidates = set(string_literals(source))
            for match in re.finditer(r'''(["'`])((?:\\.|(?!\1)[^\\\n])*)\1''', source):
                value = match[2].strip()
                if match[1] == '`':
                    value = re.sub(r'\$\{[^{}]*\}', ' ', value)
                if value and not re.match(r'^(?:#|rgba?\(|hsla?\(|https?://)', value):
                    candidates.add(value)
            for literal in candidates:
                raw = without_names(literal, credit_literals(files['synthesis.json']))
                require(not extra.intersection(nums(raw)), js.name+': ungrounded attribution number in JS')
    capture = root/'build/onscreen.json'
    if not capture.exists():
        return 0
    data = read_json(root, 'build/onscreen.json')
    require(isinstance(data, dict) and isinstance(data.get('items'), list) and data['items'], 'invalid build/onscreen.json')
    for path in [root/'script.json', *root.glob('*.js')]:
        require(capture.stat().st_mtime_ns >= path.stat().st_mtime_ns, 'stale build/onscreen.json; preview again')
    subtitles = {s['id']: {sub for sub, _ in s['s']} for s in files['script.json']['scenes']}
    second_line = False
    for index, item in enumerate(data['items']):
        require(isinstance(item, dict) and text(item.get('scene'), 'capture') in screen, 'unknown captured scene')
        sid = item['scene']
        if second_line:
            second_line = False
            continue
        label = text(item.get('text'), sid+'.capture')
        # A caption may wrap inside a model name. Only reconstruct a known
        # subtitle drawn at the same instant, never infer a missing prefix.
        if index+1 < len(data['items']) and item.get('t') is not None:
            following = data['items'][index+1]
            if (isinstance(following, dict) and following.get('scene') == sid and
                    following.get('t') == item['t'] and following.get('px') == item.get('px')):
                joined = label+' '+text(following.get('text'), sid+'.capture')
                if joined in subtitles[sid]:
                    label, second_line = joined, True
        check_numbers(label, *screen[sid], sid+'.capture')
    last = files['script.json']['scenes'][-1]['id']
    labels = {' '.join(i['text'].split()) for i in data['items'] if i['scene'] == last}
    for paper in files['paper/meta.json']['papers']:
        require(credit_line(paper) & labels, 'missing or incorrect credit line for '+paper['version'])
    return len(data['items'])


def compile_folder(root):
    m = read_json(root, 'synthesis.json')
    fields(m, 'synthesis', 'schema title lang tts papers claims relations scenes')
    require(type(m['schema']) is int and m['schema'] == 1, 'expected synthesis schema 1')
    taken = MARKERS.copy()
    papers = index(m['papers'], 'papers', taken)
    claims = index(m['claims'], 'claims', taken)
    relations = index(m['relations'], 'relations', taken)
    raw, credits = read_papers(root, papers)
    amounts = check_claims(claims, papers, raw)
    check_relations(relations, claims, papers, amounts)
    script, sources, uses, screen = storyboard(m, papers, claims, relations, amounts)
    files = outputs(m, raw, credits, script, sources, uses)
    exported = any((root/name).exists() for name in ('script.json', 'sources.json', 'credits.json', 'claims.json', 'build/onscreen.json'))
    captured = audit_job(root, files, screen) if exported else 0
    return files, dict(ok=True, verified=False, papers=len(papers), claims=len(claims), relations=len(relations),
                       scenes=len(screen), sentences=len(sources), credits=len(credits), captured=captured)


def write_job(out, files):
    require(not out.is_symlink(), '--out may not be a symlink')
    if out.exists():
        require(out.is_dir() and not any(out.iterdir()), '--out must be a new or empty job directory')
    else:
        out.mkdir(parents=True)
    (out/'paper').mkdir()
    # Exclusive creates only. Write gate inputs before any playable files.
    for name in ['claims.json'] + [key for key in files if key != 'claims.json']:
        obj = files[name]
        data = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2)+'\n'
        with (out/name).open('xb') as f:
            f.write(data.encode('utf-8'))


def preflight(root):
    """Apply the extra audit to synthesis exports, including incomplete copies."""
    packet = root/'synthesis.json'
    claims = root/'claims.json'
    if not packet.exists() and not packet.is_symlink():
        if claims.is_file():
            data = json.loads(claims.read_text(encoding='utf-8'))
            require(not isinstance(data, dict) or 'synthesis' not in data, 'missing synthesis.json')
        return
    _, report = compile_folder(root)
    require(report['captured'], 'run preview before verification or render')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='p2v synthesis', description=__doc__, allow_abbrev=False)
    parser.add_argument('folder', type=Path, help='folder containing synthesis.json and local paper texts')
    parser.add_argument('--out', type=Path, help='write a new or empty job directory after validation')
    parser.add_argument('--json', action='store_true', help='print a machine-readable report')
    args = parser.parse_args(argv)
    try:
        files, result = compile_folder(args.folder)
        if args.out:
            write_job(args.out, files)
            result['out'] = str(args.out)
    except (OSError, ValueError, RecursionError) as exc:
        result = dict(ok=False, error=str(exc))
    if args.json:
        print(json.dumps(result))
    elif result['ok']:
        print('Validated: papers {papers}, claims {claims}, relations {relations}, scenes {scenes}, '
              'sentences {sentences}, captured strings {captured}. Not verified or approved.'.format(**result))
        if args.out:
            print(f'Wrote {args.out}. Author original scenes and complete normal checks. See references/synthesis.md.')
    else:
        print('synthesis: '+result['error'], file=sys.stderr)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
