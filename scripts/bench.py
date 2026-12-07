#!/usr/bin/env python3
"""Make the same paper's video with different writer models, under the same readers, and compare.

    p2v bench run <arxiv id> --writers <spec>[,<spec>...] [--dir DIR] [--verifier SPEC] [--reviewer SPEC] [--story SPEC] [--parallel N] [--minutes M] [--resume]
    p2v bench score <DIR> [--scorers SPEC,SPEC]
    p2v bench report <DIR>

A writer spec is `<harness>:<model>`: claude:sonnet, codex:gpt-6-luna, agy:gemini-4-neon-high, cursor:gpt-5.6-sol-high,
opencode:ollama-local/qwen3.8:27b-mlx. claude:opus+sonnet splits the job: the first model does steps 1 to 5 (reading the
paper, BRIEF.md, script and claims), the second the rest. Each writer gets a work folder of its own (DIR/<name>/, with jobs/ and videos/)
and runs the whole skill there without anyone watching.

What is held fixed, so that the writer is the only thing that differs: the paper, the skill, the verifier and the
reviewer (command-line tools that `p2v verify` and `p2v review` run themselves; defaults claude:opus and codex), and
the two scorers that grade every finished video against references/explain-rubric.md without knowing who wrote it.

Harnesses differ in what they let an unattended model do. claude runs `claude -p` on the clean copy (only p2v and ls,
edits only under its jobs/, the real skill folder, the user's work folder and the installed skill denied). codex runs in its workspace sandbox (writes only in its work folder). agy runs
with a rule that allows p2v and plain file commands only; cursor and opencode run with their own permission modes,
inside sandbox-exec on macOS that hides the real skill folder and the user's jobs (elsewhere they are NOT confined:
give them a work folder you can afford to lose).
The steps a sandbox cannot run (browser, readers) go through scripts/remote.py, started here for every run.
"""
import datetime, hashlib, json, os, random, re, shutil, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
SKILL = ROOT                     # the skill folder the writers are given: a clean copy of this one during `bench run`
P2V = os.path.join(SKILL, 'p2v')
DIMS = ['hook', 'throughline', 'jargon', 'intuition_first', 'load', 'evidence_meaning', 'visual_support', 'takeaway', 'core_idea_landed']

PROMPT = '''You are running the paper2video skill with nobody watching: do not ask questions, decide and go on.
The skill folder is {root}. Read {root}/SKILL.md now and follow it exactly for this request: {paper}
- Wherever SKILL.md writes ${{CLAUDE_SKILL_DIR}}/p2v, run {root}/p2v. $ARGUMENTS is the request above.
- The verifier and the reviewer are command-line tools on this machine: `p2v verify` and `p2v review` run them
  themselves and file VERIFY.md and REVIEW.md. You never spawn a reader and never write those two files. Exit 0 means
  passed; exit 1 means the output tells you what to fix; then you run the command again.
- Create and edit files only under {jobs}. Never edit anything in {root}. No uploads, no git, no installs.
- A step that takes minutes (tts, preview, render, verify, review) is still running, not stuck: wait for it.
Work until the final report SKILL.md asks for, print it, and stop.'''

AGY_COMMANDS = 'ls cat head tail grep wc sed find mkdir echo pwd date sort uniq cut tr diff true test cd'

def confine(argv, home):
    """argv run so that it cannot read or write the real skill folder and the user's work folder (their finished jobs),
    for a harness whose own rules do not stop a shell `find` (opencode, cursor). The bench folder (this writer's work
    folder and the clean skill copy) and the installed tools stay open. macOS only (sandbox-exec); elsewhere as is.
    Not for codex: it sandboxes itself, and a sandbox cannot start inside another."""
    if sys.platform != 'darwin' or not shutil.which('sandbox-exec'): return argv
    import p2v_paths
    real = lambda p: os.path.realpath(p)
    hide = sorted({real(p) for p in (ROOT, p2v_paths.WORK, p2v_paths.JOBS, p2v_paths.VIDEOS)})
    keep = sorted({real(os.path.join(ROOT, '.tools')), real(p2v_paths.TOOLS), real(os.path.dirname(home))} | ({real(SKILL)} if real(SKILL) != real(ROOT) else set()))
    inside = [h for h in hide if any(h == k or h.startswith(k + os.sep) for k in keep)]
    if inside: sys.exit(f'p2v bench: the bench folder {os.path.dirname(home)} holds {inside[0]}: a writer would see it. Use a --dir outside it')
    q = lambda p: '"' + p.replace('\\', '\\\\').replace('"', '\\"') + '"'
    profile = ('(version 1)(allow default)'
               + ''.join(f'(deny file-read* file-write* (subpath {q(p)}))' for p in hide)
               + ''.join(f'(allow file-read-metadata (literal {q(p)}))' for p in hide)       # a program may stat a folder it cannot open
               + ''.join(f'(allow file-read* file-write* (subpath {q(p)}))' for p in keep))   # the last rule that matches wins
    return ['sandbox-exec', '-p', profile, *argv]

def agy_settings(guard=()):
    """agy's rules for an unattended writer. Headless agy refuses a command it has no rule for, and that ends the run: p2v
    and plain file commands are allowed, nothing else. `guard`: paths it may read but not write (the real skill folder
    and the work folder around the jobs, for `p2v run`); a deny rule is a refusal the session goes on after, where a
    write outside its workspace with no rule would end it. A deny outranks any allow, so the jobs folder is never in it."""
    p2v = sorted({P2V, os.path.realpath(P2V)})
    allow = [f'command({p})' for p in p2v] + [f'command({c})' for c in AGY_COMMANDS.split()]
    allow += [f'read_file({p})' for p in sorted({SKILL, os.path.realpath(SKILL)})] if guard else []
    return {'permissions': {'allow': allow, 'deny': [f'write_file({p})' for p in guard]}}

def harness_cmd(harness, model, home, paper, lead='', jobs=None, guard=(), prompt=None):
    """(argv, extra environment) for one unattended run of the whole skill in `home` (writing under `jobs`, home/jobs by
    default). `guard` (agy only, for `p2v run`): run in the real skill folder, which is read but never written."""
    prompt = prompt or lead + PROMPT.format(root=SKILL, paper=paper, jobs=jobs or os.path.join(home, 'jobs'))
    if harness == 'claude':
        # Not `p2v run`: its /paper2video resolves to the installed skill (often a link to the real folder, with the user's
        # own jobs next to it). The session follows the clean copy's SKILL.md like the other harnesses; reading or editing
        # the real folder, the user's work folder and the installed skill is denied, and so are skills and subagents.
        import p2v_paths
        real, jobs = os.path.realpath, os.path.join(home, 'jobs')
        hidden = sorted({real(x) for x in (ROOT, p2v_paths.WORK, p2v_paths.JOBS, p2v_paths.VIDEOS, os.path.expanduser('~/.claude/skills/paper2video'))})
        if any(real(home).startswith(h + os.sep) for h in hidden): sys.exit(f'p2v bench: {home} is inside {hidden}: use a --dir outside it')
        allow = [f'Bash({P2V} *)', f'Bash({real(P2V)} *)', 'Bash(ls *)', 'Read', 'Glob', 'Grep'] + [f'Edit(/{j}/**)' for j in sorted({jobs, real(jobs)})]
        deny = ['Skill', 'Task', 'Agent'] + [f'{t}(/{h}/**)' for h in hidden for t in ('Read', 'Edit')]
        import review
        return ['claude', '-p', prompt, *review.claude_model(model), '--permission-mode', 'dontAsk', '--allowedTools', ','.join(allow),
                '--disallowedTools', ','.join(deny), '--add-dir', SKILL, '--output-format', 'json'], {}
    if harness == 'codex':  return ['codex', 'exec', '--skip-git-repo-check', '-C', home, '--sandbox', 'workspace-write', '-c', 'sandbox_workspace_write.network_access=true', '-m', model, prompt], {}
    if harness == 'agy':
        note = (f'\n- Shell: only {P2V} and these commands are allowed: {AGY_COMMANDS.replace(" ", ", ")}. Any other command is refused and ends the run, '
                'so do not try one (no python, no node, no rm), and run one command per call (no `;`, `&&` or `|` chains).')
        # the bench's skill is a copy and joins the workspace; the real one (guard) is only read
        where = [] if guard else ['--add-dir', SKILL]
        return ['agy', '--print', prompt + note, '--model', model, '--mode', 'accept-edits', *where, '--settings', json.dumps(agy_settings(guard)), '--output-format', 'text'], {}
    if harness == 'cursor': return confine(['cursor-agent', '-p', prompt, '--model', model, '--workspace', home, '--force', '--trust', '--output-format', 'text'], home), {}
    if harness == 'grok':     # headless grok runs only what a rule allows: p2v, listing files, and its own file tools inside the work folder
        rules_ = [f'Bash({P2V} *)', 'Bash(ls *)', 'Read', f'Write({home}/**)', f'Edit({home}/**)']
        note = (f'\n- Shell: every call is ONE command and nothing else: `{P2V} <subcommand> ...` or `ls <path>`. No `;`, `&&`, `|`, `echo`, `env`, '
                'no other program: anything else is refused, and a refused command ends the whole run. Read and write files with your file tools, not the shell.')
        prompt = prompt + note
        return ['grok', '--single', prompt, '-m', model, '--cwd', home, '--permission-mode', 'dontAsk', *[x for r in rules_ for x in ('--allow', r)],
                '--no-subagents', '--disable-web-search', '--output-format', 'plain'], {}
    if harness == 'opencode':
        # a provider from the environment: P2V_BENCH_OPENAI_BASE (+ _KEY) adds "bench/<model>" served by any OpenAI-compatible
        # endpoint (a strata or vLLM server on another machine, through a tunnel), next to the user's own opencode providers
        # The task also goes into an instructions file, which opencode puts in every request: a compacted history once lost
        # the skill folder, and the writer searched the disk for it. The user's installed skills are off (one of them is
        # this skill, with their jobs next to it).
        note = os.path.join(home, 'BENCH_TASK.md')
        open(note, 'w', encoding='utf-8').write('# The task of this session\n\n' + PROMPT.format(root=SKILL, paper=paper, jobs=os.path.join(home, 'jobs')) + '\n')
        cfg = {'compaction': {'auto': True}, 'share': 'disabled', 'autoupdate': False, 'instructions': [note], 'permission': {'skill': 'deny'}}
        if model.startswith('bench/') and os.environ.get('P2V_BENCH_OPENAI_BASE'):
            name = model.split('/', 1)[1]
            ctx = int(os.environ.get('P2V_BENCH_CONTEXT', '131072'))
            cfg['provider'] = {'bench': {'npm': '@ai-sdk/openai-compatible', 'name': 'bench endpoint',
                'options': {'baseURL': os.environ['P2V_BENCH_OPENAI_BASE'], 'apiKey': os.environ.get('P2V_BENCH_OPENAI_KEY', 'none')},
                'models': {name: {'name': name, 'tool_call': True, 'limit': {'context': ctx, 'input': ctx - 4096, 'output': 16384}}}}}
        return confine(['opencode', 'run', prompt, '-m', model, '--dir', home, '--auto'], home), {'OPENCODE_CONFIG_CONTENT': json.dumps(cfg)}
    sys.exit(f'p2v bench: no harness "{harness}" (claude, codex, agy, grok, cursor, opencode)')

def slug(spec): return re.sub(r'[^A-Za-z0-9.]+', '-', spec).strip('-')
def read_json(f, default=None):
    try: return json.load(open(f, encoding='utf-8'))
    except (OSError, ValueError): return default
def read(f):
    try: return open(f, encoding='utf-8', errors='replace').read()
    except OSError: return ''


# ---------- run ----------
RESUME = '''The paper2video job for {paper} under {jobs} was started earlier and is not finished: the last session stopped
before the video existed. Carry on from where it is, do not start over. Run `{p2v} status {job}`: it says which step the
job is at and the next command. Everything else is as before:

'''
# A writer spec may name two models: claude:opus+sonnet. The first writes steps 1 to 5 (the paper read, BRIEF.md, the
# script and the claims, checked to FAIL 0 WARN 0), the second everything after (scenes, narration, preview, verification
# and its fixes, review, render), so a strong model is paid only where reading the paper decides the video.
PLAN = '''This session does steps 1 to 5 of SKILL.md only: fetch, read the paper and fill BRIEF.md, write script.json and
claims.json, run `{p2v} check {job}` until it says FAIL 0 WARN 0, then `{p2v} story {job}` until the story read passes.
Then stop and print a short note of what you left.
Another writer continues from step 6 with only the files you leave, so make BRIEF.md complete: the outline, the shot
list, the story chain, the mechanism rows and the title card picture, each concrete enough to build without reading the whole paper
again. Do not write scenes.js and do not run tts, preview, verify, review or render. If the job already exists, carry
on from where it is. This replaces the last line of the instructions below.

'''
HANDOFF = '''The paper2video job for {paper} under {jobs} was started by another writer, who did steps 1 to 5: BRIEF.md (outline,
shot list, mechanism rows, title card picture), script.json and claims.json, checked to FAIL 0 WARN 0 and through the story read. Carry on from
step 6 (scenes) to the end. Read BRIEF.md first and build what it plans; change the script or the claims only where a
check or the verifier asks for it. `{p2v} status {job}` says the next command. Everything else is as before:

'''
MAX_RESUMES = 5   # a session that ends early is started again on the same files, as a person would type "go on"; counted per writer
# a session the provider refused (a spend cap, a usage limit) says nothing about the writer: the run stops there, to be resumed
LIMIT = re.compile(r'spend cap|usage limit|hit your [0-9-]+ ?hour limit|out of usage credits|rate limit exceeded|quota (?:exceeded|reached)|RESOURCE_EXHAUSTED|insufficient_quota', re.I)

def refused(said, seconds):
    """The provider's refusal, if a session ended on one: a short session that says so, or any session whose last lines do
    (a quota used up halfway through a long one). The match is the reason; None when the writer just stopped."""
    m = LIMIT.search(said) if seconds < 120 else None
    return m or LIMIT.search(said[-800:])

# a server too busy right now (no capacity for the model, overloaded) says nothing about the writer either, and passes in
# a minute or two: wait, start the session again, and count it neither as a restart nor as a session that changed nothing
BUSY = re.compile(r'no capacity available|experiencing high traffic|overloaded_error|\b(?:503|529)\b.{0,40}(?:unavailable|overloaded)', re.I)
BUSY_WAITS = (60, 120, 240, 480, 600)   # seconds, one after another; still busy after the last: stop, to be resumed

def busy(said):
    """The server's 'too busy, try again', if the session ended on one (its last lines). The match is the reason."""
    return BUSY.search(said[-800:])

def skill_copy(base):
    """A copy of the skill with only what git tracks (and new files not ignored), working-tree versions, plus a link to
    the installed tools. The skill folder of the person running the bench also holds their own finished jobs, among
    them often the very paper being benched; a writer that reads one is no longer writing on its own."""
    dst = os.path.join(base, f'_skill-{datetime.datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}'); os.makedirs(dst)   # one per run: a run going on keeps its own
    files = subprocess.run(['git', '-C', ROOT, 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], capture_output=True, text=True, check=True).stdout.split('\0')
    for f in filter(None, files):
        src = os.path.join(ROOT, f)
        if not os.path.isfile(src): continue
        os.makedirs(os.path.dirname(os.path.join(dst, f)), exist_ok=True); shutil.copy2(src, os.path.join(dst, f))
    if os.path.isdir(os.path.join(ROOT, '.tools')): os.symlink(os.path.join(ROOT, '.tools'), os.path.join(dst, '.tools'))
    return dst

def step_server(d, env):
    """The steps a confined shell cannot run (browser, readers, tools folder): a server outside, answering requests that the
    session's p2v leaves as files in d (no socket needed). Sets P2V_REMOTE in env; returns the process, to terminate."""
    server = subprocess.Popen([sys.executable, os.path.join(SKILL, 'scripts', 'remote.py'), 'serve', '--dir', d], env=env, stdout=subprocess.PIPE, text=True)
    k, _, v = server.stdout.readline().strip().removeprefix('export ').partition('=')
    env[k] = v
    return server

def keep_awake():
    """A Mac that goes to sleep halfway (idle, or the lid closed on power) runs a session only in its short dark wakes: a
    night run that should take an hour took three, readers' timeouts (a clock that stops in sleep) never fired, and every
    stream was reset on wake. Keep it awake while this process runs (a closed lid may still put it to sleep)."""
    if sys.platform == 'darwin' and shutil.which('caffeinate'):
        subprocess.Popen(['caffeinate', '-ims', '-w', str(os.getpid())])
        print('the Mac is kept awake while this runs (caffeinate); keep the lid open', flush=True)

def run_one(spec, paper, base, readers, minutes, resume=False):
    """One writer: a session, then (while the video does not exist and time is left) new sessions on the same files.
    Every writer gets the same rule, so how often it had to be restarted is part of what is compared."""
    harness, _, model = spec.partition(':')
    models = model.split('+') if harness == 'claude' else [model]
    home = os.path.join(base, slug(spec)); os.makedirs(os.path.join(home, 'jobs'), exist_ok=True); os.makedirs(os.path.join(home, 'logs'), exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith('P2V_') or k.startswith('P2V_BENCH_')}
    env.update({'P2V_HOME': home, 'P2V_VERIFIER': readers['verifier'], 'P2V_REVIEWER': readers['reviewer'], 'P2V_STORY': readers['story'], 'PWD': home})   # PWD: opencode starts from it
    server = step_server(os.path.join(home, '.p2v-requests'), env) if harness != 'claude' else None
    old = read_json(os.path.join(home, 'bench.json'), {}) if resume else {}
    sessions, spent = old.get('sessions', 1 if old else 0), old.get('minutes', 0) * 60
    # a resume gets its own budget (time and restarts) on top of what was spent; the totals stay in bench.json
    last_session, until = sessions + MAX_RESUMES - (1 if old else 0), spent + minutes * 60
    started = old.get('started') or datetime.datetime.now().isoformat(timespec='seconds'); code = old.get('exit')
    handed = old.get('handed_over_after')       # two models: the session after which the second one took over
    phase_sessions = dict(old.get('phase_sessions') or {})
    print(f'[{spec}] {"resumed" if old else "started"} in {home}', flush=True); idle = waits = waited = 0
    with open(os.path.join(home, 'writer.log'), 'a', encoding='utf-8') as log:
        while spent < until and sessions - waited <= last_session:
            if sessions and facts(home).get('reached') == 'video': break
            J = job_of(home); job = os.path.basename(J) if J else paper
            fmt = dict(paper=paper, jobs=os.path.join(home, 'jobs'), p2v=P2V, job=job)
            if len(models) > 1 and handed is None and sessions and planned(home): handed = sessions
            m = models[0] if len(models) == 1 or handed is None else models[1]
            if len(models) > 1 and handed is None: lead = PLAN.format(**fmt)
            elif len(models) > 1 and handed == sessions: lead = HANDOFF.format(**fmt)
            elif sessions: lead = RESUME.format(**fmt)
            else: lead = ''
            argv, extra = harness_cmd(harness, m, home, paper, lead=lead)
            log.write(f'\n===== session {sessions + 1}{" (resume)" if sessions else ""}{f" [{m}]" if len(models) > 1 else ""} =====\n'); log.flush()
            # claude prints one JSON document (result, cost, tokens): kept per session, its result text goes to the log
            out = open(os.path.join(home, 'logs', f'session-{sessions + 1}-{slug(m)}.json'), 'w', encoding='utf-8') if harness == 'claude' else log
            t0 = time.time(); mark = log.tell(); before = progress(home)
            try: code = subprocess.run(argv, cwd=home, env={**env, **extra}, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT if out is log else log, timeout=max(60, until - spent)).returncode
            except subprocess.TimeoutExpired: code = 'timeout'
            except OSError as e: code = f'not started ({e})'; spent += time.time() - t0; sessions += 1; break
            finally:
                if out is not log:
                    out.close(); res = read_json(out.name, {}) or {}
                    log.write(str(res.get('result') or read(out.name)[-2000:]) + '\n'); log.flush()
            spent += time.time() - t0; sessions += 1; phase_sessions[m] = phase_sessions.get(m, 0) + 1
            if code == 'timeout': break
            log.flush()
            with open(log.name, encoding='utf-8', errors='replace') as f: f.seek(mark); said = f.read()
            why = refused(said, time.time() - t0)
            if why:
                code = 'limit'; print(f'[{spec}] the provider refused the session ({why.group(0)}): stopped, resume later', flush=True); break
            why = busy(said)
            if why:
                if waits == len(BUSY_WAITS):
                    code = 'busy'; print(f'[{spec}] the server stayed busy ({why.group(0)}): stopped, resume later', flush=True); break
                pause = BUSY_WAITS[waits]; waits += 1; waited += 1
                print(f'[{spec}] the server is busy ({why.group(0)}): trying again in {pause // 60} min', flush=True)
                time.sleep(pause); continue
            waits = 0
            # two sessions in a row that change nothing are stuck on something outside the writer (a reader tool that
            # fails, a step that cannot run): starting more only spends them; fix it and resume
            idle = idle + 1 if progress(home) == before else 0
            if idle >= 2:
                code = 'stuck'; print(f'[{spec}] two sessions in a row changed nothing (see the end of writer.log): stopped, fix what blocks it and resume', flush=True); break
    if server: server.terminate()
    doc = {'writer': spec, 'paper': paper, 'started': started, 'minutes': round(spent / 60, 1), 'sessions': sessions, 'exit': code, **readers}
    if len(models) > 1: doc.update(handed_over_after=handed, phase_sessions=phase_sessions)
    json.dump(doc, open(os.path.join(home, 'bench.json'), 'w'), indent=1)
    print(f'[{spec}] finished: {facts(home).get("reached")}, {sessions} session(s), {doc["minutes"]} min', flush=True)

def cmd_run(args):
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args else d
    paper = args[0] if args and not args[0].startswith('--') else sys.exit(__doc__)
    writers = [w.strip() for w in (opt('--writers') or sys.exit('p2v bench run: --writers claude:sonnet,codex:gpt-6-luna,...')).split(',') if w.strip()]
    base = os.path.abspath(opt('--dir') or os.path.join(os.getcwd(), f'bench-{paper}'))
    readers = {'verifier': opt('--verifier', 'claude:opus'), 'reviewer': opt('--reviewer', 'codex')}
    readers['story'] = opt('--story', readers['verifier'])   # the story read: a command-line tool too (a writer of another harness has no subagents)
    par, minutes = int(opt('--parallel', '3')), int(opt('--minutes', '120'))
    os.makedirs(base, exist_ok=True)
    keep_awake()
    global SKILL, P2V
    SKILL = skill_copy(base); P2V = os.path.join(SKILL, 'p2v')
    print(f'skill: a clean copy in {SKILL} (no jobs of your own)')
    resume = '--resume' in args   # writers that ran before and did not reach a video get more sessions (up to MAX_RESUMES in all)
    todo = [w for w in writers if not os.path.exists(os.path.join(base, slug(w), 'bench.json'))
            or (resume and facts(os.path.join(base, slug(w))).get('reached') != 'video')]
    print(f'{len(todo)} writers to run ({len(writers) - len(todo)} already done) in {base}; readers: {readers}; {par} at a time')
    sem = threading.Semaphore(par)
    def work(w):
        with sem: run_one(w, paper, base, readers, minutes, resume=resume)
    ts = [threading.Thread(target=work, args=(w,)) for w in todo]
    for t in ts: t.start(); time.sleep(5)
    for t in ts: t.join()
    return 0


# ---------- what a run left behind ----------
def planned(home):
    """Steps 1 to 5 are done: a script with scenes, claims, and `p2v check` at FAIL 0 WARN 0."""
    f = facts(home)
    return f.get('reached') not in (None, 'nothing', 'fetch') and (f.get('claims') or 0) > 0 and f.get('check_fail') == 0 and f.get('check_warn') == 0

def job_of(home):
    J = os.path.join(home, 'jobs')
    ids = [d for d in (os.listdir(J) if os.path.isdir(J) else []) if not d.startswith('_') and os.path.isdir(os.path.join(J, d))]
    return os.path.join(J, ids[0]) if ids else None

AUTHORED = ('BRIEF.md', 'script.json', 'claims.json', 'STORY.md', 'scenes.js', 'VERIFY.md', 'REVIEW.md')
def progress(home, J=None, videos=None):
    """What a session leaves behind when it got anywhere: the files the writer and the readers write, and the videos."""
    J = J or job_of(home); out = []
    for p in [os.path.join(J, f) for f in AUTHORED] if J else []:
        if os.path.exists(p): st = os.stat(p); out.append((p, st.st_mtime_ns, st.st_size))
    V = videos or os.path.join(home, 'videos')
    return out + sorted(os.listdir(V) if os.path.isdir(V) else [])

def facts(home):
    import rules
    from check_claims import nums
    b = read_json(os.path.join(home, 'bench.json'), {}) or {}
    out = {'writer': b.get('writer', os.path.basename(home)), 'minutes': b.get('minutes'), 'sessions': b.get('sessions', 1), 'exit': b.get('exit')}
    J = job_of(home)
    if not J: return {**out, 'reached': 'nothing'}
    job = os.path.basename(J); B = os.path.join(J, 'build')
    script, C = read_json(os.path.join(J, 'script.json')), read_json(os.path.join(J, 'claims.json'))
    v, r = read(os.path.join(J, 'VERIFY.md')), read(os.path.join(J, 'REVIEW.md'))
    mp4 = os.path.exists(os.path.join(B, f'{job}.mp4'))
    stage = 'video' if mp4 else 'review' if r else 'verify' if v else 'preview' if os.path.exists(os.path.join(B, 'onscreen.json')) else 'narration' if os.path.exists(os.path.join(B, 'timing.json')) else 'script' if script and len(script.get('scenes', [])) > 1 else 'fetch'
    out.update(reached=stage, job=J)
    verdicts = re.findall(r'^\s*overall:\s*([A-Za-z-]+)', v, re.M | re.I)
    out.update(verify_rounds=len(verdicts), verify_first=(verdicts[0].upper() if verdicts else None), verify_last=(verdicts[-1].upper() if verdicts else None))
    rounds = re.findall(r'^findings:\s*(\d+) BLOCKER, (\d+) MINOR', r, re.M)
    out.update(review_rounds=len(rounds), review_first_blockers=(int(rounds[0][0]) if rounds else None), review_first_minors=(int(rounds[0][1]) if rounds else None),
               review_last=(re.findall(r'^review:\s*(\w+)', r, re.M) or [None])[-1])
    if script and C:
        sents = rules.sentences(script); js = ''.join(read(os.path.join(J, f)) for f in os.listdir(J) if f.endswith('.js'))
        t = read_json(os.path.join(B, 'timing.json'), []) or []
        fact = re.findall(r'^export const \w+ = \(\) => (.)', js, re.M)
        out.update(scenes=len(script.get('scenes', [])), sentences=len(sents), words=sum(len(x[3].split()) for x in sents), claims=len(C.get('claims', [])),
                   seconds=round(max((x.get('start', 0) + x.get('dur', 0) for x in t), default=0)),
                   numbers_said=sum(len([n for n in nums(x[2]) if not rules.small(n)]) for x in sents),
                   scenes_over_budget=len(rules.scene_gaps({'claims': []}, script)), terms_listed=len(script.get('terms') or {}),
                   js_lines=js.count('\n'), custom_scenes=sum(c == '{' for c in fact), template_scenes=sum(c != '{' for c in fact))
        try:
            import check_claims
            rows = check_claims.check(J, read(os.path.join(J, 'paper', 'paper.txt')), C, script) + rules.warn_rows(J, C, script)
            out.update(check_fail=sum(x[0] == 'FAIL' for x in rows), check_warn=sum(x[0] == 'WARN' for x in rows))
        except Exception as e: out['check_error'] = str(e)[:80]
    L = os.path.join(home, 'logs')    # claude records cost and tokens: one JSON per session (or `p2v run`'s <job>.json from before)
    logs = [x for x in (read_json(os.path.join(L, f)) for f in sorted(os.listdir(L)) if f.endswith('.json')) if isinstance(x, dict)] if os.path.isdir(L) else []
    if logs:
        by = {}
        for x in logs:
            for k, u in (x.get('modelUsage') or {}).items(): by[k] = by.get(k, 0) + (u.get('costUSD') or 0)
        out.update(usd=round(sum(x.get('total_cost_usd') or 0 for x in logs), 2), usd_by_model={k: round(v, 2) for k, v in by.items()},
                   output_tokens=sum((u.get('outputTokens') or 0) for x in logs for u in (x.get('modelUsage') or {}).values()))
    m = re.findall(r'tokens used[:\s]*([\d,]+)', read(os.path.join(home, 'writer.log')), re.I)
    if m: out['tokens_used'] = int(m[-1].replace(',', ''))
    return out


# ---------- score ----------
def packet(J, dst):
    os.makedirs(dst); B = os.path.join(J, 'build')
    for f in ('script.json',): shutil.copy(os.path.join(J, f), dst)
    shutil.copy(os.path.join(B, 'onscreen.json'), dst)
    imgs = ['contact.jpg'] if os.path.exists(os.path.join(B, 'contact.jpg')) else sorted(f for f in os.listdir(B) if re.fullmatch(r'preview_\d+\.jpg', f))
    for f in imgs: shutil.copy(os.path.join(B, f), dst)
    meta = read_json(os.path.join(J, 'paper', 'meta.json'), {}) or {}; t = read(os.path.join(J, 'paper', 'paper.txt')); i = t.lower().find('abstract')
    open(os.path.join(dst, 'abstract.txt'), 'w', encoding='utf-8').write(str(meta.get('title', '')) + '\n\n' + (t[i:i + 2200] if i >= 0 else t[:2500]))
    shutil.copy(os.path.join(ROOT, 'references', 'explain-rubric.md'), os.path.join(dst, 'PROMPT.md'))

def last_json(text):
    for m in reversed(list(re.finditer(r'\{', text))):
        try:
            d = json.JSONDecoder().raw_decode(text[m.start():])[0]
            if isinstance(d, dict) and 'scores' in d: return d
        except ValueError: continue
    return None

def cmd_score(args):
    import review
    base = os.path.abspath(args[0]) if args else sys.exit(__doc__)
    scorers = (args[args.index('--scorers') + 1] if '--scorers' in args else 'codex,claude:sonnet').split(',')
    homes = sorted(os.path.join(base, d) for d in os.listdir(base) if os.path.exists(os.path.join(base, d, 'bench.json')))
    S = os.path.join(base, '_scores'); os.makedirs(S, exist_ok=True)
    key = read_json(os.path.join(S, 'key.json'), {}) or {}
    jobs = []
    for h in homes:
        J = job_of(h)
        if not J or not os.path.exists(os.path.join(J, 'build', 'onscreen.json')): print(f'{os.path.basename(h)}: no preview to score'); continue
        name = key.get(os.path.basename(h)) or hashlib.sha1((os.path.basename(h) + str(random.random())).encode()).hexdigest()[:6]   # a scorer never sees who wrote it
        key[os.path.basename(h)] = name
        for sc in scorers:
            d = os.path.join(S, name, slug(sc))
            if os.path.exists(os.path.join(d, 'explain.json')): continue
            shutil.rmtree(d, ignore_errors=True); packet(J, d); jobs.append((os.path.basename(h), sc, d))
    json.dump(key, open(os.path.join(S, 'key.json'), 'w'), indent=1)
    kick = 'Follow PROMPT.md in the current folder exactly: read only the files in this folder (look at the image sheets), create or edit nothing. Your final answer is the JSON object.'
    def work(who, sc, d):
        spec = review.parse_spec(sc) or sys.exit(f'scorer "{sc}" is not understood')
        argv = review.PRESETS[spec['name']](spec.get('model'), kick)
        out = os.path.join(d, 'last.txt'); argv = [a.replace('{dir}', d).replace('{out}', out).replace('{prompt}', os.path.join(d, 'PROMPT.md')) for a in argv]
        try: r = subprocess.run(argv, cwd=d, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1500)
        except subprocess.TimeoutExpired: print(f'{who} / {sc}: no answer in time'); return
        doc = last_json(read(out)) or last_json(r.stdout or '')
        if doc: json.dump(doc, open(os.path.join(d, 'explain.json'), 'w'), indent=1); print(f'{who} / {sc}: overall {doc.get("overall")}', flush=True)
        else: open(os.path.join(d, 'session.txt'), 'w').write((r.stdout or '') + (r.stderr or '')); print(f'{who} / {sc}: no JSON in the answer ({d}/session.txt)', flush=True)
    sem = threading.Semaphore(4)
    def guarded(*a):
        with sem: work(*a)
    ts = [threading.Thread(target=guarded, args=j) for j in jobs]
    for t in ts: t.start()
    for t in ts: t.join()
    return 0


# ---------- report ----------
def cmd_report(args):
    base = os.path.abspath(args[0]) if args else sys.exit(__doc__)
    homes = sorted(os.path.join(base, d) for d in os.listdir(base) if os.path.exists(os.path.join(base, d, 'bench.json')))
    key = read_json(os.path.join(base, '_scores', 'key.json'), {}) or {}
    rows = []
    for h in homes:
        f = facts(h); sc = {}
        d = os.path.join(base, '_scores', key.get(os.path.basename(h), '-'))
        for s in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            e = read_json(os.path.join(d, s, 'explain.json'))
            if e: sc[s] = e
        f['scores'] = {s: {'overall': e.get('overall'), **{k: (e.get('scores') or {}).get(k) for k in DIMS}, 'weakest': (e.get('weakest_scene') or {}).get('id'), 'strongest': (e.get('strongest_scene') or {}).get('id')} for s, e in sc.items()}
        rows.append(f)
    json.dump(rows, open(os.path.join(base, 'report.json'), 'w'), indent=1)
    mean = lambda f, k: (lambda v: round(sum(v) / len(v), 1) if v else None)([s[k] for s in f['scores'].values() if isinstance(s.get(k), (int, float))])
    cols = [('writer', lambda f: f['writer']), ('reached', lambda f: f.get('reached')), ('sess', lambda f: f.get('sessions')), ('min', lambda f: f.get('minutes')), ('usd', lambda f: f.get('usd')),
            ('verify', lambda f: f'{(f.get("verify_last") or "-")[:7]} x{f.get("verify_rounds") or 0}'), ('review r1', lambda f: f'{f.get("review_first_blockers")}B {f.get("review_first_minors")}m' if f.get('review_rounds') else '-'),
            ('review', lambda f: f'{f.get("review_last") or "-"} x{f.get("review_rounds") or 0}'), ('check', lambda f: f'{f.get("check_fail")}F {f.get("check_warn")}W' if 'check_fail' in f else '-'),
            ('sec', lambda f: f.get('seconds')), ('scenes', lambda f: f.get('scenes')), ('custom', lambda f: f.get('custom_scenes')), ('nums', lambda f: f.get('numbers_said')),
            ('overall', lambda f: mean(f, 'overall')), ('jargon', lambda f: mean(f, 'jargon')), ('load', lambda f: mean(f, 'load')), ('intuition', lambda f: mean(f, 'intuition_first')), ('visual', lambda f: mean(f, 'visual_support'))]
    table = [[('' if c(f) is None else str(c(f))) for _, c in cols] for f in rows]
    w = [max(len(n), *(len(r[i]) for r in table)) if table else len(n) for i, (n, _) in enumerate(cols)]
    print('  '.join(n.ljust(w[i]) for i, (n, _) in enumerate(cols)))
    for r in table: print('  '.join(x.ljust(w[i]) for i, x in enumerate(r)))
    print(f'\nscores are the mean of the scorers (overall out of 10, the rest out of 5); details: {os.path.join(base, "report.json")}')
    return 0


if __name__ == '__main__':
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ('', [])
    fn = {'run': cmd_run, 'score': cmd_score, 'report': cmd_report}.get(cmd) or (lambda a: sys.exit(__doc__))
    sys.exit(fn(args))
