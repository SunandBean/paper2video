"""Writer-side checks, isolated from media and from the publication gates."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, mock_open, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import story  # noqa: E402


class Story(unittest.TestCase):
    def setUp(self):
        self.plan = dict(case='a cup', basis='demonstrated', problem='open.0', payoff='open.1',
                         mechanism='how.0', application='arm.0', limit='arm.1', payoff_claim='c1', application_claim='c3')
        self.s = {'lang': 'en', 'story': self.plan, 'scenes': [
            {'id': key, 's': [[t, t] for t in sentences]} for key, sentences in [
                ('open', ['The cup is out of reach.', 'A camera guides the arm.']),
                ('how', ['Compare possible moves.']), ('arm', ['The arm reaches the cup.', 'It needs a goal image.'])]]}
        self.c = {'claims': [dict(id=f'c{i}', kind='quote', quote='paper passage', used_in=[ref])
                             for i, ref in enumerate(story.sentences(self.s))]}
        self.time = [{'id': s['id'], 'start': i * 40, 'dur': 40, 'sents': [dict(start=k * 10, dur=8, sub=t[0])
                     for k, t in enumerate(s['s'])]} for i, s in enumerate(self.s['scenes'])]

    def run_story(self, timing=None):
        return story.inspect(self.s, self.c, timing)

    def test_clock(self):
        r = self.run_story(self.time)
        self.assertEqual([x['ref'] for x in r['opening']], ['open.0', 'open.1'])
        self.assertEqual(r['beats']['application']['end'], 88)
        self.assertEqual(r['notes'], [])
        self.assertTrue(r['editorial_only'])

    def test_late_point(self):
        self.time[0]['sents'][1]['dur'] = 20
        self.assertFalse(self.run_story(self.time)['notes'])
        self.time[0]['sents'][1]['dur'] = 21
        self.assertIn('finishes after 30s', self.run_story(self.time)['notes'][0])

    def test_non_english(self):
        self.s['lang'] = 'ko'
        self.assertEqual(self.run_story()['opening'], [])
        self.assertEqual(len(self.run_story(self.time)['opening']), 2)

    def test_estimate(self):
        self.assertIn('estimate', self.run_story()['timing'])

    def test_stale(self):
        for t in [self.time[::-1], self.time[:-1], [], self.time*2]:
            self.assertEqual(self.run_story(t)['timing'], 'stale')
        self.time[0]['sents'][0]['sub'] = 'Previous script.'
        self.assertEqual(self.run_story(self.time)['opening'], [])
        self.assertEqual(story.inspect(self.s, self.c, self.time, True)['timing'], 'stale')

    def test_scene_boundaries(self):
        for i, patch in [(0, {'dur': 1}), (2, {'dur': 17}), (2, {'dur': None}), (1, {'start': 39}),
                         (1, {'start': 41}), (0, {'start': False}), (2, {'dur': float('inf')})]:
            with self.subTest(i=i, patch=patch):
                t = self.time.copy()
                t[i] = dict(t[i], **patch)
                r = self.run_story(t)
                self.assertEqual(r['timing'], 'stale')
                self.assertFalse(r['opening'])
                self.assertIsNone(r['beats']['payoff']['end'])
        self.assertEqual(self.run_story(self.time + [dict(id='extra', start=120, dur=1, sents=[])])['timing'], 'stale')
        self.time[2]['dur'] = 18
        self.time[1]['start'] = 40.001
        self.assertEqual(self.run_story(self.time)['timing'], 'timing.json')

    def test_final_credits(self):
        before = self.run_story(self.time)
        estimate = self.run_story()
        for hold in (3, 5.25, 30):
            with self.subTest(hold=hold):
                self.s['scenes'].append(dict(id='credits', s=[], hold_seconds=hold))
                timed = self.time + [dict(id='credits', start=120, dur=hold, sents=[])]
                self.assertEqual(self.run_story(), estimate)
                self.assertEqual(self.run_story(timed), before)
                self.s['scenes'].pop()

    def test_legacy_narrated_credits(self):
        self.s['scenes'].append(dict(id='credits', s=[['Source.', 'Source.']]))
        timing = self.time + [dict(id='credits', start=120, dur=4, sents=[dict(start=0, dur=2, sub='Source.')])]
        self.assertEqual(self.run_story(timing)['timing'], 'timing.json')

    def test_invalid_credits(self):
        narrated = self.s['scenes'][0]
        credit = dict(id='credits', s=[], hold_seconds=5)
        bad = [[credit], [credit, narrated], [narrated, credit, credit],
               [dict(narrated, hold_seconds=5), credit], [dict(narrated, id='credits'), credit],
               [narrated, dict(credit, id='extra')], [narrated, dict(id='extra', s=[])],
               [narrated, dict(id='credits', s=[])], [narrated, dict(id='credits', hold_seconds=5)],
               [narrated, dict(credit, s=narrated['s'])],
               [narrated, dict(credit, s=None)]]
        bad.extend([narrated, dict(credit, hold_seconds=v)]
                   for v in (None, False, '5', 2.999, 30.001, float('nan'), float('inf')))
        for scenes in bad:
            with self.subTest(scenes=scenes), self.assertRaises(ValueError):
                story.sentences({'scenes': scenes})
        with self.assertRaises(ValueError):
            story.sentences({'scenes': [narrated, credit], 'format': {'w': 1080, 'h': 1920}})

    def test_stale_credits(self):
        credit = dict(id='credits', start=120, dur=5, sents=[])
        timed = self.time + [credit]
        self.assertEqual(self.run_story(timed)['timing'], 'stale')  # unexpected slate
        self.s['scenes'].append(dict(id='credits', s=[], hold_seconds=5))
        bad = [self.time, [], timed + [dict(credit, start=125)],
               [dict(credit, start=0)] + [dict(s, start=s['start'] + 5) for s in self.time],
               self.time + [dict(id='credits', start=120, dur=5)]]
        for change in [dict(id='extra'), dict(sents=None), dict(sents=[{}]), dict(sents={}),
                       dict(dur=5.001), dict(dur='5'), dict(dur=True), dict(dur=float('nan')),
                       dict(start=119), dict(start=121), dict(start=float('inf')), dict(start=False)]:
            bad.append(self.time + [dict(credit, **change)])
        for timing in bad:
            with self.subTest(timing=timing):
                result = self.run_story(timing)
                self.assertEqual(result['timing'], 'stale')
                self.assertFalse(result['opening'])
                self.assertIsNone(result['beats']['payoff']['end'])
        self.s['scenes'][-1]['hold_seconds'] = 6
        self.assertEqual(self.run_story(timed)['timing'], 'stale')

    def test_tts_pause_before_credits(self):
        import tts
        # Exercise the silent engine in memory, without a model, NumPy or job files.
        for count, credits, tails in [(1, True, [1.0]), (1, False, [1.6]),
                                      (3, True, [1.6, 0.9, 1.0]), (3, False, [1.6, 0.9, 3.5])]:
            with self.subTest(count=count, credits=credits):
                scenes = self.s['scenes'][:count]
                if credits:
                    scenes.append(dict(id='credits', s=[], hold_seconds=5.00051))
                script = {'scenes': scenes}
                numpy = MagicMock()
                numpy.zeros.side_effect = lambda size, dtype: range(size)
                with patch.dict(sys.modules, numpy=numpy), patch.object(tts, 'np'), \
                        patch.object(sys, 'argv', ['tts', 'job', '--engine', 'silent']), \
                        patch.object(tts, 'open', mock_open(read_data=json.dumps(script)), create=True), \
                        patch.object(tts, 'os'), patch.object(tts, 'wave'), \
                        patch.object(tts.json, 'dump') as dump, patch.object(sys, 'stdout', io.StringIO()):
                    tts.main()
                pcm = numpy.concatenate.call_args[0][0]
                self.assertEqual(len(pcm[-2 if credits else -1]), int(tails[-1] * tts.SR))
                timing = dump.call_args[0][0]
                self.assertEqual(story.inspect(script, {'claims': []}, timing)['timing'], 'timing.json')
                for scene, tail in zip(timing, tails):
                    last = scene['sents'][-1]
                    # Scene and sentence times round independently to milliseconds.
                    self.assertAlmostEqual(scene['dur'] - last['start'] - last['dur'], tail, delta=.002)

    def test_nonfinite(self):
        self.time[0]['sents'][0]['dur'] = float('nan')
        self.assertEqual(self.run_story(self.time)['timing'], 'stale')

    def test_legacy(self):
        del self.s['story']
        self.assertTrue(self.run_story()['opening'])
        self.assertEqual(self.run_story()['beats'], {})

    def test_broken_refs(self):
        for role in story.ROLES:
            old = self.plan[role]
            self.plan[role] = 'missing.0'
            with self.assertRaisesRegex(ValueError, role): self.run_story()
            self.plan[role] = old

    def test_misplaced_claim(self):
        self.plan['application_claim'] = 'c2'
        with self.assertRaisesRegex(ValueError, 'used_in'): self.run_story()

    def test_illustration_needs_label(self):
        self.plan['basis'] = 'illustrative'
        with self.assertRaisesRegex(ValueError, 'opinion'): self.run_story()
        self.c['claims'][3]['kind'] = 'opinion'
        with self.assertRaisesRegex(ValueError, 'label'): self.run_story()
        self.c['claims'][3]['on_screen_label'] = 'illustration'
        self.assertEqual(self.run_story()['basis'], 'illustrative')
        self.plan['basis'] = 'demonstrated'
        with self.assertRaisesRegex(ValueError, 'evidence'): self.run_story()

    def test_no_opinion_as_payoff(self):
        self.c['claims'][1]['kind'] = 'opinion'
        with self.assertRaisesRegex(ValueError, 'payoff'): self.run_story()

    def test_proposal_needs_quote(self):
        self.plan['basis'] = 'proposed'
        self.assertEqual(self.run_story()['basis'], 'proposed')
        self.c['claims'][3].update(kind='table', table='A', row='model', values=['2'])
        with self.assertRaisesRegex(ValueError, 'proposal'): self.run_story()
        self.plan['basis'] = 'demonstrated'
        self.assertEqual(self.run_story()['basis'], 'demonstrated')

    def test_load(self):
        self.s['scenes'][1]['s'] = [['2, 4, 8', 'Two, four, eight.']]
        self.assertEqual(self.run_story()['numbers']['how'], 3)
        self.assertIn('how.0', self.run_story()['notes'][0])

    def test_malformed_table_evidence(self):
        for idx, role in [(1, 'payoff'), (3, 'application')]:
            claim = self.c['claims'][idx]
            claim.update(kind='table', table='Table 1', row='Model')
            for values in [None, True, '2', [], {}, [''], ['2', '  '], ['\u00ad'], [None], [False], [[]], [float('nan')]]:
                with self.subTest(role=role, values=values), self.assertRaisesRegex(ValueError, role):
                    claim['values'] = values
                    self.run_story()
            claim['values'] = [0, 0.5, '2']
            self.assertEqual(self.run_story()['notes'], [])

    def test_selected_claim_and_voice(self):
        self.c['claims'].append(dict(self.c['claims'][3], id='other'))
        self.s['scenes'][0]['s'][1][1] = 'A camera does not guide the arm.'
        r = self.run_story(self.time)
        self.assertEqual(r['opening'][1]['tts_text'], self.s['scenes'][0]['s'][1][1])
        self.assertEqual(r['beats']['payoff']['tts_text'], r['opening'][1]['tts_text'])
        self.assertEqual(r['beats']['payoff']['selected_claim'], 'c1')
        self.assertEqual(r['beats']['application']['selected_claim'], 'c3')
        self.plan['application_claim'] = 'other'
        beat = self.run_story()['beats']['application']
        self.assertEqual(beat['selected_claim'], 'other')
        self.assertEqual(beat['claims'], ['c3', 'other'])

    def test_listening_load_is_not_claim_coverage(self):
        from check_claims import spoken_numbers
        self.assertEqual(spoken_numbers('Zero percent, one percent, two percent.'), ['2'])
        for voice in ['Zero percent, one percent, two percent.', '0%, 1%, 2%.', 'One, one, one.',
                      'Ten and twenty and thirty.', 'One hundred and two, forty-seven, zero point five.']:
            with self.subTest(voice=voice):
                self.s['scenes'][1]['s'][0][1] = voice
                r = self.run_story()
                self.assertEqual(r['numbers']['how'], 3)
                self.assertIn('3 spoken number cues', r['notes'][0])

    def test_cli_null_timing_and_plain_report(self):
        with tempfile.TemporaryDirectory() as d:
            job = Path(d)/'arm'
            (job/'build').mkdir(parents=True)
            self.s['scenes'][0]['s'][1][1] = 'A camera does not guide the arm.'
            for name, value in [('script', self.s), ('claims', self.c)]:
                (job/(name+'.json')).write_text(json.dumps(value))
            def run():
                return subprocess.run([str(ROOT/'p2v'), 'story', 'arm'], capture_output=True, text=True,
                                      env={**os.environ, 'P2V_JOBS': d})
            r = run()
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('TTS: A camera does not guide the arm.', r.stdout)
            self.assertIn('selected: c1', r.stdout)
            self.assertIn('selected: c3', r.stdout)
            (job/'build'/'timing.json').write_text('null')
            r = run()
            self.assertEqual(r.returncode, 2)
            self.assertIn('timing.json', r.stderr)
            self.assertFalse(r.stdout)

    def test_cli_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            job = Path(d)/'arm'
            job.mkdir()
            for name, value in [('script', self.s), ('claims', self.c)]:
                (job/(name+'.json')).write_text(json.dumps(value))
            before = {p:p.read_bytes() for p in job.iterdir()}
            def run(ref):
                return subprocess.run([str(ROOT/'p2v'), 'story', ref, '--json'], capture_output=True, text=True,
                                      env={**os.environ, 'P2V_JOBS': d})
            r = run('arm')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(json.loads(r.stdout)['editorial_only'])
            self.assertEqual(run('../arm').returncode, 2)
            self.assertEqual(run('missing').returncode, 2)
            self.assertEqual(before, {p:p.read_bytes() for p in job.iterdir()})


if __name__ == '__main__':
    unittest.main()
