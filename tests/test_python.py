#!/usr/bin/env python3
"""Regression tests for the Python side (standard library only; no tools needed).

    python3 tests/test_python.py        (or: ./p2v test)
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from check_claims import nums, spoken_numbers  # noqa: E402
from fetch_paper import parse_id  # noqa: E402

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
        self.assertEqual(code, 1); self.assertIn('too short', out)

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
SHORT_SENTS = [('hook', '60.9 accuracy on the test split.', ['c1']), ('body', 'The baseline reaches 59.2.', ['c2']),
               ('body', 'It runs in 15.4 seconds per image.', ['c3']), ('body', 'All experiments use one seed.', ['c4']),
               ('body', 'The dataset has 42 scenes.', ['c5']), ('end', 'The full video explains the rest.', [])]


def make_short(base, job, slug, sents=SHORT_SENTS, hook_claims=('c1',), fmt=None, js="export const end = 'shortEndCard';\n", onscreen=None):
    """A short of `job` (made with make_job): scenes grouped from (scene id, sentence, claim ids)."""
    S = os.path.join(base, job, 'shorts', slug); os.makedirs(S, exist_ok=True)
    scenes, cmap = [], {}
    for sid, text, ids in sents:
        if not scenes or scenes[-1]['id'] != sid: scenes.append({'id': sid, 'label': '', 's': []})
        if ids: cmap[f'{sid}.{len(scenes[-1]["s"])}'] = ids
        scenes[-1]['s'].append([text, text])
    script = {'lang': 'en', 'format': fmt or {'w': 1080, 'h': 1920, 'fps': 30}, 'short': {'hook_claims': list(hook_claims), 'claims': cmap}, 'scenes': scenes}
    with open(os.path.join(S, 'script.json'), 'w', encoding='utf-8') as f: json.dump(script, f)
    with open(os.path.join(S, 'scenes.js'), 'w', encoding='utf-8') as f: f.write(js)
    if onscreen is not None:
        os.makedirs(os.path.join(S, 'build'), exist_ok=True)
        with open(os.path.join(S, 'build', 'onscreen.json'), 'w', encoding='utf-8') as f: json.dump(onscreen, f)
    return S


def write_plan(base, job, angles):
    os.makedirs(os.path.join(base, job, 'shorts'), exist_ok=True)
    with open(os.path.join(base, job, 'shorts', 'plan.json'), 'w', encoding='utf-8') as f: json.dump({'job': job, 'angles': angles}, f)


ANGLES = [{'slug': 'accuracy', 'hook': '60.9 accuracy on the test split.', 'hook_claims': ['c1'], 'claims': ['c1', 'c2'], 'est_seconds': 50},
          {'slug': 'speed', 'hook': '15.4 seconds per image.', 'hook_claims': ['c3'], 'claims': ['c3', 'c4'], 'est_seconds': 50}]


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
        sents = [list(s) for s in SHORT_SENTS]; sents[1][2] = ['c99']
        make_short(self.base, 'p1', 'accuracy', sents)
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('claim c99 is not in p1/claims.json', out)

    def test_new_number_fails_in_strict_mode(self):
        sents = [list(s) for s in SHORT_SENTS]; sents[1][1] = 'The baseline reaches 59.2, which is 77.7 times better.'
        make_short(self.base, 'p1', 'accuracy', sents)
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('num 77.7', out)
        self.assertEqual(self.short(strict=False)[0], 0, 'a WARN only fails with --strict')

    def test_number_needs_its_own_sentence_claim(self):
        sents = [list(s) for s in SHORT_SENTS]; sents[2][2] = ['c4']; sents[3][2] = ['c4', 'c3']   # 15.4 is said in body.1, c3 is cited only in body.2
        make_short(self.base, 'p1', 'accuracy', sents)
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('15.4 is covered by a claim, but not by one whose used_in lists body.1', out)

    def test_hook_rules(self):
        sents = [list(s) for s in SHORT_SENTS]; sents[0][1] = 'A strong accuracy on the test split.'
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertIn('the first sentence has no number', self.short()[1])
        sents[0][1] = '59.2 accuracy on the test split.'
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertIn("hook number 59.2 is not in hook_claims ['c1']", self.short()[1])
        sents[0][1] = 'Did you know? 60.9 accuracy on the test split.'
        make_short(self.base, 'p1', 'accuracy', sents)
        self.assertIn('stock opener "did you know"', self.short()[1])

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

    def test_sentence_count_and_format(self):
        make_short(self.base, 'p1', 'accuracy', SHORT_SENTS[:3] + SHORT_SENTS[-1:])
        self.assertIn('4 sentences; a short has 6-9', self.short()[1])
        make_short(self.base, 'p1', 'accuracy', fmt={'w': 1920, 'h': 1080, 'fps': 30})
        self.assertIn('a short is 1080x1920 at 30 fps', self.short()[1])

    def test_hooks_do_not_overlap(self):
        make_short(self.base, 'p1', 'accuracy')
        speed = [('hook', '15.4 seconds per image.', ['c3'])] + [s for s in SHORT_SENTS[1:] if s[2] != ['c3']] + [('body', 'It reaches 60.9 accuracy on the test split.', ['c1'])]
        speed = [speed[0]] + [s for s in speed[1:] if s[0] != 'end'] + [SHORT_SENTS[-1]]
        make_short(self.base, 'p1', 'speed', speed, hook_claims=('c3',))
        self.assertEqual(self.short('speed')[0], 0, self.short('speed')[1])           # a different claim and number: fine
        make_short(self.base, 'p1', 'speed', SHORT_SENTS, hook_claims=('c1',))      # same hook as "accuracy"
        code, out = self.short('speed')
        self.assertEqual(code, 1)
        self.assertIn("hook overlaps with accuracy: both rest on claim ['c1']", out)
        self.assertIn("hook overlaps with accuracy: both open with ['60.9']", out)
        self.assertIn('differ from the plan', out)

    def test_at_most_three_shorts(self):
        for slug in ('accuracy', 'b', 'c', 'd'): make_short(self.base, 'p1', slug)
        self.assertIn('already has 3 shorts', self.short()[1])

    def test_slug_must_be_in_the_plan(self):
        make_short(self.base, 'p1', 'unplanned')
        self.assertIn('unplanned is not an angle of shorts/plan.json', self.short('unplanned')[1])

    def test_text_outside_the_safe_area_fails(self):
        make_short(self.base, 'p1', 'accuracy', onscreen={'items': [{'text': '60.9', 'scene': 'hook'}],
                                                      'violations': [{'text': 'too wide', 'scene': 'hook', 'over': 40, 'box': [0, 0, 1, 1]}]})
        code, out = self.short()
        self.assertEqual(code, 1); self.assertIn('"too wide" (hook) is drawn 40 px outside the safe area', out)

    def test_plan(self):
        before = sorted(os.path.join(d, f) for d, _, fs in os.walk(self.base) for f in fs)
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 0, out); self.assertIn('plan: 2 angles, FAIL 0', out)
        self.assertEqual(before, sorted(os.path.join(d, f) for d, _, fs in os.walk(self.base) for f in fs), 'checking a plan writes nothing')
        write_plan(self.base, 'p1', [ANGLES[0], {**ANGLES[1], 'hook': 'Also 60.9 accuracy, in 15.4 seconds.', 'hook_claims': ['c3', 'c1'], 'claims': ['c1', 'c3']}])
        code, out = self.run_py('check_short.py', '--plan', 'p1')
        self.assertEqual(code, 1); self.assertIn('hook overlaps with speed', out)
        write_plan(self.base, 'p1', [ANGLES[0]])
        self.assertIn('1 angles; a plan offers 2-3', self.run_py('check_short.py', '--plan', 'p1')[1])
        write_plan(self.base, 'p1', [ANGLES[0], {**ANGLES[1], 'est_seconds': 20, 'claims': ['c3', 'zz']}])
        out = self.run_py('check_short.py', '--plan', 'p1')[1]
        self.assertIn('est_seconds 20 is outside 45-60', out); self.assertIn('claim zz is not in p1/claims.json', out)

    def test_brief_lists_claims_and_hooks(self):
        make_short(self.base, 'p1', 'accuracy')
        code, out = self.run_py('check_short.py', '--brief', 'p1')
        self.assertEqual(code, 0, out)
        self.assertIn('c3 | quote | 15.4', out); self.assertIn('- accuracy: c1: 60.9 accuracy on the test split.', out)

    def test_verify_brief(self):
        S = make_short(self.base, 'p1', 'accuracy')
        code, out = self.run_py('check_short.py', '--verify-brief', 'p1/shorts/accuracy', 'abcdef012345')
        self.assertEqual(code, 0, out)
        with open(os.path.join(S, 'build', 'VERIFY_brief.md'), encoding='utf-8') as f: brief = f.read()
        self.assertIn('    inputs: abcdef012345', brief)
        self.assertIn('- full video a.0: Our method reaches 60.9 accuracy on the test split.', brief)
        self.assertIn('- short hook.0: 60.9 accuracy on the test split.', brief)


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
        env = {k: v for k, v in os.environ.items() if not k.startswith('P2V_')}
        r = subprocess.run([P2V, *args], capture_output=True, text=True, env=env)
        return r.returncode, r.stdout + r.stderr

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
