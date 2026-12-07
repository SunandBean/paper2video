#!/usr/bin/env python3
"""The story of a video: does it explain, scene after scene, or does it go through a list?

The checks and both readers of verification judge sentences against the paper. None of them asks whether the video as a
whole is one explanation that a viewer can follow: each scene answering the question the scene before left open, with
the reasons said. A script can pass every fact check and still sound like bullet points read aloud. This file holds the
parts of the story step that need no reader:

  plan_gaps(script)    WARN rows: the story plan in script.json is missing or incomplete
  hints(script)        places that read like a list or like a jump (heuristic; for the writer and the story reader)
  digest(script)       12 hex characters naming what the story reader judged (the plan and every subtitle, in order)
  state(J, script)     where the story read stands: none | stale | fix | answered | pass
  packet / report      what the story reader gets, and how its report is read

The command itself is `p2v story <job>` (scripts/review.py, which runs the readers). references/story.md says what a
story plan is and what the reader looks for.

The plan (script.json, from the job template):
  "story": {"question": "the one question the video answers", "answer": "the answer, in a sentence a viewer can repeat"}
  every scene but the last: "q": "the question the viewer has as this scene starts, and that this scene answers"
A job whose script.json has no "story" key was made before this step and is not held to it.
"""
import datetime, hashlib, json, os, re

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates', 'job', 'script.json')

def _starter():
    """The placeholder texts of the job template, which a plan has to replace."""
    try: t = json.load(open(TEMPLATE, encoding='utf-8'))
    except (OSError, ValueError): return set()
    return {str(v).strip() for v in (t.get('story') or {}).values()} | {str(s.get('q', '')).strip() for s in t.get('scenes', [])} - {''}

MAX_ROUNDS = 3
SHAPES_BAD = ('lists',)
LINKS_BAD = ('jump',)

# Words that carry a reason or a turn from one sentence to the next. A scene whose sentences hold almost none of them is
# facts side by side; a scene that opens with none of them, and shares no word with the end of the scene before, starts over.
LINK = re.compile(r"\b(?:because|since|so|so that|therefore|thus|hence|which means|that means|this means|meaning|that's why|this is why|"
                  r"that is why|why|but|yet|however|instead|rather|unlike|whereas|while|although|though|despite|even|still|"
                  r"if|when|until|unless|then|otherwise|as a result|to do that|to fix|to solve|to get|to make|in order to|"
                  r"the catch|the problem|the trouble|the trick|the idea|the answer|the reason|the key|the result)\b", re.I)
# A sentence that opens on what was just said ("That alone ...", "This is ...", "It ...") holds on to it, which is how a spoken
# explanation holds together. Openers that only add one more item ("Also", "Next", "Another") do the opposite: they mark a list.
BACK = re.compile(r"^\s*(?:that|this|these|those|it|its|it's|they|here|here's|there)\b", re.I)
ADDITIVE = re.compile(r"^\s*(?:also|additionally|in addition|another|next|plus|moreover|furthermore|finally|lastly|second(?:ly)?|third(?:ly)?)\b", re.I)
STOP = set('the a an of on in at to for with and or by from per as is are was were be been its it their this that these those each than '
           'into out over under more less most least can could will would may might has have had not no only also very just about '
           'one two three four five six seven eight nine ten every all any some such what which who how where when why there here '
           'they them we our you your he she his her let lets let\'s s'.split())


def sentences(script):
    return [(f"{s['id']}.{k}", s['id'], sub, tts) for s in script.get('scenes', []) for k, (sub, tts) in enumerate(s.get('s', []))]

def applies(script):
    """A job made from the current template carries a story plan, so it is held to the story step."""
    return isinstance(script, dict) and 'story' in script

def is_question(q): return bool(re.search(r'[?？]\s*$', str(q or '').strip()))

def plan_gaps(script):
    """[(where, what is missing)] for the story plan of a job that has one."""
    if not applies(script): return []
    st = script.get('story') if isinstance(script.get('story'), dict) else {}
    out, starter = [], _starter()
    if str(st.get('question', '')).strip() in starter or str(st.get('answer', '')).strip() in starter:
        out.append(('story', 'script.json "story" still holds the template\'s placeholder text: write the question this video answers and its answer'))
    if not str(st.get('question', '')).strip():
        out.append(('story', 'script.json "story" has no "question": the one question the whole video answers, as a viewer would ask it'))
    elif not is_question(st['question']):
        out.append(('story', f'"story.question" ("{st["question"][:80]}") is not a question: write it as the viewer would ask it, ending in "?"'))
    if not str(st.get('answer', '')).strip():
        out.append(('story', 'script.json "story" has no "answer": the answer to that question in one sentence a viewer can repeat after watching'))
    scenes = script.get('scenes', [])
    seen = {}
    for s in scenes[:-1]:   # the last scene is the end card
        q = str(s.get('q', '')).strip()
        if q in starter: out.append((s.get('id', '?'), '"q" still holds the template\'s placeholder text: write the question the viewer has as this scene starts'))
        elif not q: out.append((s.get('id', '?'), 'scene has no "q": the question the viewer has as it starts (the one the scene before left open) and that it answers'))
        elif not is_question(q): out.append((s.get('id', '?'), f'"q" ("{q[:80]}") is not a question: write what the viewer is wondering, ending in "?"'))
        else:
            k = ' '.join(q.lower().split())
            if k in seen: out.append((s.get('id', '?'), f'"q" is the same as scene {seen[k]}: two scenes answering one question is one scene, or one of them has no job'))
            seen.setdefault(k, s.get('id', '?'))
    return out


def _content(s): return {w for w in re.findall(r"[a-z][a-z0-9'-]{3,}", str(s).lower()) if w not in STOP}

def hints(script):
    """[(where, kind, text)]: scenes that read like a list, and scene openings that start over. English only: the
    word lists are English. A hint is a question for the writer and the story reader, never a verdict."""
    if (script.get('lang') or 'en') != 'en': return []
    scenes = script.get('scenes', [])
    out = []
    for i, s in enumerate(scenes[:-1]):
        subs = [x[0] for x in s.get('s', [])]
        if not subs: continue
        if len(subs) >= 3:
            tied = sum(1 for k, x in enumerate(subs) if k > 0 and (((LINK.search(x) or BACK.match(x)) and not ADDITIVE.match(x)) or '?' in x))
            added = sum(1 for x in subs[1:] if ADDITIVE.match(x))
            if tied < (len(subs) - 1) / 2 or added >= 2:   # the first sentence of a scene has nothing in it to tie to
                out.append((s['id'], 'list', f'{len(subs)} sentences, {tied} tied to the one before' + (f', {added} that only add one more ("also", "next", "another")' if added else '')
                            + ': does each sentence follow from the one before, or are they facts side by side?'))
        if i <= 1: continue   # the first scene after the title card opens the story: nothing to follow yet
        prev = [x[0] for x in scenes[i - 1].get('s', [])][-2:]
        first = subs[0]
        if not (_content(first) & _content(' '.join(prev))) and not (LINK.search(first) and not ADDITIVE.match(first)) and '?' not in first:
            out.append((s['id'], 'jump', f'opens with "{first[:90]}", which shares no word with the end of {scenes[i - 1]["id"]} and gives no reason to go on: '
                                         'does the viewer know why this comes next?'))
    return out


def digest(script):
    """What the story reader judged: the plan and every subtitle, in order (not the claims, not the scene code)."""
    doc = {'story': script.get('story'), 'scenes': [[s.get('id'), s.get('label', ''), s.get('q', ''), [x[0] for x in s.get('s', [])]] for s in script.get('scenes', [])]}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


# ---------- what the reader gets ----------
def transcript(script):
    """The video as a viewer meets it: scene titles and subtitles, in order, nothing else."""
    out = [f'# {script.get("title") or "the video"}', '']
    for i, s in enumerate(script.get('scenes', [])):
        out.append(f'## {s["id"]}' + (f' ({s["label"]})' if s.get('label') else ''))
        out += [x[0] for x in s.get('s', [])] + ['']
    return '\n'.join(out)

def plan(script):
    st = script.get('story') or {}
    out = ['# What the writer meant the story to be', '', f'question the video answers: {st.get("question", "")}', f'its answer: {st.get("answer", "")}', '',
           '| scene | the question the writer says this scene answers |', '|---|---|']
    out += [f'| {s["id"]} | {" ".join(str(s.get("q", "-")).split())} |' for s in script.get('scenes', [])[:-1]]
    return '\n'.join(out) + '\n'

PROMPT = '''You are the story reader of ONE explainer video about an arXiv paper ({job}), before its narration is recorded.
Other readers check every fact against the paper. You do not: you judge whether the video, heard once from start to
end, is ONE explanation that a viewer can follow, or a list of points read out one after another.

The viewer: knows basic ML, not this subfield, watches once without pausing, and keeps only what the video made them
care about. Each scene should answer a question the viewer already has (because the scene before raised it), and
leave the next one. Sentences inside a scene should build on each other (because, so, but, which means), not sit side
by side.

Files in this folder:
- transcript.md: the video's scenes in order, with every subtitle (the narration says the same words). Read it FIRST,
  from start to end, as the viewer would, before you open anything else.
- abstract.txt: the paper's title and abstract (what the paper contributes). Read it after your first pass.
- plan.md: the question the writer meant the video to answer, and the question they meant each scene to answer.
  Read it last: judge what the transcript does, not what the plan says it does.
- hints.md: places a word count flagged as list-like or as a jump. Most are real; some are not. Rule on each.

What to do:
1. After your first pass through transcript.md, before reading anything else, write `retell:` — the video in 3 to 5
   sentences as this viewer would retell it to a friend. Then `question:` — the question the video seemed to answer.
2. One row per scene except the last (the end card), in order:
   - "for the viewer": what the viewer gets from this scene, in a few words.
   - "link": `start` for the first scene; otherwise `follows` when the viewer knows, as the scene begins, why it comes
     next (the scene before left this question, or the scene says why it turns here); `jump` when it starts over, or
     only follows the paper's table of contents ("Next, the detection head").
   - "shape": `explains` when the sentences build one idea, each following from the one before, with the reason said;
     `lists` when they are points side by side, a tour of parts, or a string of facts and numbers with nothing tying them.
     A short scene of two sentences can explain; a scene of limits or results can explain too, when it says what each
     one means for the question of the video.
   - "note": why, with the sentence ids (scene id.index, counted from 0) you mean.
   - "fix": for a `jump` or a `lists`: one concrete rewrite direction (the question to open with, the "because" that is
     missing, the two sentences to merge, the scene to move). Not a full rewrite. "none" otherwise.
3. `core:` landed | missed — compare your retell with the abstract's main contribution: is what this viewer would keep
   the paper's main idea? `missed` when they would keep side details, or nothing that holds together.
4. One line per hint in hints.md: `hint <where>: agree | disagree — why`.

Do not check facts or numbers, do not report style preferences, do not rewrite the script. Create or edit no file{report_file}.
Write in English.
{round_note}
The report, in exactly this format:

# Story {job}
retell: ...
question: ...
| scene | for the viewer | link | shape | note | fix |
|---|---|---|---|---|---|
| problem | ... | start | explains | ... | none |
core: landed
hint ...: agree — ...
story: PASS

The LAST line is exactly `story: PASS` (no `jump`, no `lists`, core landed) or `story: FIX`.
'''

KICK = ('You are the story reader of one explainer video. Follow PROMPT.md in the current folder exactly: read only the files in this folder, '
        'create or edit nothing. Your final answer is the report itself, ending with the story: line.')


def write_packet(P, job, script, abstract, prev_report='', changed=None, reply='', agent=True):
    os.makedirs(P, exist_ok=True)
    w = lambda f, s: open(os.path.join(P, f), 'w', encoding='utf-8').write(s)
    w('transcript.md', transcript(script))
    w('plan.md', plan(script))
    w('abstract.txt', abstract or '(no abstract found in paper.txt)\n')
    hs = hints(script)
    w('hints.md', '# Hints (found by counting words; rule on each)\n\n' + ('\n'.join(f'- {where} ({kind}): {text}' for where, kind, text in hs) if hs else 'none') + '\n')
    note = ''
    if prev_report:
        note = ('\nThis is a later round. Your earlier report is below. The writer changed the script since then'
                + (f' (scenes changed: {", ".join(changed)})' if changed else '') + '. Read the whole transcript again from the start:\n'
                'a fix in one scene can break the link into the next. Give every scene a row again. Withdraw a `jump` or `lists` only\n'
                'if the transcript now reads differently' + (', or if the writer\'s reply below convinces you on the transcript itself' if reply else '') + '.\n\n'
                '--- earlier report ---\n' + prev_report.strip() + '\n--- end ---\n' + (f'\n--- the writer\'s reply ---\n{reply.strip()}\n--- end ---\n' if reply else ''))
    w('PROMPT.md', PROMPT.format(job=job, round_note=note, report_file=' except REPORT.md, which holds your report and nothing else' if agent else ''))
    w('inputs', digest(script) + '\n')
    return P


# ---------- what the reader said ----------
def _rows(text):
    out = []
    for line in text.splitlines():
        if not line.lstrip().startswith('|'): continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if all(re.fullmatch(r':?-{2,}:?', c or '--') for c in cells) or (cells and cells[0].lower() == 'scene'): continue
        out.append(cells)
    return out

def extract(text):
    """The report inside a reader's output: from the last '# Story' heading to the last `story:` line."""
    i = text.rfind('# Story ')
    if i < 0: return None
    body = text[i:]
    m = list(re.finditer(r'^\s*story:\s*(PASS|FIX)\b.*$', body, re.M | re.I))
    if not m or not _rows(body): return None
    return body[:m[-1].end()].strip()

def judge(report, script):
    """(verdict, problems): FIX when a scene is a jump or a list, the core idea is missed, or a scene has no row; the
    rows decide, whatever the reader's last line says."""
    ids = [s['id'] for s in script.get('scenes', [])[:-1]]
    rows = {r[0].strip('` '): r for r in _rows(report) if r}
    probs = []
    for sid in ids:
        r = rows.get(sid)
        if not r or len(r) < 4: probs.append(f'{sid}: no row'); continue
        link, shape = r[2].lower(), r[3].lower()
        if any(b in link for b in LINKS_BAD): probs.append(f'{sid}: jump' + (f' ({r[5]})' if len(r) > 5 and r[5].lower() not in ('', 'none', '-') else ''))
        if any(b in shape for b in SHAPES_BAD): probs.append(f'{sid}: lists' + (f' ({r[5]})' if len(r) > 5 and r[5].lower() not in ('', 'none', '-') else ''))
    core = re.findall(r'^\s*core:\s*(landed|missed)\b', report, re.I | re.M)
    if not core: probs.append('core: no core line')
    elif core[-1].lower() == 'missed': probs.append('core: missed (a viewer would not keep the paper\'s main idea)')
    return ('FIX' if probs else 'PASS'), probs


# ---------- STORY.md ----------
def read(f):
    try: return open(f, encoding='utf-8').read()
    except OSError: return ''

def last_round(text):
    marks = [m.start() for m in re.finditer(r'^## Round \d+', text, re.M)]
    return text[marks[-1]:] if marks else text

def state(J, script):
    """{'status': none | stale | fix | answered | pass, 'why', 'rounds', 'open', 'digest'}"""
    d = digest(script); text = read(os.path.join(J, 'STORY.md'))
    rounds = len(re.findall(r'^## Round \d+', text, re.M))
    verdicts = [v.upper() for v in re.findall(r'^story:\s*(PASS|FIX)\b', text, re.M | re.I)]
    st = {'digest': d, 'rounds': rounds, 'open': next((i for i, v in enumerate(reversed(verdicts)) if v == 'PASS'), len(verdicts))}
    seen = re.findall(r'^inputs:\s*([0-9a-f]{12})\b', text, re.M)
    if not rounds or not verdicts: return {**st, 'status': 'none', 'why': 'there is no STORY.md yet'}
    if seen[-1:] != [d]: return {**st, 'status': 'stale', 'why': f'STORY.md covers the script as it was ({seen[-1] if seen else "?"}); the story plan or a subtitle changed since ({d})'}
    if verdicts[-1] == 'PASS': return {**st, 'status': 'pass', 'why': f'STORY.md: story PASS for the script as it is ({d})'}
    reply = os.path.join(J, 'STORY_reply.md')
    if os.path.exists(reply) and os.path.getmtime(reply) > os.path.getmtime(os.path.join(J, 'STORY.md')):
        return {**st, 'status': 'answered', 'why': 'STORY.md ends in story: FIX and STORY_reply.md answers it'}
    return {**st, 'status': 'fix', 'why': 'STORY.md ends in story: FIX'}

def file_round(J, job, report, script, n, spec):
    verdict, probs = judge(report, script)
    said = (re.findall(r'^\s*story:\s*(PASS|FIX)\b', report, re.M | re.I) or [''])[-1].upper()
    body = re.sub(r'^\s*story:\s*(PASS|FIX)\b.*$', '', report, flags=re.M | re.I).strip()
    sec = [f'## Round {n}', f'reader: {spec}, {datetime.date.today().isoformat()}', f'inputs: {digest(script)}',
           f'to fix: {"; ".join(probs)}' if probs else 'to fix: none',
           *([f'(the reader\'s own last line said {said}; the rows decide)'] if said and said != verdict else []), '', body, '', f'story: {verdict}', '']
    f = os.path.join(J, 'STORY.md'); old = read(f)
    with open(f, 'w', encoding='utf-8') as fh: fh.write((old.rstrip() + '\n\n' if old.strip() else f'# Story: {job}\n\n') + '\n'.join(sec))
    return verdict, probs

def changed_scenes(old_script, script):
    a = {s.get('id'): (s.get('q'), [x[0] for x in s.get('s', [])]) for s in (old_script or {}).get('scenes', [])}
    b = {s.get('id'): (s.get('q'), [x[0] for x in s.get('s', [])]) for s in script.get('scenes', [])}
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
