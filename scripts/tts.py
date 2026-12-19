#!/usr/bin/env python3
"""Narration + timing for a job.

    ./p2v tts <job> [--engine kokoro|supertonic|silent] [--voice af_heart] [--speed 1.0]
    python scripts/tts.py --download-models     (used by ./p2v setup)

Reads <jobs>/<job>/script.json and writes
    <jobs>/<job>/build/narration.wav, build/timing.json

timing.json drives the video: one entry per scene with sentence start/dur, so scene
animations can key off sentence boundaries (S.P(k) in scenes.js).

Engines (picked from script.json "lang" unless tts.engine is set)
  kokoro      English (default for lang "en"). Local, Apache-2.0 weights. Voices: af_heart, am_michael, bf_emma, ...
              Models auto-download to <tools>/models/ (see scripts/p2v_paths.py).
  supertonic  Korean and 30 other languages (default for any lang other than "en"). Local ONNX, Supertonic 3,
              OpenRAIL-M weights. Voices: F1-F5, M1-M5. Model auto-downloads on first use (Hugging Face cache).
  silent      no audio; durations estimated from word count. For layout previews only.
"""
import argparse, hashlib, json, os, sys, wave, urllib.request
np = None  # imported in main(): `--download-models` must work before the venv is proven importable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2v_paths import JOBS, MODELS  # noqa: E402
SR = 24000  # set per engine in main()
REL = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/'
KOKORO_FILES = {  # name: (size, sha256) of the model-files-v1.0 release assets
    'kokoro-v1.0.onnx': (325532387, '7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5'),
    'voices-v1.0.bin': (28214398, 'bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d'),
}

def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()

def ensure_models(full_check=False):
    """Download the Kokoro files once and verify size + SHA-256. Every run checks the size; setup
    (full_check) also re-hashes existing files, so a corrupt or replaced file is downloaded again."""
    os.makedirs(MODELS, exist_ok=True)
    for name, (size, digest) in KOKORO_FILES.items():
        p = os.path.join(MODELS, name)
        if os.path.exists(p) and os.path.getsize(p) == size and (not full_check or sha256(p) == digest):
            continue
        print(f'downloading {name} ({size / 1e6:.0f} MB) ...', flush=True)
        urllib.request.urlretrieve(REL + name, p + '.part')
        if os.path.getsize(p + '.part') != size or sha256(p + '.part') != digest:
            os.remove(p + '.part'); sys.exit(f'{name}: download does not match the expected size/SHA-256; not installed')
        os.replace(p + '.part', p)

def load_kokoro():
    # phonemizer copies libespeak-ng into a temp dir before dlopen; on hardened/sandboxed macOS
    # the copy can fail library validation. Symlink to the original instead.
    try:
        import phonemizer.backend.espeak.api as _api
        _orig_copy = _api.shutil.copy
        def _copy(src, dst, follow_symlinks=True):
            try: os.symlink(os.path.abspath(src), dst); return dst
            except OSError: return _orig_copy(src, dst, follow_symlinks=follow_symlinks)
        _api.shutil.copy = _copy
    except (ImportError, AttributeError):
        pass  # phonemizer internals changed: keep its default behaviour
    from kokoro_onnx import Kokoro
    ensure_models()
    return Kokoro(os.path.join(MODELS, 'kokoro-v1.0.onnx'), os.path.join(MODELS, 'voices-v1.0.bin'))

def load_supertonic():
    from supertonic import TTS
    return TTS(auto_download=True)

def trim(x, thr=10 ** (-45 / 20)):
    idx = np.where(np.abs(x) > thr)[0]
    return x[idx[0]: idx[-1] + 1] if len(idx) else x

def main():
    if sys.argv[1:] == ['--download-models']:
        ensure_models(full_check=True); print('kokoro models ok (SHA-256 verified)'); return
    global np
    try:
        import numpy as np
    except Exception as e:
        sys.exit(f'numpy cannot be imported ({e.__class__.__name__}): run ./p2v setup, then ./p2v tts <job>')
    ap = argparse.ArgumentParser()
    ap.add_argument('job')
    ap.add_argument('--engine'); ap.add_argument('--voice'); ap.add_argument('--speed', type=float)
    a = ap.parse_args()
    J = os.path.join(JOBS, a.job)
    with open(os.path.join(J, 'script.json'), encoding='utf-8') as f: script = json.load(f)
    cfg = script.get('tts', {})
    global SR
    slang = (script.get('lang') or 'en').lower()
    engine = a.engine or cfg.get('engine') or ('kokoro' if slang == 'en' else 'supertonic')
    if engine == 'kokoro' and slang != 'en':
        sys.exit(f'kokoro has no "{slang}" voice; use --engine supertonic (or remove tts.engine from script.json)')
    voice = a.voice or cfg.get('voice') or ('af_heart' if engine == 'kokoro' else 'F1')
    speed = a.speed or cfg.get('speed') or (1.0 if engine == 'kokoro' else 1.05)
    lang = ('en-gb' if voice.startswith('b') else 'en-us') if engine == 'kokoro' else slang
    B = os.path.join(J, 'build'); os.makedirs(B, exist_ok=True)
    for f in ('timing.json', 'narration.wav'):
        if os.path.exists(os.path.join(B, f)): os.remove(os.path.join(B, f))
    k = load_kokoro() if engine == 'kokoro' else load_supertonic() if engine == 'supertonic' else None
    if engine == 'supertonic':
        SR = int(k.sample_rate); style = k.get_voice_style(voice_name=voice)

    def synth(text):
        if engine == 'kokoro':
            s, sr = k.create(text, voice=voice, speed=speed, lang=lang)
            assert sr == SR, sr
            return trim(np.asarray(s, dtype=np.float32))
        if engine == 'supertonic':
            w, _ = k.synthesize(text, voice_style=style, lang=lang, speed=speed)
            return trim(np.asarray(w, dtype=np.float32).reshape(-1))
        if engine == 'silent':
            return np.zeros(int(SR * max(1.2, len(text.split()) / 2.6 / speed)), dtype=np.float32)
        sys.exit(f'unknown engine {engine}')

    pcm = []; T = 0.0; timeline = []
    def add(x):
        nonlocal T; pcm.append(x); T += len(x) / SR
    def silence(sec): add(np.zeros(int(round(sec * SR)), dtype=np.float32))
    scenes = script['scenes']
    # Silences in seconds: before the first sentence of a scene (first scene, others), between sentences, and after
    # the last sentence (first scene, last scene, others). A portrait job (a short: script.json "format" with h > w)
    # speaks almost at once and keeps the gaps short; a landscape job keeps the pauses it always had.
    fmt = script.get('format') or {}
    portrait = (fmt.get('h') or 1080) > (fmt.get('w') or 1920)
    LEAD0, LEAD, GAP, TAIL0, TAIL_LAST, TAIL = (0.3, 0.3, 0.35, 0.6, 2.5, 0.6) if portrait else (1.4, 0.6, 0.45, 1.6, 3.5, 0.9)
    # A short may set how long its end card stays after the last word: "short": { "end_hold": seconds } (1.5 to 5).
    hold = (script.get('short') or {}).get('end_hold') if portrait else None
    if isinstance(hold, (int, float)) and not isinstance(hold, bool): TAIL_LAST = min(5.0, max(1.5, float(hold)))
    def pauses(x):
        """Where the voice pauses inside a sentence, as shares of its length (the middle of every silence of 80 ms or
        more that is not at an end). A short shows a long sentence as caption chunks, and the TTS gives no word
        timings: the player moves a chunk boundary that follows punctuation to the nearest pause."""
        n = int(SR * 0.01); m = len(x) // n
        if m < 30: return []
        e = np.sqrt((np.asarray(x[:m * n], dtype=np.float64).reshape(m, n) ** 2).mean(axis=1)); quiet = e < max(1e-4, float(e.max()) * 0.03)
        out, i = [], 0
        while i < m:
            if not quiet[i]: i += 1; continue
            j = i
            while j < m and quiet[j]: j += 1
            if i > 5 and j < m - 5 and j - i >= 8: out.append(round((i + j) / 2 * n / len(x), 4))
            i = j
        return out
    # Optional final silent credit slate. Match its WAV silence to its time on screen.
    credit = scenes[-1] if scenes and 'hold_seconds' in scenes[-1] else None
    if credit is not None:
        hold = credit['hold_seconds']
        if (portrait or len(scenes) < 2 or credit.get('id') != 'credits' or credit.get('s') != []
                or type(hold) not in (float, int) or not 3 <= hold <= 30):
            raise ValueError('invalid silent credit slate')
        scenes = scenes[:-1]
    for si, sc in enumerate(scenes):
        if 'hold_seconds' in sc:
            raise ValueError('only the last scene can hold')
        lead = LEAD0 if si == 0 else LEAD
        if credit is not None and si == len(scenes) - 1:
            tail = 1.0  # Also when the only narrated scene is the first scene.
        else:
            tail = TAIL0 if si == 0 else (TAIL_LAST if si == len(scenes) - 1 else TAIL)
        start = T; silence(lead); sents = []
        for kk, (sub, tts) in enumerate(sc['s']):
            x = synth(tts)
            s0 = T - start; add(x)
            sents.append({'start': round(s0, 3), 'dur': round(T - start - s0, 3), 'sub': sub})
            ps = pauses(x) if portrait else []   # landscape timing.json keeps exactly the keys it always had
            if ps: sents[-1]['pauses'] = ps
            if kk < len(sc['s']) - 1: silence(GAP)
            print(f'  {sc["id"]}.{kk}  {len(x) / SR:5.2f}s', flush=True)
        silence(tail)
        timeline.append({'id': sc['id'], 'start': round(start, 3), 'dur': round(T - start, 3), 'sents': sents})
    if credit is not None:
        start = T
        silence(hold)
        # Round the requested hold once, without accumulating sample or clock rounding.
        timeline.append({'id': 'credits', 'start': round(start, 3), 'dur': round(hold, 3), 'sents': []})
    audio = np.clip(np.concatenate(pcm), -1, 1)
    with wave.open(os.path.join(B, 'narration.wav'), 'wb') as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((audio * 32767).astype('<i2').tobytes())
    with open(os.path.join(B, 'timing.json'), 'w', encoding='utf-8') as f: json.dump(timeline, f, ensure_ascii=False, indent=1)
    print(f'total {T:.1f}s  engine={engine}' + (f' voice={voice}' if engine != 'silent' else '') + f' lang={slang}  -> {B}/timing.json')

if __name__ == '__main__':
    main()
