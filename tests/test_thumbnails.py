#!/usr/bin/env python3
"""Regression tests for the checks of thumbnails (scripts/check_thumbnail.py; standard library only, no tools needed).

    python3 tests/test_thumbnails.py        (or: ./p2v test)
"""
import contextlib, io, json, os, shutil, struct, subprocess, sys, tempfile, unittest, warnings, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = tempfile.mkdtemp(prefix='p2vthumb-')
JOBS = os.path.join(BASE, 'jobs')
for k in [k for k in os.environ if k.startswith('P2V_')]: del os.environ[k]
os.environ.update(P2V_JOBS=JOBS, P2V_HOME=BASE, P2V_BRAND=os.path.join(BASE, 'brand'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import check_thumbnail as ct  # noqa: E402
import review  # noqa: E402

CLAIMS = [
    {'id': 'c1', 'kind': 'quote', 'text': 'up to 3x faster', 'quote': 'Our method is up to 3x faster than the baseline on long sequences', 'used_in': ['hook.0']},
    {'id': 'c2', 'kind': 'quote', 'text': 'about 2.4 times cheaper', 'quote': 'Training is about 2.4 times cheaper', 'used_in': ['how.0']},
    {'id': 'c3', 'kind': 'opinion', 'text': 'a neat idea', 'on_screen_label': 'our take', 'used_in': ['end.0']},
    {'id': 'c4', 'kind': 'quote', 'text': 'best among compared', 'quote': 'It is the best method among the ones we compare', 'used_in': ['how.1']},
    {'id': 'c5', 'kind': 'quote', 'text': 'unused', 'quote': 'A sentence the video never says', 'used_in': []},
    {'id': 'c6', 'kind': 'quote', 'text': 'far fewer memory reads', 'quote': 'TestNet reads memory far fewer times', 'used_in': ['hook.0', 'hook.1']},
]
SCENES = [{'id': 'hook', 's': [['TestNet reads memory far fewer times.', 'TestNet reads memory far fewer times.'], ['That is the whole trick.', 'That is the whole trick.']]},
          {'id': 'how', 's': [['Training is about 2.4 times cheaper.', 'Training is about two point four times cheaper.'], ['Best among the compared methods.', 'Best among the compared methods.']]},
          {'id': 'end', 's': [['A neat idea, in our view.', 'A neat idea, in our view.']]}]
CONCEPT = {'slug': 'fewer-reads', 'hook': 'it is faster because it reads less', 'headline': 'FEWER MEMORY READS', 'emphasis': 2,
           'claims': ['c6'], 'source': 'hook.0', 'metaphor': 'a tiny fast desk next to a huge slow archive'}
PLAN = {'accent': '#ff9f43', 'accent_why': 'the warm colour of a hot chip', 'concepts': [CONCEPT]}
SCENE = {'bg': None, 'items': [{'type': 'rect', 'x': 100, 'y': 100, 'w': 300, 'h': 200, 'r': 20, 'fill': 'accent'},
                               {'type': 'arrow', 'x1': 100, 'y1': 600, 'x2': 800, 'y2': 600, 'stroke': 'white', 'width': 20}]}


def png(w, h):
    raw = b''.join(b'\x00' + b'\x40\x80\xc0' * w for _ in range(h))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')

def write(f, data):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, 'wb' if isinstance(data, bytes) else 'w', encoding=None if isinstance(data, bytes) else 'utf-8') as fh:
        fh.write(data if isinstance(data, (bytes, str)) else json.dumps(data))

def make(name, verify='pass', schema=None, plan=True, thumb=True):
    """A job with claims, script and VERIFY.md: 'pass' (names the inputs), 'legacy' (an old PASS), 'fix', or None."""
    J = os.path.join(JOBS, name)
    claims = {'paper': '2601.00001', 'claims': CLAIMS, 'allow_numbers': {}}
    if schema: claims['schema'] = schema
    write(os.path.join(J, 'claims.json'), claims)
    write(os.path.join(J, 'script.json'), {'arxiv': '2601.00001', 'title': 'TestNet: Faster Things', 'scenes': SCENES})
    if verify == 'pass': write(os.path.join(J, 'VERIFY.md'), f'# Verification\ninputs: {review.digest(J)}\n\n| flow | 3 | ok | | |\n\noverall: PASS\n')
    elif verify == 'legacy': write(os.path.join(J, 'VERIFY.md'), '# Verification\n\noverall: PASS\n')
    elif verify == 'fix': write(os.path.join(J, 'VERIFY.md'), f'inputs: {review.digest(J)}\noverall: FIX-AND-RERUN\n')
    if plan: write(os.path.join(J, 'thumbnails', 'plan.json'), {'job': name, **PLAN})
    if thumb: write(os.path.join(J, 'thumbnails', 'fewer-reads', 'thumb.json'), thumb_doc(name))
    return J

def thumb_doc(name, **kw):
    d = {'job': name, 'arxiv': '2601.00001', 'slug': 'fewer-reads', 'tag': 'TestNet · arXiv 2601.00001', 'headline': 'FEWER MEMORY READS', 'emphasis': 2,
         'claims': ['c6'], 'source': 'hook.0', 'accent': '#ff9f43', 'metaphor': 'a tiny fast desk next to a huge slow archive',
         'illustration': 'illustration, not paper data: a desk and an archive', 'brand': False, 'art': None, 'scene': SCENE}
    d.update(kw); return d

def set_thumb(J, **kw):
    write(os.path.join(J, 'thumbnails', 'fewer-reads', 'thumb.json'), thumb_doc(os.path.basename(J), **kw))

def run(*args):
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_thumbnail.py'), *args], env=dict(os.environ), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr

def exits(fn, *a):
    try:
        with contextlib.redirect_stderr(io.StringIO()): fn(*a)
    except SystemExit as e: return e.code
    return None

def texts(rows, level='FAIL'): return ' | '.join(r[2] for r in rows if r[0] == level)


class Gate(unittest.TestCase):
    def test_only_a_job_verified_as_it_is_now(self):
        make('g-none', verify=None); make('g-fix', verify='fix'); J = make('g-stale')
        write(os.path.join(J, 'script.json'), {'arxiv': '2601.00001', 'title': 'TestNet: Faster Things, edited', 'scenes': SCENES})
        for job in ('g-none', 'g-fix', 'g-stale'): self.assertEqual(exits(ct.load, job), 2, job)
        os.environ['P2V_GATE'] = 'off'   # the render gate's escape does not open this one
        try: self.assertEqual(exits(ct.load, 'g-stale'), 2)
        finally: del os.environ['P2V_GATE']
        code, out = run('--check', 'g-stale', 'fewer-reads')
        self.assertEqual(code, 2); self.assertIn('not a verified video as it is now', out)

    def test_current_schema_needs_the_second_review(self):
        make('g-schema2', schema=2)
        self.assertEqual(exits(ct.load, 'g-schema2'), 2)

    def test_thumbnail_cannot_disable_a_required_second_review(self):
        make('g-required', schema=2)
        os.environ['P2V_REVIEWER'] = 'off'
        try: self.assertEqual(exits(ct.load, 'g-required'), 2)
        finally: del os.environ['P2V_REVIEWER']

    def test_job_link_cannot_redirect_writes(self):
        J = make('g-linked-target')
        os.symlink(J, os.path.join(JOBS, 'g-linked-alias'))
        self.assertEqual(exits(ct.job_dir, 'g-linked-alias'), 2)

    def test_no_claims_no_thumbnail(self):
        J = make('g-noclaims'); os.remove(os.path.join(J, 'claims.json'))
        self.assertEqual(exits(ct.load, 'g-noclaims'), 2)

    def test_legacy_pass_makes_previews_only(self):
        make('g-legacy', verify='legacy')
        rows, spec = ct.check('g-legacy', 'fewer-reads')
        self.assertFalse(ct.fails(rows), rows); self.assertEqual(spec['verification'], 'legacy')
        self.assertIn('Previews are made; an approved thumbnail needs a current PASS', texts(rows, 'REVIEW'))

    def test_bad_ids_and_linked_folders(self):
        J = make('g-link', thumb=False)
        for bad in ('../x', 'a/b', '.hidden', ''): self.assertEqual(exits(ct.job_dir, bad), 2, bad)
        for bad in ('Bad', '../x', 'a/b', 'x' * 41): self.assertEqual(exits(ct.thumb_dir, J, bad), 2, bad)
        out = tempfile.mkdtemp(prefix='p2vthumb-out-')
        os.symlink(out, os.path.join(J, 'thumbnails', 'fewer-reads'))
        self.assertEqual(exits(ct.thumb_dir, J, 'fewer-reads'), 2)


class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.J = make('p-job', thumb=False)
        _, C, cls.by_id, cls.script, _ = ct.load('p-job')
        cls.keys = ct.sentence_keys(cls.script)

    def rows(self, **kw):
        return ct.concept_rows({**CONCEPT, **kw}, self.by_id, self.keys, 1)

    def test_brief_lists_verified_claims_and_writes_nothing(self):
        J = make('p-brief', plan=False, thumb=False)
        code, out = run('--plan', 'p-brief')
        self.assertEqual(code, 4, out)
        for cid in ('c1', 'c2', 'c4', 'c6'): self.assertIn(f'- {cid} ', out)
        self.assertNotIn('- c3 ', out, 'an opinion'); self.assertNotIn('- c5 ', out, 'a claim the video never says')
        self.assertFalse(os.path.exists(os.path.join(J, 'thumbnails')))

    def test_good_plan(self):
        code, out = run('--plan', 'p-job')
        self.assertEqual(code, 0, out); self.assertIn('[fewer-reads] FEWER MEMORY READS', out)

    def test_words(self):
        self.assertFalse(ct.fails(self.rows()))
        self.assertIn('has 5 word(s)', texts(self.rows(headline='FAR FEWER MEMORY READS NOW')))
        self.assertIn('has 1 word(s)', texts(self.rows(headline='FEWER')))
        self.assertIn('characters the bundled font', texts(self.rows(headline='FEWER READS 🚀')))
        self.assertIn('emphasis is 3', texts(self.rows(emphasis=3)))

    def test_numbers_only_from_cited_claims(self):
        self.assertIn('number 5 in "5X FASTER" is not in the claims', texts(self.rows(headline='5X FASTER', claims=['c1'])))
        self.assertIn('number 3', texts(self.rows(headline='3X FEWER READS')), 'c6 has no 3')
        self.assertIn('number 3', texts(self.rows(headline='THREE TIMES FASTER')), 'a number in words is a number')
        self.assertIn('drops "up to"', texts(self.rows(headline='THREE TIMES FASTER', claims=['c1'])))

    def test_the_paper_s_qualifier_stays_with_its_number(self):
        r = self.rows(headline='3X FASTER', claims=['c1'])
        self.assertIn('drops "up to"', texts(r))
        self.assertNotIn('drops', texts(self.rows(headline='UP TO 3X FASTER', claims=['c1'])))
        r = self.rows(headline='2.4X CHEAPER TRAINING', claims=['c2'], source='how.0')
        self.assertFalse(ct.fails(r), r); self.assertIn('"about 2.4"', texts(r, 'REVIEW'))

    def test_a_different_qualifier_or_unit_does_not_count(self):
        for headline in ('AVERAGE 3X FASTER', 'AT LEAST 3X FASTER', 'UP TO 3% FASTER', '3X FASTER ON AVERAGE'):
            self.assertTrue(ct.fails(self.rows(headline=headline, claims=['c1'])), headline)
        self.assertFalse(ct.fails(self.rows(headline='UP TO 3X FASTER', claims=['c1'])))
        for quote in ('Up to 3.0x faster', 'Speedup: up to 3x', 'Up to 3x faster'):
            claim = {'quote': quote}
            self.assertTrue(ct.fails(ct.headline_rows('3X FASTER', ['q'], {'q': claim}, None)), quote)
        self.assertEqual(ct.number_context('3', 'Up to 3.5x faster'), (set(), set()))
        self.assertEqual(ct.number_context('4', 'Up to 3x, 4% savings'), (set(), {'%'}))

    def test_suffix_qualifier_is_not_an_unconditional_result(self):
        claims = {'a': {'quote': 'Training is 3x faster on average'}}
        self.assertTrue(ct.fails(ct.headline_rows('3X FASTER', ['a'], claims, None)))
        self.assertFalse(ct.fails(ct.headline_rows('AVERAGE 3X FASTER', ['a'], claims, None)))
        self.assertTrue(ct.fails(ct.headline_rows('PEAK 3X FASTER', ['a'], claims, None)))
        self.assertTrue(ct.fails(ct.headline_rows('AVERAGE 3X FASTER', ['a'], {'a': {'quote': '3x faster'}}, None)))
        self.assertEqual(ct.number_context('3', '3 on average')[0], {'on average'})

    def test_table_numbers_are_labels_not_measurements(self):
        c = {'kind': 'table', 'table': 'Table 9', 'row': 'TestNet', 'values': ['25%'], 'text': 'lower latency'}
        self.assertTrue(ct.fails(ct.headline_rows('9 FEWER READS', ['a'], {'a': c}, None)))
        self.assertFalse(ct.fails(ct.headline_rows('25% LESS LATENCY', ['a'], {'a': c}, None)))
        for part in ('Table 9', 'TestNet', '25%'): self.assertIn(part, ct.source_copy(c))
        derived = {'kind': 'derived', 'from': ['c1', 'c2'], 'derivation': '30 - 5 = 25', 'on_screen_label': 'our estimate'}
        for part in ('c1', 'c2', '30 - 5 = 25', 'our estimate'): self.assertIn(part, ct.source_copy(derived))

    def test_absolutes_and_hype(self):
        self.assertIn('"BEST" in "BEST MEMORY TRICK" says more than', texts(self.rows(headline='BEST MEMORY TRICK')))
        self.assertIn('"INSANE"', texts(self.rows(headline='INSANE MEMORY TRICK')))
        self.assertIn('"BEATS"', texts(self.rows(headline='TESTNET BEATS ALL')))
        r = self.rows(headline='BEST COMPARED METHOD', claims=['c4'], source='how.1')   # the paper's own word: the reviewer judges it
        self.assertFalse(ct.fails(r), r); self.assertIn('stands in the cited claims', texts(r, 'REVIEW'))

    def test_claims_and_source(self):
        self.assertIn('is an opinion', texts(self.rows(claims=['c3'], source='end.0')))
        self.assertIn('not used in any sentence', texts(self.rows(claims=['c5'])))
        self.assertIn('claim c9 is not in', texts(self.rows(claims=['c9'])))
        self.assertIn('none of the cited claims', texts(self.rows(source='how.0')))
        self.assertIn('is not a sentence of the video', texts(self.rows(source='zzz.0')))
        self.assertIn('at least one', texts(self.rows(claims=[])))
        self.assertIn('"metaphor" is missing', texts(self.rows(metaphor='')))

    def test_plan_level_rules(self):
        J = make('p-rules', thumb=False)
        def plan_fails(**kw):
            write(os.path.join(J, 'thumbnails', 'plan.json'), {'job': 'p-rules', **PLAN, **kw})
            return texts(ct.plan_rows('p-rules', J, *ct.load('p-rules')[1:4])[0])
        self.assertIn('used twice', plan_fails(concepts=[CONCEPT, {**CONCEPT, 'headline': 'FEWER SLOW READS'}]))
        self.assertIn('the headline "fewer memory reads"', plan_fails(concepts=[CONCEPT, {**CONCEPT, 'slug': 'other'}]))
        self.assertIn('list of 1-3', plan_fails(concepts=[{**CONCEPT, 'slug': f's{i}', 'headline': f'FEWER READS {"ABCD"[i]}'} for i in range(4)]))
        self.assertIn('default green', plan_fails(accent='#76b900'))
        self.assertIn('"accent_why" is missing', plan_fails(accent_why=''))
        self.assertIn('"job" is "other"', plan_fails(job='other'))


class Thumb(unittest.TestCase):
    def test_good_thumbnail_and_its_render_input(self):
        make('t-good')
        rows, spec = ct.check('t-good', 'fewer-reads')
        self.assertFalse(ct.fails(rows), rows)
        self.assertEqual(spec['headline'], 'FEWER MEMORY READS'); self.assertEqual(len(spec['hash']), 12)
        self.assertEqual(spec['verification'], 'pass'); self.assertIsNone(spec['art']); self.assertIsNone(spec['brand'])

    def test_new_never_overwrites(self):
        J = make('t-new', thumb=False)
        code, out = run('--new', 't-new', 'fewer-reads')
        self.assertEqual(code, 4, out)
        f = os.path.join(J, 'thumbnails', 'fewer-reads', 'thumb.json')
        doc = json.load(open(f)); self.assertEqual((doc['headline'], doc['claims'], doc['accent']), ('FEWER MEMORY READS', ['c6'], '#ff9f43'))
        write(f, '{"edited": true}')
        code, out = run('--new', 't-new', 'fewer-reads')
        self.assertEqual(code, 1); self.assertIn('is not overwritten', out); self.assertEqual(open(f).read(), '{"edited": true}')
        code, out = run('--check', 't-new', 'fewer-reads')
        self.assertEqual(code, 1); self.assertIn("unknown field(s) ['edited']", out)
        self.assertEqual(run('--new', 't-new', 'not-planned')[0], 2)

    def test_scaffold_fails_until_the_picture_is_drawn(self):
        make('t-empty', thumb=False); run('--new', 't-empty', 'fewer-reads')
        code, out = run('--check', 't-empty', 'fewer-reads')
        self.assertEqual(code, 1); self.assertIn('the picture is empty', out); self.assertIn('"illustration" is missing', out)

    def test_identity(self):
        J = make('t-id')
        def fail(**kw): set_thumb(J, **kw); return texts(ct.check('t-id', 'fewer-reads')[0])
        self.assertIn('a thumbnail moved from another job', fail(job='other'))
        self.assertIn('"slug" is "other"', fail(slug='other'))
        self.assertIn('"arxiv" is "2601.99999"', fail(arxiv='2601.99999'))
        self.assertIn('does not hold the arXiv id', fail(tag='TestNet'))
        self.assertIn('"OtherNet" is not a name', fail(tag='OtherNet · arXiv 2601.00001'))
        self.assertIn('number 99 in the tag', fail(tag='TestNet · arXiv 2601.00001 · 99'))
        self.assertIn('accent #5b8cff is not the plan', fail(accent='#5b8cff'))
        self.assertIn("unknown field(s) ['claims_extra']", fail(claims_extra=['c1']))

    def test_tag_may_use_a_name_from_the_paper_text(self):
        # a paper without a method name: the tag names it by words of its own text, also across a line break
        J = make('t-id-paper')
        def rows(**kw): set_thumb(J, **kw); return texts(ct.check('t-id-paper', 'fewer-reads')[0])
        self.assertIn('"Memory read practice" is not a name', rows(tag='Memory read practice · arXiv 2601.00001'))
        write(os.path.join(J, 'paper', 'paper.txt'), '=== page 1 ===\nPitfalls that compromise memory read\npractice are listed.\n')
        self.assertNotIn('is not a name', rows(tag='Memory read practice · arXiv 2601.00001'))
        self.assertIn('"OtherNet" is not a name', rows(tag='OtherNet · arXiv 2601.00001'))

    def test_build_rechecks_the_plan_and_requires_a_paper(self):
        J = make('t-plan')
        write(os.path.join(J, 'thumbnails', 'plan.json'), {'job': 'another', **PLAN})
        self.assertTrue(ct.fails(ct.check('t-plan', 'fewer-reads')[0]))
        self.assertTrue(ct.fails(ct.identity_rows(thumb_doc('x'), 'x', 'fewer-reads', {}, {})))

    def test_reverification_does_not_reuse_a_legacy_brief_or_approval(self):
        J = make('t-upgrade', verify='legacy')
        h = ct.check('t-upgrade', 'fewer-reads')[1]['hash']
        write(os.path.join(J, 'VERIFY.md'), f'inputs: {review.digest(J)}\noverall: PASS\n')
        self.assertNotEqual(h, ct.check('t-upgrade', 'fewer-reads')[1]['hash'])

    def test_scene_is_data(self):
        J = make('t-scene')
        def fail(items=None, **scene):
            set_thumb(J, scene={'bg': None, 'items': SCENE['items'] if items is None else items, **scene}); return texts(ct.check('t-scene', 'fewer-reads')[0])
        rect = {'type': 'rect', 'x': 1, 'y': 1, 'w': 10, 'h': 10, 'fill': 'white'}
        self.assertIn('type "script" is not one of', fail([{'type': 'script', 'src': 'x.js'}]))
        self.assertIn("unknown field(s) ['onload']", fail([{**rect, 'onload': 'alert(1)'}]))
        self.assertIn('rect.fill is "javascript:alert(1)"', fail([{**rect, 'fill': 'javascript:alert(1)'}]))
        self.assertIn('rect.x is "1", not a number', fail([{**rect, 'x': '1'}]))
        self.assertIn('rect.x is true, not a number', fail([{**rect, 'x': True}]))
        self.assertIn('neither fill nor stroke', fail([{k: v for k, v in rect.items() if k != 'fill'}]))
        self.assertIn('rect.alpha is 2', fail([{**rect, 'alpha': 2}]))
        self.assertIn('301 items', fail([rect] * 301))
        self.assertIn('poly.points', fail([{'type': 'poly', 'points': [[1, 2]], 'fill': 'red'}]))
        self.assertIn('grid has 1600 cells', fail([{'type': 'grid', 'x': 0, 'y': 0, 'cols': 40, 'rows': 40, 'w': 5, 'h': 5, 'fill': 'dim'}]))
        self.assertIn('grid.on', fail([{'type': 'grid', 'x': 0, 'y': 0, 'cols': 2, 'rows': 2, 'w': 5, 'h': 5, 'fill': 'dim', 'on': [[2, 0]]}]))
        self.assertIn('the picture is empty', fail([]))
        self.assertIn("unknown field(s) ['code']", fail(code='draw()'))
        set_thumb(J, scene=SCENE, render='() => fetch("x")')
        self.assertIn("unknown field(s) ['render']", texts(ct.check('t-scene', 'fewer-reads')[0]))

    def test_artwork_stays_inside_the_folder(self):
        J = make('t-art'); T = os.path.join(J, 'thumbnails', 'fewer-reads')
        write(os.path.join(T, 'art', 'ok.png'), png(512, 512))
        write(os.path.join(T, 'art', 'small.png'), png(64, 64))
        write(os.path.join(T, 'art', 'fake.png'), 'not an image')
        outside = os.path.join(BASE, 'outside.png'); write(outside, png(512, 512))
        os.symlink(outside, os.path.join(T, 'art', 'link.png'))
        good = {'file': 'art/ok.png', 'credit': 'drawn by the writer', 'license': 'own work, CC0', 'generated': False}
        def check(**art):
            set_thumb(J, art={**good, **art}); return ct.check('t-art', 'fewer-reads')
        rows, spec = check()
        self.assertFalse(ct.fails(rows), rows); self.assertEqual(spec['art']['path'], os.path.realpath(os.path.join(T, 'art', 'ok.png')))
        for bad, why in (('../outside.png', 'not a plain relative path'), (outside, 'not a plain relative path'), ('art/link.png', 'a link to a file outside'),
                         ('art/fake.png', 'not a readable PNG'), ('art/missing.png', 'does not exist'), ('art/ok.gif', 'not a plain relative path')):
            self.assertIn(why, texts(check(file=bad)[0]), bad)
        self.assertIn('at least 256 px', texts(check(file='art/small.png')[0]))
        self.assertIn('art.credit is missing', texts(check(credit='')[0]))
        self.assertIn('names its tool', texts(check(generated=True)[0]))
        self.assertFalse(ct.fails(check(generated=True, tool='an image model, prompt in art/prompt.txt')[0]))
        self.assertIn("unknown field(s) ['url']", texts(check(url='https://example.com/a.png')[0]))
        set_thumb(J, art=good, scene={'bg': None, 'items': []})   # artwork alone is a picture
        self.assertFalse(ct.fails(ct.check('t-art', 'fewer-reads')[0]))

    def test_brand_is_optional(self):
        J = make('t-brand')
        set_thumb(J, brand=True)
        self.assertIn('brand.json is missing', texts(ct.check('t-brand', 'fewer-reads')[0]))
        B = os.environ['P2V_BRAND']
        write(os.path.join(B, 'brand.json'), {'name': 'paper channel', 'logo': '../x.png'})
        self.assertIn('not a plain relative path', texts(ct.check('t-brand', 'fewer-reads')[0]))
        write(os.path.join(B, 'logo.png'), png(300, 300)); write(os.path.join(B, 'brand.json'), {'name': 'paper channel', 'logo': 'logo.png'})
        rows, spec = ct.check('t-brand', 'fewer-reads')
        self.assertFalse(ct.fails(rows), rows); self.assertEqual(spec['brand']['name'], 'paper channel')
        h1 = spec['hash']; write(os.path.join(B, 'logo.png'), png(320, 320))
        self.assertNotEqual(ct.check('t-brand', 'fewer-reads')[1]['hash'], h1, 'the mark is part of what was reviewed')
        shutil.rmtree(B)

    def test_inputs_hash_follows_words_picture_and_art(self):
        J = make('t-hash'); T = os.path.join(J, 'thumbnails', 'fewer-reads')
        h = lambda: ct.check('t-hash', 'fewer-reads')[1]['hash']
        h0 = h(); self.assertEqual(h(), h0, 'the same files give the same hash')
        set_thumb(J, headline='FEWER SLOW READS'); h1 = h(); self.assertNotEqual(h1, h0)
        set_thumb(J, headline='FEWER SLOW READS', scene={'bg': 'dim', 'items': SCENE['items']}); h2 = h(); self.assertNotEqual(h2, h1)
        write(os.path.join(T, 'art', 'a.png'), png(512, 512))
        set_thumb(J, headline='FEWER SLOW READS', scene={'bg': 'dim', 'items': SCENE['items']}, art={'file': 'art/a.png', 'credit': 'drawn by me', 'license': 'own work', 'generated': False})
        h3 = h(); write(os.path.join(T, 'art', 'a.png'), png(513, 512)); self.assertNotEqual(h(), h3)


class Review(unittest.TestCase):
    def setUp(self):
        self.job = 'r-' + self._testMethodName
        self.J = make(self.job); self.T = os.path.join(self.J, 'thumbnails', 'fewer-reads')
        _, self.spec = ct.check(self.job, 'fewer-reads'); self.h = self.spec['hash']
        self.v = review.verify_state(self.job, self.J)

    def report(self, h=None, image='0123456789ab', verdict='APPROVED', rows=ct.REVIEW_ITEMS, who='reviewer: a fresh subagent, 2026-12-18', bad=()):
        body = '\n'.join(f'| {i} | {"fix" if i in bad else "ok"} | |' for i in rows)
        write(os.path.join(self.T, 'REVIEW.md'), f'# Thumbnail review\n{who}\ninputs: {h or self.h}\nimage: {image}\n\n| item | verdict | note |\n|---|---|---|\n{body}\n\nthumbnail: {verdict}\n')

    def state(self, image='0123456789ab', v=None): return ct.review_state(self.T, self.h, image, v or self.v)['status']

    def test_states(self):
        self.assertEqual(self.state(), 'none')
        self.report(); self.assertEqual(self.state(), 'approved')
        self.assertEqual(self.state(image='ffffffffffff'), 'stale', 'another image than the one reviewed')
        self.report(h='aaaaaaaaaaaa'); self.assertEqual(self.state(), 'stale')
        self.report(who=''); self.assertEqual(self.state(), 'incomplete')
        self.report(rows=ct.REVIEW_ITEMS[:-1]); self.assertEqual(self.state(), 'incomplete')
        self.report(bad=('rights',)); self.assertEqual(self.state(), 'incomplete')
        self.report(verdict='CHANGES'); self.assertEqual(self.state(), 'changes')
        self.report(verdict='REJECTED'); self.assertEqual(self.state(), 'rejected')
        self.report(); self.assertEqual(self.state(v={'status': 'legacy', 'why': 'old'}), 'legacy')

    def test_incomplete_round_cannot_inherit_an_earlier_approval(self):
        self.report()
        path = os.path.join(self.T, 'REVIEW.md')
        first = ct.read(path)
        for line in ('reviewer:', 'image:', 'inputs:', 'thumbnail:'):
            second = '\n'.join(s for s in first.splitlines() if not s.startswith(line))
            write(path, first + '\n## Round 2\n' + second)
            self.assertNotEqual(self.state(), 'approved', line)
        write(path, first + '\n## Round 2\n' + first)
        self.assertEqual(self.state(), 'approved')

    def test_only_one_explicit_approval_with_one_named_review_and_unique_rows(self):
        for verdict in ('APPROVED | CHANGES | REJECTED', 'APPROVED pending changes', 'REJECTED\nthumbnail: APPROVED'):
            self.report(verdict=verdict)
            self.assertNotEqual(self.state(), 'approved', verdict)
        for who in ('reviewer: ', 'reviewer: <model or name>, <date>'):
            self.report(who=who)
            self.assertNotEqual(self.state(), 'approved', who)
        self.report(rows=ct.REVIEW_ITEMS + ('rights',))
        self.assertNotEqual(self.state(), 'approved')

    def test_linked_review_is_not_an_approval(self):
        self.report()
        os.symlink(os.path.join(self.T, 'REVIEW.md'), os.path.join(self.T, 'other-review'))
        other = os.path.join(self.T, 'another'); os.makedirs(other)
        os.symlink(os.path.join(self.T, 'other-review'), os.path.join(other, 'REVIEW.md'))
        self.assertNotEqual(ct.review_state(other, self.h, '0123456789ab', self.v)['status'], 'approved')

    def test_a_later_round_is_judged_on_its_own_rows(self):
        self.report(h='aaaaaaaaaaaa')
        with open(os.path.join(self.T, 'REVIEW.md'), 'a') as f:
            f.write(f'\n## Round 2\nreviewer: the same subagent\ninputs: {self.h}\nimage: 0123456789ab\n\n| item | verdict | note |\n|---|---|---|\n| headline | ok | |\n\nthumbnail: APPROVED\n')
        self.assertEqual(self.state(), 'incomplete', 'round 2 must rule on every item again')

    def test_review_brief_shows_source_and_attribution(self):
        B = os.path.join(self.T, 'build'); preview = os.path.join(B, f'preview-{self.h}.jpg'); write(preview, b'\xff\xd8\xff fake')
        code, out = run('--review', self.job, 'fewer-reads', preview)
        self.assertEqual(code, 5, out); self.assertIn('PREVIEW ONLY, not approved', out)
        self.assertIn('c6: "TestNet reads memory far fewer times"', out); self.assertIn('artwork: none', out)
        brief = open(os.path.join(B, f'review-{self.h}.md')).read()
        for s in ('PREVIEW ONLY', f'inputs: {self.h}', '| c6 | quote | TestNet reads memory far fewer times', 'source sentence hook.0', 'illustration note:', '| badge |'):
            self.assertIn(s, brief)
        write(os.path.join(B, f'review-{self.h}.md'), 'edited by hand')
        image = ct.sha12(preview); self.report(image=image)
        code, out = run('--review', self.job, 'fewer-reads', preview)
        self.assertEqual(code, 0, out); self.assertIn('APPROVED for inputs', out)
        self.assertEqual(open(os.path.join(B, f'review-{self.h}.md')).read(), 'edited by hand', 'an existing brief is not rewritten')
        other = os.path.join(B, 'preview-other.jpg'); write(other, b'\xff\xd8\xff')
        self.assertEqual(run('--review', self.job, 'fewer-reads', other)[0], 1)

    def test_review_checks_the_exact_bytes_held_for_release(self):
        preview = os.path.join(self.T, 'build', f'preview-{self.h}.jpg')
        write(preview, b'changed during the render')
        self.report(image=ct.sha12(preview))
        code, out = run('--review', self.job, 'fewer-reads', preview, '0123456789ab')
        self.assertEqual(code, 1, out); self.assertIn('changed during review', out)

    def test_image_sizes(self):
        f = os.path.join(BASE, 'size.png'); write(f, png(300, 200)); self.assertEqual(ct.image_info(f), ('png', 300, 200))
        jpg = b'\xff\xd8\xff\xe0' + struct.pack('>H', 16) + b'JFIF\x00' + b'\x00' * 9 + b'\xff\xc0' + struct.pack('>HBHH', 17, 8, 720, 1280) + b'\x00' * 12
        f = os.path.join(BASE, 'size.jpg'); write(f, jpg); self.assertEqual(ct.image_info(f), ('jpeg', 1280, 720))


if __name__ == '__main__':
    warnings.filterwarnings('ignore', category=ResourceWarning)   # files the older helpers leave to the garbage collector
    try: unittest.main(verbosity=1, warnings=False)
    finally: shutil.rmtree(BASE, ignore_errors=True)
