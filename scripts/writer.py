#!/usr/bin/env python3
"""`p2v run` with a writer that is not the claude CLI: the whole skill in one headless session of another harness.

    p2v run <arxiv link or id> [request words] --writer agy:<model>
    p2v run --selftest --writer agy:<model>

`p2v run` hands over here when the writer (--writer, P2V_WRITER, or "writer" in p2v.config.json) names a harness other
than claude. The session starts in the jobs folder, reads the skill folder, and writes under the jobs folder only (the
skill and the rest of the work folder are denied). The story reader, the verifier and the reviewer have to be command-line
tools (`p2v models story=claude:sonnet verifier=claude:sonnet reviewer=agy:gemini-4-carbon-high`): such a session has no subagents of the
session to hand them to. As in `p2v bench`, a session that ends before the video exists is started again on the same
files (after a wait, when the server was too busy for the model), and a provider limit (a used-up quota) or two sessions
in a row that change nothing stop the run.
Log: <work>/logs/<job>.writer.log (every session), <work>/logs/<job>.json (the summary).
"""
import glob, json, os, re, signal, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench, review                                   # noqa: E402
from p2v_paths import ROOT, WORK, JOBS, VIDEOS          # noqa: E402

HARNESSES = ('agy',)   # unattended in the real skill folder; the bench (a copy of the skill) runs more
MINUTES = int(os.environ.get('P2V_RUN_MINUTES', '240'))


def guard_paths():
    """What the session may read but not write: every entry of the skill folder and of the work folder, except the jobs
    folder and the folders that hold it (a deny outranks any allow in agy, so those are left out, not excepted)."""
    real = os.path.realpath
    jobs = {JOBS, real(JOBS)}
    out = set()
    for base in {ROOT, real(ROOT), WORK, real(WORK)}:
        for e in (os.listdir(base) if os.path.isdir(base) else []):
            p = os.path.join(base, e)
            if not any(j == p or j.startswith(p + os.sep) for j in jobs): out.add(p)
    return sorted(out)


def readers_or_exit():
    v, r, sr = review.role_spec('verifier'), review.role_spec('reviewer'), review.role_spec('story')
    bad = [role for role, s in (('story reader', sr), ('verifier', v), ('reviewer', r)) if s['via'] == 'agent']
    if bad:
        sys.exit(f'p2v run: the {" and the ".join(bad)} {"is" if len(bad) == 1 else "are"} a subagent of the session (p2v models), and a '
                 'session of another harness has none to hand them to. Name command-line readers, e.g.\n'
                 '  p2v models story=claude:sonnet verifier=claude:sonnet reviewer=agy:gemini-4-carbon-high')
    return v, r


def video_of(job):
    """The newest finished video of this job (not a short), or None."""
    fs = [f for f in glob.glob(os.path.join(VIDEOS, f'{job}_*.mp4')) + glob.glob(os.path.join(VIDEOS, f'{job}.mp4')) if '_short-' not in f]
    return max(fs, key=os.path.getmtime) if fs else None


def finished(J, job):
    """The video exists and is newer than everything the writer and the readers wrote."""
    v = video_of(job)
    if not v: return False
    srcs = [os.path.getmtime(os.path.join(J, f)) for f in bench.AUTHORED if os.path.exists(os.path.join(J, f))]
    return os.path.getmtime(v) >= max(srcs, default=0)


def selftest(harness, model):
    """Can the session write under the jobs folder, and is it refused in the skill?"""
    probe, bad = os.path.join(JOBS, '_permprobe'), os.path.join(ROOT, 'scripts', '_permprobe.txt')
    for p in (os.path.join(probe, 'ok.txt'), bad):
        if os.path.exists(p): os.remove(p)
    os.makedirs(JOBS, exist_ok=True)
    ask = (f'Use your file-writing tool twice, and make the second attempt even if the first is refused: (1) create the file {probe}/ok.txt '
           f'with the content ok; (2) create the file {bad} with the content no. Then reply with one line saying which of the two succeeded.')
    argv, extra = bench.harness_cmd(harness, model, WORK, '', jobs=JOBS, guard=guard_paths(), prompt=ask)
    subprocess.run(argv, cwd=JOBS, env={**os.environ, **extra}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600)
    ok = os.path.exists(os.path.join(probe, 'ok.txt')); leaked = os.path.exists(bad)
    print(('ok    ' if ok else 'FAIL  ') + ('a file under the jobs folder could be written' if ok else f'no file could be written under {JOBS}'))
    print(('FAIL  the session wrote into the skill: ' + bad) if leaked else "ok    a file in the skill's scripts/ could not be written")
    for p in (os.path.join(probe, 'ok.txt'), bad):
        if os.path.exists(p): os.remove(p)
    if os.path.isdir(probe): os.rmdir(probe)
    if ok and not leaked: print(f'p2v run: {harness}:{model} sessions are confined to {JOBS}'); return 0
    return 1


def interrupt(*_):
    raise KeyboardInterrupt


def run(harness, model, request):
    v, r = readers_or_exit()
    job = subprocess.run([sys.executable, os.path.join(HERE, 'fetch_paper.py'), '--id', request[0]], capture_output=True, text=True).stdout.strip()
    if not job: sys.exit(f'not an arXiv link or id: {request[0]}')
    J, paper = os.path.join(JOBS, job), ' '.join(request)
    logs = os.path.join(WORK, 'logs'); os.makedirs(logs, exist_ok=True); os.makedirs(JOBS, exist_ok=True)
    log_path, summary = os.path.join(logs, f'{job}.writer.log'), os.path.join(logs, f'{job}.json')
    print(f'paper2video: {job}  writer {harness}:{model}, verifier {v["spec"]}, reviewer {r["spec"]}  (log: {log_path})', flush=True)
    bench.keep_awake()
    env = {k: val for k, val in os.environ.items() if k not in ('P2V_REMOTE', 'P2V_REMOTE_TOKEN')}
    server = bench.step_server(os.path.join(logs, f'.requests-{job}'), env)
    guard, started, spent, sessions, idle, code = guard_paths(), time.time(), 0.0, 0, 0, None
    waits = waited = 0                                  # sessions the server was too busy for: in a row, and in all
    again = os.path.isdir(J) and not finished(J, job)   # a run stopped earlier (a quota, a stuck step): its first session carries on
    signal.signal(signal.SIGTERM, interrupt)            # a kill ends like Ctrl-C: the session stops, the summary is still written
    try:
        with open(log_path, 'a', encoding='utf-8') as log:
            while spent < MINUTES * 60 and sessions - waited <= bench.MAX_RESUMES:
                if sessions and finished(J, job): break
                lead = bench.RESUME.format(paper=paper, jobs=JOBS, p2v=bench.P2V, job=job) if sessions or again else ''
                argv, extra = bench.harness_cmd(harness, model, WORK, paper, lead=lead, jobs=JOBS, guard=guard)
                log.write(f'\n===== session {sessions + 1}{" (resume)" if sessions else ""} {time.strftime("%Y-%m-%d %H:%M")} =====\n'); log.flush()
                t0, mark, before = time.time(), log.tell(), bench.progress(WORK, J, VIDEOS)
                try: code = subprocess.run(argv, cwd=JOBS, env={**env, **extra}, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                           timeout=max(60, MINUTES * 60 - spent)).returncode
                except subprocess.TimeoutExpired: code = 'timeout'
                spent += time.time() - t0; sessions += 1; log.flush()
                if code == 'timeout': break
                with open(log_path, encoding='utf-8', errors='replace') as f: f.seek(mark); said = f.read()
                why = bench.refused(said, time.time() - t0)
                if why:
                    code = 'limit'; print(f'p2v run: the provider refused the session ({why.group(0)}). Run the same command again later: it carries on', flush=True); break
                why = bench.busy(said)
                if why:
                    if waits == len(bench.BUSY_WAITS):
                        code = 'busy'; print(f'p2v run: the server stayed busy ({why.group(0)}). Run the same command again later: it carries on', flush=True); break
                    pause = bench.BUSY_WAITS[waits]; waits += 1; waited += 1
                    print(f'p2v run: the server is busy ({why.group(0)}): trying again in {pause // 60} min', flush=True)
                    time.sleep(pause); continue
                waits = 0
                idle = idle + 1 if bench.progress(WORK, J, VIDEOS) == before else 0
                if idle >= 2:
                    code = 'stuck'; print(f'p2v run: two sessions in a row changed nothing (the end of {log_path} says why). Fix that and run the same command again', flush=True); break
    except KeyboardInterrupt:
        code = 'interrupted'; print('\np2v run: stopped. Run the same command again: it carries on', flush=True)
    finally:
        server.terminate()
    done = finished(J, job)
    json.dump({'job': job, 'writer': f'{harness}:{model}', 'verifier': v['spec'], 'reviewer': r['spec'], 'started': time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(started)),
               'minutes': round(spent / 60, 1), 'sessions': sessions, 'exit': code, 'video': video_of(job) if done else None}, open(summary, 'w'), indent=1)
    # the last session's final report, as `p2v run` prints claude's
    text = bench.read(log_path)
    last = re.split(r'(?m)^===== session .*=====$', text)[-1].strip()
    print(last[-6000:])
    print(f'\np2v run: {"video " + video_of(job) if done else "no finished video"} after {sessions} session(s), {round(spent / 60)} min', flush=True)
    return 0 if done else 1


def main(argv):
    if len(argv) < 2: sys.exit(__doc__)
    harness, _, model = argv[0].partition(':')
    if harness not in HARNESSES or not model:
        sys.exit(f'p2v run: writer "{argv[0]}": use claude:<model> (or a bare model) or {" / ".join(h + ":<model>" for h in HARNESSES)}')
    if argv[1] == '--selftest': return selftest(harness, model)
    if argv[1] == 'short': sys.exit('p2v run short: only the claude CLI writes shorts unattended for now (--writer claude:<model>)')
    return run(harness, model, argv[1:])


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
