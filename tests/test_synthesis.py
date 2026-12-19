"""Local-only multi-paper regression tests. The example is fictional; no downloads."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import synthesis  # noqa: E402
from check_claims import check  # noqa: E402


class Synthesis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root/'story'
        self.out = self.root/'jobs'/'example'
        shutil.copytree(ROOT/'templates/synthesis', self.src)
        self.manifest = self.src/'synthesis.json'
        self.base = json.loads(self.manifest.read_text())

    def cli(self, *args, ok=True):
        p = subprocess.run([str(ROOT/'p2v'), 'synthesis', *args, '--json'], cwd=self.root,
                           env=dict(os.environ, P2V_REMOTE='not-used', PYTHONDONTWRITEBYTECODE='1'),
                           capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 0 if ok else 1, p.stderr + p.stdout)
        result = json.loads(p.stdout)
        self.assertIs(result['ok'], ok)
        return result

    def modify(self, path, value):
        m = copy.deepcopy(self.base)
        target = m
        for k in path[:-1]:
            target = target[k]
        target[path[-1]] = value
        self.manifest.write_text(json.dumps(m))

    def reject(self, changes):
        for path, value, error in changes:
            with self.subTest(path=path, value=value):
                self.modify(path, value)
                with self.assertRaisesRegex(ValueError, error):
                    synthesis.compile_folder(self.src)

    def test_cli_and_gate_inputs(self):
        before = {p: p.read_bytes() for p in self.src.iterdir()}
        self.assertEqual(self.cli(self.src)['sentences'], 3)
        self.assertEqual(before, {p: p.read_bytes() for p in self.src.iterdir()})
        self.assertFalse(self.out.exists())
        result = self.cli(self.src, '--out', self.out)
        self.assertFalse(result['verified'])
        self.assertEqual(self.cli(self.out)['papers'], 2)
        for name in ('VERIFY.md', 'REVIEW.md', 'scenes.js', 'build'):
            self.assertFalse((self.out/name).exists())
        read = lambda file: json.loads((self.out/file).read_text())
        script, claims, sources = map(read, ['script.json', 'claims.json', 'sources.json'])
        self.assertEqual(claims['schema'], 2)
        self.assertEqual(set(claims['allow_numbers']), {'2301.00001v1', '2401.00002v2', 'CC BY 4.0', 'Apache-2.0'})
        self.assertEqual(claims['claims'][0]['used_in'], ['intro.1', 'change.0'])
        self.assertEqual(sources[-1], dict(ref='change.0', **self.base['scenes'][1]['s'][0]))
        self.assertEqual(script['scenes'][-1]['s'][0], [sources[-1]['sub'], sources[-1]['voice']])
        self.assertEqual(len(read('credits.json')), 2)
        for paper in self.base['papers']:
            for field in ('byline', 'version', 'title', 'license', 'license_url'):
                self.assertIn(paper[field], (self.out/'CREDITS.md').read_text())
        rows = check(str(self.out), (self.out/'paper/paper.txt').read_text(), claims, script)
        self.assertFalse([r for r in rows if r[0] in ('FAIL', 'WARN')], rows)

    def test_write_safety(self):
        self.modify(('claims', 0, 'quote'), 'bad quote')
        self.assertIn('quote', self.cli(self.src, '--out', self.out, ok=False)['error'])
        self.assertFalse(self.out.exists())
        self.manifest.write_text(json.dumps(self.base))
        self.out.mkdir(parents=True)
        link = self.root/'link'
        link.symlink_to(self.out, target_is_directory=True)
        self.cli(self.src, '--out', link, ok=False)
        self.assertFalse(list(self.out.iterdir()))
        self.cli(self.src, '--out', self.out)
        self.assertIn('empty', self.cli(self.src, '--out', self.out, ok=False)['error'])
        self.cli(self.out)

    def test_papers(self):
        self.reject([(('schema',), True, 'schema'), (('papers',), self.base['papers'][:1], 'two papers'),
                     (('papers', 0, 'sha256'), '0'*64, 'sha256'), (('papers', 0, 'version'), 'latest', 'version'),
                     (('papers', 0, 'version'), '2301.00001v2', 'stamp'),
                     (('papers', 1, 'version'), '2301.00001v2', 'distinct'),
                     (('papers', 0, 'path'), '../story/A.txt', 'relative'),
                     (('papers', 0, 'path'), str(self.src/'A.txt'), 'relative'),
                     (('papers', 0, 'byline'), '   ', 'byline'), (('papers', 0, 'license_url'), 'x', 'license'),
                     (('papers', 1, 'license'), 'CC0 1.0', 'license'), (('papers', 0, 'aliases'), ['87%'], 'alias')])
        (self.src/'link').symlink_to(self.src/'A.txt')
        self.reject([(('papers', 0, 'path'), 'link', 'symbolic')])

    def test_quotes_and_numbers(self):
        self.reject([(('claims', 0, 'paper'), 'B', 'quote'), (('claims', 0, 'paper'), 'missing', 'unknown'),
                     (('claims', 0, 'from'), True, 'range'), (('claims', 1, 'to'), 900, 'range'),
                     (('claims', 0, 'id'), 'B-rate', 'duplicate'), (('claims', 1, 'quote'), '70%', 'quote'),
                     (('claims', 0, 'numbers'), ['6%'], 'not in'), (('claims', 0, 'numbers'), ['60'], 'not in'),
                     (('claims', 0, 'numbers'), [60], 'text'), (('claims', 0, 'claim'), 'It was 70%.', 'unsupported'),
                     (('claims', 0, 'claim'), 'It was -60%.', 'unsupported'), (('claims', 0, 'claim'), '60.5%', 'unsupported'),
                     (('claims', 0, 'claim'), 'Ninety hours.', 'unsupported')])

    def test_relations(self):
        self.reject([(('relations', 0, 'kind'), 'rumor', 'kind'), (('relations', 0, 'refs'), ['A-rate'], 'endpoint'),
                     (('relations', 0, 'refs'), ['extension'], 'claim ids'),
                     (('relations', 0, 'phrase'), 'Invented documentation', 'phrase'),
                     (('relations', 0, 'from'), 'B', 'endpoint'), (('relations', 0, 'evidence'), 'A-rate', 'target'),
                     (('relations', 0, 'text'), 'Gain of 10%.', 'unsupported'),
                     (('scenes', 1, 's', 0, 'refs'), ['B-rate'], 'cross-paper')])
        for kind in ('synthesis', 'lineage'):
            rel = dict(self.base['relations'][0], kind=kind)
            del rel['phrase'], rel['evidence']
            self.modify(('relations', 0), rel)
            files, _ = synthesis.compile_folder(self.src)
            self.assertEqual(files['claims.json']['synthesis']['relations'][0]['kind'], kind)

    def test_script_and_art(self):
        sentence = ('scenes', 0, 's', 1)
        visual = ('scenes', 0, 'visual')
        self.reject([(sentence+('refs',), ['SYNTHESIS'], 'evidence'), (sentence+('refs',), [], 'refs'),
                     (sentence+('refs',), ['missing'], 'unknown'), (sentence+('refs',), ['B-rate'], 'unsupported'),
                     (sentence+('sub',), '70%', 'unsupported'), (sentence+('voice',), 'Seventy percent.', 'unsupported'),
                     (sentence+('voice',), '70%', 'unsupported'), (sentence+('voice',), None, 'voice'),
                     (visual+('kind',), 'paper-figure', 'original'), (visual+('onscreen',), ['one percent'], 'unsupported'),
                     (('scenes', 1, 's', 0, 'voice'), 'Sixty percent.', 'differs'), (visual+('description',), 'Draw 9%.', 'unsupported'),
                     (visual+('refs',), ['ILLUSTRATION'], 'unsupported'), (visual+('onscreen',), ['70%'], 'unsupported'),
                     (('scenes', 1, 'id'), 'intro', 'duplicate'), (('tts', 'speed'), False, 'speed')])

    def test_final_credit_slate(self):
        refs = [c['id'] for c in self.base['claims']]
        old = self.base['scenes'][-1]['visual']['onscreen']
        self.base['scenes'][-1]['visual']['onscreen'] = old[:1]
        self.base['scenes'].append(dict(id='credits', s=[], hold_seconds=9,
             visual=dict(kind='original', description='Paper credits', refs=refs, onscreen=old[1:])))
        self.manifest.write_text(json.dumps(self.base))
        files, stats = synthesis.compile_folder(self.src)
        self.assertEqual(stats['sentences'], 3)
        self.assertEqual(files['script.json']['scenes'][-1], dict(id='credits', s=[], hold_seconds=9))
        self.reject([(('scenes', 2, 'hold_seconds'), t, 'silent credits') for t in (False, 0, 31, '3')])
        self.reject([(('scenes', 2, 'visual', 'refs'), [refs[0]], 'every paper'),
                     (('scenes', 0, 'hold_seconds'), 5, 'silent credits')])

    def test_missing_credit_in_capture(self):
        refs = [c['id'] for c in self.base['claims']]
        old = self.base['scenes'][-1]['visual']['onscreen']
        self.base['scenes'][-1]['visual']['onscreen'] = old[:1]
        self.base['scenes'].append(dict(id='credits', s=[], hold_seconds=9,
             visual=dict(kind='original', description='Paper credits', refs=refs, onscreen=old[1:])))
        self.manifest.write_text(json.dumps(self.base))
        files, _ = synthesis.compile_folder(self.src)
        synthesis.write_job(self.out, files)
        (self.out/'build').mkdir()
        labels = [dict(scene='credits', text=p['byline']+' / '+p['version']+' / '+p['license']) for p in self.base['papers']]
        path = self.out/'build'/'onscreen.json'
        path.write_text(json.dumps(dict(items=labels)))
        self.assertEqual(synthesis.compile_folder(self.out)[1]['captured'], 2)
        path.write_text(json.dumps(dict(items=labels[:1])))
        with self.assertRaisesRegex(ValueError, 'credit line'):
            synthesis.compile_folder(self.out)

    def test_exact_integer_scales(self):
        self.assertEqual(synthesis.scaled_values('over 1 million hours and 4 thousand examples'), {'1000000', '4000'})
        for s in ('1.5 million', '-4 thousand', 'x3 billion', '40 thousandths'):
            self.assertEqual(synthesis.scaled_values(s), set())

    def test_credit_labels_are_literal(self):
        path = ('scenes', 1, 'visual', 'onscreen')
        self.modify(path, ['B. Example / 2401.00002v2 / CC BY 4.0', 'Narration: Kokoro (Apache-2.0)'])
        synthesis.compile_folder(self.src)
        self.reject([(path, ['B. Example / 2401.00002v1'], 'unsupported'),
                     (path, ['B. Example / CC BY 3.0'], 'unsupported'),
                     (path, ['Accuracy: 4.0'], 'unsupported')])

    def test_export_drift_and_actual_capture(self):
        files, _ = synthesis.compile_folder(self.src)
        synthesis.write_job(self.out, files)
        build = self.out/'build'
        build.mkdir()
        capture = build/'onscreen.json'
        labels = [dict(scene='change', text=t) for t in self.base['scenes'][-1]['visual']['onscreen']]
        capture.write_text(json.dumps({'items': labels+[dict(scene='intro', text='60%')]}))
        self.assertEqual(synthesis.compile_folder(self.out)[1]['captured'], len(labels)+1)
        capture.write_text(json.dumps({'items': [dict(scene='intro', text='70%')]}))
        with self.assertRaisesRegex(ValueError, 'intro.capture'):
            synthesis.compile_folder(self.out)
        os.utime(capture, (5, 5))
        with self.assertRaisesRegex(ValueError, 'stale build'):
            synthesis.compile_folder(self.out)
        (self.out/'sources.json').write_text('[]')
        with self.assertRaisesRegex(ValueError, 'sources.json'):
            synthesis.compile_folder(self.out)

    def test_credits_strict_and_scoped(self):
        for engine, voice in [('kokoro', 'Kokoro af_heart (Apache-2.0)'), ('supertonic', 'Supertonic 3 F1 (OpenRAIL-M)')]:
            with self.subTest(engine=engine):
                self.base['tts'] = {'engine': engine}
                labels = self.base['scenes'][-1]['visual']['onscreen']
                labels[-2] = 'Narration: '+voice
                self.manifest.write_text(json.dumps(self.base))
                files, _ = synthesis.compile_folder(self.src)
                out = self.out.parent/engine
                synthesis.write_job(out, files)
                js = out/'scenes.js'
                js.write_text('const credits = '+json.dumps(labels)+';')
                (out/'build').mkdir()
                gate = files['claims.json']
                gate['settings'] = {'A: bench': {'paper': 'A', 'quote': self.base['claims'][0]['quote'], 'conditions': ['bench']},
                                    'B: bench': {'paper': 'B', 'quote': self.base['claims'][1]['quote'], 'conditions': ['bench']}}
                for c in gate['claims']:
                    c['benchmark'] = c['paper']+': bench'
                (out/'claims.json').write_text(json.dumps(gate))
                def capture(rows):
                    items = [dict(scene='change', text=t) for t in rows]
                    items.append(dict(scene='intro', text='Bench: 60%'))
                    (out/'build/onscreen.json').write_text(json.dumps(dict(items=items)))
                capture(labels)
                synthesis.preflight(out)
                p = subprocess.run([sys.executable, '-B', str(ROOT/'scripts/check_claims.py'), engine, '--strict'],
                                   env=dict(os.environ, P2V_JOBS=str(out.parent)), capture_output=True, text=True, timeout=15)
                self.assertEqual(p.returncode, 0, p.stdout+p.stderr)
                for wrong in [labels[-2:], labels[2:], [t.replace('A. Example', 'B. Example') for t in labels],
                              [t.replace('v2', 'v3') for t in labels], [t.replace('BY 4.0', 'BY 3.0') for t in labels],
                              labels+['Accuracy: 4.0'], labels+['Accuracy: 2%']]:
                    capture(wrong)
                    with self.assertRaises(ValueError):
                        synthesis.preflight(out)
                js.write_text('const label = `Bench: ${v.toFixed(2)}%`;')
                capture(labels)
                synthesis.preflight(out)
                for delim in ("'", '"', '`'):
                    js.write_text(f'const stray = {delim}Accuracy: 4.0{delim};')
                    capture(labels)
                    with self.assertRaisesRegex(ValueError, 'attribution number'):
                        synthesis.preflight(out)

    def test_narration_cannot_borrow_credit_numbers(self):
        for engine, value in [('kokoro', 'two'), ('supertonic', 'three'), ('kokoro', 'four')]:
            with self.subTest(engine=engine, value=value):
                m = copy.deepcopy(self.base)
                m['tts'] = {'engine': engine}
                m['scenes'][-1]['visual']['onscreen'] = ['Bench: 70%']
                m['scenes'][0]['s'][0]['voice'] = f'Imagine a sensor responding in {value} milliseconds.'
                self.manifest.write_text(json.dumps(m))
                with self.assertRaisesRegex(ValueError, 'unsupported attribution'):
                    synthesis.compile_folder(self.src)

    def test_settings_ownership_and_missing_packet(self):
        files, _ = synthesis.compile_folder(self.src)
        synthesis.write_job(self.out, files)
        gate = files['claims.json']
        gate['settings'] = {'A: bench': dict(paper='A', quote=self.base['claims'][1]['quote'], conditions=['bench'])}
        gate['claims'][0]['benchmark'] = 'A: bench'
        path = self.out/'claims.json'
        path.write_text(json.dumps(gate))
        with self.assertRaisesRegex(ValueError, 'owning paper'):
            synthesis.compile_folder(self.out)
        gate['settings']['A: bench']['quote'] = self.base['claims'][0]['quote']
        gate['claims'][1]['benchmark'] = 'A: bench'
        path.write_text(json.dumps(gate))
        with self.assertRaisesRegex(ValueError, 'claim paper'):
            synthesis.compile_folder(self.out)
        incomplete = self.root/'partial'
        incomplete.mkdir()
        shutil.copy(path, incomplete/'claims.json')
        with self.assertRaisesRegex(ValueError, 'missing synthesis'):
            synthesis.preflight(incomplete)

    def test_duplicate_fields_and_tampering(self):
        self.manifest.write_text('{"schema":1,"schema":1}')
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            synthesis.compile_folder(self.src)
        paper = self.src/'A.txt'
        data = paper.read_bytes().replace(b'60%', b'61%')
        paper.write_bytes(data)
        self.modify(('papers', 0, 'sha256'), hashlib.sha256(data).hexdigest())
        with self.assertRaisesRegex(ValueError, 'quote mismatch'):
            synthesis.compile_folder(self.src)


if __name__ == '__main__':
    unittest.main()
