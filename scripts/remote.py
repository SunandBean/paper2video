#!/usr/bin/env python3
"""Run the steps a sandboxed agent cannot run itself, outside its sandbox.

An agent harness that confines its shell (Codex's workspace sandbox, for one) cannot start headless Chromium, and the
command-line tools that verify and review cannot start inside it either. So those steps are handed to a small server
that runs outside the sandbox and accepts nothing but them:

    python3 scripts/remote.py serve [--port N]     prints `export P2V_REMOTE=127.0.0.1:<port>` and `export P2V_REMOTE_TOKEN=...`
    python3 scripts/remote.py serve --dir DIR      for a sandbox that blocks even loopback: requests are files in DIR
                                                   (a folder the sandboxed shell can write); prints `export P2V_REMOTE=file:DIR`
    P2V_REMOTE=... P2V_REMOTE_TOKEN=... p2v preview <job>      (p2v sends fetch, check, status, tts, preview, render, verify, review there)

The server runs `<skill>/p2v <step> <job> [flags]` with its own environment (its P2V_HOME decides the folders) and
returns the output and the exit code. A request is refused unless the step is one of STEPS, the job is a job id and
every other argument is one of FLAGS. It listens on loopback only and wants the token.
"""
import json, os, re, secrets, subprocess, sys, threading, time, urllib.request, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = ('doctor', 'fetch', 'check', 'status', 'tts', 'preview', 'render', 'verify', 'review')
FLAGS = {'--again', '--keep-frames', '--allow-stale', '--strict', '--gpu', '--workers', '--gpu-device', '--engine', '--voice', '--speed'}
# what `p2v fetch` takes: an arXiv id or link (new style, or old style such as hep-th/9901001)
PAPER = re.compile(r'(https?://(www\.)?arxiv\.org/(abs|pdf)/)?([0-9]{4}\.[0-9]{4,5}|[a-z-]+(\.[A-Z]{2})?/[0-9]{7})(v[0-9]+)?(\.pdf)?')
VALUE = re.compile(r'[A-Za-z0-9_.:-]{1,40}')
JOB = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*(/shorts/[a-z0-9][a-z0-9-]{0,39})?')


def allowed(args):
    """None when `args` is a step this server runs, else why not."""
    if not args or args[0] not in STEPS: return f'only these steps are run here: {", ".join(STEPS)}'
    if args[0] == 'doctor': return None if len(args) == 1 else 'doctor takes no arguments'
    if args[0] == 'fetch': return None if len(args) == 2 and PAPER.fullmatch(args[1]) else 'fetch takes one arXiv id or link'
    if len(args) < 2 or not JOB.fullmatch(args[1]): return 'the second argument is a job id'
    i = 2
    while i < len(args):
        a = args[i]
        if a not in FLAGS: return f'not accepted here: {a}'
        if a in ('--gpu', '--workers', '--gpu-device', '--engine', '--voice', '--speed'):
            if i + 1 >= len(args) or not VALUE.fullmatch(args[i + 1]): return f'{a} needs a plain value'
            i += 1
        i += 1
    return None


class Handler(BaseHTTPRequestHandler):
    token = ''
    def log_message(self, *a): pass
    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        except ValueError: body = {}
        args = [str(a) for a in body.get('args') or []]
        if not secrets.compare_digest(str(body.get('token', '')), self.token): return self.reply(403, {'code': 2, 'out': 'p2v remote: wrong token\n'})
        if allowed(args): return self.reply(400, {'code': 2, 'out': f'p2v remote: {allowed(args)}\n'})
        code, out = run_step(args)
        self.reply(200, {'code': code, 'out': out})
    def reply(self, status, doc):
        data = json.dumps(doc).encode()
        self.send_response(status); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)


def serve(port=0, token=None):
    Handler.token = token or secrets.token_hex(16)
    srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'export P2V_REMOTE=127.0.0.1:{srv.server_address[1]}\nexport P2V_REMOTE_TOKEN={Handler.token}', flush=True)
    srv.serve_forever()


def run_step(args):
    """(exit code, output) of one allowed step, run here with this server's environment."""
    why = allowed(args)
    if why: return 2, f'p2v remote: {why}\n'
    env = {k: v for k, v in os.environ.items() if k not in ('P2V_REMOTE', 'P2V_REMOTE_TOKEN')}   # the steps run here, not sent on again
    r = subprocess.run([os.path.join(ROOT, 'p2v'), *args], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return r.returncode, r.stdout


# ---------- requests as files, for a sandbox that blocks every socket ----------
def serve_dir(d, stop=None):
    """Answer <id>.req.json with <id>.res.json. Setting the stop event drains active answers before return."""
    if stop is None: stop = threading.Event()
    os.makedirs(d, exist_ok=True)
    print(f'export P2V_REMOTE=file:{os.path.abspath(d)}', flush=True)
    busy = {}  # only the poller updates this mapping; workers just write their answers
    def answer(f):
        try: args = [str(a) for a in json.load(open(f)).get('args') or []]
        except (OSError, ValueError): args = []
        code, out = run_step(args)
        rid = os.path.basename(f)[:-len('.req.json')]; tmp = os.path.join(d, f'.{rid}.tmp')
        json.dump({'code': code, 'out': out}, open(tmp, 'w')); os.replace(tmp, os.path.join(d, f'{rid}.res.json'))
        os.remove(f)
    while not stop.is_set():
        busy = {f: worker for f, worker in busy.items() if worker.is_alive()}
        for n in sorted(os.listdir(d)):
            f = os.path.join(d, n)
            if n.endswith('.req.json') and f not in busy:
                busy[f] = threading.Thread(target=answer, args=(f,), daemon=True)
                busy[f].start()
        open(os.path.join(d, '.alive'), 'w').write(str(time.time()))
        stop.wait(.3)
    for worker in busy.values(): worker.join()

def call_dir(d, args):
    rid = uuid.uuid4().hex; tmp = os.path.join(d, f'.{rid}.req.tmp'); res = os.path.join(d, f'{rid}.res.json')
    try: json.dump({'args': args}, open(tmp, 'w')); os.replace(tmp, os.path.join(d, f'{rid}.req.json'))
    except OSError as e: print(f'p2v: cannot write a request into {d} ({e})'); return 3
    t0 = time.time()
    while not os.path.exists(res):
        if time.time() - t0 > 3600: print(f'p2v: no answer from the step server watching {d} in an hour (is `remote.py serve --dir` running?)'); return 3
        if time.time() - t0 > 15 and os.path.exists(os.path.join(d, f'{rid}.req.json')) and not os.path.exists(os.path.join(d, '.alive')):
            print(f'p2v: nothing is answering requests in {d}: start `python3 scripts/remote.py serve --dir {d}` outside the sandbox'); os.remove(os.path.join(d, f'{rid}.req.json')); return 3
        time.sleep(.5)
    doc = json.load(open(res)); os.remove(res)
    sys.stdout.write(doc.get('out', '')); return int(doc.get('code', 1))


def call(args):
    if os.environ['P2V_REMOTE'].startswith('file:'): return call_dir(os.environ['P2V_REMOTE'][5:], args)
    req = urllib.request.Request(f'http://{os.environ["P2V_REMOTE"]}/', method='POST', headers={'Content-Type': 'application/json'},
                                 data=json.dumps({'args': args, 'token': os.environ.get('P2V_REMOTE_TOKEN', '')}).encode())
    try:
        # straight to loopback: a sandbox may set HTTP(S)_PROXY, and a proxy answers for 127.0.0.1 itself
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=3600) as r: doc = json.load(r)
    except urllib.error.HTTPError as e:
        try: doc = json.load(e)
        except ValueError: print(f'p2v: the step server at {os.environ["P2V_REMOTE"]} answered HTTP {e.code} (is this shell allowed to reach loopback?)'); return 3
    except (OSError, ValueError) as e: print(f'p2v: the step server at {os.environ["P2V_REMOTE"]} did not answer ({e}). A sandbox that blocks loopback cannot use it'); return 3
    sys.stdout.write(doc.get('out', '')); return int(doc.get('code', 1))


if __name__ == '__main__':
    if sys.argv[1:2] == ['serve'] and '--dir' in sys.argv: serve_dir(sys.argv[sys.argv.index('--dir') + 1])
    elif sys.argv[1:2] == ['serve']:
        port = int(sys.argv[sys.argv.index('--port') + 1]) if '--port' in sys.argv else 0
        serve(port, os.environ.get('P2V_REMOTE_TOKEN'))
    elif sys.argv[1:2] == ['call']: sys.exit(call(sys.argv[2:]))
    else: sys.exit(__doc__)
