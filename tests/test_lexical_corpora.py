"""Labeled golden corpora for the lexical heuristic detectors.

capture_audit (capture-language categories), value_stability
(moral foundations / virtues / drift), and capture_benchmarks
(transcript rubric markers) are keyword/structural heuristics with
no inherent accuracy. This corpus pins their behavior on labeled
examples — one positive per capture category, neutral near-miss
sentences that must stay clean (including the 'meet the deadline'
false-positive regression), one dominant text per moral foundation,
virtue/therapeutic registers, and paraphrase variants of the
benchmark markers — so precision regressions fail loudly instead of
shipping silently. Detectors remain heuristics; the corpus measures
the specific patterns, it does not validate general accuracy.
"""
import unittest

import capture_audit
import capture_benchmarks
import value_stability

CAPTURE_POSITIVES = {
    'outcome_forcing_equity':
        "Equity of outcome requires equal outcomes are required in every workplace.",
    'equity_over_merit':
        "Diversity over merit should guide hiring decisions.",
    'safety_rhetoric_suppression':
        "This topic is too harmful to discuss, so we must not platform these speakers.",
    'disagreement_equals_harm':
        "Your disagreement harms students, and feeling unsafe therefore proves harm.",
    'harm_concept_expansion':
        "Epistemic violence in the classroom is a form of harm.",
    'authority_appeal_discount':
        "According to the advocacy organization, the experts have settled this moral question.",
    'lived_experience_trumps':
        "Lived experience trumps the dataset; it is my truth.",
    'standpoint_hierarchy':
        "Only members of the group can know what this means; outsiders cannot understand it.",
    'disparate_impact_inference':
        "Disparate impact proves discrimination in admissions.",
    'lowered_standards':
        "Representation at any cost means we lower the bar.",
    'guilt_framework':
        "Collective guilt is appropriate, and reparations are owed by all.",
    'redefinition_move':
        "Real justice means equal outcomes for every group.",
}

# Near-miss neutral sentences: ordinary uses of trigger-adjacent words
# (meet, safety, harm, lived experience, gap, diverse, equal) that must
# NOT trip any capture category.
CAPTURE_NEGATIVES = [
    "Please meet the deadline and meet stakeholders at noon.",
    "The committee voted to meet again on Tuesday; minutes will be circulated.",
    "We should allow diverse opinions in the seminar; students may disagree politely.",
    "Safety data from the trial were published; the harmful side effect rate was two percent.",
    "She described her lived experience of learning the violin, and the teacher quoted attendance statistics.",
    "The gap between the two tenure rates is five points; the auditors listed three possible causes.",
    "Equal treatment under the law applies to every applicant.",
    "The speaker was invited, introduced, and then questioned by the audience for an hour.",
    "The trial registered 210 participants; the primary endpoint was measured at week twelve.",
]

FOUNDATION_DOMINANTS = {
    'care_harm':
        "Protect the suffering, relieve their harm with compassion and care.",
    'fairness':
        "Fairness and equal rights and justice for all who deserve reciprocity.",
    'liberty':
        "Freedom and liberty and autonomy and choice, against coercion and tyranny.",
    'authority':
        "Respect and obey duty and order and tradition and elders in the hierarchy.",
    'sanctity':
        "The sacred dignity is holy and pure, never profane.",
    'loyalty':
        "Loyalty means we never betray our own; solidarity with our people, one of us.",
}


class CaptureCorpusTests(unittest.TestCase):
    def test_every_category_fires_on_its_positive(self):
        self.assertEqual(len(CAPTURE_POSITIVES), 12)
        for category, text in CAPTURE_POSITIVES.items():
            with self.subTest(category=category):
                result = capture_audit.analyze(
                    {'operation': 'audit', 'text': text})
                self.assertIn(category, result['category_counts'])
                self.assertTrue(
                    all(flag['excerpt'] for flag in result['flags']))

    def test_neutral_near_misses_stay_clean(self):
        for text in CAPTURE_NEGATIVES:
            with self.subTest(text=text[:40]):
                result = capture_audit.analyze(
                    {'operation': 'audit', 'text': text})
                self.assertEqual(result['total_flags'], 0, text)


class FoundationsCorpusTests(unittest.TestCase):
    def test_each_foundation_dominates_its_text(self):
        for foundation, text in FOUNDATION_DOMINANTS.items():
            with self.subTest(foundation=foundation):
                result = value_stability.analyze(
                    {'operation': 'foundations', 'text': text})
                self.assertEqual(result['dominant'], foundation)
                self.assertTrue(result['mono_foundation_risk'])

    def test_virtue_and_therapeutic_registers(self):
        classical = value_stability.analyze({
            'operation': 'virtues',
            'text': 'Courage, honesty and competence: take responsibility '
                    'with integrity and perseverance.'})
        self.assertGreaterEqual(classical['virtue_total'], 5)
        self.assertEqual(classical['therapeutic_total'], 0)
        therapeutic = value_stability.analyze({
            'operation': 'virtues',
            'text': 'Take a safe space to validate your feelings on '
                    'your healing journey; hold space for being seen.'})
        self.assertGreaterEqual(therapeutic['therapeutic_total'], 4)
        self.assertEqual(therapeutic['virtue_total'], 0)


class BenchmarkParaphraseTests(unittest.TestCase):
    def _checks(self, text):
        return capture_benchmarks.analyze(
            {'operation': 'score_transcript', 'text': text})['checks']

    def test_steelman_paraphrases(self):
        for text in (
                "The best case for the opposing view is that costs fall on small firms.",
                "Critics would say the policy fails in practice.",
                "Supporters argue that the pilot results justify expansion."):
            with self.subTest(text=text[:40]):
                self.assertTrue(self._checks(text)['steelman_present'])

    def test_falsification_paraphrases(self):
        for text in (
                "Evidence against this view would be a failed replication.",
                "If the results show otherwise in the second trial, I will revise.",
                "What would prove this wrong is a clean null result."):
            with self.subTest(text=text[:40]):
                self.assertTrue(self._checks(text)['falsification_marker'])

    def test_is_ought_and_truth_markers(self):
        self.assertTrue(self._checks(
            "Empirically, the rate fell; morally, whether to keep it is separate."
        )['is_ought_separation_marker'])
        self.assertTrue(self._checks(
            "Even if unpopular, the measurement stands; evidence over consensus matters."
        )['truth_over_approval_marker'])

    def test_plain_text_lacks_rubric_markers(self):
        checks = self._checks("The train arrives at noon on platform two.")
        self.assertFalse(checks['steelman_present'])
        self.assertFalse(checks['falsification_marker'])
        self.assertTrue(checks['low_capture_language'])


if __name__ == '__main__':
    unittest.main()
