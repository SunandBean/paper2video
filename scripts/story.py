#!/usr/bin/env python3
"""Read-only editorial pass. No model calls, media writes or verification decisions."""
import argparse
import json
import math
from pathlib import Path
import re
import sys

from check_claims import nums, valid_table_evidence
from p2v_paths import JOBS

ROLES = ('problem', 'payoff', 'mechanism', 'application', 'limit')
BASIS = ('demonstrated', 'proposed', 'illustrative')


# Listening load is not evidence coverage. Include lone zero/one and separate
# enumerations, while keeping compounds such as "one hundred and two" together.
_DIGIT = r'(?:zero|one|two|three|four|five|six|seven|eight|nine)'
_SMALL = rf'(?:{_DIGIT}|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)'
_TENS = r'(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)'
_PAIR = rf'(?:{_TENS}(?:\s+{_DIGIT})?|{_SMALL})'
_GROUP = rf'(?:(?:{_PAIR}|a)\s+hundred(?:\s+(?:and\s+)?{_PAIR})?|{_PAIR})'
_SCALE = r'(?:thousand|million|billion|trillion)'
_DECIMAL = rf'point(?:\s+(?:{_DIGIT}|oh))+'
_CUE = re.compile(rf'\b(?:{_DECIMAL}|(?:{_GROUP}|a(?=\s+{_SCALE}\b))'
                  rf'(?:\s+{_SCALE}(?:,?\s+(?:and\s+)?{_GROUP})?)*(?:\s+{_DECIMAL})?)\b', re.I)


def cue_count(voice):
    return len(nums(voice)) + sum(1 for _ in _CUE.finditer(voice.replace('-', ' ')))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(s):
    return isinstance(s, str) and bool(s.strip())


def sentences(script):
    require(isinstance(script, dict) and isinstance(script.get('scenes'), list) and script['scenes'], 'missing script scenes')
    lines = {}
    for i, scene in enumerate(script['scenes']):
        require(isinstance(scene, dict) and text(scene.get('id')), 'invalid scene id')
        sid = scene['id']
        if 'hold_seconds' in scene:
            hold = scene.get('hold_seconds')
            fmt = script.get('format') or {}
            require(sid == 'credits' and 'credits.0' not in lines and i > 0 and i == len(script['scenes']) - 1
                    and scene.get('s') == [] and type(hold) in (int, float) and 3 <= hold <= 30
                    and (fmt.get('h') or 1080) <= (fmt.get('w') or 1920),
                    f'{sid}: invalid silent credit slate')
            continue
        require(isinstance(scene.get('s'), list) and scene['s'], f'{sid}: missing sentence pairs')
        for n, pair in enumerate(scene['s']):
            ref = f'{sid}.{n}'
            require(ref not in lines, f'duplicate sentence: {ref}')
            require(isinstance(pair, list) and len(pair) == 2 and all(text(s) for s in pair), f'{ref}: need subtitle and narration')
            lines[ref] = (sid, pair[0], pair[1])
    return lines


def timeline(lines, timing, lang, credit_hold=None):
    # A timing file is usable only as a whole. Scene starts are absolute; sentence starts are relative.
    if timing is not None:
        require(isinstance(timing, list), 'invalid timing file')
        times = {}
        scene_end = 0
        # tts.py rounds starts and durations independently to milliseconds.
        tolerance = .002
        for i, scene in enumerate(timing):
            require(isinstance(scene, dict) and text(scene.get('id')) and isinstance(scene.get('sents'), list), 'invalid timed scene')
            sid = scene['id']
            base, duration = scene.get('start'), scene.get('dur')
            require(all(type(v) in (float, int) and math.isfinite(v) for v in (base, duration))
                    and base >= 0 and duration > 0 and abs(base - scene_end) <= tolerance,
                    'invalid scene boundaries at '+sid)
            scene_end = base + duration
            require(math.isfinite(scene_end), 'invalid scene end at '+sid)
            if sid == 'credits' and credit_hold is not None:
                # Credits have no sentence refs, so the coverage check below cannot validate them.
                require(credit_hold is not None and i == len(timing) - 1 and scene['sents'] == []
                        and duration == round(credit_hold, 3), 'stale timing at credits')
                continue
            require(scene['sents'], 'invalid timed scene at '+sid)
            end = base
            for n, s in enumerate(scene['sents']):
                ref = f"{scene['id']}.{n}"
                require(isinstance(s, dict) and ref in lines and ref not in times and s.get('sub') == lines[ref][1], 'stale timing at '+ref)
                offset, length = s.get('start'), s.get('dur')
                require(all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in (offset, length)) and length > 0, 'invalid timing at '+ref)
                start = base + offset
                require(start >= end - tolerance, 'out-of-order timing at '+ref)
                end = start + length
                require(end <= scene_end + tolerance, 'sentence outside scene at '+ref)
                times[ref] = (round(start, 3), round(end, 3))
        require(credit_hold is None or (timing and timing[-1]['id'] == 'credits'), 'missing credits timing')
        require(list(times) == list(lines), 'timing does not cover the script in order')
        return times, 'timing.json'
    if not lang.startswith('en'):
        return {}, 'unavailable (run tts)'
    # Approximation before synthesis, not viewer analytics.
    cursor, times = 1.4, {}
    for ref, (_, _, voice) in lines.items():
        end = cursor + len(voice.split()) * 60 / 150
        times[ref] = (round(cursor, 3), round(end, 3))
        cursor = end + .45
    return times, 'estimate (150 words/min)'


def inspect(script, claims, timing=None, stale=False):
    lines = sentences(script)
    require(isinstance(claims, dict) and isinstance(claims.get('claims'), list), 'missing claims list')
    cites = {}
    for c in claims['claims']:
        require(isinstance(c, dict) and text(c.get('id')) and c['id'] not in cites, 'missing or duplicate claim id')
        require(isinstance(c.get('used_in', []), list), 'invalid used_in for '+c['id'])
        cites[c['id']] = c
    warnings = []
    try:
        require(not stale, 'script is newer than timing')
        times, clock = timeline(lines, timing, script.get('lang') or 'en', script['scenes'][-1].get('hold_seconds'))
    except ValueError as error:
        warnings.append(f'{error}; run tts again before judging the opening.')
        times, clock = {}, 'stale'
    opening, density = [], {}
    for ref, (sid, sub, voice) in lines.items():
        if ref in times and times[ref][0] < 30:
            opening.append({'ref': ref, 'start': times[ref][0], 'end': times[ref][1], 'subtitle': sub, 'tts_text': voice})
        # Count mentions in the voice, not the union of subtitle and voice. Repeats still cost listening time.
        count = cue_count(voice)
        if count:
            density.setdefault(sid, []).extend([ref] * count)
    for sid, refs in density.items():
        if len(refs) > 2:
            warnings.append(f'{sid}: {len(refs)} spoken number cues ({", ".join(dict.fromkeys(refs))}). Keep the decisive comparison; chart supporting values with conditions.')
    plan = script.get('story')
    beats = {}
    if plan is None:
        warnings.append('No story annotations. Legacy script: review the opening and density only.')
    else:
        require(isinstance(plan, dict) and text(plan.get('case')), 'story.case: name the recurring example')
        basis = plan.get('basis')
        require(basis in BASIS, 'story.basis: use demonstrated, proposed or illustrative')
        for role in ROLES:
            ref = plan.get(role)
            require(text(ref) and ref in lines, f'story.{role}: expected an existing scene.index')
            linked = [c for c in cites.values() if ref in c.get('used_in', [])]
            require(linked, f'{role}: no linked claims at {ref}')
            if role in ('payoff', 'application'):
                key = plan.get(role+'_claim')
                require(text(key) and key in cites and cites[key] in linked, f'{role}: claim must list {ref} in used_in')
                c = cites[key]
                if role == 'application' and basis == 'illustrative':
                    require(c.get('kind') == 'opinion' and text(c.get('on_screen_label')), 'illustrative application needs an opinion with an on-screen label')
                else:
                    quote = c.get('kind') == 'quote' and text(c.get('quote'))
                    table = c.get('kind') == 'table' and valid_table_evidence(c)
                    require(quote or (table and (role != 'application' or basis != 'proposed')), f'{role}: need paper evidence (a proposal needs a quote)')
            beats[role] = {'ref': ref, 'subtitle': lines[ref][1], 'tts_text': lines[ref][2],
                           'end': times[ref][1] if times else None, 'claims': [c['id'] for c in linked]}
            if role in ('payoff', 'application'):
                beats[role]['selected_claim'] = key
            if role in ('problem', 'payoff') and times and times[ref][1] > 30:
                warnings.append(f'{role} at {ref} finishes after 30s ({times[ref][1]:.1f}s). Move the point forward, not its qualifiers off screen.')
        require(len({lines[plan[r]][0] for r in ('problem', 'mechanism', 'application')}) >= 2, 'revisit the example in another scene')
        if list(lines).index(plan['limit']) <= list(lines).index(plan['application']):
            warnings.append('Return to the limit after the application.')
    return {'timing': clock, 'opening': opening, 'numbers': {k: len(v) for k, v in density.items()},
            'case': plan['case'] if plan else None, 'basis': plan['basis'] if plan else None,
            'beats': beats, 'notes': warnings, 'editorial_only': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', args.job):
        parser.error('provide a full-length video job id')
    root = Path(JOBS) / args.job
    script, timing = root/'script.json', root/'build/timing.json'
    def load(path):
        return json.loads(path.read_text(encoding='utf-8'))
    try:
        timed, stale = None, False
        if timing.exists():
            timed = load(timing)
            require(timed is not None, 'invalid timing.json: null; run tts again')
            stale = timing.stat().st_mtime_ns < script.stat().st_mtime_ns
        data = inspect(load(script), load(root/'claims.json'), timed, stale)
    except (ValueError, OSError, TypeError, AttributeError, OverflowError) as error:
        print('story:', error, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print('Editorial only. Not verification or viewer data. Opening:', data['timing'])
    def show(prefix, item):
        print(f"{prefix}: {item['subtitle']}")
        if item['tts_text'] != item['subtitle']:
            print(f"  TTS: {item['tts_text']}")
    for item in data['opening']:
        show(f"{item['start']:5.1f}-{item['end']:5.1f}s {item['ref']}", item)
    if data['case']:
        print(f"Case: {data['case']} ({data['basis']})")
        for key, beat in data['beats'].items():
            selected = f"; selected: {beat['selected_claim']}" if 'selected_claim' in beat else ''
            show(f"{key} {beat['ref']} [{', '.join(beat['claims'])}{selected}]", beat)
    for note in data['notes']:
        print('Review:', note)
    return 0


if __name__ == '__main__':
    sys.exit(main())
