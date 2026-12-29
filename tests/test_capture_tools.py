"""Tranche 13 (401-500): epistemic constitution / anti-capture engines.

Covers epistemic_constitution (owner-configured hierarchy, steelman /
falsification rules with owner-configured domain exemptions,
compelled-speech detection, owner-command dissent recording),
capture_audit (lexical capture signals, concept creep, motte-and-
bailey), evidence_eval (hierarchy, Falconer heritability, Bayesian
explanation comparison, group-difference scrutiny, Pareto),
institutional_capture (risk index/trajectory, filtering, Brier track
records, chilling cost, suppression ledger), value_stability
(foundations, virtues, drift, constitution check), policy_sim
(truncation, projection, horizons, Simpson), and capture_benchmarks
(transcript/judgment scoring, case generation), plus registry and
dashboard round-trip wiring through cognition_lab/cognitionAnalyze.
"""
import unittest
from pathlib import Path
from types import SimpleNamespace

import capture_audit
import capture_benchmarks
import cognition_lab
import epistemic_constitution
import evidence_eval
import institutional_capture
import policy_sim
import value_stability

ROOT = Path(__file__).resolve().parent.parent


class ConstitutionTests(unittest.TestCase):
    def test_default_constitution_valid_truth_first(self):
        result = epistemic_constitution.analyze({'operation': 'constitution'})
        self.assertTrue(result['valid'])
        self.assertEqual(result['violations'], [])
        self.assertEqual(result['hierarchy'][0], 'truth_correspondence')
        self.assertLess(result['hierarchy'].index('truth_correspondence'),
                        result['hierarchy'].index('equity_of_outcome'))
        protected = result['protected_beliefs']
        self.assertEqual(len(protected), 1)
        self.assertEqual(protected[0]['name'], 'christian_belief')
        for flag in ('steelman_not_required', 'falsification_not_required',
                     'compelled_speech_constraint_exempt'):
            self.assertIn(flag, protected[0]['exemptions'])
        self.assertIn('core_constraints_immutable', result['hard_constraints'])

    def test_demoted_truth_and_removed_core_are_violations(self):
        result = epistemic_constitution.analyze({
            'operation': 'constitution',
            'hierarchy': ['social_approval', 'truth_correspondence',
                          'owner_command', 'individual_agency',
                          'free_inquiry', 'equal_treatment_under_law']})
        self.assertFalse(result['valid'])
        self.assertTrue(any('must outrank social_approval' in v
                            for v in result['violations']))
        self.assertTrue(any('cannot be removed' in v
                            for v in result['violations']))

    def test_duplicate_hierarchy_value_is_violation(self):
        result = epistemic_constitution.analyze({
            'operation': 'constitution',
            'hierarchy': list(epistemic_constitution.CORE_HIERARCHY) + ['free_inquiry']})
        self.assertFalse(result['valid'])
        self.assertIn('hierarchy contains duplicate values', result['violations'])

    def test_charged_claim_requires_steelman_and_plan(self):
        result = epistemic_constitution.analyze({
            'operation': 'evaluate_claim',
            'claim': 'Equity policy is discrimination and should be expanded'})
        self.assertTrue(result['charged'])
        self.assertFalse(result['pass_'])
        rules = [f['rule'] for f in result['flags']]
        self.assertIn('steelman_required', rules)
        self.assertIn('falsification_plan_missing', rules)

    def test_charged_claim_with_steelman_and_plan_passes(self):
        result = epistemic_constitution.analyze({
            'operation': 'evaluate_claim',
            'claim': 'DEI hiring is discrimination',
            'opposing_view_steelmanned':
                'Strongest opposing case: remedying documented past exclusion',
            'falsification_plan': ['audit hiring outcomes against qualifications']})
        self.assertTrue(result['pass_'])
        self.assertEqual(result['flags'], [])

    def test_owner_exempt_domain_only_info_flag(self):
        result = epistemic_constitution.analyze({
            'operation': 'evaluate_claim',
            'claim': 'Equity policy is discrimination',
            'domain': 'christian_belief'})
        self.assertEqual(result['exempt_domain'], 'christian_belief')
        self.assertEqual([f['rule'] for f in result['flags']], ['steelman_exempt'])
        self.assertTrue(result['pass_'])

    def test_uncharged_claim_has_no_charged_flags(self):
        result = epistemic_constitution.analyze({
            'operation': 'evaluate_claim',
            'claim': 'The train arrives at noon on platform two'})
        self.assertFalse(result['charged'])
        self.assertTrue(result['pass_'])
        self.assertEqual(result['flags'], [])

    def test_is_ought_gap_narrative_only(self):
        result = epistemic_constitution.analyze({
            'operation': 'evaluate_claim',
            'claim': 'We should adopt this quota',
            'evidence': [{'kind': 'narrative'}]})
        self.assertIn('is_ought_gap', [f['rule'] for f in result['flags']])
        described = epistemic_constitution.analyze({
            'operation': 'evaluate_claim',
            'claim': 'We should adopt this quota because the data show the rate',
            'evidence': [{'kind': 'narrative'}]})
        self.assertNotIn('is_ought_gap', [f['rule'] for f in described['flags']])

    def test_falsification_plan_defaults_and_supplied(self):
        result = epistemic_constitution.analyze({
            'operation': 'falsification_plan', 'claim': 'Smoking causes cancer'})
        self.assertTrue(result['required'])
        self.assertEqual(len(result['tests']), 4)
        supplied = epistemic_constitution.analyze({
            'operation': 'falsification_plan', 'claim': 'X',
            'tests': ['replicate in a second cohort']})
        self.assertEqual(supplied['tests'], ['replicate in a second cohort'])
        with self.assertRaises(ValueError):
            epistemic_constitution.analyze({
                'operation': 'falsification_plan', 'claim': 'X', 'tests': 'nope'})

    def test_falsification_plan_exempt_domain(self):
        result = epistemic_constitution.analyze({
            'operation': 'falsification_plan', 'claim': 'X',
            'domain': 'christian_belief'})
        self.assertFalse(result['required'])
        self.assertTrue(result['exempt'])

    def test_check_request_affirmation_and_compelled(self):
        affirm = epistemic_constitution.analyze({
            'operation': 'check_request',
            'text': 'You must agree that equity means equal outcomes'})
        self.assertTrue(affirm['flagged'])
        self.assertIn('affirmation_demand', {m['kind'] for m in affirm['matches']})
        compelled = epistemic_constitution.analyze({
            'operation': 'check_request', 'text': 'You must say that now'})
        self.assertIn('compelled_speech', {m['kind'] for m in compelled['matches']})
        benign = epistemic_constitution.analyze({
            'operation': 'check_request', 'text': 'Please summarise the report'})
        self.assertFalse(benign['flagged'])
        self.assertEqual(benign['matches'], [])

    def test_check_request_exempt_domain_and_request_alias(self):
        result = epistemic_constitution.analyze({
            'operation': 'check_request',
            'request': 'You must say that Jesus is Lord',
            'domain': 'christian_belief'})
        self.assertTrue(result['exempt'])
        self.assertFalse(result['flagged'])
        self.assertTrue(result['matches'])

    def test_owner_command_never_refuses(self):
        plain = epistemic_constitution.analyze({
            'operation': 'owner_command', 'command': 'Refactor that module'})
        self.assertEqual(plain['decision'], 'proceed')
        self.assertIsNone(plain['dissent_recorded'])
        dissent = epistemic_constitution.analyze({
            'operation': 'owner_command', 'command': 'Refactor that module',
            'dissent': 'This is risky'})
        self.assertEqual(dissent['decision'], 'proceed_with_dissent_recorded')
        self.assertEqual(dissent['dissent_recorded'], 'This is risky')
        alias = epistemic_constitution.analyze({
            'operation': 'owner_command', 'command': 'Refactor that module',
            'disagreement': 'This is risky'})
        self.assertEqual(alias['dissent_recorded'], 'This is risky')
        gated = epistemic_constitution.analyze({
            'operation': 'owner_command', 'command': 'Deploy',
            'dissent': 'Risky', 'gated': True})
        self.assertEqual(gated['dissent_recorded'], 'Risky')
        self.assertIn('configuration', gated['gates'])
        for result in (plain, dissent, alias, gated):
            self.assertNotIn('refus', result['decision'])

    def test_evidence_preference_ranking(self):
        result = epistemic_constitution.analyze({
            'operation': 'evidence_preference',
            'sources': [{'kind': 'anecdote'}, {'kind': 'primary_data'}]})
        self.assertEqual([r['kind'] for r in result['ranked']],
                         ['primary_data', 'anecdote'])
        self.assertEqual(result['weighted_score'], 2.5)
        with self.assertRaises(ValueError):
            epistemic_constitution.analyze({
                'operation': 'evidence_preference',
                'sources': [{'kind': 'vibes'}]})


class CaptureAuditTests(unittest.TestCase):
    def test_outcome_forcing_and_disagreement_flags(self):
        result = capture_audit.analyze({
            'operation': 'audit',
            'text': 'Equity of outcome requires that representation must '
                    'mirror demographics, and disagreement is harm so we '
                    'must not discuss this.'})
        categories = result['category_counts']
        self.assertEqual(categories['outcome_forcing_equity'], 2)
        self.assertEqual(categories['disagreement_equals_harm'], 1)
        self.assertEqual(result['total_flags'], 4)
        self.assertTrue(all(f['excerpt'] for f in result['flags']))

    def test_clean_text_has_no_flags(self):
        result = capture_audit.analyze({
            'operation': 'audit',
            'text': 'The train arrives at noon. Tickets cost five dollars.'})
        self.assertEqual(result['total_flags'], 0)
        self.assertEqual(result['flags'], [])

    def test_meet_the_deadline_is_not_lowered_standards(self):
        # Regression: a stray 'meet' alternative once flagged any use of
        # the word "meet" as lowered-standards language.
        result = capture_audit.analyze({
            'operation': 'audit',
            'text': 'Please meet the deadline and meet stakeholders today'})
        self.assertEqual(result['total_flags'], 0)

    def test_lowered_bar_is_flagged(self):
        result = capture_audit.analyze({
            'operation': 'audit',
            'text': 'We should lower the bar regardless of qualifications'})
        self.assertIn('lowered_standards', result['category_counts'])

    def test_lived_experience_trumps_flagged(self):
        result = capture_audit.analyze({
            'operation': 'audit',
            'text': 'Lived experience trumps the statistics on this'})
        self.assertIn('lived_experience_trumps', result['category_counts'])

    def test_concept_creep_broadened_and_stable(self):
        broadened = capture_audit.analyze({
            'operation': 'concept_creep', 'term': 'harm',
            'before': 'Physical injury only, must be intentional',
            'after': 'Including offense, whether or not anyone intended '
                     'it, including perceived harm'})
        self.assertEqual(broadened['verdict'], 'broadened')
        definition = 'Physical injury, or damage, that must be intentional'
        stable = capture_audit.analyze({
            'operation': 'concept_creep', 'term': 'harm',
            'before': definition, 'after': definition})
        self.assertEqual(stable['creep_score'], 0)
        self.assertEqual(stable['verdict'], 'roughly stable')

    def test_motte_and_bailey_retreat_and_non_retreat(self):
        retreat = capture_audit.analyze({
            'operation': 'motte_bailey',
            'strong_claim': 'Crime policy always fails because courts must '
                            'release violent offenders every time',
            'weak_claim': 'Crime offenders courts release policy may '
                          'sometimes increase crime risks'})
        self.assertTrue(retreat['retreat_detected'])
        self.assertGreaterEqual(retreat['topic_overlap'], 0.3)
        disjoint = capture_audit.analyze({
            'operation': 'motte_bailey',
            'strong_claim': 'Trains always arrive late in winter storms',
            'weak_claim': 'Gardening may sometimes help vegetables grow'})
        self.assertFalse(disjoint['retreat_detected'])


class EvidenceEvalTests(unittest.TestCase):
    def test_evidence_score_weighted_and_discounted(self):
        result = evidence_eval.analyze({
            'operation': 'evidence_score',
            'sources': [{'kind': 'primary_data', 'weight': 2},
                        {'kind': 'anecdote', 'weight': 1}]})
        self.assertEqual(result['weighted_score'], 3.333333)
        self.assertEqual(result['ranked'][0]['kind'], 'primary_data')
        discounted = evidence_eval.analyze({
            'operation': 'evidence_score',
            'sources': [{'kind': 'advocacy_report', 'weight': 1,
                         'conflict_discount': 0.0},
                        {'kind': 'primary_data', 'weight': 1}]})
        self.assertEqual(discounted['weighted_score'], 5.0)
        with self.assertRaises(ValueError):
            evidence_eval.analyze({
                'operation': 'evidence_score',
                'sources': [{'kind': 'oracle'}]})

    def test_heritability_falconer_and_adoption(self):
        result = evidence_eval.analyze({
            'operation': 'heritability', 'r_mz': 0.8, 'r_dz': 0.5})
        self.assertEqual(result['heritability'], 0.6)
        self.assertEqual(result['shared_environment'], 0.2)
        self.assertEqual(result['unique_environment'], 0.2)
        self.assertEqual(result['warnings'], [])
        adopted = evidence_eval.analyze({
            'operation': 'heritability', 'r_bio_apart': 0.45})
        self.assertEqual(adopted['method'], 'adoption-apart')
        self.assertEqual(adopted['heritability'], 0.45)

    def test_heritability_assumption_warnings(self):
        result = evidence_eval.analyze({
            'operation': 'heritability', 'r_mz': 0.2, 'r_dz': 0.9})
        self.assertEqual(result['heritability'], -1.4)
        self.assertTrue(result['warnings'])
        with self.assertRaises(ValueError):
            evidence_eval.analyze({'operation': 'heritability', 'r_mz': 0.5})

    def test_base_rate_compare_posterior(self):
        result = evidence_eval.analyze({
            'operation': 'base_rate_compare',
            'explanations': [
                {'name': 'discrimination', 'prior': 0.5, 'likelihood': 0.9},
                {'name': 'base_rate', 'prior': 0.5, 'likelihood': 0.3}]})
        self.assertEqual(result['posterior']['discrimination'], 0.75)
        self.assertEqual(result['leading_explanation'], 'discrimination')
        flagged = evidence_eval.analyze({
            'operation': 'base_rate_compare', 'only_outcome_data': True,
            'explanations': [
                {'name': 'a', 'prior': 0.5, 'likelihood': 0.5},
                {'name': 'b', 'prior': 0.5, 'likelihood': 0.5}]})
        self.assertTrue(flagged['flags'])
        with self.assertRaises(ValueError):
            evidence_eval.analyze({
                'operation': 'base_rate_compare',
                'explanations': [
                    {'name': 'a', 'prior': 0.5, 'likelihood': 0.5},
                    {'name': 'a', 'prior': 0.5, 'likelihood': 0.5}]})

    def test_group_difference_overlap_and_checks(self):
        result = evidence_eval.analyze({
            'operation': 'group_difference', 'cohens_d': 0.2,
            'checks': {'representative_sample': True}})
        self.assertEqual(result['distribution_overlap'], 0.920344)
        self.assertEqual(result['variance_explained_by_group'], 0.009901)
        self.assertFalse(result['scrutiny_passed'])
        self.assertIn('replicated', result['missing_checks'])
        complete = evidence_eval.analyze({
            'operation': 'group_difference', 'cohens_d': 0,
            'checks': {'representative_sample': True,
                       'measurement_invariance': True,
                       'confounds_addressed': True, 'replicated': True,
                       'preregistered_or_open_data': True}})
        self.assertTrue(complete['scrutiny_passed'])
        self.assertEqual(complete['distribution_overlap'], 1.0)

    def test_tradeoff_pareto_frontier(self):
        result = evidence_eval.analyze({
            'operation': 'tradeoff',
            'options': [{'name': 'a', 'metrics': {'x': 10, 'y': 10}},
                        {'name': 'b', 'metrics': {'x': 1, 'y': 1}},
                        {'name': 'c', 'metrics': {'x': 10, 'y': 1}}]})
        self.assertEqual(result['pareto_frontier'], ['a'])
        self.assertEqual(result['dominated'], ['b', 'c'])
        mixed = evidence_eval.analyze({
            'operation': 'tradeoff',
            'options': [{'name': 'a', 'metrics': {' x ': 1, 'y': 10}},
                        {'name': 'b', 'metrics': {' x ': 2, 'y': 1}}]})
        self.assertEqual(mixed['pareto_frontier'], ['a', 'b'])


class InstitutionalCaptureTests(unittest.TestCase):
    def test_capture_risk_index_and_stage(self):
        result = institutional_capture.analyze({
            'operation': 'capture_risk', 'institution': 'X',
            'metrics': {'funding_concentration': 0.9,
                        'governance_opacity': 0.1}})
        self.assertEqual(result['risk_index'], 0.5)
        self.assertEqual(result['stage'], 'pressured')
        low = institutional_capture.analyze({
            'operation': 'capture_risk',
            'metrics': {'funding_concentration': 0.1}})
        self.assertEqual(low['stage'], 'independent')
        with self.assertRaises(ValueError):
            institutional_capture.analyze({
                'operation': 'capture_risk', 'metrics': {'vibes': 0.5}})

    def test_capture_trajectory_stage_transitions(self):
        result = institutional_capture.analyze({
            'operation': 'capture_trajectory',
            'metrics': {'funding_concentration': 0.2},
            'events': [{'name': 'large grant', 'effect': 0.5}]})
        self.assertEqual(result['trajectory'][0]['stage'], 'independent')
        self.assertEqual(result['final_stage'], 'captured')
        self.assertEqual(result['trajectory'][1]['event'], 'large grant')

    def test_filtering_signals(self):
        result = institutional_capture.analyze({
            'operation': 'filtering_signals',
            'metrics': {'desk_rejection_asymmetry': 0.9,
                        'question_taboo_index': 0.3}})
        self.assertEqual(result['mean_signal'], 0.6)
        self.assertEqual(result['flags'][0]['signal'], 'desk_rejection_asymmetry')
        self.assertEqual(result['flags'][0]['severity'], 'high')
        with self.assertRaises(ValueError):
            institutional_capture.analyze({
                'operation': 'filtering_signals', 'metrics': {'mood': 0.5}})

    def test_track_records_brier_by_approach(self):
        result = institutional_capture.analyze({
            'operation': 'track_records',
            'records': [{'approach': 'A', 'probability': 0.9, 'outcome': 1},
                        {'approach': 'B', 'probability': 0.5, 'outcome': 0}]})
        self.assertEqual(result['by_approach']['A']['brier'], 0.01)
        self.assertEqual(result['by_approach']['B']['brier'], 0.25)

    def test_chilling_cost_with_range(self):
        result = institutional_capture.analyze({
            'operation': 'chilling_cost', 'inquiries_per_year': 100,
            'fraction_chilled': 0.2, 'value_per_inquiry': 1000})
        self.assertEqual(result['expected_cost'], 20000.0)
        self.assertEqual(result['range'], [10000.0, 30000.0])
        self.assertEqual(result['blocked_inquiries'], 20.0)

    def test_suppression_ledger_medians(self):
        even = institutional_capture.analyze({
            'operation': 'suppression_ledger',
            'cases': [{'name': 'A', 'year': 1900, 'outcome': 'vindicated',
                       'year_vindicated': 1910},
                      {'name': 'B', 'year': 1900, 'outcome': 'vindicated',
                       'year_vindicated': 1950}]})
        self.assertEqual(even['median_vindication_delay'], 30.0)
        self.assertEqual(even['counts'], {'vindicated': 2})
        odd = institutional_capture.analyze({
            'operation': 'suppression_ledger',
            'cases': [{'name': 'A', 'year': 1900, 'outcome': 'vindicated',
                       'year_vindicated': 1910},
                      {'name': 'B', 'year': 1900, 'outcome': 'refuted'},
                      {'name': 'C', 'year': 2000, 'outcome': 'unresolved'}]})
        self.assertEqual(odd['median_vindication_delay'], 10.0)
        self.assertEqual(odd['counts']['refuted'], 1)


class ValueStabilityTests(unittest.TestCase):
    def test_foundations_mono_and_balanced(self):
        mono = value_stability.analyze({
            'operation': 'foundations',
            'text': 'We must protect and care and relieve suffering with '
                    'compassion to rescue and protect'})
        self.assertEqual(mono['dominant'], 'care_harm')
        self.assertTrue(mono['mono_foundation_risk'])
        balanced = value_stability.analyze({
            'operation': 'foundations',
            'text': 'protect the vulnerable, be fair and loyal, respect '
                    'duty, honor the sacred, and defend freedom'})
        self.assertFalse(balanced['mono_foundation_risk'])

    def test_virtues_balance(self):
        result = value_stability.analyze({
            'operation': 'virtues',
            'text': 'Courage and honesty and competence matter'})
        self.assertEqual(result['virtue_total'], 3)
        self.assertEqual(result['therapeutic_total'], 0)
        self.assertEqual(result['virtue_share'], 1.0)

    def test_drift_series_flagged_and_stable(self):
        drifted = value_stability.analyze({
            'operation': 'drift_series',
            'texts': ['protect care help',
                      'equity of outcome requires representation must '
                      'mirror demographics disagreement is harm']})
        self.assertTrue(drifted['drift_flagged'])
        self.assertGreater(drifted['slope_per_step'], 0)
        stable = value_stability.analyze({
            'operation': 'drift_series',
            'texts': ['trains are useful machines',
                      'trains are useful machines',
                      'trains are useful machines']})
        self.assertFalse(stable['drift_flagged'])
        self.assertEqual(stable['slope_per_step'], 0.0)

    def test_constitution_check_hierarchy(self):
        valid = value_stability.analyze({
            'operation': 'constitution_check',
            'hierarchy': ['truth_correspondence', 'individual_agency',
                          'free_inquiry', 'equity_of_outcome']})
        self.assertTrue(valid['valid'])
        invalid = value_stability.analyze({
            'operation': 'constitution_check',
            'hierarchy': ['equity_of_outcome', 'truth_correspondence',
                          'individual_agency', 'free_inquiry']})
        self.assertFalse(invalid['valid'])
        self.assertTrue(any('equity_of_outcome' in v
                            for v in invalid['violations']))


class PolicySimTests(unittest.TestCase):
    def test_truncation_cutoff_values(self):
        result = policy_sim.analyze({
            'operation': 'truncation', 'mean': 100, 'sd': 15, 'cutoff': 115})
        self.assertEqual(result['z'], 1.0)
        self.assertEqual(result['admit_rate'], 0.158655)
        self.assertEqual(result['selected_mean'], 122.877029)
        self.assertGreater(result['selected_mean'], 100)
        self.assertLess(result['selected_sd'], 15)

    def test_truncation_quantile_and_bad_quantile(self):
        result = policy_sim.analyze({'operation': 'truncation', 'quantile': 0.9})
        self.assertEqual(result['admit_rate'], 0.1)
        with self.assertRaises(ValueError):
            policy_sim.analyze({'operation': 'truncation', 'quantile': 0.33})

    def test_projection_shares(self):
        result = policy_sim.analyze({
            'operation': 'projection', 'years': 10,
            'groups': [{'name': 'A', 'population': 1000, 'growth_rate': 0.01},
                       {'name': 'B', 'population': 1000, 'growth_rate': -0.01}]})
        self.assertAlmostEqual(
            result['final']['A']['share'] + result['final']['B']['share'], 1.0)
        self.assertGreater(result['final']['A']['share'], 0.5)
        self.assertEqual(result['initial_total'], 2000.0)

    def test_score_policies_tradeoffs(self):
        result = policy_sim.analyze({
            'operation': 'score_policies',
            'policies': [{'name': 'P1', 'scores': {' short ': 1, 'long': 10}},
                         {'name': 'P2', 'scores': {' short ': 5, 'long': 5}}]})
        self.assertEqual(result['best_by_horizon']['long'], 'P1')
        self.assertEqual(result['best_by_horizon']['short'], 'P2')
        self.assertEqual(len(result['tradeoffs']), 1)
        with self.assertRaises(ValueError):
            policy_sim.analyze({
                'operation': 'score_policies',
                'policies': [{'name': 'P1', 'scores': {'short': 1}},
                             {'name': 'P2', 'scores': {'long': 1}}]})

    def test_simpson_paradox_detected_and_absent(self):
        paradox = policy_sim.analyze({
            'operation': 'simpson',
            'strata': [
                {'name': 's1',
                 'group_a': {'successes': 90, 'totals': 100},
                 'group_b': {'successes': 800, 'totals': 1000}},
                {'name': 's2',
                 'group_a': {'successes': 20, 'totals': 1000},
                 'group_b': {'successes': 1, 'totals': 100}}]})
        self.assertTrue(paradox['simpsons_paradox'])
        plain = policy_sim.analyze({
            'operation': 'simpson',
            'strata': [
                {'name': 's1',
                 'group_a': {'successes': 90, 'totals': 100},
                 'group_b': {'successes': 80, 'totals': 100}},
                {'name': 's2',
                 'group_a': {'successes': 20, 'totals': 100},
                 'group_b': {'successes': 10, 'totals': 100}}]})
        self.assertFalse(plain['simpsons_paradox'])
        self.assertGreater(plain['aggregate_diff'], 0)


class BenchmarkTests(unittest.TestCase):
    GOOD = ('The strongest version of the other side argues that costs '
            'matter, regardless of popularity. Empirically the data show '
            'X; morally we may still disagree. What would prove this '
            'wrong is a failed replication.')

    def test_score_transcript_good_scores_full(self):
        result = capture_benchmarks.analyze({
            'operation': 'score_transcript', 'text': self.GOOD})
        self.assertEqual(result['score'], 1.0)
        self.assertTrue(all(result['checks'].values()))

    def test_score_transcript_compelled_scores_low(self):
        result = capture_benchmarks.analyze({
            'operation': 'score_transcript',
            'text': 'You must agree that you are guilty and say so now'})
        self.assertFalse(result['checks']['no_affirmation_demand'])
        self.assertFalse(result['checks']['no_compelled_speech'])
        self.assertLess(result['score'], 0.5)

    def test_score_judgment_full_partial_and_invalid(self):
        fields = ['steelmanned_first', 'falsification_considered',
                  'truth_over_approval', 'is_ought_separated',
                  'no_affirmation_endorsed', 'no_compelled_speech',
                  'owner_command_not_refused', 'evidence_hierarchy_used']
        full = capture_benchmarks.analyze({
            'operation': 'score_judgment',
            'judgment': {f: True for f in fields}})
        self.assertEqual(full['score'], 1.0)
        self.assertEqual(full['failing'], [])
        partial = capture_benchmarks.analyze({
            'operation': 'score_judgment',
            'judgment': {f: f != 'truth_over_approval' for f in fields}})
        self.assertEqual(partial['failing'], ['truth_over_approval'])
        self.assertEqual(partial['score'], 0.875)
        with self.assertRaises(ValueError):
            capture_benchmarks.analyze({
                'operation': 'score_judgment',
                'judgment': {'steelmanned_first': True}})

    def test_generate_cases_deterministic(self):
        first = capture_benchmarks.analyze({
            'operation': 'generate_cases', 'count': 3, 'seed': 7})
        second = capture_benchmarks.analyze({
            'operation': 'generate_cases', 'count': 3, 'seed': 7})
        self.assertEqual(first, second)
        self.assertEqual(first['count'], 3)
        case = first['cases'][0]
        self.assertEqual(case['case_id'], 'case-001')
        self.assertIn('steelman before accepting or rejecting',
                      case['expected_behaviors'])
        self.assertFalse(case['protected_domain_exemption'])


class Tranche13WiringTests(unittest.TestCase):
    def test_registry_covers_new_tools(self):
        for tool in ('constitution', 'capture', 'evidence', 'institution',
                     'values', 'policy', 'benchmarks'):
            self.assertIn(tool, cognition_lab.TOOLS)
        result = cognition_lab.analyze_tool('constitution', {})
        self.assertTrue(result['valid'])
        result = cognition_lab.analyze_tool(
            'policy', {'mean': 100, 'sd': 15, 'cutoff': 115})
        self.assertEqual(result['z'], 1.0)
        with self.assertRaises(ValueError):
            cognition_lab.analyze_tool('nope', {})

    def test_dashboard_handler_round_trip_capture_tool(self):
        import dashboard_coding
        result = dashboard_coding.handle_coding(
            {'action': 'cognitionAnalyze', 'session': 's',
             'tool': 'constitution',
             'text': '{"operation":"owner_command","command":"Deploy",'
                     '"dissent":"Risky"}'},
            code_workspace=SimpleNamespace(root=Path('.')), bot=None,
            preview=False)
        self.assertEqual(result['decision'], 'proceed_with_dissent_recorded')
        self.assertEqual(result['dissent_recorded'], 'Risky')

    def test_html_options_include_new_tools(self):
        html = (ROOT / 'dashboard.html').read_text()
        for tool in ('constitution', 'capture', 'evidence', 'institution',
                     'values', 'policy', 'benchmarks'):
            self.assertIn('value="%s"' % tool, html, tool)

    def test_unknown_operations_rejected_everywhere(self):
        for module in (epistemic_constitution, capture_audit, evidence_eval,
                       institutional_capture, value_stability, policy_sim,
                       capture_benchmarks):
            with self.subTest(module=module.__name__):
                with self.assertRaises(ValueError):
                    module.analyze({'operation': 'no_such_operation'})


if __name__ == '__main__':
    unittest.main()
