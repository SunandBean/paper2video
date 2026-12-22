#!/usr/bin/env python3
"""Regression tests for the Python side (standard library only; no tools needed).

    python3 tests/test_python.py        (or: ./p2v test)
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from check_claims import nums, spoken_numbers  # noqa: E402
from fetch_paper import clean_text, parse_id  # noqa: E402

P2V = os.path.join(ROOT, 'p2v')


def make_job(base, name, paper, scenes, claims, allow=None, js=None, onscreen=None):
    J = os.path.join(base, name)
    os.makedirs(os.path.join(J, 'paper'))
    with open(os.path.join(J, 'paper', 'paper.txt'), 'w', encoding='utf-8') as f: f.write('=== page 1 ===\n' + paper)
    with open(os.path.join(J, 'script.json'), 'w', encoding='utf-8') as f: json.dump({'scenes': scenes}, f)
    with open(os.path.join(J, 'claims.json'), 'w', encoding='utf-8') as f: json.dump({'claims': claims, 'allow_numbers': allow or {}}, f)
    if js is not None:
        with open(os.path.join(J, 'scenes.js'), 'w', encoding='utf-8') as f: f.write(js)
    if onscreen is not None:
        os.makedirs(os.path.join(J, 'build'), exist_ok=True)
        with open(os.path.join(J, 'build', 'onscreen.json'), 'w', encoding='utf-8') as f: json.dump({'items': onscreen}, f)
    return J


def check(base, name):
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_claims.py'), name],
                       env={**{k: v for k, v in os.environ.items() if not k.startswith('P2V_')}, 'P2V_JOBS': base},
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


QUOTE = {'id': 'c1', 'kind': 'quote', 'text': 'accuracy 60.9', 'quote': 'Our method reaches 60.9 accuracy', 'used_in': ['a.0']}
PAPER = ('Our method reaches 60.9 accuracy. The dataset has 42 scenes.\nTable 2: Main results.\nOurs     60.9    41.2\n'
         'Table 5: Other results.\nBaseline   77.7\n')


class Numbers(unittest.TestCase):
    def test_tokens(self):
        cases = {
            '-3 and 3': ['-3', '3'], '1e-3': ['1e-3'], '10^3': ['10^3'], '10^{-4}': ['10^-4'],
            '2-3 range': ['2', '3'], '(\u22128.5%)': ['-8.5'], '+10.07 points': ['10.07'],
            '142센티미터': ['142'], '1,000 and 1,2': ['1000', '1,2'], 'v2 3D 60.9.': ['60.9'], '67.0%': ['67'], '1-D slice': [], '0.50': ['0.5'], '1.000': ['1.000'], '10.0x': ['10'],
            '\u2460 Intro \u246a Limits': [],
        }
        for s, want in cases.items():
            self.assertEqual(nums(s), want, s)


    def test_spoken(self):
        cases = {'sixty point nine': ['60.9'], 'forty-seven percent': ['47'], 'two hundred and twelve': ['212'],
                 'one model': [], 'measure-zero set': [], 'three, one-hundred-eighty degree': ['3', '180'],
                 'twenty twenty six': ['2026'], 'nineteen ninety': ['1990'], 'zero point four two': ['0.42'],
                 'point five': ['0.5'], 'one hundred and one': ['101'], 'a thousand': ['1000'],
                 'three hundred thousand': ['300000'], 'two point zero five': ['2.05'], 'one of the two': ['2'],
                 'twelve three': ['12', '3'], 'forty five': ['45']}
        for s, want in cases.items():
            self.assertEqual(spoken_numbers(s), want, s)


class ArxivIds(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_id('https://arxiv.org/abs/2610.35607v2?context=cs'), ('2610.35607', 'v2', '2610.35607'))
        self.assertEqual(parse_id('arXiv:2609.30404'), ('2609.30404', '', '2609.30404'))
        self.assertEqual(parse_id('hep-th/9901001')[2], 'hep-th_9901001')
        self.assertEqual(parse_id('https://arxiv.org/pdf/math.GT/0309136v1')[2], 'math.GT_0309136')
        self.assertIsNone(parse_id('12610.303401'))
        self.assertIsNone(parse_id('hello'))

    def test_paper_text_has_no_control_characters(self):
        # pdftotext wrote a figure's embedded-font labels as NUL + glyph code (2602.02905, page 8): the file read as binary
        raw = 'ons are   \x00$\x00J\x00H\x00Q\x00W\x00\x03\x00\x0b\x00R\x00\x17\x7f\n\tTable 2: F1 46.7 \u00b1 23.4\r\n'
        out = clean_text(raw)
        self.assertEqual(out, 'ons are   $JHQWR\n\tTable 2: F1 46.7 \u00b1 23.4\r\n')
        self.assertEqual(clean_text('plain text, caf\u00e9, 1,024\n'), 'plain text, caf\u00e9, 1,024\n')


class Checker(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='p2vtest-')

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def run_job(self, **kw):
        make_job(self.base, 'j', kw.pop('paper', PAPER), kw.pop('scenes'), kw.pop('claims', [QUOTE]), **kw)
        return check(self.base, 'j')

    def test_clean_job_passes(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['It reaches 60.9.', 'It reaches 60.9.']]}])
        self.assertEqual(code, 0, out); self.assertIn('FAIL 0  WARN 0', out)

    def test_unsourced_subtitle_number(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['It reaches 70.1.', 'It reaches 70.1.']]}])
        self.assertIn('num 70.1', out)

    def test_narration_number(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['It reaches 60.9.', 'It reaches 61.9.']]}])
        self.assertIn('num 61.9', out)

    def test_sign_matters(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['It drops -60.9.', 'x']]}])
        self.assertIn('num -60.9', out)

    def test_onscreen_number(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['ok', 'ok']]}], js='export default {};',
                                 onscreen=[{'text': 'Ours 99.5', 'scene': 'a'}])
        self.assertIn('num 99.5', out)

    def test_empty_quote_fails(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['ok', 'ok']]}],
                                 claims=[{'id': 'c1', 'kind': 'quote', 'text': 'x', 'quote': ''}])
        self.assertEqual(code, 1); self.assertIn('has no "quote"', out)

    def test_short_quote_says_how_long(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['ok', 'ok']]}],
                                 claims=[{'id': 'c1', 'kind': 'quote', 'text': 'x', 'quote': 'short'}])
        self.assertEqual(code, 1); self.assertIn('too short', out); self.assertIn('at least 8', out)

    def test_quote_messages_name_the_fix(self):
        # the paper's words in "text" and no "quote" (what a weaker model wrote 43 times): say to move them
        import check_claims as cc
        raw = 'Intro\nDreamer is the first algorithm to collect diamonds in Minecraft from scratch without human data.\nIt uses experi-\nmentation a lot.\n'
        P, paper = cc.Passages(raw), cc.norm(raw)
        st, d = cc.quote_row({'text': 'the first algorithm to collect diamonds in Minecraft'}, paper, P)
        self.assertEqual(st, 'FAIL'); self.assertIn('word for word', d)
        st, d = cc.quote_row({'quote': 'Dreamer is the first method to collect diamonds in Minecraft'}, paper, P)
        self.assertIn('line 2', d); self.assertIn('"method" where the paper has "algorithm"', d)
        st, d = cc.quote_row({'quote': 'It uses experimentation a lots'}, paper, P)
        self.assertIn('line 3', d); self.assertIn('experimentation', d)   # a word broken at a line end is one word
        st, d = cc.quote_row({'quote': 'completely unrelated words about cooking pasta'}, paper, P)
        self.assertIn('not a paraphrase', d)

    def test_table_values_require_real_cells(self):
        bad = [[''], ['\u00ad'], ['60.9', ' '], None, True, '60.9', [], [None], [False], [{}], [float('inf')]]
        for i, values in enumerate(bad + [[0], [60.9]]):
            name = 'table' + str(i)
            c = dict(id='c1', kind='table', table='Table 2', row='Ours', values=values, used_in=['a.0'])
            paper = 'Table 2: Main results.\nOurs    0    60.9\n'
            J = make_job(self.base, name, paper, [{'id': 'a', 's': [['The best.', 'The best.']]}], [c])
            with open(os.path.join(J, 'claims.json'), 'w') as f:
                json.dump({'schema': 2, 'claims': [c]}, f)
            code, out = check(self.base, name)
            with self.subTest(values=values):
                self.assertNotIn('Traceback', out)
                if i >= len(bad):
                    self.assertIn('PASS 1', out)
                else:
                    self.assertEqual(code, 1, out)
                    self.assertIn('FAIL   c1', out)

    def test_table_value_must_stand_alone(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['ok', 'ok']]}],
                                 claims=[{'id': 'c1', 'kind': 'table', 'text': 'x', 'table': 'Table 2', 'row': 'Ours', 'values': ['60']}])
        self.assertEqual(code, 1)

    def test_failed_claim_does_not_cover(self):
        bad = {'id': 'c2', 'kind': 'quote', 'text': 'speed 70', 'quote': 'this sentence is not in the paper'}
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['70 times faster', 'x']]}], claims=[QUOTE, bad])
        self.assertIn('num 70', out)

    def test_spoken_number_checked(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['It reaches 60.9.', 'It reaches sixty one point nine.']]}])
        self.assertIn('num 61.9', out)

    def test_spoken_number_matches_digits(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['It reaches 60.9.', 'It reaches sixty point nine.']]}])
        self.assertIn('FAIL 0  WARN 0', out)

    def test_number_must_belong_to_sentence_claim(self):
        other = {'id': 'c2', 'kind': 'quote', 'text': '42 scenes', 'quote': 'The dataset has 42 scenes', 'used_in': ['a.0']}
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['It reaches 60.9.', 'x'], ['Accuracy is 42% higher.', 'x']]}],
                                 claims=[QUOTE, other])
        self.assertIn('not by one whose used_in lists a.1', out)

    def test_table_value_from_other_table_fails(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['ok', 'ok']]}],
                                 claims=[{'id': 'c1', 'kind': 'table', 'text': 'x', 'table': 'Table 2', 'row': 'Baseline', 'values': ['77.7']}])
        self.assertEqual(code, 1, out)

    def test_roman_caption_scope(self):
        paper = 'TABLE I: First.\nOurs 11.1\nTABLE II: Second.\nBaseline 22.2\n'
        code, out = self.run_job(paper=paper, scenes=[{'id': 'a', 's': [['ok', 'ok']]}],
                                 claims=[{'id': 'c1', 'kind': 'table', 'text': 'x', 'table': 'TABLE I', 'row': 'Baseline', 'values': ['22.2']}])
        self.assertEqual(code, 1, out)

    def test_duplicate_ids_fail(self):
        code, out = self.run_job(scenes=[{'id': 'a', 's': [['ok', 'ok']]}], claims=[QUOTE, dict(QUOTE)])
        self.assertIn('duplicate claim id', out)


SHORT_PAPER = ('Our method reaches 60.9 accuracy on the test split. The baseline reaches 59.2 accuracy. '
               'It runs in 15.4 seconds per image. All experiments use one seed. The dataset has 42 scenes.\n')
SHORT_CLAIMS = [
    {'id': 'c1', 'kind': 'quote', 'text': '60.9 accuracy, test split', 'quote': 'Our method reaches 60.9 accuracy on the test split', 'used_in': ['a.0']},
    {'id': 'c2', 'kind': 'quote', 'text': 'baseline 59.2', 'quote': 'The baseline reaches 59.2 accuracy', 'used_in': ['a.1']},
    {'id': 'c3', 'kind': 'quote', 'text': '15.4 s per image', 'quote': 'It runs in 15.4 seconds per image', 'used_in': ['a.2']},
    {'id': 'c4', 'kind': 'quote', 'text': 'one seed', 'quote': 'All experiments use one seed', 'used_in': ['a.3']},
    {'id': 'c5', 'kind': 'quote', 'text': '42 scenes', 'quote': 'The dataset has 42 scenes', 'used_in': ['a.4']},
]
PARENT_SCENES = [{'id': 'a', 'label': '', 's': [[c['quote'] + '.', c['quote'] + '.'] for c in SHORT_CLAIMS]}]
SHORT_SENTS = [('hook', 'How accurate is it on the test split?', ['c1']), ('body', 'Our method reaches 60.9 accuracy on the test split.', ['c1']),
               ('body', 'The baseline reaches 59.2.', ['c2']), ('body', 'It runs in 15.4 seconds per image.', ['c3']),
               ('body', 'All experiments use one seed.', ['c4']), ('end', 'The full video explains the rest.', [])]


ACCENT = '#3fd0ff'
def make_short(base, job, slug, sents=SHORT_SENTS, payoff='body.0', payoff_claims=('c1',), fmt=None, js="export const end = 'shortEndCard';\n",
               onscreen=None, figures=None, rev=None):
    """A short of `job` (made with make_job): scenes grouped from (scene id, sentence, claim ids); figures = {sentence key: [figure ids]}."""
    S = os.path.join(base, job, 'shorts', slug); os.makedirs(S, exist_ok=True)
    scenes, cmap = [], {}
    for sid, text, ids in sents:
        if not scenes or scenes[-1]['id'] != sid: scenes.append({'id': sid, 'label': '', 's': []})
        if ids: cmap[f'{sid}.{len(scenes[-1]["s"])}'] = ids
        scenes[-1]['s'].append([text, text])
    short = {'accent': ACCENT, 'payoff': payoff, 'payoff_claims': list(payoff_claims), 'claims': cmap}
    if figures is not None: short['figures'] = figures
    if rev is not None: short['rev'] = rev
    script = {'lang': 'en', 'format': fmt or {'w': 1080, 'h': 1920, 'fps': 30}, 'short': short, 'scenes': scenes}
    with open(os.path.join(S, 'script.json'), 'w', encoding='utf-8') as f: json.dump(script, f)
    with open(os.path.join(S, 'scenes.js'), 'w', encoding='utf-8') as f: f.write(js)
    if onscreen is not None:
        os.makedirs(os.path.join(S, 'build'), exist_ok=True)
        with open(os.path.join(S, 'build', 'onscreen.json'), 'w', encoding='utf-8') as f: json.dump(onscreen, f)
    return S


def write_plan(base, job, angles, accent=None, why='the blue of the method in the paper\'s plots'):
    os.makedirs(os.path.join(base, job, 'shorts'), exist_ok=True)
    with open(os.path.join(base, job, 'shorts', 'plan.json'), 'w', encoding='utf-8') as f: json.dump({'job': job, 'accent': ACCENT if accent is None else accent, 'accent_why': why, 'angles': angles}, f)


ANGLES = [{'slug': 'accuracy', 'hook': 'How accurate is it on the test split?', 'visual': 'the paper figure of the test split', 'payoff': 'Our method reaches 60.9 accuracy on the test split.',
           'payoff_claims': ['c1'], 'claims': ['c1', 'c2'], 'est_seconds': 50},
          {'slug': 'speed', 'hook': 'How long does one image take?', 'visual': 'an original animation of the sampler', 'payoff': 'It runs in 15.4 seconds per image.',
           'payoff_claims': ['c3'], 'claims': ['c3', 'c4'], 'est_seconds': 50}]
SPEED_SENTS = [('hook', 'How long does one image take?', ['c3']), ('body', 'It runs in 15.4 seconds per image.', ['c3']), ('body', 'All experiments use one seed.', ['c4']),
               ('body', 'Our method reaches 60.9 accuracy on the test split.', ['c1']), ('body', 'The baseline reaches 59.2.', ['c2']), SHORT_SENTS[-1]]

JPEG = b'\xff\xd8\xff\xe0 not a real picture, only bytes \xff\xd9'
def tiny_pdf():
    """A one-page PDF by hand: a JPEG image (object 5) inside a Form XObject, drawn 20x10 pt at (30, 40), and a 2x2 gray
    Flate image (object 7) drawn 5x5 pt above it, at (1, 90). The page is 100x100 pt."""
    import zlib
    gray = zlib.compress(bytes([0, 64, 128, 255]))
    stream = lambda d, body: b'<< ' + d + b' /Length ' + str(len(body)).encode() + b' >>\nstream\n' + body + b'\nendstream'
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Resources << /XObject << /Fm1 4 0 R /Im2 7 0 R >> >> /Contents 6 0 R >>',
            stream(b'/Type /XObject /Subtype /Form /BBox [0 0 100 100] /Resources << /XObject << /Im1 5 0 R >> >>', b'q /Im1 Do Q'),
            stream(b'/Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode', JPEG),
            stream(b'', b'q 20 0 0 10 30 40 cm /Fm1 Do Q q 5 0 0 5 1 90 cm /Im2 Do Q'),
            stream(b'/Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode', gray)]
    out, offs = b'%PDF-1.4\n', []
    for i, o in enumerate(objs): offs.append(len(out)); out += f'{i + 1} 0 obj\n'.encode() + o + b'\nendobj\n'
    xref = len(out)
    out += f'xref\n0 {len(objs) + 1}\n'.encode() + b'0000000000 65535 f \n' + b''.join(f'{o:010d} 00000 n \n'.encode() for o in offs)
    return out + f'trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()

try:
    import pypdf  # noqa: F401
    HAVE_PYPDF = True
except ImportError:
    HAVE_PYPDF = False
FIG = {'id': 'f1', 'figure': 'Fig. 11', 'page': 1, 'object': 5, 'file': 'paper/figures/p01_obj5.jpg', 'panel': 'left panel',
       'caption': 'The dataset has 42 scenes', 'shows': 'two pixels', 'third_party': {'status': 'none', 'what': 'a plot drawn by the authors'}}
FIG_JS = "export const end = 'shortEndCard';\nconst img = '/jobs/p1/paper/figures/p01_obj5.jpg';\n"
FIG_TEXT = ['selected example (paper Fig. 11)', 'Figure: A. Author, CC BY 4.0, cropped']

def add_figures(base, job, figs=(FIG,), data=JPEG, reuse='allowed with attribution (note changes)'):
    """paper.pdf, meta.json, figures.json and the extracted file of FIG for a job made with make_job."""
    P = os.path.join(base, job)
    with open(os.path.join(P, 'paper', 'paper.pdf'), 'wb') as f: f.write(tiny_pdf())
    with open(os.path.join(P, 'paper', 'meta.json'), 'w') as f: json.dump({'license': 'CC BY 4.0', 'figure_reuse': reuse}, f)
    with open(os.path.join(P, 'figures.json'), 'w') as f: json.dump({'paper': job, 'credit': 'A. Author', 'figures': list(figs)}, f)
    os.makedirs(os.path.join(P, 'paper', 'figures'), exist_ok=True)
    with open(os.path.join(P, 'paper', 'figures', 'p01_obj5.jpg'), 'wb') as f: f.write(data)


class Shorts(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix='p2vshort-')
        J = make_job(self.base, 'p1', SHORT_PAPER, PARENT_SCENES, SHORT_CLAIMS, allow={'100': 'GPU name H100'})
        with open(os.path.join(J, 'VERIFY.md'), 'w') as f: f.write('# Verification\noverall: FIX-AND-RERUN\n\n## Round 2\noverall: PASS\n')
        write_plan(self.base, 'p1', ANGLES)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def run_py(self, *args):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', *args[:1]), *args[1:]],
                           env={**{k: v for k, v in os.environ.items() if not k.startswith('P2V_')}, 'P2V_JOBS': self.base}, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def short(self, slug='accuracy', strict=True):
        return self.run_py('check_claims.py', f'p1/shorts/{slug}', *(['--strict'] if strict else []))

    def test_good_short_passes(self):
        make_short(self.base, 'p1', 'accuracy')
        code, out = self.short()
        self.assertEqual(code, 0, out)
        self.assertIn('FAIL 0  WARN 0', out)
        self.assertTrue(os.path.exists(os.path.join(self.base, 'p1', 'shorts', 'accuracy', 'build', 'VERIFY_auto.md')))
        self.assertFalse(os.path.exists(os.path.join(self.base, 'p1', 'build', 'VERIFY_auto.md')), 'the job itself is not written to')

    def test_parent_must_have_passed(self):
        make_short(self.base, 'p1', 'accuracy')
        with open(os.path.join(self.base, 'p1', 'VERIFY.md'), 'w') as f: f.write('overall: PASS\n\n## Round 2\noverall: FIX-AND-RERUN\n')
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('does not end in "overall: PASS"', out)

    def test_only_claims_of_the_job(self):
        sents = [list(s) for s in SHORT_SENTS]; sents[2][2] = ['c99']
        make_short(self.base, 'p1', 'accuracy', sents)
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('claim c99 is not in p1/claims.json', out)

    def test_new_number_fails_in_strict_mode(self):
        sents = [list(s) for s in SHORT_SENTS]; sents[2][1] = 'The baseline reaches 59.2, which is 77.7 times better.'
        make_short(self.base, 'p1', 'accuracy', sents)
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('num 77.7', out)
        self.assertEqual(self.short(strict=False)[0], 0, 'a WARN only fails with --strict')

    def test_end_hold_and_a_wordy_first_frame(self):
        import check_short
        make_short(self.base, 'p1', 'accuracy')
        P = os.path.join(self.base, 'p1', 'shorts', 'accuracy', 'script.json')
        with open(P) as f: script = json.load(f)
        base = check_short.estimate_seconds(script)
        for hold, bad in ((4, False), (1.5, False), (9, True), ('long', True), (True, True)):
            script['short']['end_hold'] = hold
            with open(P, 'w') as f: json.dump(script, f)
            self.assertEqual('short.end_hold is' in self.short()[1], bad, hold)
        script['short']['end_hold'] = 4
        self.assertAlmostEqual(check_short.estimate_seconds(script), base + 1.5)   # 4 s instead of the default 2.5
        for cover, bad in ((0, False), (12.5, False), (-1, True), (75, True), ('first', True)):
            script['short']['cover'] = cover
            with open(P, 'w') as f: json.dump(script, f)
            self.assertEqual('short.cover is' in self.short()[1], bad, cover)
        make_short(self.base, 'p1', 'accuracy', onscreen={'items': [], 'first_frame': ['word ' * 31]})
        code, out = self.short()
        self.assertEqual(code, 0, out); self.assertIn('REVIEW hook       frame 0 draws 31 words (more than 30)', out)
        make_short(self.base, 'p1', 'accuracy', onscreen={'items': [], 'first_frame': ['word ' * 30]})
        self.assertNotIn('frame 0 draws', self.short()[1])
        fill = {'samples': 9, 'top': {'min': 1, 'at': 0}, 'bottom': {'min': 1, 'at': 0}}
        make_short(self.base, 'p1', 'accuracy', onscreen={'items': [], 'fill': {**fill, 'detail0': 0.11}})
        code, out = self.short()
        self.assertEqual(code, 0, out); self.assertIn('REVIEW hook       frame 0 has little to look at: 11% of it shows any detail', out)
        make_short(self.base, 'p1', 'accuracy', onscreen={'items': [], 'fill': {**fill, 'detail0': 0.31}})
        self.assertNotIn('little to look at', self.short()[1])

    def test_every_paper_gets_its_own_accent_colour(self):
        make_short(self.base, 'p1', 'accuracy')
        P = os.path.join(self.base, 'p1', 'shorts', 'accuracy', 'script.json')
        with open(P) as f: script = json.load(f)
        def short_with(accent):
            if accent is None: script['short'].pop('accent', None)
            else: script['short']['accent'] = accent
            with open(P, 'w') as f: json.dump(script, f)
            return self.short()[1]
        self.assertIn('choose one colour for this paper as "#rrggbb"', short_with(None))
        self.assertIn('choose one colour for this paper as "#rrggbb"', short_with('blue'))
        self.assertIn("is the engine's default green, a company's brand colour", short_with('#76b900'))
        self.assertIn('is too dark', short_with('#102a66'))
        self.assertIn('is nearly gray', short_with('#c8ccd0'))
        self.assertIn("differs from the plan's #3fd0ff: the shorts of one paper share its colour", short_with('#ff9f43'))
        self.assertNotIn('accent', short_with('#3FD0FF'))
        write_plan(self.base, 'p1', ANGLES, accent='')
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 1); self.assertIn('choose one colour for this paper', out)
        write_plan(self.base, 'p1', ANGLES, why='')
        self.assertIn('"accent_why" is missing', self.run_py('check_short.py', '--plan', 'p1')[1])
        write_plan(self.base, 'p1', ANGLES)
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 0, out); self.assertIn('accent  #3fd0ff', out)

    def test_license_names_on_the_end_card_are_not_numbers(self):
        end = "export const end = () => shortEndCard({ lines: ['%s'] });\n"
        make_short(self.base, 'p1', 'accuracy', js=end % 'Narration: Kokoro af_heart (Apache-2.0)')
        self.assertEqual(self.short()[0], 0, self.short()[1])   # the line templates/short/scenes.js ships with
        make_short(self.base, 'p1', 'accuracy', js=end % 'Narration: Kokoro af_heart, version 2.0')
        self.assertIn('num 2 ', self.short()[1])                # a bare 2.0 is still a number nobody vouches for

    def test_number_needs_its_own_sentence_claim(self):
        sents = [list(s) for s in SHORT_SENTS]; sents[3][2] = ['c4']; sents[4][2] = ['c4', 'c3']   # 15.4 is said in body.2, c3 is cited only in body.3
        make_short(self.base, 'p1', 'accuracy', sents)
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('15.4 is covered by a claim, but not by one whose used_in lists body.2', out)

    def test_name_with_a_digit_from_a_cited_claim(self):
        P = os.path.join(self.base, 'p1')
        with open(os.path.join(P, 'paper', 'paper.txt'), 'a', encoding='utf-8') as f: f.write('Timings are on an A40 GPU.\n')
        with open(os.path.join(P, 'claims.json'), encoding='utf-8') as f: doc = json.load(f)
        doc['claims'].append({'id': 'c6', 'kind': 'quote', 'text': 'timed on one small GPU', 'quote': 'Timings are on an A40 GPU', 'used_in': ['a.2']})
        with open(os.path.join(P, 'claims.json'), 'w', encoding='utf-8') as f: json.dump(doc, f)
        sents = [list(s) for s in SHORT_SENTS]; sents[3] = ['body', 'It runs in 15.4 seconds per image on an A40 GPU.', ['c3', 'c6']]
        def spoken():   # the narration says the name the way a voice does; that is where the check sees a number
            f = os.path.join(make_short(self.base, 'p1', 'accuracy', sents), 'script.json')
            with open(f, encoding='utf-8') as fh: sc = json.load(fh)
            for scene in sc['scenes']:
                for pair in scene['s']: pair[1] = pair[1].replace('A40', 'A forty')
            with open(f, 'w', encoding='utf-8') as fh: json.dump(sc, fh)
            return self.short()
        code, out = spoken()
        self.assertEqual(code, 0, out)   # "A40" stands word for word in the quote of a claim the sentence cites
        sents[3][2] = ['c3']             # without that claim the 40 is a number nothing covers
        code, out = spoken()
        self.assertEqual(code, 1, out); self.assertIn('40', out)

    def test_the_report_names_the_rules_that_held(self):
        S = make_short(self.base, 'p1', 'accuracy', onscreen={'items': [], 'violations': [], 'fill': {'samples': 3, 'top': {'min': 0.9, 'at': 1}, 'bottom': {'min': 0.8, 'at': 2}}})
        out = self.short()[1]
        with open(os.path.join(S, 'build', 'VERIFY_auto.md'), encoding='utf-8') as f: out += f.read()   # PASS rows are in the report file
        for want in ('1080x1920 at 30 fps', '6 sentences (6-9)', 'first sentence: 8 words (at most 10)', 'every sentence but the last cites a claim or a figure',
                     'last sentence: points to the full video', "payoff sentence: its numbers come from payoff_claims ['c1']", 'no text outside the safe area',
                     'Only the measured length counts (45-60 s)'):
            self.assertIn(want, out)

    def test_hook_rules(self):
        make_short(self.base, 'p1', 'accuracy')   # the hook has no number: the number is the payoff
        self.assertEqual(self.short()[0], 0, self.short()[1])
        sents = [list(s) for s in SHORT_SENTS]; sents[0][1] = 'How accurate is our new method on the held out test split?'
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertIn('the first sentence has 12 words; the hook is at most 10', self.short()[1])
        sents[0][1] = 'Is 59.2 accuracy good on the test split?'
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertIn("hook number 59.2 is not in the claims cited for it ['c1']", self.short()[1])
        sents[0][1] = 'Is 60.9 accuracy good on the test split?'   # a number its own claim vouches for is fine
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertEqual(self.short()[0], 0, self.short()[1])
        sents[0][1] = 'Did you know how accurate this is?'
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertIn('stock opener "did you know"', self.short()[1])
        sents[0] = ['hook', 'How accurate is it on the test split?', []]
        make_short(self.base, 'p1', 'accuracy', sents)
        out = self.short()[1]
        self.assertIn('the first sentence cites no claim and no figure', out); self.assertIn('hook.0     sentence cites no claim', out)

    def test_payoff_rules(self):
        make_short(self.base, 'p1', 'accuracy', payoff='nope.0')
        self.assertIn('short.payoff is "nope.0"; it names the sentence that states the headline number', self.short()[1])
        make_short(self.base, 'p1', 'accuracy', payoff='hook.0')
        self.assertIn('short.payoff is the first sentence', self.short()[1])
        make_short(self.base, 'p1', 'accuracy', payoff='end.0')
        self.assertIn('short.payoff is the last sentence', self.short()[1])
        make_short(self.base, 'p1', 'accuracy', payoff='body.3')   # "All experiments use one seed."
        out = self.short()[1]
        self.assertIn('the payoff sentence has no number', out); self.assertIn('payoff claim c1 is not listed for body.3', out)
        make_short(self.base, 'p1', 'accuracy', payoff='body.1')   # 59.2 is not what c1 vouches for
        self.assertIn("payoff number 59.2 is not in payoff_claims ['c1']", self.short()[1])
        make_short(self.base, 'p1', 'accuracy', payoff_claims=())
        out = self.short()[1]
        self.assertIn('payoff_claims is empty', out); self.assertIn('differ from the plan', out)

    def test_last_sentence_points_to_the_full_video(self):
        sents = [list(s) for s in SHORT_SENTS]; sents[-1][1] = 'Watch more on this channel.'
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertIn('must point to the full video', self.short()[1])
        sents[-1] = ['end', 'The full video has 42 scenes.', ['c5']]
        make_short(self.base, 'p1', 'accuracy', sents)
        out = self.short()[1]
        self.assertIn('cites no claim', out); self.assertIn('has no number', out)
        make_short(self.base, 'p1', 'accuracy', js='export const end = 1;\n')
        self.assertIn('scenes.js does not use shortEndCard', self.short()[1])

    def test_pointer_and_length_in_other_languages(self):
        import check_short
        make_short(self.base, 'p1', 'accuracy')
        P = os.path.join(self.base, 'p1', 'shorts', 'accuracy', 'script.json')
        with open(P) as f: script = json.load(f)
        def save(lang, last):
            script['lang'] = lang; script['scenes'][-1]['s'][-1] = [last, last]
            with open(P, 'w') as f: json.dump(script, f, ensure_ascii=False)
            return self.short()[1]
        self.assertIn('the last sentence must point to the full video (say "전체 영상" or "풀영상" or "풀 영상" or "본편")', save('ko', 'The full video explains the rest.'))
        self.assertNotIn('must point to the full video', save('ko', '나머지는 전체 영상에서 설명해요.'))
        out = save('ja', '続きは本編で。')
        self.assertNotIn('must point to the full video', out); self.assertIn('no pointer phrase is known for lang "ja"', out)
        ko = {'lang': 'ko', 'scenes': [{'s': [['', '가나다라 마바사']]}, {'s': [['', '아자차카 타파하']]}]}   # 14 characters, 2 scenes
        self.assertAlmostEqual(check_short.estimate_seconds(ko), 14 / check_short.KO_CHARS_PER_SECOND + 0.9 + 2.8)

    def test_sentence_count_format_and_rev(self):
        make_short(self.base, 'p1', 'accuracy', SHORT_SENTS[:3] + SHORT_SENTS[-1:])
        self.assertIn('4 sentences; a short has 6-9', self.short()[1])
        make_short(self.base, 'p1', 'accuracy', fmt={'w': 1920, 'h': 1080, 'fps': 30})
        self.assertIn('a short is 1080x1920 at 30 fps', self.short()[1])
        make_short(self.base, 'p1', 'accuracy', rev=2)
        self.assertEqual(self.short()[0], 0, self.short()[1])
        for bad in (1, '2', 2.5, True):
            make_short(self.base, 'p1', 'accuracy', rev=bad)
            self.assertIn('a revision is an integer >= 2', self.short()[1], repr(bad))

    def test_payoffs_do_not_overlap(self):
        make_short(self.base, 'p1', 'accuracy')
        make_short(self.base, 'p1', 'speed', SPEED_SENTS, payoff_claims=('c3',))
        self.assertEqual(self.short('speed')[0], 0, self.short('speed')[1])           # a different claim and number: fine
        make_short(self.base, 'p1', 'speed', SHORT_SENTS, payoff_claims=('c1',))    # same payoff as "accuracy"
        code, out = self.short('speed')
        self.assertEqual(code, 1)
        self.assertIn("payoff overlaps with accuracy: both rest on claim ['c1']", out)
        self.assertIn("payoff overlaps with accuracy: both state ['60.9']", out)
        self.assertIn('differ from the plan', out)

    def test_at_most_three_shorts(self):
        for slug in ('accuracy', 'b', 'c', 'd'): make_short(self.base, 'p1', slug)
        self.assertIn('already has 3 shorts', self.short()[1])

    def test_slug_must_be_in_the_plan(self):
        make_short(self.base, 'p1', 'unplanned')
        self.assertIn('unplanned is not an angle of shorts/plan.json', self.short('unplanned')[1])

    def test_text_outside_the_safe_area_fails(self):
        make_short(self.base, 'p1', 'accuracy', onscreen={'items': [{'text': '60.9', 'scene': 'body'}],
                                                      'violations': [{'text': 'too wide', 'scene': 'hook', 'over': 40, 'box': [0, 0, 1, 1]}]})
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('"too wide" (hook) is drawn 40 px outside the safe area', out)

    def test_a_plain_black_frame_is_not_a_failure(self):
        # a short's background is plain black: strips above and below the safe area that hold nothing are fine
        fill = {'samples': 9, 'top': {'min': 0.0, 'at': 12.4}, 'bottom': {'min': 0.07, 'at': 3.1}}
        make_short(self.base, 'p1', 'accuracy', onscreen={'items': [], 'fill': fill})
        code, out = self.short()
        self.assertEqual(code, 0, out); self.assertNotIn('filled', out)

    def fig_short(self, **kw):
        kw.setdefault('js', FIG_JS); kw.setdefault('figures', {'hook.0': ['f1']})
        return make_short(self.base, 'p1', 'accuracy', **kw)

    def test_paper_figure(self):
        add_figures(self.base, 'p1')
        sents = [list(s) for s in SHORT_SENTS]; sents[0][2] = []   # the hook rests on the figure alone
        self.fig_short(sents=sents)
        code, out = self.short(strict=HAVE_PYPDF)
        self.assertEqual(code, 0, out)
        self.assertEqual('figure files were not compared with the PDF: pypdf is not installed' in out, not HAVE_PYPDF, out)
        with open(os.path.join(self.base, 'p1', 'shorts', 'accuracy', 'build', 'VERIFY_auto.md')) as f: auto = f.read()
        if HAVE_PYPDF: self.assertIn('p01_obj5.jpg is image object 5 on page 1 of paper.pdf, unchanged', auto)
        # the label "Fig. 11" may be shown: its number is allowed, and the scene carries the source and the selection note
        self.fig_short(onscreen={'items': [{'text': t, 'scene': 'hook'} for t in FIG_TEXT], 'scene_text': {'hook': FIG_TEXT}})
        self.assertEqual(self.short(strict=HAVE_PYPDF)[0], 0, self.short()[1])
        self.fig_short(onscreen={'items': [], 'scene_text': {'hook': ['paper Fig. 11'], 'body': FIG_TEXT}})
        self.assertIn("""scene "hook" shows this figure without ['CC BY 4.0', 'cropped', 'selected example'] on screen""", self.short()[1])
        add_figures(self.base, 'p1', figs=[{**FIG, 'selected': False, 'changes': 'adapted'}])
        self.fig_short(onscreen={'items': [], 'scene_text': {'hook': ['paper Fig. 11, CC BY 4.0, adapted']}})
        self.assertEqual(self.short(strict=HAVE_PYPDF)[0], 0, self.short()[1])

    def test_a_figure_that_opens_the_short_is_credited_in_the_first_frame(self):
        add_figures(self.base, 'p1')
        on = {'items': [{'text': t, 'scene': 'hook'} for t in FIG_TEXT], 'scene_text': {'hook': FIG_TEXT}}
        self.fig_short(onscreen={**on, 'first_frame': ['Paper tag']})      # note and credit fade in later
        code, out = self.short(strict=HAVE_PYPDF)
        self.assertEqual(code, 1); self.assertIn("the first frame shows this figure without ['paper Fig. 11', 'CC BY 4.0', 'cropped', 'selected example']", out)
        self.fig_short(onscreen={**on, 'first_frame': ['Paper tag'] + FIG_TEXT})
        self.assertEqual(self.short(strict=HAVE_PYPDF)[0], 0, self.short()[1])
        with open(os.path.join(self.base, 'p1', 'shorts', 'accuracy', 'build', 'VERIFY_auto.md')) as f: self.assertIn('the first frame carries its source, license, change and selection note', f.read())
        sents = [list(s) for s in SHORT_SENTS]
        self.fig_short(sents=sents, figures={'body.0': ['f1']}, onscreen={'items': [], 'scene_text': {'body': FIG_TEXT}, 'first_frame': []})
        self.assertNotIn('the first frame shows', self.short()[1])          # a figure later in the short: the scene rule is enough

    def test_a_chip_on_a_figure_may_not_cover_its_data(self):
        add_figures(self.base, 'p1')
        on = {'items': [], 'scene_text': {'hook': FIG_TEXT}, 'first_frame': FIG_TEXT}
        self.fig_short(onscreen={**on, 'figure_labels': {'yellow = DPO': {'ink': 0.014, 'placed': 'by the scene'}}})
        code, out = self.short(strict=HAVE_PYPDF)
        self.assertEqual(code, 1); self.assertIn('the chip "yellow = DPO" covers part of the figure it is drawn on (1.4% of the area under it', out)
        self.fig_short(onscreen={**on, 'figure_labels': {'pink = PPO': {'ink': 0.0, 'placed': 'by the template'}}})
        self.assertEqual(self.short(strict=HAVE_PYPDF)[0], 0, self.short()[1])

    def test_a_small_figure_blown_up_is_noted_for_the_verifier(self):
        add_figures(self.base, 'p1')
        on = {'items': [], 'scene_text': {'hook': FIG_TEXT}, 'first_frame': FIG_TEXT}
        self.fig_short(onscreen={**on, 'figure_scale': {'f1': {'scale': 5.97, 'stored': 224, 'drawn': 1338}}})
        code, out = self.short(strict=HAVE_PYPDF)
        self.assertEqual(code, 0, out)   # a note for the verifier, not a failure
        self.assertIn('REVIEW fig f1     drawn 6.0 times its stored size (224 px wide in the PDF, 1338 px on screen', out)
        self.fig_short(onscreen={**on, 'figure_scale': {'f1': {'scale': 1.99, 'stored': 640, 'drawn': 1274}}})
        self.assertNotIn('times its stored size', self.short()[1])

    def test_paper_figure_rules(self):
        self.fig_short()                                           # no figures.json at all
        out = self.short()[1]
        self.assertIn('figure f1 is cited but p1/figures.json does not exist', out)
        self.assertIn('scenes.js loads "/jobs/p1/paper/figures/p01_obj5.jpg", which is not the file of a figure this short cites', out)
        add_figures(self.base, 'p1', reuse='NOT allowed without author permission: draw your own visuals')
        self.fig_short()
        self.assertIn('p1/paper/meta.json does not allow figure reuse', self.short()[1])
        add_figures(self.base, 'p1', figs=[{**FIG, 'caption': 'A caption the paper does not have'}, {'id': 'f2', 'figure': 'Fig. 2'}])
        self.fig_short(figures={'hook.0': ['f1', 'f2', 'f3'], 'zz.0': ['f1']}, js=FIG_JS + "const b = 'other.png';\n")
        out = self.short()[1]
        for want in ('caption quote NOT found in paper.txt', "figures.json entry needs ['page', 'object', 'file', 'caption', 'shows']", 'figure f3 is not in p1/figures.json',
                     'short.figures names a sentence that is not in the script', 'scenes.js loads "other.png"'):
            self.assertIn(want, out)
        add_figures(self.base, 'p1')
        self.fig_short(js="export const end = 'shortEndCard';\n")   # cited, never used
        self.assertIn('cited, but scenes.js does not use it (loadFigures()["f1"], or its file p01_obj5.jpg)', self.short()[1])
        self.fig_short(js="export const end = 'shortEndCard';\nconst FIG = await loadFigures(), img = FIG['f1'];\n")
        self.assertEqual(self.short(strict=HAVE_PYPDF)[0], 0, self.short()[1])   # used by id through loadFigures()
        self.fig_short(js="export const end = 'shortEndCard';\nconst F = '/jobs/p1/paper/figures/', img = F + 'p01_obj5.jpg';   // not 'x.png'\n")
        self.assertEqual(self.short(strict=HAVE_PYPDF)[0], 0, self.short()[1])   # a file name joined to a folder is fine too
        # what else is in the picture, and under which terms
        TP = {'status': 'open', 'what': 'a frame of the Example simulator', 'terms': 'code MIT; scene assets not stated', 'sources': ['https://example.org/sim'], 'checked': '2026-11-27',
              'credit': 'Frames rendered in the Example simulator (example.org/sim)', 'open': 'the scene assets have no stated license'}
        for tp, want in ((None, 'figures.json entry needs "third_party"'), ({'status': 'fine'}, 'figures.json entry needs "third_party"'), ({'status': 'none'}, 'third_party status "none" needs "what"'),
                         ({**TP, 'sources': []}, "needs ['sources']"), ({**TP, 'open': ''}, "needs ['open']"), ({**TP, 'credit': ''}, "needs ['credit']"), ({**TP, 'checked': 'today'}, 'must be a date')):
            add_figures(self.base, 'p1', figs=[{k: v for k, v in {**FIG, 'third_party': tp}.items() if v is not None}])
            self.fig_short(js="export const end = 'shortEndCard';\nconst img = 'p01_obj5.jpg';\n")
            self.assertIn(want, self.short()[1])
        add_figures(self.base, 'p1', figs=[{**FIG, 'third_party': TP}])
        self.fig_short(js="export const end = 'shortEndCard';\nconst img = 'p01_obj5.jpg';\n")
        code, out = self.short(strict=HAVE_PYPDF)
        self.assertEqual(code, 0, out)   # an open item is for the user: it is listed, it does not fail
        self.assertIn('third-party content not cleared, tell the user before this short is published: the scene assets have no stated license', out)
        code, out = self.run_py('check_short.py', '--credits', 'p1/shorts/accuracy')   # what a description has to credit
        self.assertEqual(code, 0, out)
        with open(out.strip(), encoding='utf-8') as f: credits = f.read()
        for want in ('Paper figures shown: Fig. 11 (cropped; selected examples), from the paper under CC BY 4.0.', 'Frames rendered in the Example simulator (example.org/sim)',
                     '## For the description', '## For the user (not part of the description)', 'Decide before this short is published:', '- the scene assets have no stated license', 'Not affiliated with the authors.'):
            self.assertIn(want, credits)
        add_figures(self.base, 'p1', figs=[{**FIG, 'file': '../p01_obj5.jpg'}])
        self.fig_short(js="export const end = 'shortEndCard';\nconst img = 'p01_obj5.jpg';\n")
        self.assertIn('is outside the job folder', self.short()[1])

    @unittest.skipUnless(HAVE_PYPDF, 'pypdf is not installed for this python')
    def test_paper_figure_bytes_must_match_the_pdf(self):
        add_figures(self.base, 'p1', data=JPEG + b' retouched')
        self.fig_short()
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('p01_obj5.jpg differs from image object 5 on page 1 of paper.pdf', out)
        add_figures(self.base, 'p1', figs=[{**FIG, 'object': 6}])
        self.fig_short()
        self.assertIn('page 1 has no image object 6', self.short()[1])

    @unittest.skipUnless(HAVE_PYPDF, 'pypdf is not installed for this python')
    def test_figures_tool(self):
        add_figures(self.base, 'p1')
        shutil.rmtree(os.path.join(self.base, 'p1', 'paper', 'figures'))
        code, out = self.run_py('figures.py', 'p1')
        self.assertEqual(code, 0, out)
        self.assertIn('object      5  2x2 DCTDecode', out); self.assertIn('object      7  2x2 FlateDecode', out); self.assertIn('2 images on 1 pages', out)
        self.assertFalse(os.path.exists(os.path.join(self.base, 'p1', 'paper', 'figures')), 'listing writes nothing')
        # where the page draws each image (y from the top), listed in reading order: object 7 sits above object 5
        self.assertIn('object      7  2x2 FlateDecode  at x 1 y 5, 5x5 pt', out); self.assertIn('object      5  2x2 DCTDecode  at x 30 y 50, 20x10 pt', out)
        self.assertLess(out.index('object      7'), out.index('object      5'))
        self.assertIn('--page N --object K', out)
        code, out = self.run_py('figures.py', 'p1', '--page', '1')
        self.assertEqual(code, 0, out)
        F = os.path.join(self.base, 'p1', 'paper', 'figures')
        self.assertEqual(sorted(os.listdir(F)), ['p01_obj5.jpg', 'p01_obj7.png'])
        with open(os.path.join(F, 'p01_obj5.jpg'), 'rb') as f: self.assertEqual(f.read(), JPEG, 'a JPEG stream is written byte for byte')
        import figures, zlib
        with open(os.path.join(F, 'p01_obj7.png'), 'rb') as f: png = f.read()
        self.assertEqual(png, figures.png(2, 2, 1, bytes([0, 64, 128, 255])))
        other = png.replace(zlib.compress(b'\x00\x00\x40\x00\x80\xff', 9), zlib.compress(b'\x00\x00\x40\x00\x80\xff', 1))
        self.assertTrue(figures.same_image(png, other), 'the same pixels under another compression level are the same image')
        self.assertFalse(figures.same_image(png, figures.png(2, 2, 1, bytes([0, 64, 128, 254]))))
        self.assertEqual(self.run_py('figures.py', 'p1', '--page', '1', '--object', '9')[1].splitlines()[0], 'page 1 has no image object 9')
        self.assertNotEqual(self.run_py('figures.py', 'p1', '--page', '3')[0], 0)
        self.assertNotEqual(self.run_py('figures.py', 'p1/shorts/accuracy')[0], 0)

    @unittest.skipUnless(HAVE_PYPDF and shutil.which('pdftoppm'), 'needs pypdf and pdftoppm (poppler)')
    def test_a_vector_figure_is_a_rendered_region_of_the_page(self):
        import figures
        add_figures(self.base, 'p1')
        code, out = self.run_py('figures.py', 'p1', '--page', '1', '--rect', '0,0,100,100', '--dpi', '72')
        self.assertEqual(code, 0, out)
        F = os.path.join(self.base, 'p1', 'paper', 'figures', 'p01_rect_0_0_100_100.png')
        self.assertTrue(os.path.isfile(F), out); self.assertIn('"rect": [0.0, 0.0, 100.0, 100.0], "dpi": 72', out)
        ver = figures.poppler()[1]
        entry = {**FIG, 'rect': [0, 0, 100, 100], 'dpi': 72, 'poppler': ver, 'file': 'paper/figures/p01_rect_0_0_100_100.png'}; del entry['object']
        js = "export const end = 'shortEndCard';\nconst FIG = await loadFigures(), img = FIG['f1'];\n"
        def run(e):
            with open(os.path.join(self.base, 'p1', 'figures.json'), 'w') as f: json.dump({'paper': 'p1', 'figures': [e]}, f)
            self.fig_short(js=js)
            code, out = self.short()
            with open(os.path.join(self.base, 'p1', 'shorts', 'accuracy', 'build', 'VERIFY_auto.md')) as f: return code, out + f.read()
        code, out = run(entry)
        self.assertEqual(code, 0, out); self.assertIn('is region [0, 0, 100, 100] of page 1 of paper.pdf at 72 dpi, unchanged', out)
        with open(F, 'wb') as f: f.write(figures.png(2, 2, 1, bytes([0, 64, 128, 255])))          # not what the PDF draws
        code, out = run(entry)
        self.assertEqual(code, 1); self.assertIn('rendered again with the same poppler', out)
        code, out = run({**entry, 'poppler': '0.1'})                                                 # rendered elsewhere: the verifier compares
        self.assertEqual(code, 0, out); self.assertIn('REVIEW fig f1', out)
        self.assertIn("figures.json entry needs ['rect']", run({**entry, 'rect': ''})[1] + run({k: v for k, v in entry.items() if k != 'rect'})[1] or '')
        self.assertNotEqual(self.run_py('figures.py', 'p1', '--page', '1', '--rect', '50,50,100,100')[0], 0)   # outside the page
        code, out = self.run_py('figures.py', 'p1', '--page', '1', '--render')
        self.assertEqual(code, 0, out); self.assertTrue(os.path.isfile(os.path.join(self.base, 'p1', 'paper', 'figures', 'p01_page.png'))); self.assertIn('a grid every 50 pt', out)

    def test_credits_caption_marks_and_letters(self):
        import check_short
        add_figures(self.base, 'p1', figs=[{**FIG, 'selected': False, 'changes': 'panels separated'}])
        self.fig_short(js="export const end = 'shortEndCard';\nconst img = 'p01_obj5.jpg';\n")
        code, out = self.run_py('check_short.py', '--credits', 'p1/shorts/accuracy')
        with open(out.strip(), encoding='utf-8') as f: credits = f.read()
        self.assertIn('Paper figures shown: Fig. 11 (panels separated), from the paper under CC BY 4.0.', credits)   # a whole plot is not a "selected example"
        script = {'scenes': [{'id': 'a', 's': [['DPO drops | the separate reward model.', 'D P O drops the separate reward model.']]}]}
        self.assertEqual(check_short.sentences(script)[0][1], 'DPO drops the separate reward model.')   # the forced caption break is not part of the sentence
        plain = {'scenes': [{'id': 'a', 's': [['', 'Deepo drops the separate reward model.']]}]}
        self.assertAlmostEqual(check_short.estimate_seconds(script) - check_short.estimate_seconds(plain), (2 + 3 * check_short.LETTER_WEIGHT) / check_short.WORDS_PER_SECOND)

    def test_two_shorts_do_not_open_on_the_same_figure(self):
        add_figures(self.base, 'p1')
        self.fig_short()
        make_short(self.base, 'p1', 'speed', SPEED_SENTS, payoff_claims=('c3',), js=FIG_JS, figures={'hook.0': ['f1']})
        self.assertIn("hook overlaps with accuracy: both open on figure ['f1']", self.short('speed')[1])
        make_short(self.base, 'p1', 'speed', SPEED_SENTS, payoff_claims=('c3',), js=FIG_JS, figures={'body.1': ['f1']})   # later in the short: fine
        self.assertNotIn('overlaps', self.short('speed')[1])

    def test_plan(self):
        before = sorted(os.path.join(d, f) for d, _, fs in os.walk(self.base) for f in fs)
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 0, out); self.assertIn('plan: 2 angles, FAIL 0', out); self.assertIn('visual  an original animation of the sampler', out)
        self.assertEqual(before, sorted(os.path.join(d, f) for d, _, fs in os.walk(self.base) for f in fs), 'checking a plan writes nothing')
        write_plan(self.base, 'p1', [ANGLES[0], {**ANGLES[1], 'payoff': 'Also 60.9 accuracy, in 15.4 seconds.', 'payoff_claims': ['c3', 'c1'], 'claims': ['c1', 'c3']}])
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 1); self.assertIn("payoff overlaps with speed: both rest on claim ['c1']", out); self.assertIn("both state ['60.9']", out)
        write_plan(self.base, 'p1', [ANGLES[0]])
        self.assertIn('1 angles; a plan offers 2-3', self.run_py('check_short.py', '--plan', 'p1')[1])
        write_plan(self.base, 'p1', [ANGLES[0], {**ANGLES[1], 'est_seconds': 20, 'claims': ['c3', 'zz']}])
        out = self.run_py('check_short.py', '--plan', 'p1')[1]
        self.assertIn('est_seconds 20 is outside 45-60', out); self.assertIn('claim zz is not in p1/claims.json', out)
        write_plan(self.base, 'p1', [{**ANGLES[0], 'visual': ' ', 'hook': '60.9 accuracy on the test split, measured with one seed, is the headline.', 'figures': ['f9']},
                                     {**ANGLES[1], 'payoff': 'It is fast.', 'payoff_claims': ['c5']}])
        out = self.run_py('check_short.py', '--plan', 'p1')[1]
        for want in ('"visual" is empty', 'the first sentence has 13 words', 'figure f9 is not in p1/figures.json', 'does not allow figure reuse',
                     'the payoff sentence has no number', "payoff claim c5 is not in the angle's claims"):
            self.assertIn(want, out)
        add_figures(self.base, 'p1')
        write_plan(self.base, 'p1', [{**ANGLES[0], 'figures': ['f9']}, ANGLES[1]])   # a figure may be planned before it is registered
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 0, out); self.assertIn('INFO   accuracy   figure f9 is not in p1/figures.json yet: register it', out)
        write_plan(self.base, 'p1', [{**ANGLES[0], 'figures': ['f1']}, {**ANGLES[1], 'figures': ['f1']}])
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 1); self.assertIn("hook overlaps with speed: both open on figure ['f1']", out)

    def test_brief_lists_claims_figures_and_what_is_taken(self):
        make_short(self.base, 'p1', 'accuracy')
        code, out = self.run_py('check_short.py', '--brief', 'p1')
        self.assertEqual(code, 0, out)
        self.assertIn('c3 | quote | 15.4', out)
        self.assertIn('- accuracy: hook: How accurate is it on the test split? | payoff c1: Our method reaches 60.9 accuracy on the test split.', out)
        self.assertIn('Not available for this paper: open on an original animation instead.', out)
        add_figures(self.base, 'p1')
        out = self.run_py('check_short.py', '--brief', 'p1')[1]
        self.assertIn('- f1: Fig. 11, page 1, paper/figures/p01_obj5.jpg: two pixels', out); self.assertIn('`p2v figures p1` lists the images', out)

    def test_verify_brief(self):
        add_figures(self.base, 'p1')
        S = self.fig_short(onscreen={'items': [], 'scene_text': {'hook': FIG_TEXT}, 'fill': {'samples': 3, 'top': {'min': 0.9, 'at': 1}, 'bottom': {'min': 0.75, 'at': 2.5}}})
        with open(os.path.join(S, 'build', 'timing.json'), 'w') as f:   # what the TTS measured: the verifier gets it in the brief
            json.dump([{'id': 'hook', 'start': 0, 'dur': 20.0, 'sents': []}, {'id': 'end', 'start': 20.0, 'dur': 5.1, 'sents': [{'start': 0.3, 'dur': 2.3}]}], f)
        code, out = self.run_py('check_short.py', '--verify-brief', 'p1/shorts/accuracy', 'abcdef012345')
        self.assertEqual(code, 0, out)
        with open(os.path.join(S, 'build', 'VERIFY_brief.md'), encoding='utf-8') as f: brief = f.read()
        self.assertIn('- length: 25.1 s (a short is 45-60 s)', brief)
        self.assertIn('- the last scene ("end", the end card) is on screen for 5.1 s, 2.5 s of it after its last word', brief)
        self.assertIn('    inputs: abcdef012345', brief)
        self.assertIn('- full video a.0: Our method reaches 60.9 accuracy on the test split.', brief)
        self.assertIn('- short body.0: Our method reaches 60.9 accuracy on the test split.', brief)
        self.assertIn('| hook.0 | c1 | f1 | How accurate is it on the test split? |', brief)
        for want in ('## The hook', '- what the plan says the first two seconds show: the paper figure of the test split', '- payoff sentence (body.0): Our method reaches 60.9',
                     '## Paper figures', '### f1 (Fig. 11, page 1, PDF object 5)', 'paper/figures/p01_obj5.jpg', '- short hook.0: How accurate',
                     '- must be on screen in the same scene: "paper Fig. 11", "CC BY 4.0", "cropped", "selected example"', '/paper/paper.pdf (only the pages named',
                     '## The frame', 'The background of a short is plain black.'):
            self.assertIn(want, brief)


class Paths(unittest.TestCase):
    def paths(self, root_link, home, **env):
        r = subprocess.run([sys.executable, os.path.join(root_link, 'scripts', 'p2v_paths.py')],
                           env={**{k: v for k, v in os.environ.items() if not k.startswith('P2V_')}, 'HOME': home, **env},
                           capture_output=True, text=True)
        return dict(l.split(None, 1) for l in r.stdout.strip().splitlines())

    def test_layouts(self):
        home = tempfile.mkdtemp(prefix='p2vhome-')
        try:
            cache = os.path.join(home, '.claude', 'plugins', 'cache', 'mkt', 'paper2video', 'abc123')
            skills = os.path.join(home, '.claude', 'skills', 'paper2video')
            for d in (cache, skills):
                os.makedirs(os.path.join(d, 'scripts'))
                shutil.copy(os.path.join(ROOT, 'scripts', 'p2v_paths.py'), os.path.join(d, 'scripts'))
            p = self.paths(cache, home)
            self.assertEqual(p['P2V_TOOLS'], os.path.join(home, '.claude', 'plugins', 'data', 'paper2video-mkt'))
            self.assertEqual(p['P2V_JOBS'], os.path.join(home, 'paper2video', 'jobs'))
            p = self.paths(skills, home)
            self.assertEqual(p['P2V_TOOLS'], os.path.join(skills, '.tools'))
            self.assertEqual(p['P2V_OUT'], os.path.join(home, 'paper2video', 'videos'))
            p = self.paths(skills, home, P2V_HOME='/tmp/x y')
            self.assertEqual(p['P2V_JOBS'], '/tmp/x y/jobs')
        finally:
            shutil.rmtree(home, ignore_errors=True)


class Cli(unittest.TestCase):
    def p2v(self, *args):
        # Tools can live outside the checkout. Never inherit work paths or remote routing.
        env = {k: v for k, v in os.environ.items() if k == 'P2V_TOOLS' or not k.startswith('P2V_')}
        r = subprocess.run([P2V, *args], capture_output=True, text=True, env=env)
        return r.returncode, r.stdout + r.stderr

    def test_external_tools_without_inheriting_work_dirs(self):
        import shlex
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            tools = os.path.join(d, 'external tools')
            with patch.dict(os.environ, P2V_TOOLS=tools, P2V_HOME=d, P2V_JOBS=d, P2V_OUT=d):
                code, out = self.p2v('paths')
            self.assertEqual(code, 0, out)
            paths = dict(shlex.split(line)[1].split('=', 1) for line in out.splitlines())
            self.assertEqual(paths['P2V_TOOLS'], tools)
            for key in ('P2V_HOME', 'P2V_JOBS', 'P2V_OUT'):
                self.assertNotEqual(paths[key], d)

    def test_rejects_bad_job_ids(self):
        for bad in ('../scripts', 'a b', '.hidden', ''):
            code, out = self.p2v('check', bad)
            self.assertEqual(code, 2, (bad, out))

    def test_missing_job(self):
        code, out = self.p2v('check', 'no-such-job-xyz')
        self.assertIn(code, (2, 3), out)

    def test_unknown_command(self):
        self.assertEqual(self.p2v('bogus')[0], 2)


if __name__ == '__main__':
    unittest.main(verbosity=1)
