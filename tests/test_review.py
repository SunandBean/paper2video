#!/usr/bin/env python3
"""Regression tests for verification and second review (scripts/rules.py, scripts/review.py). Standard library only.

    python3 tests/test_review.py        (or: ./p2v test)
"""
import json, os, shutil, stat, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import rules  # noqa: E402

PAPER = ('Our method reaches 60.9 accuracy on the ImageNet validation set with the base model, the best among compared methods.\n'
         'Table 2: Main results.\nOurs     60.9    41.2\nBaseline   55.0   39.0\n'
         'The error drops to 12.5 under the low-batch setting.\n')
END = [{'text': 'Paper license: CC BY 4.0', 'scene': 'end'}, {'text': 'Not affiliated with the authors', 'scene': 'end'},
       {'text': 'Narration: Kokoro af_heart (Apache-2.0)', 'scene': 'end'}]


def make_job(base, name, scenes, claims, schema=2, onscreen=None, js='export const a = () => ({});\n', settings={}):
    J = os.path.join(base, name)
    os.makedirs(os.path.join(J, 'paper')); os.makedirs(os.path.join(J, 'build'))
    w = lambda f, s: open(os.path.join(J, f), 'w', encoding='utf-8').write(s)
    w('paper/paper.txt', '=== page 1 ===\n' + PAPER)
    w('paper/meta.json', json.dumps({'license': 'CC BY 4.0', 'title': 'T'}))
    w('script.json', json.dumps({'lang': 'en', 'scenes': scenes}))
    doc = {'claims': claims, 'allow_numbers': {'4.0': 'license version', '2.0': 'license version'}}
    if schema: doc['schema'] = schema
    if settings is not None: doc['settings'] = settings
    w('claims.json', json.dumps(doc)); w('scenes.js', js); w('BRIEF.md', '# BRIEF: j\n\n## 0. License\n- Paper license: CC BY 4.0\n')
    if onscreen is not None:
        w('build/onscreen.json', json.dumps({'items': onscreen})); w('build/preview_01.jpg', 'x'); w('build/timing.json', '[]')
    return J


def run(base, *args, env=None):
    e = {**{k: v for k, v in os.environ.items() if not k.startswith('P2V_')}, 'P2V_JOBS': base, 'P2V_HOME': base, **(env or {})}
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'review.py'), *args], env=e, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def check(base, name):
    e = {**{k: v for k, v in os.environ.items() if not k.startswith('P2V_')}, 'P2V_JOBS': base}
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'check_claims.py'), name], env=e, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def digest(base, name):
    e = {**os.environ, 'P2V_JOBS': base}
    return subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import review; print(review.digest(sys.argv[2]))',
                           os.path.join(ROOT, 'scripts'), os.path.join(base, name)], env=e, capture_output=True, text=True).stdout.strip()


SCENES = [{'id': 'a', 's': [['Accuracy reaches 60.9 on ImageNet validation with the base model.', 'Accuracy reaches 60.9 on ImageNet validation with the base model.']]},
          {'id': 'end', 's': [['Thanks for watching.', 'Thanks for watching.']]}]
CLAIM = {'id': 'c1', 'kind': 'quote', 'text': 'accuracy 60.9', 'quote': 'Our method reaches 60.9 accuracy on the ImageNet validation set', 'used_in': ['a.0'],
         'conditions': ['ImageNet validation', 'base model']}


class Conditions(unittest.TestCase):
    def test_present(self):
        self.assertTrue(rules.condition_present('ImageNet validation', 'on the ImageNet validation set'))
        self.assertTrue(rules.condition_present('zero-shot|without fine-tuning', 'scored 40 without any fine-tuning'.replace('any ', '')))
        self.assertTrue(rules.condition_present('compared methods', 'among the methods compared'))
        self.assertFalse(rules.condition_present('low batch', 'at any batch size it wins'))
        self.assertFalse(rules.condition_present('86M base predictor', 'the pretrained model beats training from scratch'))

    def test_clean_job(self):
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', SCENES, [CLAIM], onscreen=END)
            code, out = check(d, 'j')
            self.assertEqual(code, 0, out); self.assertIn('FAIL 0  WARN 0', out)

    def test_missing_field_and_absent_condition(self):
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', SCENES, [{k: v for k, v in CLAIM.items() if k != 'conditions'}], onscreen=END)
            _, out = check(d, 'j'); self.assertIn('has no "conditions"', out); self.assertIn('WARN 1', out)
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', SCENES, [{**CLAIM, 'conditions': ['ImageNet validation', 'low batch']}], onscreen=END)
            _, out = check(d, 'j'); self.assertIn('condition "low batch" of c1', out); self.assertIn('WARN 1', out)
        with tempfile.TemporaryDirectory() as d:      # the condition may be drawn in the scene instead of spoken
            make_job(d, 'j', SCENES, [{**CLAIM, 'conditions': ['ImageNet validation', 'low batch']}], onscreen=END + [{'text': 'low batch setting', 'scene': 'a'}])
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)

    def test_before_preview_and_old_schema(self):
        with tempfile.TemporaryDirectory() as d:      # no onscreen.json yet: what the scene draws is not known, nothing is reported
            make_job(d, 'j', SCENES, [{**CLAIM, 'conditions': ['low batch']}])
            _, out = check(d, 'j'); self.assertNotIn('condition "low batch"', out)
        with tempfile.TemporaryDirectory() as d:      # a job made before the schema: no WARN, one row to rule on
            make_job(d, 'j', SCENES, [{k: v for k, v in CLAIM.items() if k != 'conditions'}], schema=None, onscreen=[])
            code, out = check(d, 'j'); self.assertEqual(code, 0); self.assertIn('FAIL 0  WARN 0', out); self.assertIn('to rule on', out)

    def test_end_card(self):
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', SCENES, [CLAIM], onscreen=END[:1])
            _, out = check(d, 'j'); self.assertIn('not affiliated', out); self.assertIn('narration voice', out); self.assertIn('WARN 2', out)

    def test_result_without_a_number(self):
        """"Larger models score higher" was measured on two tasks: the condition travels with the claim, not only with a number."""
        scenes = [SCENES[0], {'id': 'b', 's': [['Larger models score higher.', 'Larger models score higher.']]}, SCENES[1]]
        res = {'id': 'c2', 'kind': 'quote', 'text': 'larger models score higher', 'quote': 'Our method reaches 60.9 accuracy', 'used_in': ['b.0'],
               'conditions': ['low batch']}
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', scenes, [CLAIM, res], onscreen=END)
            _, out = check(d, 'j'); self.assertIn('condition "low batch" of c2', out); self.assertIn('WARN 1', out)
        with tempfile.TemporaryDirectory() as d:      # drawn once in its scene is enough
            make_job(d, 'j', scenes, [CLAIM, res], onscreen=END + [{'text': 'low-batch setting', 'scene': 'b'}])
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
        with tempfile.TemporaryDirectory() as d:      # a claim the video uses lists its conditions, [] when there are none
            make_job(d, 'j', scenes, [CLAIM, {k: v for k, v in res.items() if k != 'conditions'}], onscreen=END)
            _, out = check(d, 'j'); self.assertIn('1 claim(s) the video uses list no "conditions": c2', out); self.assertIn('WARN 1', out)
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', scenes, [CLAIM, {**res, 'conditions': []}], onscreen=END)
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)

    def test_title_card_name(self):
        """A title card that shortens the method's name ("Dreamer" for DreamerV3) names a family of methods, not this paper."""
        js = lambda t: (f"export const title = () => titleCard({{ title: '{t}', subtitle: 'Mastering Diverse Domains through World Models',\n"
                        "  art: (ctx, box, t, a) => { ctx.fillRect(box.x, box.y, 10, 10); } });\n")
        def job(d, t):
            J = make_job(d, 'j', SCENES, [CLAIM], onscreen=END, js=js(t))
            open(os.path.join(J, 'paper', 'paper.txt'), 'a', encoding='utf-8').write('Abstract\nWe present DreamerV3, a general algorithm.\n')
            open(os.path.join(J, 'paper', 'meta.json'), 'w', encoding='utf-8').write(json.dumps({'license': 'CC BY 4.0', 'title': 'Mastering Diverse Domains through World Models'}))
        with tempfile.TemporaryDirectory() as d:
            job(d, 'Dreamer')
            _, out = check(d, 'j'); self.assertIn('the title card says "Dreamer", but the abstract names the method "DreamerV3"', out); self.assertIn('WARN 1', out)
        for ok in ('DreamerV3', 'Mastering Diverse Domains'):
            with tempfile.TemporaryDirectory() as d:
                job(d, ok)
                _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out, ok)
        self.assertFalse(rules.name_like('Visual')); self.assertTrue(rules.name_like('TD-MPC2')); self.assertTrue(rules.name_like('MolmoAct'))

    def test_reveal_order(self):
        """A piece of a picture built step by step that shows up a sentence before the narration names it is a row to rule on;
        a chart that comes in whole, the title card and a caption's short last line are not."""
        scenes = [{'id': 'title', 's': [['DreamerV3.', 'DreamerV3.']]},
                  {'id': 'm', 's': [['It trains three networks.', 'It trains three networks.'], ['The encoder reads each frame.', 'The encoder reads each frame.'],
                                    ['The critic scores the paths.', 'The critic scores the paths.']]},
                  {'id': 'end', 's': [['Thanks for watching.', 'Thanks for watching.']]}]
        timing = [{'id': 'title', 'start': 0, 'dur': 3, 'sents': [{'start': .5, 'dur': 2}]},
                  {'id': 'm', 'start': 3, 'dur': 12, 'sents': [{'start': .5, 'dur': 3}, {'start': 4, 'dur': 3}, {'start': 8, 'dur': 3}]},
                  {'id': 'end', 'start': 15, 'dur': 4, 'sents': [{'start': .5, 'dur': 2}]}]
        on = [{'text': 'DreamerV3', 'scene': 'title', 't': .2}, {'text': 'Encoder', 'scene': 'm', 't': .1}, {'text': 'networks.', 'scene': 'm', 't': .5},
              {'text': 'Critic', 'scene': 'm', 't': 8.1}] + [{**e, 't': .5} for e in END]
        with tempfile.TemporaryDirectory() as d:
            J = make_job(d, 'j', scenes, [], onscreen=on)
            open(os.path.join(J, 'build', 'timing.json'), 'w').write(json.dumps(timing))
            sc = json.load(open(os.path.join(J, 'script.json')))
            self.assertEqual(rules.reveal_gaps(J, sc), [('m', 'Encoder', 0, 1)])
            rows = [r for r in rules.rule_rows(J, {'claims': []}, sc) if r['rule'] == 'reveal']
            self.assertEqual(len(rows), 1); self.assertIn('first said in m.1', rows[0]['ask'])
            # the same label in a chart that comes in whole with five other rows: walked through, not ahead
            whole = on + [{'text': f'row {c}', 'scene': 'm', 't': .1} for c in 'abcd']
            open(os.path.join(J, 'build', 'onscreen.json'), 'w').write(json.dumps({'items': whole}))
            self.assertEqual(rules.reveal_gaps(J, sc), [])
            # a preview made before times were recorded: nothing is known
            open(os.path.join(J, 'build', 'onscreen.json'), 'w').write(json.dumps({'items': [{k: v for k, v in i.items() if k != 't'} for i in on]}))
            self.assertIsNone(rules.reveal_gaps(J, sc))

    def test_title_card_picture(self):
        """The title card carries one drawn picture of the paper's idea; a bare title or an empty `art` is a WARN."""
        for js, warn in (("export const title = () => titleCard({ title: 'T', subtitle: 'about (it)' });\n", 'has no picture'),
                         ("export const title = () => titleCard({ title: 'T', art: (ctx, box, t, a) => {} });\n", 'draws nothing'),
                         ("export const title = () => titleCard({ title: 'T', art: (ctx, box, t, a) => { draw(ctx, ')'); } });\n", None)):
            with tempfile.TemporaryDirectory() as d:
                make_job(d, 'j', SCENES, [CLAIM], onscreen=END, js=js)
                _, out = check(d, 'j')
                if warn: self.assertIn(warn, out); self.assertIn('WARN 1', out)
                else: self.assertIn('FAIL 0  WARN 0', out)
        with tempfile.TemporaryDirectory() as d:      # step 5, before any scene is written: the starter title card is not judged yet
            make_job(d, 'j', SCENES, [CLAIM], js="export const title = () => titleCard({ title: 'Paper title', art: (ctx, box, t, a) => {} });\n")
            _, out = check(d, 'j'); self.assertNotIn('title card', out)

    def test_settings(self):
        """A result on a benchmark carries that benchmark's settings (claims.json "settings"); a job that reports numbers
        lists them at all; each setting quotes the paper."""
        st = {'ImageNet': {'quote': 'reaches 60.9 accuracy on the ImageNet validation set with the base model', 'conditions': ['base model']}}
        bare = {**CLAIM, 'conditions': ['ImageNet validation']}
        for settings, claim, warn in ((None, CLAIM, 'claims.json has no "settings"'),
                                      (st, bare, 'is about ImageNet, but its "conditions" leave out the ImageNet setting "base model"'),
                                      (st, CLAIM, None),
                                      (st, {**bare, 'setting_exceptions': {'base model': 'measured on the large model'}}, None),
                                      (st, {**bare, 'benchmark': []}, None),
                                      ({'ImageNet': {'quote': 'the large model reaches 99 on ImageNet', 'conditions': []}}, CLAIM, 'is not in paper.txt word for word')):
            with tempfile.TemporaryDirectory() as d:
                make_job(d, 'j', SCENES, [claim], onscreen=END, settings=settings)
                _, out = check(d, 'j')
                if warn: self.assertIn(warn, out); self.assertIn('WARN 1', out)
                else: self.assertIn('FAIL 0  WARN 0', out)

    def test_pops(self):
        """Something that appears out of empty background in one frame is a WARN; a highlight that switches, a small mark,
        a scene in "allow_pop", or a preview from before pops were looked for is not."""
        pops = [{'scene': 'a', 't': 1.5, 'px': 1400, 'from_bg': .9, 'to_bg': 0},     # rings popping in
                {'scene': 'a', 't': 3.0, 'px': 1200, 'from_bg': .8, 'to_bg': 0},
                {'scene': 'a', 't': 4.5, 'px': 4000, 'from_bg': 0, 'to_bg': 0},      # a branch turning green
                {'scene': 'a', 't': 6.0, 'px': 300, 'from_bg': 1, 'to_bg': 0}]       # a dot
        for extra, allow, warn in (({'pops': pops}, None, '2 thing(s) pop up from one frame to the next, at 1.5 s, 3 s'),
                                   ({'pops': pops}, {'a': 'a counter ticking'}, None), ({'pops': pops[2:]}, None, None), ({}, None, None)):
            with tempfile.TemporaryDirectory() as d:
                J = make_job(d, 'j', SCENES, [CLAIM], onscreen=END)
                json.dump({'items': END, **extra}, open(os.path.join(J, 'build', 'onscreen.json'), 'w'))
                if allow:
                    c = json.load(open(os.path.join(J, 'claims.json'))); c['allow_pop'] = allow; json.dump(c, open(os.path.join(J, 'claims.json'), 'w'))
                    os.utime(os.path.join(J, 'build', 'onscreen.json'))
                _, out = check(d, 'j')
                if warn: self.assertIn(warn, out); self.assertIn('WARN 1', out)
                else: self.assertIn('FAIL 0  WARN 0', out)


class Explanation(unittest.TestCase):
    """Load, terms, labels and charts: what a first-time viewer stumbles over (error types 11 to 13)."""
    def job(self, d, sub, claims=(), terms=None, onscreen=(), js=None, allow_load=None):
        scenes = [{'id': 'a', 's': [['It reads the image.', 'It reads the image.'], [sub, sub]]}, SCENES[1]]
        J = make_job(d, 'j', scenes, list(claims), onscreen=END + [{'text': t, 'scene': 'a'} for t in onscreen], **({'js': js} if js else {}))
        doc = json.load(open(os.path.join(J, 'script.json'))); doc['title'] = 'MolmoAct: reasoning in space'
        if terms is not None: doc['terms'] = terms
        json.dump(doc, open(os.path.join(J, 'script.json'), 'w'))
        if allow_load:
            c = json.load(open(os.path.join(J, 'claims.json'))); c['allow_load'] = allow_load; json.dump(c, open(os.path.join(J, 'claims.json'), 'w'))
        os.utime(os.path.join(J, 'build', 'onscreen.json'))
        return J

    def test_load(self):
        C = {'schema': 2, 'claims': []}
        sc = lambda sub, tts=None: {'scenes': [{'id': 'a', 's': [[sub, tts or sub]]}]}
        self.assertEqual(rules.load_gaps(C, sc('It scores 59.4 versus 46.9 on 3 tasks.')), [])                  # two numbers and a small count
        self.assertEqual(len(rules.load_gaps(C, sc('It scores 59.4, 46.9 and 49.4 on PushT.'))), 1)
        self.assertEqual(len(rules.load_gaps(C, sc('Short.', ' '.join(['word'] * 29)))), 1)
        self.assertEqual(rules.load_gaps({**C, 'allow_load': {'a.0': 'the three rows are the point'}}, sc('It scores 59.4, 46.9 and 49.4 on PushT.')), [])
        with tempfile.TemporaryDirectory() as d:
            self.job(d, 'It scores 59.4, 46.9 and 49.4 on the test.', terms={})
            _, out = check(d, 'j'); self.assertIn('3 numbers in one sentence', out); self.assertIn('allow_load', out)

    def test_scene_load(self):
        C = {'schema': 2, 'claims': []}
        sc = lambda subs: {'title': 'MolmoAct', 'scenes': [{'id': 'a', 's': [[s, s] for s in subs]}, {'id': 'end', 's': [['Thanks.', 'Thanks.']]}]}
        self.assertEqual(rules.scene_gaps(C, sc(['It scores 59.4 on PushT.', 'From scratch it scores 46.9.', 'Frozen, 49.4 and 91.1.'])), [])       # four numbers
        self.assertEqual(len(rules.scene_gaps(C, sc(['It scores 59.4 and 93.8.', 'From scratch, 46.9 and 87.1.', 'Frozen, 49.4.']))), 1)       # five
        self.assertEqual(len(rules.scene_gaps(C, sc(['It beats OpenVLA and RT-2-X.', 'And SpatialVLA and ThinkAct on LIBERO.']))), 1)        # five names
        self.assertEqual(rules.scene_gaps({**C, 'allow_load': {'a': 'the comparison is the scene'}}, sc(['It scores 59.4 and 93.8.', 'From scratch, 46.9 and 87.1.', 'Frozen, 49.4.'])), [])

    def test_terms_detected(self):
        det = lambda sub: sorted(rules.detected_terms({'title': 'MolmoAct: reasoning in space', 'scenes': [{'id': 'a', 's': [[sub, sub]]}]}))
        self.assertEqual(det('MolmoAct beats π0-FAST and RT-2-X on LIBERO, measured in mIoU.'), ['LIBERO', 'RT-2-X', 'mIoU', 'π0-FAST'])
        self.assertEqual(det('A GPU runs the CNN in 3D at 30 FPS on ImageNet v2.'), [])          # what this audience knows, and codes that are not terms
        self.assertEqual(det('The VLAs use a ViT and LoRA.'), ['LoRA', 'VLAs', 'ViT'])

    def test_terms_listed_and_explained(self):
        G = 'open robot model trained on many robot types'
        with tempfile.TemporaryDirectory() as d:      # not listed
            self.job(d, 'It beats OpenVLA on the test.', terms={})
            _, out = check(d, 'j'); self.assertIn('"OpenVLA" is not in script.json "terms"', out)
        with tempfile.TemporaryDirectory() as d:      # listed, but the gloss is nowhere near the first use
            self.job(d, 'It beats OpenVLA on the test.', terms={'OpenVLA': G})
            _, out = check(d, 'j'); self.assertIn(f'its gloss "{G}" is neither', out); self.assertIn('glossary(ctx', out)
        for kw in ({'onscreen': ['OpenVLA', 'an open robot model trained on many robot types']}, {}):
            with tempfile.TemporaryDirectory() as d:  # drawn in the scene, or said in the sentence
                self.job(d, 'It beats OpenVLA on the test.' if kw else 'It beats OpenVLA, an open robot model trained on many robot types.', terms={'OpenVLA': G}, **kw)
                _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
        with tempfile.TemporaryDirectory() as d:      # "common": no gloss needed, and the verifier is shown the list
            J = self.job(d, 'It beats OpenVLA on the test.', terms={'OpenVLA': 'common'})
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
            self.assertIn('marked "common" (no gloss): OpenVLA', open(os.path.join(J, 'build', 'VERIFY_auto.md')).read())

    def test_gloss_has_to_explain(self):
        with tempfile.TemporaryDirectory() as d:      # a gloss that passes the word match and says nothing
            self.job(d, 'It beats OpenVLA, an earlier robot model.', terms={'OpenVLA': 'earlier robot model'})
            _, out = check(d, 'j'); self.assertIn('does not explain it (it only names the kind of thing)', out); self.assertIn('WARN 1', out)
        with tempfile.TemporaryDirectory() as d:      # the same gloss twice: these are one kind, so one group entry
            self.job(d, 'It beats OpenVLA and RT-2-X, each a robot model trained on web data.', terms={'OpenVLA': 'robot model trained on web data', 'RT-2-X': 'robot model trained on web data'})
            _, out = check(d, 'j'); self.assertIn('the same gloss as "OpenVLA"', out)
        with tempfile.TemporaryDirectory() as d:      # a group: one gloss, shown once where the first of them appears, and it may name just the kind
            J = self.job(d, 'It beats OpenVLA and RT-2-X.', terms={'RT-2-X, OpenVLA, SpatialVLA': 'robot models it is compared with'}, onscreen=['robot models it is compared with'])
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
            self.assertIn('glosses: RT-2-X, OpenVLA, SpatialVLA = robot models it is compared with', open(os.path.join(J, 'build', 'VERIFY_auto.md')).read())
        with tempfile.TemporaryDirectory() as d:      # a key with a version lists the name the subtitle uses
            self.job(d, 'It needs less compute than GR00T N1.5 did.', terms={'GR00T N1.5': 'robot model trained on private data'}, onscreen=['robot model trained on private data'])
            _, out = check(d, 'j'); self.assertNotIn('"GR00T" is not in', out); self.assertNotIn('its gloss', out)
        with tempfile.TemporaryDirectory() as d:      # a gloss that explains one name with another
            self.job(d, 'It beats OpenVLA, a robot model pre-trained on the OXE dataset.', terms={'OpenVLA': 'robot model pre-trained on the OXE dataset'})
            _, out = check(d, 'j'); self.assertIn('it uses a name that needs explaining itself: OXE', out)
        self.assertEqual(rules.informative('variant of π0', ['π0-FAST'], ['π0']), 2)              # naming another listed term says something
        self.assertEqual(rules.informative('another model', ['GR00T'], []), 0)
        self.assertGreaterEqual(rules.informative('benchmark of simulated kitchen tasks', ['LIBERO'], []), 3)

    def test_gloss_drawn_too_small_and_terms_only_drawn(self):
        G = 'open robot model trained on many robot types'
        px = lambda J, sizes: json.dump({'items': END + [{'text': t, 'scene': 'a', 'px': p} for t, p in sizes.items()]}, open(os.path.join(J, 'build', 'onscreen.json'), 'w'))
        with tempfile.TemporaryDirectory() as d:      # the gloss is on screen, but in 16 px type
            J = self.job(d, 'It beats OpenVLA on the test.', terms={'OpenVLA': G})
            px(J, {'OpenVLA': 27, 'open robot model trained on many robot types': 16})
            _, out = check(d, 'j'); self.assertIn('is drawn at 16 px: too small to read', out); self.assertIn('WARN 1', out)
            px(J, {'OpenVLA': 27, 'open robot model trained on many robot types': 24})
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
        with tempfile.TemporaryDirectory() as d:      # said in the sentence: how small a repeat on screen is does not matter
            J = self.job(d, 'It beats OpenVLA, an open robot model trained on many robot types.', terms={'OpenVLA': G})
            px(J, {'open robot model trained on many robot types': 16})
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
            px(J, {'open robot model trained on many robot types': 12, 'Q1': 11})   # any line under 16 px is too small; a 2-character symbol is not a line
            _, out = check(d, 'j'); self.assertIn('1 line(s) of text drawn under 16 px', out); self.assertNotIn('"Q1"', out); self.assertIn('WARN 1', out)
        with tempfile.TemporaryDirectory() as d:      # a name that is only drawn (a chart row, an axis): a term like any other
            J = self.job(d, 'It wins on every row.', terms={})
            px(J, {'ADE (m)': 24, 'Table II': 20, 'CC BY 4.0': 20, 'NEW': 20})
            _, out = check(d, 'j'); self.assertIn('"ADE" is not in script.json "terms"', out); self.assertIn('WARN 1', out)
        with tempfile.TemporaryDirectory() as d:
            J = self.job(d, 'It wins on every row.', terms={'ADE': 'average displacement error in metres'})
            px(J, {'ADE (m)': 24})
            _, out = check(d, 'j'); self.assertIn('on screen (a)', out); self.assertIn('its gloss "average displacement error in metres" is neither', out)
            px(J, {'ADE (m)': 24, 'ADE: average displacement error in metres': 24})
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)

    def test_length(self):
        long = ' '.join(['word'] * 20)
        scenes = [{'id': 's' + 'abcdefghijkl'[i], 's': [['A sentence.', long]] * 3} for i in range(12)] + [SCENES[1]]     # 720 words: about 320 s
        with tempfile.TemporaryDirectory() as d:
            J = make_job(d, 'j', scenes, [], onscreen=END)
            os.remove(os.path.join(J, 'build', 'timing.json')); os.utime(os.path.join(J, 'build', 'onscreen.json'))
            _, out = check(d, 'j'); self.assertIn('by word count (723 words); the target is 300 s and up to 310 s passes', out)
            json.dump([{'start': 0, 'dur': 200}, {'start': 200, 'dur': 127}], open(os.path.join(J, 'build', 'timing.json'), 'w'))   # measured after tts
            _, out = check(d, 'j'); self.assertIn('the video is 327 s; the target is 300 s and up to 310 s passes', out); self.assertIn('Cut about 60 words', out)
            json.dump([{'start': 0, 'dur': 200}, {'start': 200, 'dur': 108}], open(os.path.join(J, 'build', 'timing.json'), 'w'))   # 308 s: inside the margin
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
            json.dump([{'start': 0, 'dur': 200}, {'start': 200, 'dur': 127}], open(os.path.join(J, 'build', 'timing.json'), 'w'))
            doc = json.load(open(os.path.join(J, 'script.json'))); doc['seconds'] = [300, 360]
            json.dump(doc, open(os.path.join(J, 'script.json'), 'w')); os.utime(os.path.join(J, 'build', 'timing.json')); os.utime(os.path.join(J, 'build', 'onscreen.json'))
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)

    def test_label_on_screen(self):
        op = {'id': 'o1', 'kind': 'opinion', 'text': 'suits offline use', 'used_in': ['a.1'], 'on_screen_label': "yellow tag 'our view' on the card"}
        with tempfile.TemporaryDirectory() as d:
            self.job(d, 'It suits offline use.', claims=[op], terms={})
            _, out = check(d, 'j'); self.assertIn('is not on screen (nor in the subtitle)', out)
        with tempfile.TemporaryDirectory() as d:
            self.job(d, 'It suits offline use.', claims=[op], terms={}, onscreen=['Our view'])
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)
        with tempfile.TemporaryDirectory() as d:      # a plain label, spoken and subtitled
            self.job(d, 'Our view: it suits offline use.', claims=[{**op, 'on_screen_label': 'our view'}], terms={})
            _, out = check(d, 'j'); self.assertIn('FAIL 0  WARN 0', out)

    def test_chart_direction(self):
        js = "import { barCompare, hBars } from '/engine/templates.js';\nexport const a = () => barCompare({ heading: 'x', rows: [] });\nexport const end = () => ({});\n"
        with tempfile.TemporaryDirectory() as d:
            J = self.job(d, 'It wins.', terms={}, js=js)
            rows = rules.rule_rows(J, {'schema': 2, 'claims': []}, json.load(open(os.path.join(J, 'script.json'))))
            self.assertEqual([(r['rule'], r['where']) for r in rows], [('chart', 'on screen (a)')])
        with tempfile.TemporaryDirectory() as d:
            J = self.job(d, 'It wins.', terms={}, js=js, onscreen=['error  ·  lower is better'])
            self.assertEqual(rules.rule_rows(J, {'schema': 2, 'claims': []}, json.load(open(os.path.join(J, 'script.json')))), [])
        with tempfile.TemporaryDirectory() as d:      # the template's default note on a metric where lower is better: a direction row
            J = self.job(d, 'It wins.', terms={}, js=js, onscreen=['error  ·  higher is better'])
            self.assertEqual([r['rule'] for r in rules.rule_rows(J, {'schema': 2, 'claims': []}, json.load(open(os.path.join(J, 'script.json'))))], ['direction'])


class BenchAndRemote(unittest.TestCase):
    def test_remote_accepts_only_pipeline_steps(self):
        import remote
        self.assertIsNone(remote.allowed(['preview', '2301.04104']))
        self.assertIsNone(remote.allowed(['render', '2301.04104', '--gpu', 'cpu', '--workers', '4']))
        self.assertIsNone(remote.allowed(['tts', '2301.04104/shorts/night-drop']))
        for ok in (['fetch', '2301.04104'], ['fetch', 'https://arxiv.org/abs/2301.04104v2'], ['fetch', 'hep-th/9901001'], ['check', 'j', '--strict'], ['status', 'j']):
            self.assertIsNone(remote.allowed(ok), ok)
        for bad in (['setup'], ['run', 'x'], ['preview'], ['preview', '../etc'], ['preview', 'j; rm -rf /'], ['render', 'j', '--out', '/tmp'],
                    ['render', 'j', '--gpu'], ['render', 'j', '--gpu', '$(id)'], ['verify', 'j', 'extra'], ['fetch', 'http://evil/x'], ['fetch', '2301.04104', '--x']):
            self.assertIsNotNone(remote.allowed(bad), bad)

    def test_remote_round_trip(self):
        import remote, threading
        from http.server import ThreadingHTTPServer
        remote.Handler.token = 'tok'
        srv = ThreadingHTTPServer(('127.0.0.1', 0), remote.Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            env = {**os.environ, 'P2V_REMOTE': f'127.0.0.1:{srv.server_address[1]}', 'P2V_REMOTE_TOKEN': 'bad'}
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'remote.py'), 'call', 'preview', 'j'], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2); self.assertIn('wrong token', r.stdout)
            env['P2V_REMOTE_TOKEN'] = 'tok'
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'remote.py'), 'call', 'setup'], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 2); self.assertIn('only these steps', r.stdout)
        finally: srv.shutdown()

    def test_remote_over_files(self):
        import remote, threading
        with tempfile.TemporaryDirectory() as d:
            q = os.path.join(d, 'q')
            env = {**{k: v for k, v in os.environ.items() if not k.startswith('P2V_')}, 'P2V_REMOTE': f'file:{q}', 'P2V_JOBS': d}
            threading.Thread(target=remote.serve_dir, args=(q,), daemon=True).start()
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'remote.py'), 'call', 'setup'], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2); self.assertIn('only these steps', r.stdout); self.assertEqual([f for f in os.listdir(q) if f.endswith('.json')], [])

    def test_bench_helpers(self):
        import bench
        if sys.platform == 'darwin' and shutil.which('sandbox-exec'):   # opencode and cursor cannot read the real skill folder (the user's jobs)
            with tempfile.TemporaryDirectory() as d:
                home = os.path.join(d, 'w'); os.makedirs(home)
                pre = bench.confine(['true'], home)[:-1]
                self.assertNotEqual(subprocess.run(pre + ['cat', os.path.join(bench.ROOT, 'SKILL.md')], capture_output=True).returncode, 0)
                self.assertEqual(subprocess.run(pre + ['ls', home], capture_output=True).returncode, 0)
        self.assertEqual(bench.slug('opencode:ollama-local/qwen3.8:27b-mlx'), 'opencode-ollama-local-qwen3.8-27b-mlx')
        doc = bench.last_json('thinking... {"a": 1}\nfinal: {"id": "x", "scores": {"hook": 3}, "overall": 6}\n')
        self.assertEqual(doc['overall'], 6); self.assertIsNone(bench.last_json('no json here {oops'))
        for said in ('ERROR: You hit your spend cap set by the owner of your workspace.', "You've hit your 5-hour limit · resets 7:30pm",
                     'error: Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 3h49m44s.'):
            self.assertTrue(bench.LIMIT.search(said), said)
        self.assertFalse(bench.LIMIT.search('the verifier asked to limit numbers per sentence'))
        # a quota used up halfway through a long session ends it with the error: that is a refusal too, not a writer that stopped
        long_ = 'Wrote BRIEF.md and the script. ' * 200 + '\nerror: Individual quota reached. Resets in 3h22m14s.\nAGY_ERROR: {"status":"RESOURCE_EXHAUSTED"}\n'
        self.assertTrue(bench.refused(long_, 900))
        self.assertFalse(bench.refused('The ProcGen paragraph mentions a quota exceeded once. ' + 'More report text. ' * 100, 900))
        self.assertTrue(bench.refused('error: Individual quota reached.', 5))
        # a server too busy for the model is waited out, not a refusal (it passes in a minute) and not a writer that stopped
        agy503 = ('Wrote BRIEF.md. ' * 100 + '\nerror: Our servers are experiencing high traffic right now, please try again in a minute. '
                  '(UNAVAILABLE (code 503): No capacity available for model gemini-4-neon-high on the server)\n'
                  'AGY_ERROR: {"short_error":"UNAVAILABLE (code 503)","status":"UNAVAILABLE","error_code":503,"retryable":true}\n')
        for said in (agy503, 'API Error: 529 {"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}'):
            self.assertTrue(bench.busy(said), said); self.assertFalse(bench.refused(said, 30), said)
        for said in ('The narration overloaded the listener with seven numbers; cut to two.', 'Table 3: 503 samples, 529 tokens on average.',
                     'error: Individual quota reached. Resets in 3h22m14s.'):
            self.assertFalse(bench.busy(said), said)
        argv, env = bench.harness_cmd('claude', 'sonnet', '/tmp/h', '2301.04104')   # the clean copy, not /paper2video (the installed skill)
        self.assertEqual(argv[:2], ['claude', '-p']); self.assertIn('SKILL.md', argv[2]); self.assertEqual(argv[argv.index('--model') + 1], 'sonnet')
        deny = argv[argv.index('--disallowedTools') + 1]
        self.assertIn(f'Read(/{os.path.realpath(ROOT)}/**)', deny); self.assertIn('Skill', deny.split(','))
        argv, _ = bench.harness_cmd('codex', 'gpt-6-luna', '/tmp/h', '2301.04104'); self.assertIn('workspace-write', argv); self.assertIn('gpt-6-luna', argv)
        argv, _ = bench.harness_cmd('agy', 'gemini-4-neon-high', '/tmp/h', '2301.04104')
        allow = json.loads(argv[argv.index('--settings') + 1])['permissions']['allow']
        self.assertIn(f'command({bench.P2V})', allow); self.assertFalse(any('python' in a or 'rm' == a[8:-1] for a in allow))
        # the agy reader: headless agy ends with no output at the first shell command it has no rule for, so reading ones are allowed
        import review
        argv = review.PRESETS['agy']('gemini-4-carbon-high', 'kick')
        allow = json.loads(argv[argv.index('--settings') + 1])['permissions']['allow']
        self.assertIn('command(ls)', allow); self.assertIn('plan', argv)
        self.assertFalse(any(c[8:-1] in ('rm', 'mv', 'cp', 'sed', 'python', 'p2v') for c in allow))
        # a claude model may end in an effort, as Antigravity's names do: it becomes --effort, for the readers and the bench writers
        argv = review.PRESETS['claude']('claude-opus-5-5-high', 'kick')
        self.assertEqual(argv[argv.index('--model') + 1], 'claude-opus-5-5'); self.assertEqual(argv[argv.index('--effort') + 1], 'high')
        self.assertNotIn('--effort', review.PRESETS['claude']('sonnet', 'kick')); self.assertNotIn('--model', review.PRESETS['claude']('', 'kick'))
        self.assertEqual(review.claude_model('opus-xhigh'), ['--model', 'opus', '--effort', 'xhigh'])
        argv, _ = bench.harness_cmd('claude', 'sonnet-medium', tempfile.gettempdir() + '/p2v-bench-x', '2301.04104')
        self.assertEqual(argv[argv.index('--model') + 1], 'sonnet'); self.assertEqual(argv[argv.index('--effort') + 1], 'medium')
        # p2v run with an agy writer: the real skill is read, never written, and the jobs folder (inside it in a dev checkout) is not denied
        import writer
        with tempfile.TemporaryDirectory() as w:
            os.makedirs(os.path.join(w, 'jobs')); os.makedirs(os.path.join(w, 'videos')); open(os.path.join(w, 'p2v.config.json'), 'w').write('{}')
            old = (writer.WORK, writer.JOBS)
            try:
                writer.WORK, writer.JOBS = w, os.path.join(w, 'jobs')
                guard = writer.guard_paths()
            finally: writer.WORK, writer.JOBS = old
            self.assertIn(os.path.join(w, 'videos'), guard); self.assertIn(os.path.join(w, 'p2v.config.json'), guard)
            self.assertIn(os.path.join(ROOT, 'scripts'), guard); self.assertIn(os.path.join(ROOT, 'SKILL.md'), guard)
            self.assertFalse(any(p == os.path.join(w, 'jobs') or os.path.join(w, 'jobs').startswith(p + os.sep) for p in guard))
            argv, _ = bench.harness_cmd('agy', 'gemini-4-neon-high', w, '2305.18290', jobs=os.path.join(w, 'jobs'), guard=guard)
            rules_ = json.loads(argv[argv.index('--settings') + 1])['permissions']
            self.assertNotIn('--add-dir', argv); self.assertIn(f'read_file({bench.SKILL})', rules_['allow'])
            self.assertIn(f'write_file({os.path.join(ROOT, "scripts")})', rules_['deny']); self.assertIn(os.path.join(w, 'jobs'), argv[2])
        with self.assertRaises(SystemExit): writer.main(['cursor:x', '2305.18290'])   # only the harnesses tested in the real skill folder
        import signal, threading, types, contextlib, io, time

        def fake_run(w, cmd, kill_after=None):
            """writer.run in the work folder w, with cmd(n) as the n-th session's command line; returns (exit code, output, summary)."""
            keep = (writer.WORK, writer.JOBS, writer.VIDEOS, writer.readers_or_exit, bench.harness_cmd, bench.step_server, bench.keep_awake, bench.BUSY_WAITS)
            handler, n = signal.getsignal(signal.SIGTERM), []
            try:
                writer.WORK, writer.JOBS, writer.VIDEOS = w, os.path.join(w, 'jobs'), os.path.join(w, 'videos')
                writer.readers_or_exit = lambda: ({'spec': 'claude:sonnet'}, {'spec': 'claude:claude-opus-5-5-high'})
                bench.harness_cmd = lambda *a, **k: (n.append(1), (cmd(len(n)), {}))[1]
                bench.step_server = lambda d, env: types.SimpleNamespace(terminate=lambda: None)
                bench.keep_awake = lambda: None; bench.BUSY_WAITS = (0, 0, 0)
                if kill_after: threading.Timer(kill_after, os.kill, (os.getpid(), signal.SIGTERM)).start()
                with contextlib.redirect_stdout(io.StringIO()) as out: code = writer.run('agy', 'gemini-4-neon-high', ['2305.18290'])
            finally:
                writer.WORK, writer.JOBS, writer.VIDEOS, writer.readers_or_exit, bench.harness_cmd, bench.step_server, bench.keep_awake, bench.BUSY_WAITS = keep
                signal.signal(signal.SIGTERM, handler)
            return code, out.getvalue(), json.load(open(os.path.join(w, 'logs', '2305.18290.json')))
        # a run that is killed (or Ctrl-C) stops its session and still writes the summary, so the next run carries on
        with tempfile.TemporaryDirectory() as w:
            t0 = time.time(); code, out, summary = fake_run(w, lambda i: ['sleep', '30'], kill_after=1.5)
            self.assertLess(time.time() - t0, 20); self.assertEqual(code, 1); self.assertIn('carries on', out); self.assertEqual(summary['exit'], 'interrupted')
        # two sessions the server was too busy for change nothing, yet the run waits and goes on (not stuck), and the third makes the video
        busy_ = 'echo "error: UNAVAILABLE (code 503): No capacity available for model gemini-4-neon-high on the server"'
        with tempfile.TemporaryDirectory() as w:
            made = os.path.join(w, 'videos', '2305.18290_DPO.mp4')
            code, out, summary = fake_run(w, lambda i: ['sh', '-c', busy_ if i < 3 else f'mkdir -p {os.path.dirname(made)} && echo v > {made}'])
            self.assertEqual(code, 0, out); self.assertEqual(out.count('the server is busy'), 2); self.assertEqual((summary['sessions'], summary['video']), (3, made))
        # a server that stays busy stops the run, to be resumed
        with tempfile.TemporaryDirectory() as w:
            code, out, summary = fake_run(w, lambda i: ['sh', '-c', busy_])
            self.assertEqual(code, 1); self.assertEqual(summary['exit'], 'busy'); self.assertEqual(summary['sessions'], 4)
        with tempfile.TemporaryDirectory() as home:   # a session that changes nothing leaves the same progress
            os.makedirs(os.path.join(home, 'jobs', 'x')); p0 = bench.progress(home)
            open(os.path.join(home, 'jobs', 'x', 'build.log'), 'w').write('a reader failed')
            self.assertEqual(bench.progress(home), p0)
            open(os.path.join(home, 'jobs', 'x', 'script.json'), 'w').write('{}')
            self.assertNotEqual(bench.progress(home), p0)


class RuleRows(unittest.TestCase):
    def rows(self, sub, onscreen=()):
        with tempfile.TemporaryDirectory() as d:
            J = make_job(d, 'j', [{'id': 'a', 's': [[sub, sub]]}, SCENES[1]], [], onscreen=END + [{'text': t, 'scene': 'a'} for t in onscreen])
            return rules.rule_rows(J, {'schema': 2, 'claims': []}, json.load(open(os.path.join(J, 'script.json'))))

    def test_types(self):
        kinds = lambda sub, **k: [r['rule'] for r in self.rows(sub, **k)]
        self.assertEqual(kinds('That was a new state of the art, from prompting alone.'), ['absolute'])
        self.assertEqual(kinds('On human demos, only CQL beats behavior cloning.'), ['absolute'])
        self.assertEqual(kinds('Drawing a path succeeded 75% of the time.'), ['unit'])
        self.assertEqual(kinds('That is 33% better than steering with new wording.'), ['unit'])
        self.assertEqual(kinds('It is 3 times faster.'), ['unit'])
        for cost in ('Each ProcGen run took 16.1 GPU days on one A100.', 'Training takes 16.1 A100 GPU days on ProcGen.',
                     'It learns diamonds using 1 GPU for 9 days.', 'Pretraining used 3.1e23 FLOPs.', 'The run cost $4,600 on TPU v3-8 chips.',
                     'It trains in 12 TPUv4 chip-hours.'):
            self.assertEqual(kinds(cost), ['unit'], cost)
        for no_cost in ('It runs for 9 days of game time in 36,000 steps.', 'The agent sees 64 frames per step.', 'They used 8 GPUs.'):
            self.assertEqual(kinds(no_cost), [], no_cost)
        self.assertEqual(kinds('It has the highest error of all compared methods.'), ['absolute', 'direction'])
        self.assertEqual(kinds('Stage one uses captions only, and text is decoded only when needed.'), [])
        self.assertEqual(kinds('There is no guarantee the path is correct; it is not always factual.'), [])
        self.assertEqual(kinds('First, the encoder reads the first frame.'), [])

    def test_onscreen_echo_is_not_listed_twice(self):
        rows = self.rows('That was the best result among compared methods.', onscreen=['That was the best result among', 'best result', 'RT-2-X (second best)', 'state of the art'])
        self.assertEqual([(r['where'], r['rule']) for r in rows], [('a.0', 'absolute'), ('on screen (a)', 'absolute')])
        self.assertTrue(all(__import__('re').fullmatch(r'R-[0-9a-f]{4}', r['id']) for r in rows)); self.assertEqual(len({r['id'] for r in rows}), 2)


def verify_md(d, ids, overall='PASS', verdict='ok'):
    rows = '\n'.join(f'| {i} | 2 | {verdict} | checked against Sec. 1 | none |' for i in ids)
    return f'# Verification: j\nverifier: test\ninputs: {d}\nlayer1: FAIL 0 WARN 0\n\n| item | layer | verdict | note | fix |\n|---|---|---|---|---|\n{rows}\n\noverall: {overall}\n'


REPORT_OK = '# Review j\nNo issues found.\nreview: OK\n'
REPORT_BLOCKER = ('# Review j\n| # | severity | where | problem | paper evidence | suggested fix |\n|---|---|---|---|---|---|\n'
                  '| 1 | BLOCKER | script.json a.0 | wrong slice | "The error drops to 12.5 under the low-batch setting." (Sec. 1) | name the setting |\n'
                  '| 2 | MINOR | script.json a.0 | wording | "this sentence is not anywhere in the paper at all" | reword |\nreview: MINOR\n')


class Readers(unittest.TestCase):
    def job(self, d):
        J = make_job(d, 'j', SCENES, [CLAIM], onscreen=END)
        return J, digest(d, 'j')

    def test_verify_states(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 5, out)
            brief = open(os.path.join(J, 'build', 'VERIFY_brief.md')).read()
            self.assertIn(f'inputs: {dg}', brief); self.assertIn('| c1 | quote |', brief); self.assertIn('ImageNet validation; base model', brief)
            self.assertIn('c1, flow, viewer, screen, licensing', brief)
            w = lambda s: open(os.path.join(J, 'VERIFY.md'), 'w').write(s)
            w(verify_md(dg, ['c1', 'flow', 'viewer', 'screen']))                       # a PASS without a row for every required id
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 5); self.assertIn('no row for: licensing', out)
            w(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing'], verdict='misleading'))   # PASS over a failing row
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 5); self.assertIn('still has a failing verdict', out)
            w(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing'], overall='FIX-AND-RERUN'))
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 1); self.assertIn('Apply the required fixes', out)
            w(verify_md('0' * 12, ['c1', 'flow', 'viewer', 'screen', 'licensing']))    # verified, then edited
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 5); self.assertIn('something changed after verification', out)
            w(verify_md(dg, ['c1, flow', 'viewer', 'screen', 'licensing']))            # several ids in one first cell
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 0, out); self.assertIn('p2v review j', out)
            # a render records more on-screen strings, which adds rows to rule on: the report is held to the ids it was given
            json.dump({'items': END + [{'text': 'the best result ever', 'scene': 'a'}]}, open(os.path.join(J, 'build', 'onscreen.json'), 'w'))
            self.assertEqual(run(d, 'verify', 'j')[0], 0); self.assertEqual(run(d, 'gate', 'j', env={'P2V_REVIEWER': 'off'})[0], 0)

    def test_later_round_names_what_changed(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            self.assertEqual(run(d, 'verify', 'j')[0], 5)
            open(os.path.join(J, 'VERIFY.md'), 'w').write(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing'], overall='FIX-AND-RERUN', verdict='misleading'))
            self.assertEqual(run(d, 'verify', 'j')[0], 1)                    # fixes are due: nothing to hand to a verifier yet
            scenes = json.loads(json.dumps(SCENES)); scenes[1]['s'][0] = ['Thank you for watching.', 'Thank you for watching.']
            json.dump({'lang': 'en', 'scenes': scenes}, open(os.path.join(J, 'script.json'), 'w')); os.utime(os.path.join(J, 'build', 'onscreen.json'))
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 5, out); self.assertIn('same verifier as before', out)
            brief = open(os.path.join(J, 'build', 'VERIFY_brief.md')).read()
            self.assertIn('This is round 2', brief); self.assertIn('- sentences: end.0', brief); self.assertIn('- claims: none', brief); self.assertIn('- scene files: none', brief)
            d2 = digest(d, 'j')                                               # round 2 rules only on what changed; round 1's rows stand for the rest
            self.assertIn('This round needs a row for each of these ids, on top of a row for every fix you confirm: none', brief)   # c1 and its sentence did not change
            open(os.path.join(J, 'VERIFY.md'), 'a').write(f'\n## Round 2\ninputs: {d2}\n| item | layer | verdict | note | fix |\n|---|---|---|---|---|\n| c1 | 2 | ok | fixed | none |\n\noverall: PASS\n')
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 0, out)
            # round 3: the sentence that says c1's number changes, so c1 needs a row in that round; a row of an earlier round is not enough
            scenes[0]['s'][0] = ['Accuracy is 60.9 on ImageNet validation with the base model.'] * 2
            json.dump({'lang': 'en', 'scenes': scenes}, open(os.path.join(J, 'script.json'), 'w')); os.utime(os.path.join(J, 'build', 'onscreen.json'))
            self.assertEqual(run(d, 'verify', 'j')[0], 5); d3 = digest(d, 'j')
            self.assertIn('for every fix you confirm: c1', open(os.path.join(J, 'build', 'VERIFY_brief.md')).read())
            tail = lambda rows: f'\n## Round 3\ninputs: {d3}\n| item | layer | verdict | note | fix |\n|---|---|---|---|---|\n{rows}\noverall: PASS\n'
            base = open(os.path.join(J, 'VERIFY.md')).read()
            open(os.path.join(J, 'VERIFY.md'), 'w').write(base + tail('| flow | 3 | ok | unchanged | none |\n'))
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 5); self.assertIn('no row for: c1', out)
            open(os.path.join(J, 'VERIFY.md'), 'w').write(base + tail('| c1 | 2 | ok | Sec. 1 | none |\n'))
            self.assertEqual(run(d, 'verify', 'j')[0], 0)

    def test_not_ready(self):
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', SCENES, [CLAIM])                                # no preview yet
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 1); self.assertIn('no preview yet', out)
        with tempfile.TemporaryDirectory() as d:
            make_job(d, 'j', SCENES, [{**CLAIM, 'quote': 'this is not in the paper'}], onscreen=END)
            code, out = run(d, 'verify', 'j'); self.assertEqual(code, 1); self.assertIn('FAIL 1', out)

    def test_gate(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            code, out = run(d, 'gate', 'j'); self.assertEqual(code, 2); self.assertIn('p2v verify j', out)
            self.assertEqual(run(d, 'gate', 'j', '--preview')[0], 0); self.assertEqual(run(d, 'gate', 'j', '--no-gate')[0], 0)
            self.assertEqual(run(d, 'gate', 'j', env={'P2V_GATE': 'off'})[0], 0); self.assertEqual(run(d, 'gate', 'j/shorts/x')[0], 0)
            open(os.path.join(J, 'VERIFY.md'), 'w').write(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing']))
            code, out = run(d, 'gate', 'j'); self.assertEqual(code, 2); self.assertIn('p2v review j', out)
            self.assertEqual(run(d, 'gate', 'j', env={'P2V_REVIEWER': 'off'})[0], 0)
            open(os.path.join(J, 'REVIEW.md'), 'w').write(f'# Review: j\n\n## Round 1\ninputs: {dg}\n\nNo issues found.\n\nreview: OK\n')
            self.assertEqual(run(d, 'gate', 'j')[0], 0)
            open(os.path.join(J, 'scenes.js'), 'a').write('// edited after the review\n')
            code, out = run(d, 'gate', 'j'); self.assertEqual(code, 2); self.assertIn('something changed after verification', out)

    def test_gate_older_jobs_and_fixtures(self):
        with tempfile.TemporaryDirectory() as d:      # made before the schema: a PASS without an inputs line is enough, no review
            J = make_job(d, 'j', SCENES, [CLAIM], schema=None, onscreen=END)
            self.assertEqual(run(d, 'gate', 'j')[0], 2)
            open(os.path.join(J, 'VERIFY.md'), 'w').write('# Verification: j\n| claim | layer | verdict |\noverall: PASS\n')
            self.assertEqual(run(d, 'gate', 'j')[0], 0)
            os.remove(os.path.join(J, 'claims.json'))   # a toolchain fixture has no claims and nothing to verify
            os.remove(os.path.join(J, 'VERIFY.md')); self.assertEqual(run(d, 'gate', 'j')[0], 0)

    def tool(self, d, report):
        """A stand-in reviewer tool: prints some chatter and then the report."""
        f = os.path.join(d, 'fake-reviewer.sh')
        open(f, 'w').write('#!/bin/sh\ntest -f PROMPT.md || exit 9\necho "thinking about it"\ncat <<\'EOF\'\n' + report + 'EOF\n')
        os.chmod(f, os.stat(f).st_mode | stat.S_IXUSR)
        return {'P2V_REVIEWER': f'cmd:{f} {{prompt}}'}

    def test_review_with_a_tool(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            code, out = run(d, 'review', 'j', env=self.tool(d, REPORT_OK)); self.assertEqual(code, 2); self.assertIn('verification comes first', out)
            open(os.path.join(J, 'VERIFY.md'), 'w').write(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing']))
            code, out = run(d, 'review', 'j', env=self.tool(d, REPORT_BLOCKER)); self.assertEqual(code, 1, out)
            text = open(os.path.join(J, 'REVIEW.md')).read()
            self.assertIn('## Round 1', text); self.assertIn(f'inputs: {dg}', text); self.assertIn('findings: 1 BLOCKER, 1 MINOR · paper evidence found for 1 of 2', text)
            self.assertIn('#2 (MINOR, not found)', text); self.assertTrue(text.rstrip().endswith('review: BLOCKER'))   # the rows decide, not the tool's last line
            prompt = open(os.path.join(J, 'build', 'review', 'r1', 'PROMPT.md')).read()
            self.assertIn('Scope drift', prompt); self.assertNotIn('{', prompt.split('The report, in exactly this format')[0].replace('{job}', ''))
            self.assertTrue(os.path.exists(os.path.join(J, 'build', 'review', 'r1', 'paper.txt')))
            code, out = run(d, 'review', 'j', env=self.tool(d, REPORT_OK)); self.assertEqual(code, 1); self.assertIn('REVIEW_reply.md', out)   # nothing changed: no new round
            self.assertEqual(run(d, 'gate', 'j')[0], 2)
            os.utime(os.path.join(J, 'REVIEW.md'), (1, 1)); open(os.path.join(J, 'REVIEW_reply.md'), 'w').write('row 1: a.0 already names the setting (Sec. 1)\n')
            code, out = run(d, 'review', 'j', env=self.tool(d, REPORT_OK)); self.assertEqual(code, 0, out)
            text = open(os.path.join(J, 'REVIEW.md')).read(); self.assertIn('## Round 2', text); self.assertTrue(text.rstrip().endswith('review: OK'))
            p2 = open(os.path.join(J, 'build', 'review', 'r2', 'PROMPT.md')).read()
            self.assertIn('This is round 2', p2); self.assertIn('a.0 already names the setting', p2); self.assertIn('wrong slice', p2)
            self.assertEqual(run(d, 'gate', 'j')[0], 0)
            code, out = run(d, 'review', 'j', env=self.tool(d, REPORT_BLOCKER)); self.assertEqual(code, 0); self.assertIn('review OK for inputs', out)   # already passed

    def test_verify_with_a_tool(self):
        """A verifier that is another command-line tool: p2v runs it, files what it says, and holds it to the same rules."""
        def tool(d, body):
            f = os.path.join(d, 'fake-verifier.sh')
            open(f, 'w').write('#!/bin/sh\ntest -f build/VERIFY_brief.md || exit 9\necho "reading the paper"\ncat <<\'EOF\'\n' + body + 'EOF\n')
            os.chmod(f, os.stat(f).st_mode | stat.S_IXUSR)
            return {'P2V_VERIFIER': f'cmd:{f}', 'P2V_REVIEWER': 'off'}
        rows = lambda ids, verdict='ok': '| item | layer | verdict | note | fix |\n|---|---|---|---|---|\n' + ''.join(f'| {i} | 2 | {verdict} | Sec. 1 | none |\n' for i in ids)
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            code, out = run(d, 'verify', 'j', env=tool(d, 'I could not open the files.\n')); self.assertEqual(code, 3, out); self.assertFalse(os.path.exists(os.path.join(J, 'VERIFY.md')))
            code, out = run(d, 'verify', 'j', env=tool(d, '# Verification: j\n' + rows(['c1', 'flow', 'viewer', 'screen', 'licensing'], 'misleading') + '\noverall: FIX-AND-RERUN\n')); self.assertEqual(code, 1, out)
            text = open(os.path.join(J, 'VERIFY.md')).read(); self.assertIn(f'inputs: {dg}', text); self.assertIn('verifier: cmd:', text)   # stamped by p2v, not by the tool
            self.assertIn('Create or edit no file', open(os.path.join(J, 'build', 'VERIFY_brief.md')).read()); self.assertTrue(os.path.exists(os.path.join(J, 'build', 'refs', 'verification.md')))
            open(os.path.join(J, 'scenes.js'), 'a').write('// fixed\n'); os.utime(os.path.join(J, 'build', 'onscreen.json')); d2 = digest(d, 'j')
            code, out = run(d, 'verify', 'j', env=tool(d, '## Round 2\n' + rows(['c1', 'screen']) + '\noverall: PASS\n')); self.assertEqual(code, 0, out)
            text = open(os.path.join(J, 'VERIFY.md')).read(); self.assertIn('## Round 2', text); self.assertIn(f'inputs: {d2}', text); self.assertEqual(text.count('# Verification'), 1)
            self.assertEqual(run(d, 'gate', 'j', env={'P2V_REVIEWER': 'off'})[0], 0)
        with tempfile.TemporaryDirectory() as d:      # a PASS without a row for every id is not accepted from a tool either
            J, dg = self.job(d)
            code, out = run(d, 'verify', 'j', env=tool(d, '# Verification: j\n' + rows(['c1']) + '\noverall: PASS\n')); self.assertEqual(code, 3, out); self.assertIn('no row for', out)

    def test_review_tool_without_a_report(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            open(os.path.join(J, 'VERIFY.md'), 'w').write(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing']))
            code, out = run(d, 'review', 'j', env=self.tool(d, 'I could not read the files.\n')); self.assertEqual(code, 3, out)
            self.assertFalse(os.path.exists(os.path.join(J, 'REVIEW.md')))

    def test_review_by_a_subagent(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            open(os.path.join(J, 'VERIFY.md'), 'w').write(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing']))
            code, out = run(d, 'review', 'j', env={'P2V_REVIEWER': 'agent:sonnet'}); self.assertEqual(code, 5, out)
            self.assertIn('model "sonnet"', out); self.assertIn('REPORT.md', out)
            P = os.path.join(J, 'build', 'review', 'r1')
            open(os.path.join(P, 'REPORT.md'), 'w').write('no heading, no verdict\n')
            code, out = run(d, 'review', 'j', env={'P2V_REVIEWER': 'agent:sonnet'}); self.assertEqual(code, 5); self.assertIn('not in the required format', out)
            open(os.path.join(P, 'REPORT.md'), 'w').write(REPORT_OK)
            code, out = run(d, 'review', 'j', env={'P2V_REVIEWER': 'agent:sonnet'}); self.assertEqual(code, 0, out)
            self.assertIn('reviewer: agent:sonnet', open(os.path.join(J, 'REVIEW.md')).read())

    def test_two_rounds_then_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            def edit(n):   # a fix, then the preview again (a sheet older than the scenes is a WARN)
                open(os.path.join(J, 'scenes.js'), 'a').write(f'// fix {n}\n'); os.utime(os.path.join(J, 'build', 'onscreen.json'))
                return digest(d, 'j')
            for n in (1, 2, 3):
                dg = edit(n)
                open(os.path.join(J, 'VERIFY.md'), 'w').write(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing']))
                self.assertEqual(run(d, 'review', 'j', env=self.tool(d, REPORT_BLOCKER))[0], 1)
            dg = edit(4)
            open(os.path.join(J, 'VERIFY.md'), 'w').write(verify_md(dg, ['c1', 'flow', 'viewer', 'screen', 'licensing']))
            code, out = run(d, 'review', 'j', env=self.tool(d, REPORT_OK)); self.assertEqual(code, 1); self.assertIn('BLOCKED (needs user)', out)
            code, out = run(d, 'review', 'j', '--again', env=self.tool(d, REPORT_OK)); self.assertEqual(code, 0, out)

    def test_models(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = run(d, 'models'); self.assertEqual(code, 0); self.assertIn('reviewer  agent', out)
            code, out = run(d, 'models', 'reviewer=agent:haiku', 'writer=sonnet'); self.assertEqual(code, 0, out)
            self.assertEqual(json.load(open(os.path.join(d, 'p2v.config.json'))), {'reviewer': 'agent:haiku', 'writer': 'sonnet'})
            self.assertIn('reviewer  agent:haiku', run(d, 'models')[1])
            self.assertIn('reviewer  off', run(d, 'models', env={'P2V_REVIEWER': 'off'})[1])
            self.assertNotEqual(run(d, 'models', 'reviewer=nonsense')[0], 0); self.assertNotEqual(run(d, 'models', 'verifier=off')[0], 0)

    def test_status(self):
        with tempfile.TemporaryDirectory() as d:
            J, dg = self.job(d)
            code, out = run(d, 'status', 'j'); self.assertEqual(code, 0, out)
            self.assertIn('ok  5 check', out); self.assertIn('--  9 verify', out); self.assertIn('next: p2v verify j', out)



import story  # noqa: E402

STORY_SCENES = [
    {'id': 'a', 'q': 'How accurate is the method?', 's': [['Accuracy reaches 60.9 on ImageNet validation with the base model.', 'Accuracy reaches 60.9 on ImageNet validation with the base model.']]},
    {'id': 'end', 's': [['Thanks for watching.', 'Thanks for watching.']]}]
PLAN = {'question': 'How well does the method work?', 'answer': 'It reaches 60.9 on ImageNet validation with the base model.'}
STORY_PASS = '# Story j\nretell: it is accurate.\nquestion: how accurate?\n| scene | for the viewer | link | shape | note | fix |\n|---|---|---|---|---|---|\n| a | the result | start | explains | a.0 | none |\ncore: landed\nstory: PASS\n'
STORY_LIST = STORY_PASS.replace('| explains |', '| lists |').replace('a.0 | none', 'a.0 | open on why accuracy matters')


class Story(unittest.TestCase):
    def job(self, d, plan=PLAN, scenes=STORY_SCENES):
        J = make_job(d, 'j', scenes, [CLAIM], onscreen=END)
        doc = json.load(open(os.path.join(J, 'script.json')))
        if plan is not None: doc['story'] = plan
        json.dump(doc, open(os.path.join(J, 'script.json'), 'w'))
        os.utime(os.path.join(J, 'build', 'onscreen.json'))   # the preview is as new as the script
        return J

    def tool(self, d, report):
        f = os.path.join(d, 'fake-story.sh')
        open(f, 'w').write('#!/bin/sh\ntest -f transcript.md || exit 9\ngrep -q "Story" PROMPT.md || exit 9\necho "listening"\ncat <<\'EOF\'\n' + report + 'EOF\n')
        os.chmod(f, os.stat(f).st_mode | stat.S_IXUSR)
        return {'P2V_STORY': f'cmd:{f}', 'P2V_REVIEWER': 'off'}

    def test_plan_gaps(self):
        sc = lambda *qs: [{'id': f's{i}', 'q': q, 's': [['x', 'x']]} for i, q in enumerate(qs)] + [{'id': 'end', 's': [['x', 'x']]}]
        self.assertEqual(story.plan_gaps({'scenes': sc('')}), [])                                   # a job made before the story step
        self.assertEqual(story.plan_gaps({'story': PLAN, 'scenes': sc('Why?', 'How?')}), [])
        whats = lambda scr: ' '.join(w for _, w in story.plan_gaps(scr))
        self.assertIn('no "answer"', whats({'story': {'question': 'Why?'}, 'scenes': sc('Why?')}))
        self.assertIn('not a question', whats({'story': {'question': 'It works.', 'answer': 'x'}, 'scenes': sc('Why?')}))
        self.assertIn('has no "q"', whats({'story': PLAN, 'scenes': sc('Why?', '')}))
        self.assertIn('same as scene s0', whats({'story': PLAN, 'scenes': sc('Why does it work?', 'Why  does it work?')}))
        t = json.load(open(os.path.join(ROOT, 'templates', 'job', 'script.json')))
        self.assertIn('placeholder', whats(t))                                                         # the template itself is not a plan

    def test_hints(self):
        scr = {'lang': 'en', 'scenes': [{'id': 't', 's': [['Title.', 'x']]},
                                        {'id': 'a', 's': [['Cars need depth.', 'x'], ['Six cameras are used.', 'x'], ['Also, the model predicts boxes.', 'x'], ['Another head does occupancy.', 'x']]},
                                        {'id': 'b', 's': [['Quantum cats purr loudly.', 'x']]},
                                        {'id': 'c', 's': [['So the cats need a model too.', 'x'], ['That is why the boxes matter, because cats move.', 'x'], ['But they are fast.', 'x']]},
                                        {'id': 'end', 's': [['Bye.', 'x']]}]}
        got = [(w, k) for w, k, _ in story.hints(scr)]
        self.assertEqual(got, [('a', 'list'), ('b', 'jump')])
        self.assertEqual(story.hints({**scr, 'lang': 'ko'}), [])

    def test_judge(self):
        scr = {'scenes': STORY_SCENES}
        self.assertEqual(story.judge(STORY_PASS, scr), ('PASS', []))
        v, probs = story.judge(STORY_LIST, scr); self.assertEqual(v, 'FIX'); self.assertIn('a: lists (open on why accuracy matters)', probs)   # the rows decide, not the last line
        self.assertEqual(story.judge(STORY_PASS.replace('landed', 'missed'), scr)[0], 'FIX')
        self.assertIn('a: no row', story.judge(STORY_PASS.replace('| a |', '| b |'), scr)[1])
        self.assertIsNone(story.extract('no report here'))
        self.assertTrue(story.extract('chatter\n' + STORY_PASS + 'more chatter').endswith('story: PASS'))

    def test_check_warns_on_an_incomplete_plan(self):
        with tempfile.TemporaryDirectory() as d:
            self.job(d, plan={'question': 'How well does it work?'})
            code, out = check(d, 'j'); self.assertIn('WARN   story', out); self.assertIn('no "answer"', out)

    def test_story_read_by_a_subagent(self):
        with tempfile.TemporaryDirectory() as d:
            J = self.job(d)
            code, out = run(d, 'story', 'j', env={'P2V_REVIEWER': 'off'}); self.assertEqual(code, 5, out); self.assertIn('story reader', out)
            P = os.path.join(J, 'build', 'story', 'r1')
            for f in ('transcript.md', 'plan.md', 'abstract.txt', 'hints.md', 'PROMPT.md', 'inputs'): self.assertTrue(os.path.exists(os.path.join(P, f)), f)
            self.assertFalse(os.path.exists(os.path.join(P, 'paper.txt'))); self.assertFalse(os.path.exists(os.path.join(P, 'claims.json')))   # it judges no facts
            self.assertIn('Accuracy reaches 60.9', open(os.path.join(P, 'transcript.md')).read())
            self.assertIn('How accurate is the method?', open(os.path.join(P, 'plan.md')).read())
            self.assertNotIn('{', open(os.path.join(P, 'PROMPT.md')).read().split('The report, in exactly this format')[0].replace('{job}', ''))
            code, out = run(d, 'verify', 'j', env={'P2V_REVIEWER': 'off'}); self.assertEqual(code, 2, out); self.assertIn('story read comes first', out)
            self.assertEqual(run(d, 'gate', 'j')[0], 2)
            open(os.path.join(P, 'REPORT.md'), 'w').write(STORY_PASS)
            code, out = run(d, 'story', 'j', env={'P2V_REVIEWER': 'off'}); self.assertEqual(code, 0, out)
            text = open(os.path.join(J, 'STORY.md')).read(); self.assertIn('## Round 1', text); self.assertIn(f'inputs: {story.digest(json.load(open(os.path.join(J, "script.json"))))}', text)
            code, out = run(d, 'verify', 'j', env={'P2V_REVIEWER': 'off'}); self.assertEqual(code, 5, out)   # on to verification
            self.assertIn('fresh subagent', out)

    def test_story_rounds_with_a_tool(self):
        with tempfile.TemporaryDirectory() as d:
            J = self.job(d)
            code, out = run(d, 'story', 'j', env=self.tool(d, 'I could not read it.\n')); self.assertEqual(code, 3, out)
            code, out = run(d, 'story', 'j', env=self.tool(d, STORY_LIST.replace('story: PASS', 'story: PASS'))); self.assertEqual(code, 1, out)
            self.assertIn('a: lists', out); self.assertIn('Rewrite what', out)
            text = open(os.path.join(J, 'STORY.md')).read(); self.assertTrue(text.rstrip().endswith('story: FIX')); self.assertIn("the reader's own last line said PASS", text)
            code, out = run(d, 'story', 'j', env=self.tool(d, STORY_PASS)); self.assertEqual(code, 1); self.assertIn('Rewrite what', out)   # nothing changed: no new round
            # the writer rewrites the scene: the script changes, a new round reads it with the earlier report
            doc = json.load(open(os.path.join(J, 'script.json')))
            doc['scenes'][0]['s'][0] = ['So how accurate is it? It reaches 60.9 on ImageNet validation with the base model.'] * 2
            json.dump(doc, open(os.path.join(J, 'script.json'), 'w'))
            code, out = run(d, 'story', 'j', env=self.tool(d, STORY_PASS)); self.assertEqual(code, 0, out)
            p2 = open(os.path.join(J, 'build', 'story', 'r2', 'PROMPT.md')).read()
            self.assertIn('This is a later round', p2); self.assertIn('scenes changed: a', p2); self.assertIn('open on why accuracy matters', p2)
            self.assertTrue(open(os.path.join(J, 'STORY.md')).read().rstrip().endswith('story: PASS'))
            # a later change to a subtitle makes the read stale again: verification and the render wait for it
            doc['scenes'][0]['s'][0] = ['Accuracy reaches 60.9 on ImageNet validation with the base model.'] * 2
            json.dump(doc, open(os.path.join(J, 'script.json'), 'w'))
            code, out = run(d, 'verify', 'j', env={'P2V_REVIEWER': 'off'}); self.assertEqual(code, 2); self.assertIn('story read comes first', out)

    def test_three_rounds_then_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            J = self.job(d)
            for i in range(3):
                doc = json.load(open(os.path.join(J, 'script.json'))); doc['story']['answer'] = f'It reaches 60.9 on ImageNet validation with the base model, try {i}.'
                json.dump(doc, open(os.path.join(J, 'script.json'), 'w'))
                code, out = run(d, 'story', 'j', env=self.tool(d, STORY_LIST)); self.assertEqual(code, 1, out)
            doc['story']['answer'] = 'It reaches 60.9 on ImageNet validation with the base model, try 4.'; json.dump(doc, open(os.path.join(J, 'script.json'), 'w'))
            code, out = run(d, 'story', 'j', env=self.tool(d, STORY_LIST)); self.assertEqual(code, 1); self.assertIn('BLOCKED', out)

    def test_older_jobs_and_off(self):
        with tempfile.TemporaryDirectory() as d:
            self.job(d, plan=None)
            code, out = run(d, 'story', 'j'); self.assertEqual(code, 0); self.assertIn('not held to it', out)
            code, out = run(d, 'verify', 'j', env={'P2V_REVIEWER': 'off'}); self.assertEqual(code, 5, out)    # no story plan: verification as before
        with tempfile.TemporaryDirectory() as d:
            self.job(d)
            code, out = run(d, 'verify', 'j', env={'P2V_STORY': 'off', 'P2V_REVIEWER': 'off'}); self.assertEqual(code, 5, out)
            self.assertIn('story     off', run(d, 'models', env={'P2V_STORY': 'off'})[1])

    def test_status(self):
        with tempfile.TemporaryDirectory() as d:
            self.job(d)
            code, out = run(d, 'status', 'j'); self.assertEqual(code, 0, out)
            self.assertIn('ok  5 check', out); self.assertIn('--  5b story', out); self.assertIn('next: p2v story j', out)


if __name__ == '__main__':
    unittest.main(verbosity=1, warnings='ignore')
