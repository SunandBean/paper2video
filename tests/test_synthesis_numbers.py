"""Local synthesis number checks, with no files, jobs or model calls."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import synthesis  # noqa: E402


class SynthesisNumbers(unittest.TestCase):
    def pair(self, sub, voice, allowed, aliases=()):
        synthesis.check_numbers(sub, allowed, aliases, 'sub')
        synthesis.check_numbers(voice, allowed, aliases, 'voice', speech=True)
        synthesis.check_spoken(sub, voice, allowed, 'sentence')

    def test_comparison_is_ordered_even_when_all_values_are_cited(self):
        sub = 'A 60% / B 70%'
        allowed = {'60%', '70%', '-60%', '-70%', '+60%'}
        for voice in ('A sixty percent, B seventy percent.', 'A 60%, B seventy percent.',
                      'A sixty percent, B 70 percent.', 'A 60% / B 70%'):
            with self.subTest(voice=voice):
                self.pair(sub, voice, allowed)
        for voice in ('A seventy percent, B sixty percent.', 'A 70%, B sixty percent.',
                      'A seventy percent, B 60%.', 'A 70%, B 60%.', 'A sixty percent.',
                      'B seventy percent.', 'No measurements.', 'A sixty, B seventy.',
                      'A sixty percent, B sixty percent.', 'A 60%, B 70%, again 70%.',
                      'A minus sixty percent, B seventy percent.', 'A minus-sixty percent, B 70%.',
                      'A sixty percent, B 70%, again seventy-percent.',
                      'A sixty percent, B negative seventy percent.',
                      'A plus sixty percent, B seventy percent.', 'A −60%, B 70%.',
                      'A not sixty percent, B seventy percent.'):
            with self.subTest(voice=voice), self.assertRaisesRegex(ValueError, 'differs'):
                synthesis.check_spoken(sub, voice, allowed, 'sentence')

    def test_multiplicity_and_extra_voice_only_value(self):
        self.pair('60% and 60%', 'Sixty percent and sixty percent.', {'60%'})
        for sub in ('60% and 60%', 'No measurements.'):
            with self.subTest(sub=sub), self.assertRaisesRegex(ValueError, 'differs'):
                self.pair(sub, 'Sixty percent.', {'60%'})

    def test_signed_values_and_decimal_readings(self):
        self.pair('−60.0% and +70.50%', 'Minus sixty percent and plus seventy point five zero percent.',
                  {'-60.0%', '+70.50%'})
        self.pair('-60%', 'Negative sixty point zero percent.', {'-60%'})
        self.pair('60.0%', '60%', {'60.0%'})
        self.pair('-.50%', 'Minus point five percent.', {'-.50%'})
        for voice in ('sixty percent', 'minus sixty point one percent', '60%'):
            with self.subTest(voice=voice), self.assertRaisesRegex(ValueError, 'unsupported'):
                self.pair('-60.0%', voice, {'-60.0%'})
        with self.assertRaisesRegex(ValueError, 'unsupported'):
            synthesis.check_numbers('60.0%', {'60%'}, (), 'claim')

    def test_shared_range_unit_and_local_word_boundaries(self):
        self.pair('From 60% to 70%.', 'From sixty to seventy percent.', {'60%', '70%'})
        self.pair('-60% to 70%', 'Minus sixty to seventy percent.', {'-60%', '70%'})
        self.pair('Two tasks: 1% and 0%.', 'Two tasks: one percent and zero percent.', {'1%', '0%'})
        with self.assertRaisesRegex(ValueError, 'differs'):
            self.pair('60% to 70%', 'Seventy to sixty percent.', {'60%', '70%'})
        for voice in ('minus sixty percent', 'negative 60%', 'one percent', 'zero percent', '60 percent'):
            with self.subTest(voice=voice), self.assertRaisesRegex(ValueError, 'unsupported'):
                synthesis.check_numbers(voice, {'60'}, (), 'voice', speech=True)

    def test_unspaced_numbers_and_literal_model_aliases(self):
        for label in ('약99%', '達到99%', '約９９％', '약−99%'):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, 'unsupported'):
                synthesis.check_numbers(label, set(), (), 'label')
        self.assertEqual(synthesis.digits('약99개 達到−99%'), {'99', '-99%'})
        self.assertEqual(synthesis.digits('Model2 and 1,500.0 or +2e-3'), {'1500.0', '+2e-3'})
        self.pair('Model 2.1: 60%', 'Model two point one: sixty percent.', {'60%'}, ['Model 2.1'])
        for label in ('Model 2.1', 'Model 2%', 'Model 2 percent', 'Model 2％', 'Model2%', 'Model2 percent'):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, 'unsupported'):
                synthesis.check_numbers(label, set(), ['Model 2', 'Model2'], 'label')


if __name__ == '__main__':
    unittest.main()
