#!/usr/bin/env python3
"""Images embedded in a job's paper.pdf, for reusing a paper figure in a short (pypdf only; no image library).

    ./p2v figures <job>                        list every embedded image: page, PDF object number, size, filter
    ./p2v figures <job> --page N [--object K[,K..]]
                                               write the images of page N (or only objects K) to
                                               <job>/paper/figures/pNN_obj<object>.jpg|png and print the paths

An image is taken out as the paper stores it, not rasterized from the page: a JPEG stream (/DCTDecode) is written
byte for byte, and an 8-bit /FlateDecode RGB or gray image becomes a PNG of the same pixels. What a figure draws on
top of its images (marks, labels, bars) is vector art and is not part of them. A PDF may store an image upside down
and flip it when drawing: look at the file, and record "flip": "v" for it in the job's figures.json.

Only reuse figures when paper/meta.json says figure_reuse is allowed (references/licensing.md), and register every
image a short shows in <job>/figures.json (references/shorts.md). scripts/check_short.py re-extracts each registered
image with image_bytes() and compares it with the file, so a short can only show what the PDF holds.
"""
import os, struct, sys, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from p2v_paths import JOBS  # noqa: E402


def open_pdf(path):
    from pypdf import PdfReader   # imported here: check_short.py turns a missing pypdf into a WARN
    return PdfReader(path)

def page_images(reader, page):
    """[(object number, image XObject)] of a 1-based page, in resource order, including images inside Form XObjects."""
    out, seen = [], set()
    def walk(res):
        xo = res.get('/XObject') if res is not None else None
        if xo is None: return
        xo = xo.get_object()
        for name in xo:
            ref = xo.raw_get(name); num = getattr(ref, 'idnum', None)
            if num is None or num in seen: continue   # an inline (direct) object has no number to cite
            seen.add(num); o = ref.get_object(); sub = o.get('/Subtype')
            if sub == '/Image': out.append((num, o))
            elif sub == '/Form': walk(o.get('/Resources'))
    walk(reader.pages[page - 1].get('/Resources'))
    return out

def _filter(o):
    f = o.get('/Filter')
    if f is None: return ''
    f = f.get_object() if hasattr(f, 'get_object') else f
    return str(f) if not isinstance(f, list) else '+'.join(str(x) for x in f)

def _channels(o):
    cs = o.get('/ColorSpace')
    cs = cs.get_object() if hasattr(cs, 'get_object') else cs
    if cs == '/DeviceRGB': return 3
    if cs == '/DeviceGray': return 1
    if isinstance(cs, list) and cs and cs[0] == '/ICCBased': return {1: 1, 3: 3}.get(int(cs[1].get_object().get('/N', 0)), 0)
    return 0

def describe(o):
    return f'{o.get("/Width")}x{o.get("/Height")} {_filter(o).replace("/", "") or "raw"}'

def png(w, h, channels, rows):
    """A PNG file of 8-bit gray (1 channel) or RGB (3 channels) pixels given as w*h*channels bytes."""
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    stride = w * channels
    raw = b''.join(b'\x00' + rows[y * stride:(y + 1) * stride] for y in range(h))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2 if channels == 3 else 0, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')

def encode(o):
    """(file bytes, extension) of an image XObject, or (None, why it is not supported)."""
    f = _filter(o)
    if f == '/DCTDecode': return bytes(o._data), 'jpg'   # the JPEG as stored, unchanged
    if f in ('/FlateDecode', ''):
        w, h, ch = int(o.get('/Width', 0)), int(o.get('/Height', 0)), _channels(o)
        if int(o.get('/BitsPerComponent', 0)) != 8 or not ch: return None, 'not supported: only 8-bit DeviceRGB or DeviceGray'
        data = o.get_data()
        if len(data) != w * h * ch: return None, f'not supported: {len(data)} bytes for {w}x{h}x{ch}'
        return png(w, h, ch, data), 'png'
    return None, f'not supported: filter {f.replace("/", "")}'

def image_bytes(reader, page, obj):
    """(file bytes, extension) of image object `obj` on 1-based `page`, as `p2v figures` writes it; (None, reason) otherwise."""
    if not isinstance(page, int) or not 1 <= page <= len(reader.pages): return None, f'the PDF has no page {page}'
    for num, o in page_images(reader, page):
        if num == obj: return encode(o)
    return None, f'page {page} has no image object {obj}'

def _png_pixels(b):
    if not b.startswith(b'\x89PNG\r\n\x1a\n'): return None
    i, head, data = 8, None, b''
    while i + 8 <= len(b):
        n, t = struct.unpack('>I', b[i:i + 4])[0], b[i + 4:i + 8]
        if t == b'IHDR': head = b[i + 8:i + 8 + n]
        if t == b'IDAT': data += b[i + 8:i + 8 + n]
        i += 12 + n
    try: return head, zlib.decompress(data)
    except zlib.error: return None

def same_image(a, b):
    """True if two extracted files are the same image: equal bytes, or two PNGs with equal header and pixel data
    (another zlib version may compress the same pixels differently)."""
    if a == b: return True
    pa, pb = _png_pixels(a), _png_pixels(b)
    return pa is not None and pa == pb

def file_name(page, obj, ext):
    return f'p{page:02d}_obj{obj}.{ext}'


def main():
    a = sys.argv[1:]
    if not a or a[0].startswith('-'): sys.exit(__doc__)
    job, a = a[0], a[1:]
    page, only = None, None
    try:
        while a:
            if a[0] == '--page' and len(a) > 1: page = int(a[1]); a = a[2:]
            elif a[0] == '--object' and len(a) > 1: only = {int(x) for x in a[1].split(',')}; a = a[2:]
            else: raise ValueError(a[0])
    except ValueError as e:
        sys.exit(f'p2v figures: bad argument {e}\nusage: p2v figures <job> [--page N [--object K[,K..]]]')
    if '/' in job: sys.exit(f'p2v figures: {job} is not a job id (figures belong to the job, not to a short)')
    if only is not None and page is None: sys.exit('p2v figures: --object needs --page N')
    J = os.path.join(JOBS, job); pdf = os.path.join(J, 'paper', 'paper.pdf')
    if not os.path.isfile(pdf): sys.exit(f'p2v figures: no {pdf} (run: p2v fetch <arxiv link>)')
    try: reader = open_pdf(pdf)
    except ImportError: sys.exit('p2v figures needs pypdf (run: p2v setup)')
    n = len(reader.pages)
    if page is None:
        total = 0
        for p in range(1, n + 1):
            for num, o in page_images(reader, p):
                _, ext = encode(o); total += 1
                print(f'page {p:3d}  object {num:6d}  {describe(o)}' + ('' if ext in ('jpg', 'png') else f'  ({ext})'))
        print(f'{total} images on {n} pages. Extract a page with: p2v figures {job} --page N')
        return 0
    if not 1 <= page <= n: sys.exit(f'p2v figures: page {page} is outside 1-{n}')
    out = os.path.join(J, 'paper', 'figures'); wrote = 0
    found = page_images(reader, page)
    for k in sorted(only or []):
        if k not in {num for num, _ in found}: print(f'page {page} has no image object {k}')
    for num, o in found:
        if only is not None and num not in only: continue
        data, ext = encode(o)
        if data is None: print(f'page {page}  object {num}  {describe(o)}  {ext}'); continue
        os.makedirs(out, exist_ok=True)
        f = os.path.join(out, file_name(page, num, ext))
        with open(f, 'wb') as fh: fh.write(data)
        wrote += 1; print(f)
    print(f'{wrote} of {len(found)} images of page {page} -> {out}' if found else f'page {page} has no embedded images (vector figures cannot be taken out this way)')
    if wrote: print('Look at each file (a PDF may store an image upside down: "flip": "v"), then register the ones a short shows in '
                    + os.path.join(J, 'figures.json'))
    return 0

if __name__ == '__main__':
    sys.exit(main())
