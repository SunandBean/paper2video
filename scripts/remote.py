#!/usr/bin/env python3
"""Run the steps a sandboxed agent cannot run itself, outside its sandbox.

An agent harness that confines its shell (Codex's workspace sandbox, for one) cannot start headless Chromium, and the
command-line tools that verify and review cannot start inside it either. So those steps are handed to a small server
that runs outside the sandbox and accepts nothing but them:

    python3 scripts/remote.py serve [--port N]     prints `export P2V_REMOTE=127.0.0.1:<port>` and `export P2V_REMOTE_TOKEN=...`
    P2V_REMOTE=... P2V_REMOTE_TOKEN=... p2v preview <job>      (p2v sends fetch, check, status, tts, preview, render, verify, review there)

The server runs `<skill>/p2v <step> <job> [flags]` with its own environment (its P2V_HOME decides the folders) and
returns the output and the exit code. A request is refused unless the step is one of STEPS, the job is a job id and
every other argument is one of FLAGS. It listens on loopback only and wants the token.
"""
import json, os, re, secrets, subprocess, sys, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = ('fetch', 'check', 'status', 'tts', 'preview', 'render', 'verify', 'review')
FLAGS = {'--again', '--keep-frames', '--allow-stale', '--strict', '--gpu', '--workers', '--gpu-device', '--engine', '--voice', '--speed'}
# what `p2v fetch` takes: an arXiv id or link (new style, or old style such as hep-th/9901001)
PAPER = re.compile(r'(https?://(www\.)?arxiv\.org/(abs|pdf)/)?([0-9]{4}\.[0-9]{4,5}|[a-z-]+(\.[A-Z]{2})?/[0-9]{7})(v[0-9]+)?(\.pdf)?')
VALUE = re.compile(r'[A-Za-z0-9_.:-]{1,40}')
JOB = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*(/shorts/[a-z0-9][a-z0-9-]{0,39})?')


def allowed(args):
    """None when `args` is a step this server runs, else why not."""
    if not args or args[0] not in STEPS: return f'only these steps are run here: {", ".join(STEPS)}'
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
        why = allowed(args)
        if why: return self.reply(400, {'code': 2, 'out': f'p2v remote: {why}\n'})
        env = {k: v for k, v in os.environ.items() if k not in ('P2V_REMOTE', 'P2V_REMOTE_TOKEN')}   # the steps run here, not sent on again
        r = subprocess.run([os.path.join(ROOT, 'p2v'), *args], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.reply(200, {'code': r.returncode, 'out': r.stdout})
    def reply(self, status, doc):
        data = json.dumps(doc).encode()
        self.send_response(status); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)


def serve(port=0, token=None):
    Handler.token = token or secrets.token_hex(16)
    srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'export P2V_REMOTE=127.0.0.1:{srv.server_address[1]}\nexport P2V_REMOTE_TOKEN={Handler.token}', flush=True)
    srv.serve_forever()


def call(args):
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
    if sys.argv[1:2] == ['serve']:
        port = int(sys.argv[sys.argv.index('--port') + 1]) if '--port' in sys.argv else 0
        serve(port, os.environ.get('P2V_REMOTE_TOKEN'))
    elif sys.argv[1:2] == ['call']: sys.exit(call(sys.argv[2:]))
    else: sys.exit(__doc__)
