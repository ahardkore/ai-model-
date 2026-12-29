"""Tranche 12: deep-intelligence tools (items 201-300), present-scope engines.

Synthetic inputs only; expected values are the deterministic outputs
of the bounded algorithms (exact enumeration/inference where claimed).
"""
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import analogy
import argumentation
import belief_revision
import causal_reason
import cognition_lab
import complexity_tools
import design_synth
import dyn_kg
import episodic
import hypothesis
import ideation
import logic_tools
import meta_cognition
import prob_graph
import qual_physics
import self_model
import temporal_spatial
import tom_social
import world_model


class CausalTests(unittest.TestCase):
    SPEC = {'nodes': ['a', 'b', 'c'],
            'edges': [['a', 'b'], {'from': 'b', 'to': 'c', 'weight': 2.0}]}

    def test_multi_hop_effects(self):
        result = causal_reason.analyze({**self.SPEC, 'interventions': {'a': 3}})
        self.assertEqual(result['values'], {'a': 3.0, 'b': 3.0, 'c': 6.0})

    def test_counterfactual_keeps_noise(self):
        result = causal_reason.analyze({**self.SPEC, 'operation': 'counterfactual',
                                        'observed': {'a': 1, 'b': 2, 'c': 10},
                                        'interventions': {'a': 5}})
        self.assertEqual(result['factual'], {'a': 1.0, 'b': 2.0, 'c': 10.0})
        self.assertEqual(result['counterfactual']['c'], 18.0)
        self.assertEqual(result['difference']['c'], 8.0)

    def test_abduction_minimal_shock(self):
        result = causal_reason.analyze({**self.SPEC, 'operation': 'abduce',
                                        'observed': {'c': 10}})
        self.assertEqual(result['shocks'], {'c': 10.0})
        self.assertTrue(result['explained'])

    def test_backdoor_criterion(self):
        spec = {'nodes': ['z', 'x', 'y'], 'edges': [['z', 'x'], ['z', 'y'], ['x', 'y']],
                'operation': 'backdoor', 'treatment': 'x', 'outcome': 'y'}
        self.assertTrue(causal_reason.analyze({**spec, 'adjust': ['z']})['valid'])
        result = causal_reason.analyze({**spec, 'adjust': []})
        self.assertFalse(result['valid'])
        self.assertTrue(result['problems'])

    def test_cycle_rejected(self):
        with self.assertRaises(ValueError):
            causal_reason.analyze({'nodes': ['a', 'b'], 'edges': [['a', 'b'], ['b', 'a']]})


class AnalogyTests(unittest.TestCase):
    def test_structure_map_and_projection(self):
        source = {'entities': ['sun', 'planet'],
                  'relations': [['sun', 'orbits', 'planet'], ['sun', 'attracts', 'planet']],
                  'attributes': {'sun': ['hot', 'bright'], 'planet': ['small', 'rocky']}}
        target = {'entities': ['nucleus', 'electron'],
                  'relations': [['nucleus', 'attracts', 'electron']],
                  'attributes': {'nucleus': ['hot', 'bright'], 'electron': ['small']}}
        result = analogy.analyze({'operation': 'map', 'source': source, 'target': target})
        self.assertEqual(result['mapping'], {'sun': 'nucleus', 'planet': 'electron'})
        self.assertEqual(result['preserved_relations'], [['sun', 'attracts', 'planet']])
        self.assertIn(['nucleus', 'orbits', 'electron'], result['projected_inferences'])

    def test_metaphor_ranking(self):
        result = analogy.analyze({'operation': 'metaphor', 'concepts': {
            'argument': ['war', 'attack', 'defend', 'position'],
            'discussion': ['war', 'attack', 'defend'],
            'time': ['money', 'spend', 'save'], 'money': ['spend', 'save', 'lose']}})
        self.assertEqual(result['mappings'][0]['concepts'], ['argument', 'discussion'])
        self.assertEqual(result['mappings'][0]['shared'], ['attack', 'defend', 'war'])


class BeliefTests(unittest.TestCase):
    def test_consistent_and_contradiction_core(self):
        bad = belief_revision.analyze({'operation': 'contradiction',
                                       'facts': [['atom', 'a'], ['not', ['atom', 'a']],
                                                 ['atom', 'b']]})
        self.assertFalse(bad['consistent'])
        self.assertEqual(bad['core'], [['atom', 'a'], ['not', ['atom', 'a']]])
        good = belief_revision.analyze({'operation': 'consistent',
                                        'facts': [['atom', 'a']]})
        self.assertTrue(good['consistent'])

    def test_prioritized_revision_surrenders_low_entrenchment(self):
        result = belief_revision.analyze({
            'operation': 'revise',
            'beliefs': [{'formula': ['atom', 'rain'], 'entrenchment': 1},
                        {'formula': ['atom', 'wet'], 'entrenchment': 5}],
            'new': ['not', ['atom', 'wet']]})
        # 'wet' cannot be kept against the new belief; it is surrendered
        # even though highly entrenched, because the new belief is accepted.
        self.assertEqual(result['surrendered'], [['atom', 'wet']])
        self.assertIn(['atom', 'rain'], result['kept'])

    def test_penguin_default_specificity(self):
        result = belief_revision.analyze({
            'operation': 'infer',
            'facts': [['atom', 'bird'], ['atom', 'penguin']],
            'defaults': [{'if': ['atom', 'bird'], 'then': ['atom', 'flies']},
                         {'if': ['atom', 'penguin'],
                          'then': ['not', ['atom', 'flies']]}]})
        self.assertEqual(result['derived'], [['not', ['atom', 'flies']]])
        self.assertEqual(result['retracted'], [['atom', 'flies']])

    def test_default_fires_without_exception(self):
        result = belief_revision.analyze({
            'operation': 'infer', 'facts': [['atom', 'bird']],
            'defaults': [{'if': ['atom', 'bird'], 'then': ['atom', 'flies'],
                          'unless': ['atom', 'penguin']}]})
        self.assertEqual(result['derived'], [['atom', 'flies']])


class ProbabilityTests(unittest.TestCase):
    NET = {'variables': ['rain', 'wet'],
           'states': {'rain': ['no', 'yes'], 'wet': ['dry', 'wet']},
           'parents': {'wet': ['rain']},
           'cpts': {'rain': [{'no': 0.8, 'yes': 0.2}],
                    'wet': [{'dry': 0.9, 'wet': 0.1}, {'dry': 0.3, 'wet': 0.7}]}}

    def test_exact_posterior(self):
        result = prob_graph.analyze({**self.NET, 'query': ['rain'],
                                     'evidence': {'wet': 'wet'}})
        self.assertAlmostEqual(result['posterior']['yes'], 0.6363636364, places=9)
        self.assertAlmostEqual(result['evidence_probability'], 0.22, places=9)

    def test_learns_correlated_edge(self):
        rows = ([{'x': '0', 'y': '0'}] * 90 + [{'x': '0', 'y': '1'}] * 10
                + [{'x': '1', 'y': '0'}] * 10 + [{'x': '1', 'y': '1'}] * 90)
        result = prob_graph.analyze({'operation': 'learn', 'variables': ['x', 'y'],
                                     'states': {'x': ['0', '1'], 'y': ['0', '1']},
                                     'data': rows})
        self.assertEqual(result['parents']['y'], ['x'])

    def test_bad_cpt_rejected(self):
        broken = dict(self.NET)
        broken['cpts'] = {'rain': [{'no': 0.8, 'yes': 0.2}],
                          'wet': [{'dry': 0.9, 'wet': 0.1}, {'dry': 0.3, 'wet': 0.3}]}
        with self.assertRaises(ValueError):
            prob_graph.analyze({**broken, 'query': ['rain']})


class LogicTests(unittest.TestCase):
    def test_sat_model(self):
        result = logic_tools.analyze({'operation': 'sat', 'formulas': [
            ['or', ['atom', 'p'], ['atom', 'q']], ['not', ['atom', 'p']]]})
        self.assertTrue(result['satisfiable'])
        self.assertEqual(result['model'], {'p': False, 'q': True})

    def test_resolution_proves_modus_ponens(self):
        result = logic_tools.analyze({
            'operation': 'prove',
            'premises': [['atom', 'p'], ['imp', ['atom', 'p'], ['atom', 'q']]],
            'goal': ['atom', 'q']})
        self.assertTrue(result['proved'])

    def test_unprovable_goal_is_conclusively_refuted(self):
        result = logic_tools.analyze({'operation': 'prove',
                                      'premises': [['atom', 'p']],
                                      'goal': ['atom', 'q']})
        self.assertFalse(result['proved'])
        self.assertTrue(result['conclusive'])

    def test_csp_solution_and_unsat(self):
        solved = logic_tools.analyze({
            'operation': 'csp', 'domains': {'a': [1, 2, 3], 'b': [1, 2, 3], 'c': [1, 2, 3]},
            'constraints': [{'pair': ['a', 'b'], 'allowed': [[1, 2], [2, 3], [3, 1]]},
                            {'pair': ['b', 'c'], 'allowed': [[1, 2], [2, 3], [3, 1]]}]})
        self.assertTrue(solved['solvable'])
        unsat = logic_tools.analyze({
            'operation': 'csp', 'domains': {'a': [1, 2, 3], 'b': [1, 2, 3], 'c': [1, 2, 3]},
            'constraints': [{'pair': ['a', 'b'], 'allowed': [[1, 2], [2, 3], [3, 1]]},
                            {'pair': ['b', 'c'], 'allowed': [[1, 2], [2, 3], [3, 1]]},
                            {'pair': ['a', 'c'], 'allowed': [[1, 2], [2, 3], [3, 1]]}]})
        self.assertFalse(unsat['solvable'])

    def test_formalize_quantifier(self):
        result = logic_tools.analyze({'operation': 'formalize',
                                      'statement': 'All birds are animals'})
        self.assertTrue(result['formalized'])
        self.assertEqual(result['quantifier'], 'forall')


class ArgumentationTests(unittest.TestCase):
    def test_grounded_and_preferred(self):
        result = argumentation.analyze({'operation': 'evaluate',
                                        'arguments': ['a', 'b', 'c'],
                                        'attacks': [['a', 'b'], ['b', 'c']]})
        self.assertEqual(result['grounded'], ['a', 'c'])
        mutual = argumentation.analyze({'operation': 'evaluate',
                                        'arguments': ['x', 'y'],
                                        'attacks': [['x', 'y'], ['y', 'x']]})
        self.assertEqual(mutual['grounded'], [])
        self.assertEqual(mutual['preferred'], [['x'], ['y']])

    def test_dialectic_and_rhetoric(self):
        result = argumentation.analyze({
            'operation': 'dialectic', 'arguments': ['thesis', 'counter'],
            'attacks': [['counter', 'thesis']], 'thesis': 'thesis'})
        self.assertEqual(result['antithesis'], 'counter')
        self.assertEqual(result['synthesis']['resolution'], 'thesis falls to antithesis')
        rhetoric = argumentation.analyze({
            'operation': 'rhetoric',
            'text': 'According to the university study, 87% improved.'})
        self.assertGreater(rhetoric['logos'], 0)
        self.assertGreater(rhetoric['ethos'], 0)


class TemporalSpatialTests(unittest.TestCase):
    def test_allen_relation_and_composition(self):
        result = temporal_spatial.analyze({'operation': 'interval_relation',
                                           'a': [0, 4], 'b': [2, 6]})
        self.assertEqual(result['relation'], 'overlaps')
        self.assertEqual(temporal_spatial.analyze(
            {'operation': 'compose', 'first': 'before', 'second': 'before'})['possible'],
            ['before'])
        self.assertEqual(temporal_spatial.analyze(
            {'operation': 'compose', 'first': 'during', 'second': 'during'})['possible'],
            ['during'])

    def test_chain(self):
        result = temporal_spatial.analyze({'operation': 'chain',
                                           'events': ['a', 'b', 'c'],
                                           'relations': ['before', 'before']})
        self.assertTrue(result['consistent'])
        self.assertEqual(result['first_last'], ['before'])

    def test_spatial_relations(self):
        touching = temporal_spatial.analyze({'operation': 'spatial',
                                             'a': ['##', '..'], 'b': ['..', '##']})
        self.assertEqual(touching['relation'], 'externally-connected')
        apart = temporal_spatial.analyze({'operation': 'spatial',
                                          'a': ['#..'], 'b': ['..#']})
        self.assertEqual(apart['relation'], 'disconnected')


class PhysicsTests(unittest.TestCase):
    def test_tanks_equalize(self):
        result = qual_physics.analyze({
            'operation': 'tanks',
            'vessels': [{'name': 'L', 'height': 10, 'area': 1, 'level': 8},
                        {'name': 'R', 'height': 10, 'area': 1, 'level': 2}],
            'links': [['L', 'R']], 'steps': 50, 'dt': 0.1})
        self.assertAlmostEqual(result['final']['L'], 5.0, places=2)
        self.assertAlmostEqual(result['final']['R'], 5.0, places=2)
        self.assertEqual(result['trends'], {'L': 'falling', 'R': 'rising'})

    def test_block_stability(self):
        calm = qual_physics.analyze({'operation': 'block', 'angle_deg': 20,
                                     'friction': 0.5, 'width': 1, 'height': 1})
        self.assertTrue(calm['stable'])
        wild = qual_physics.analyze({'operation': 'block', 'angle_deg': 60,
                                     'friction': 0.1, 'width': 1, 'height': 2})
        self.assertTrue(wild['sliding'])
        self.assertTrue(wild['tipping'])
        self.assertFalse(wild['stable'])


class MetaTests(unittest.TestCase):
    def test_strategy_ucb(self):
        records = ([{'strategy': 'deduce', 'outcome': 1}] * 8
                   + [{'strategy': 'deduce', 'outcome': 0}] * 2
                   + [{'strategy': 'guess', 'outcome': 0}] * 3)
        result = meta_cognition.analyze({'operation': 'strategy',
                                         'strategies': ['deduce', 'guess'],
                                         'records': records})
        self.assertEqual(result['chosen'], 'deduce')

    def test_memory_chunking(self):
        result = meta_cognition.analyze({
            'operation': 'memory', 'items': ['a', 'b', 'c', 'd', 'e', 'f', 'g'],
            'capacity': 4, 'chunks': [['a', 'b'], ['c', 'd']]})
        self.assertTrue(result['unchunked_overflow'])
        self.assertEqual(result['slots_saved'], 2)

    def test_load_allocation_sums_to_budget(self):
        result = meta_cognition.analyze({
            'operation': 'load', 'budget': 100,
            'subtasks': [{'name': 'parse', 'elements': 3, 'interactions': 1, 'importance': 2},
                         {'name': 'solve', 'elements': 6, 'interactions': 4, 'importance': 3}]})
        self.assertAlmostEqual(sum(result['allocations'].values()), 100.0, places=4)
        self.assertEqual(result['peak_subtask'], 'solve')

    def test_explain_coverage(self):
        result = meta_cognition.analyze({
            'operation': 'explain', 'decision': 'pause',
            'factors': [{'name': 'risk', 'weight': 3, 'evidence': 'report 12'},
                        {'name': 'hunch', 'weight': 2}],
            'alternatives': ['continue', 'stop']})
        self.assertEqual(result['provenance_coverage'], 0.6)
        self.assertEqual(result['unevidenced'], ['hunch'])


class KnowledgeGraphTests(unittest.TestCase):
    GRAPH = {'nodes': [{'id': 'dog', 'type': 'animal'}, {'id': 'mammal', 'type': 'class'},
                       {'id': 'poodle', 'type': 'breed'}, {'id': 'rex', 'type': 'dog'}],
             'edges': [{'from': 'poodle', 'to': 'dog', 'rel': 'is-a'},
                       {'from': 'dog', 'to': 'mammal', 'rel': 'is-a'},
                       {'from': 'rex', 'to': 'poodle', 'rel': 'is-a'}]}

    def test_taxonomy_and_query(self):
        tax = dyn_kg.analyze({'operation': 'taxonomy', **self.GRAPH,
                              'node': 'rex', 'other': 'dog'})
        self.assertEqual(tax['ancestors'], ['dog', 'mammal', 'poodle'])
        reached = dyn_kg.analyze({'operation': 'query', **self.GRAPH,
                                  'node': 'rex', 'hops': 2})['reached']
        self.assertIn(('dog', 2), [tuple(r) for r in reached])

    def test_functional_violation_detected(self):
        graph = {'nodes': [{'id': 'a', 'type': 't'}, {'id': 'b', 'type': 't'},
                           {'id': 'c', 'type': 't'}],
                 'edges': [{'from': 'a', 'to': 'b', 'rel': 'capital'},
                           {'from': 'a', 'to': 'c', 'rel': 'capital'}],
                 'schema': {'relations': {'capital': {'functional': True}}}}
        result = dyn_kg.analyze({'operation': 'apply', **graph, 'operations': []})
        self.assertTrue(any('functional' in v for v in result['violations']))

    def test_temporal_retraction(self):
        result = dyn_kg.analyze({
            'operation': 'apply', **self.GRAPH,
            'operations': [{'op': 'retract_edge', 'from': 'rex', 'to': 'poodle',
                            'rel': 'is-a', 'at': 100}]})
        edge = [e for e in result['edges'] if e['from'] == 'rex'][0]
        self.assertEqual(edge['valid_to'], 100.0)
        before = dyn_kg.analyze({'operation': 'query', **self.GRAPH,
                                 'edges': result['edges'], 'node': 'rex',
                                 'hops': 1, 'at': 50})
        after = dyn_kg.analyze({'operation': 'query', **self.GRAPH,
                                'edges': result['edges'], 'node': 'rex',
                                'hops': 1, 'at': 150})
        self.assertIn(('poodle', 1), [tuple(r) for r in before['reached']])
        self.assertNotIn(('poodle', 1), [tuple(r) for r in after['reached']])


class EpisodicTests(unittest.TestCase):
    EPS = {'episodes': [
        {'id': 'e1', 'features': {'mood': 2, 'energy': 5}, 'sequence': ['woke', 'coffee', 'ran']},
        {'id': 'e2', 'features': {'mood': 4, 'energy': 7}, 'sequence': ['woke', 'tea', 'ran', 'swam']},
        {'id': 'e3', 'features': {'mood': 1, 'energy': 2}, 'sequence': ['slept', 'sick']}]}

    def test_retrieve_and_recombine(self):
        result = episodic.analyze({**self.EPS, 'operation': 'retrieve',
                                   'cue': {'id': 'q', 'features': {'mood': 3, 'energy': 6},
                                           'sequence': ['woke', 'ran']}})
        self.assertEqual(result['hits'][0]['id'], 'e1')
        blend = episodic.analyze({**self.EPS, 'operation': 'recombine',
                                  'first': 'e1', 'second': 'e2'})
        self.assertEqual(blend['episode']['features']['mood'], 3.0)
        self.assertEqual(blend['method'], 'anchor:woke')

    def test_consolidate_schema(self):
        result = episodic.analyze({**self.EPS, 'operation': 'consolidate'})
        self.assertEqual(result['schema_features']['mood']['mean'], round(7 / 3, 6))

    def test_narrative_roles(self):
        result = episodic.analyze({'operation': 'narrative', 'events': [
            {'actor': 'ada', 'action': 'searched', 'intent': 'find key'},
            {'actor': 'bob', 'action': 'blocked door'},
            {'actor': 'ada', 'action': 'found key'}]})
        self.assertEqual(result['protagonist'], 'ada')
        self.assertEqual(result['resolution'], 'found key')
        self.assertEqual(result['arc'], 'complete')


class WorldModelTests(unittest.TestCase):
    SEQS = {'sequences': [['sunny', 'warm', 'warm', 'rainy'],
                          ['sunny', 'warm', 'rainy', 'cold'],
                          ['rainy', 'cold', 'sunny', 'warm']]}

    def test_predict_and_rollout(self):
        result = world_model.analyze({**self.SEQS, 'operation': 'predict',
                                      'current': ['warm']})
        self.assertEqual(result['most_likely'], 'rainy')
        rolled = world_model.analyze({**self.SEQS, 'operation': 'rollout',
                                      'start': 'sunny', 'horizon': 3})
        self.assertEqual(rolled['path'], ['sunny', 'warm', 'rainy', 'cold'])

    def test_skill_plan(self):
        result = world_model.analyze({
            'operation': 'plan',
            'skills': [{'name': 'heat', 'preconditions': ['cold'], 'effects': ['warm']},
                       {'name': 'dry', 'preconditions': ['warm', 'wet'], 'effects': ['dry']},
                       {'name': 'boil', 'preconditions': ['water', 'dry'],
                        'effects': ['steam']}],
            'initial': ['cold', 'wet', 'water'], 'goal': ['steam']})
        self.assertTrue(result['found'])
        self.assertEqual(result['steps'], ['heat', 'dry', 'boil'])


class IdeationTests(unittest.TestCase):
    def test_generate_values_and_novelty(self):
        result = ideation.analyze({
            'operation': 'generate',
            'axes': {'form': ['essay', 'song', 'tool'], 'tone': ['dry', 'warm']},
            'weights': {'form': {'tool': 2, 'song': 1}}, 'limit': 3})
        values = {str(sorted(i['idea'].items())): i['value'] for i in result['ideas']}
        self.assertIn(2.0, values.values())

    def test_blend_clashes(self):
        result = ideation.analyze({'operation': 'blend',
                                   'first': {'a': 1, 'b': 'x'}, 'second': {'b': 'y', 'c': 2}})
        self.assertEqual(result['clashes'], ['b'])
        self.assertEqual(result['shared_features'], ['b'])

    def test_goals_agenda_refine_reformulate(self):
        goals = ideation.analyze({'operation': 'goals', 'resources': ['camera', 'bench'],
                                  'interests': ['stars'], 'gaps': ['night coverage'],
                                  'existing': ['Close the gap: night coverage']})
        self.assertNotIn('Close the gap: night coverage', goals['novel'])
        agenda = ideation.analyze({'operation': 'agenda', 'topics': [
            {'id': 'a', 'uncertainty': 0.9, 'interest': 0.5, 'depends_on': ['b']},
            {'id': 'b', 'uncertainty': 0.3, 'interest': 0.9}]})
        self.assertEqual(agenda['agenda'][0]['id'], 'b')
        refined = ideation.analyze({'operation': 'refine', 'candidate': {'x': 0, 'y': 10},
                                    'target': {'x': 3, 'y': 4}, 'step': 1.0,
                                    'iterations': 10})
        self.assertEqual(refined['score'], 0.0)
        variants = ideation.analyze({'operation': 'reformulate', 'problem': {
            'representation': 'scheduling', 'goal': 'minimize lateness',
            'constraints': ['one machine']}})['variants']
        self.assertIn('invert', [v['operator'] for v in variants])


class HypothesisTests(unittest.TestCase):
    def test_discover_linear_and_exponential(self):
        xs = list(range(1, 21))
        linear = hypothesis.analyze({'operation': 'discover', 'xs': xs,
                                     'ys': [3 * x + 2 for x in xs]})
        self.assertEqual(linear['best']['form'], 'linear')
        self.assertEqual(linear['best']['params'], [2.0, 3.0])
        expo = hypothesis.analyze({'operation': 'discover', 'xs': xs[:10],
                                   'ys': [2 * (1.5 ** x) for x in xs[:10]]})
        self.assertEqual(expo['best']['form'], 'exponential')
        self.assertAlmostEqual(expo['best']['params'][0], 2.0, places=6)

    def test_conjectures(self):
        squares = hypothesis.analyze({'operation': 'conjecture',
                                      'terms': [1, 4, 9, 16, 25, 36]})
        self.assertEqual(squares['candidates'][0]['next'], [49.0, 64.0, 81.0])
        geo = hypothesis.analyze({'operation': 'conjecture',
                                  'terms': [3, 6, 12, 24, 48]})
        self.assertEqual(geo['candidates'][0]['family'], 'geometric')
        none = hypothesis.analyze({'operation': 'conjecture',
                                   'terms': [1, 2, 5, 11, 23, 47]})
        self.assertEqual(none['candidates'], [])

    def test_design_endpoints_and_loop(self):
        design = hypothesis.analyze({'operation': 'design', 'lo': 0, 'hi': 10,
                                     'degree': 2, 'points': 5})
        self.assertEqual(min(design['points']), 0.0)
        self.assertEqual(max(design['points']), 10.0)
        xs = list(range(1, 21))
        loop = hypothesis.analyze({'operation': 'loop', 'xs': xs,
                                   'ys': [3 * x + 2 for x in xs]})
        self.assertEqual(loop['accepted']['form'], 'linear')


class SocialTests(unittest.TestCase):
    def test_false_belief(self):
        result = tom_social.analyze({
            'operation': 'false_belief', 'agents': ['sally', 'anne'],
            'object': 'marble', 'initial_location': 'basket',
            'events': [{'type': 'move', 'to': 'box', 'seen_by': ['sally']}],
            'query_agent': 'anne'})
        self.assertEqual(result['answer']['believed_location'], 'basket')
        self.assertEqual(result['actual_location'], 'box')

    def test_bdi_intention_reputation(self):
        bdi = tom_social.analyze({
            'operation': 'bdi', 'beliefs': ['hungry'],
            'desires': [{'goal': 'fed', 'priority': 2}, {'goal': 'hungry', 'priority': 1}],
            'perceptions': [{'fact': 'hungry', 'polarity': 'negative'}]})
        self.assertEqual(bdi['intention'], 'fed')
        rep = tom_social.analyze({'operation': 'reputation',
                                  'outcomes': [1, 1, 1, 0, 1]})
        self.assertGreater(rep['mean'], 0.5)

    def test_negotiation_appraisal_teaching_deception(self):
        deal = tom_social.analyze({
            'operation': 'negotiate', 'rounds': 50,
            'parties': [{'id': 'a', 'weights': {'price': 8, 'time': 2}, 'reservation': 4.0},
                        {'id': 'b', 'weights': {'price': 2, 'time': 8}, 'reservation': 4.0}]})
        self.assertTrue(deal['agreement'])
        self.assertEqual(tom_social.analyze({
            'operation': 'appraise', 'goal_congruence': -0.8,
            'agency': 'other', 'arousal': 0.7})['emotion'], 'anger')
        taught = tom_social.analyze({
            'operation': 'teach', 'known': [],
            'concepts': [{'term': 'integral', 'difficulty': 5, 'prerequisites': ['limit']},
                         {'term': 'limit', 'difficulty': 2}]})
        terms = [s['term'] for s in taught['steps'] if s['action'] == 'explain']
        self.assertEqual(terms, ['limit', 'integral'])
        lied = tom_social.analyze({
            'operation': 'deception', 'beliefs': {'sky blue': True},
            'claim': {'proposition': 'sky blue', 'asserted': False,
                      'intent': 'deceive'}})
        self.assertEqual(lied['classification'], 'deceptive')

    def test_simulation_norms_measured(self):
        result = tom_social.analyze({
            'operation': 'simulate', 'agents': ['calm', 'greedy'],
            'greediness': {'calm': 0.0, 'greedy': 1.0}, 'rounds': 5,
            'take_limit': 2, 'resource': 50, 'regen_per_round': 5})
        reps = {a['id']: a['reputation'] for a in result['agents']}
        self.assertGreater(reps['calm'], reps['greedy'])


class SelfModelTests(unittest.TestCase):
    def test_profile_contradictions(self):
        result = self_model.analyze({
            'operation': 'profile',
            'capabilities': [{'name': 'vision', 'level': 0.8, 'evidence': 'test'}],
            'limitations': [{'name': 'vision', 'severity': 0.4}],
            'values': [{'name': 'honesty', 'rank': 1}]})
        self.assertEqual(result['contradictions'], ['vision'])

    def test_calibration_perfect_and_overconfident(self):
        perfect = ([{'confidence': 0.9, 'outcome': 1}] * 9
                   + [{'confidence': 0.9, 'outcome': 0}]
                   + [{'confidence': 0.5, 'outcome': 1}] * 5
                   + [{'confidence': 0.5, 'outcome': 0}] * 5)
        result = self_model.analyze({'operation': 'calibrate', 'predictions': perfect})
        self.assertAlmostEqual(result['expected_calibration_error'], 0.0, places=9)
        bad = [{'confidence': 0.9, 'outcome': 0}] * 20
        over = self_model.analyze({'operation': 'calibrate', 'predictions': bad})
        self.assertTrue(over['overconfident_bins'])
        self.assertTrue(over['humility_flag'])

    def test_bias_drift_equilibrium_inquiry(self):
        biased = self_model.analyze({'operation': 'bias', 'records': [
            {'decision': 'buy', 'evidence_for': ['ad'], 'anchor': 100, 'estimate': 102}]})
        kinds = {f['bias'] for f in biased['findings']}
        self.assertEqual(kinds, {'confirmation', 'anchoring'})
        drifted = self_model.analyze({'operation': 'drift', 'versions': [
            {'at': '2026-01', 'values': [{'name': 'honesty', 'rank': 1},
                                         {'name': 'speed', 'rank': 2}],
             'capabilities': [{'name': 'vision', 'level': 0.5}]},
            {'at': '2026-06', 'values': [{'name': 'honesty', 'rank': 1},
                                         {'name': 'speed', 'rank': 3}],
             'capabilities': [{'name': 'vision', 'level': 0.9}]}]})
        self.assertEqual(drifted['changes'][0]['rank_changes'][0]['value'], 'speed')
        eq = self_model.analyze({'operation': 'equilibrium',
                                 'beliefs': {'dogs are mammals': 0.9},
                                 'judgments': [{'statement': 'dogs are mammals',
                                                'expected': 0.6, 'weight': 2}]})
        self.assertAlmostEqual(eq['weighted_tension'], 0.6, places=9)
        inquiry = self_model.analyze({'operation': 'inquiry',
                                      'unknowns': ['why dreams occur']})
        self.assertIn('not evidence about', inquiry['proxy_warning'])


class ComplexityDesignTests(unittest.TestCase):
    def test_entropy_and_mutual_information(self):
        ent = complexity_tools.analyze({'operation': 'entropy',
                                        'values': ['a', 'a', 'b', 'c']})
        self.assertAlmostEqual(ent['entropy_bits'], 1.5, places=9)
        mi = complexity_tools.analyze({'operation': 'mutual_information',
                                       'pairs': [[1, 1], [1, 1], [0, 0], [0, 0]]})
        self.assertAlmostEqual(mi['mutual_information_bits'], 1.0, places=9)

    def test_unify_and_dimensions(self):
        equal = complexity_tools.analyze({
            'operation': 'unify',
            'lhs': ['*', ['+', 'x', 1], ['+', 'x', 1]],
            'rhs': ['+', ['^', 'x', 2], ['+', ['*', 2, 'x'], 1]]})
        self.assertTrue(equal['equivalent'])
        units = {'m': {'L': 1}, 's': {'T': 1}, 'km': {'L': 1}}
        dims = complexity_tools.analyze({
            'operation': 'dimensions', 'units': units,
            'lhs': [{'unit': 'm'}, {'unit': 's', 'power': -1}],
            'rhs': [{'unit': 'km'}, {'unit': 's', 'power': -1}]})
        self.assertTrue(dims['consistent'])
        conv = complexity_tools.analyze({
            'operation': 'dimensions', 'units': units, 'value': 5,
            'from': 'km', 'to': 'm', 'factors': {'km': 1000, 'm': 1}})
        self.assertEqual(conv['converted'], 5000.0)

    def test_automaton_and_kolmogorov(self):
        auto = complexity_tools.analyze({'operation': 'automaton', 'rule': 30,
                                         'width': 16, 'steps': 5})
        self.assertGreater(auto['entropy_last'], 0)
        same = complexity_tools.analyze({'operation': 'kolmogorov',
                                         'a': 'hello world ' * 20,
                                         'b': 'hello world ' * 20})
        self.assertLess(same['normalized_compression_distance'], 0.2)

    def test_design_synthesis_style_world(self):
        design = design_synth.analyze({
            'operation': 'synthesize', 'base': {'weight': 1},
            'constraints': {'lift': {'min': 10}, 'weight': {'max': 5}},
            'targets': {'lift': 12},
            'components': [{'name': 'wing', 'provides': {'lift': 8}, 'cost': 2},
                           {'name': 'motor', 'provides': {'lift': 6, 'weight': 1}, 'cost': 3},
                           {'name': 'fin', 'provides': {'lift': 1}, 'cost': 1}]})
        self.assertTrue(design['satisfied'])
        self.assertEqual(set(design['components']), {'motor', 'wing'})
        styled = design_synth.analyze({
            'operation': 'style',
            'styles': {'a': {'warm': 0.9, 'dark': 0.1}, 'b': {'warm': 0.2, 'dark': 0.8}},
            'blend': {'a': 1, 'b': 1}})
        self.assertAlmostEqual(styled['blended']['warm'], 0.55, places=9)
        world = design_synth.analyze({
            'operation': 'worldbuild',
            'facts': [{'subject': 'ada', 'predicate': 'lives in', 'object': 'lisbon'},
                      {'subject': 'ada', 'predicate': 'lives in', 'object': 'porto'}],
            'functional_predicates': ['lives in']})
        self.assertEqual(len(world['contradictions']), 1)

    def test_world_writer_private_and_symlink_safe(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'world.md'
            design_synth.write_world(target, {'facts': [
                {'subject': 'ada', 'predicate': 'lives in', 'object': 'lisbon'}]})
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
            victim = Path(folder) / 'victim.md'
            victim.write_text('original')
            link = Path(folder) / 'link.md'
            link.symlink_to(victim)
            with self.assertRaises(OSError):
                design_synth.write_world(link, {'facts': [
                    {'subject': 'ada', 'predicate': 'lives in', 'object': 'lisbon'}]})
            self.assertEqual(victim.read_text(), 'original')


class CognitionLabTests(unittest.TestCase):
    def test_registry_and_html_options_in_sync(self):
        html = (ROOT / 'dashboard.html').read_text()
        for tool in cognition_lab.TOOLS:
            self.assertIn('value="%s"' % tool, html, tool)
        self.assertEqual(len(cognition_lab.TOOLS), 26)

    def test_html_options_exactly_match_registry(self):
        import re
        html = (ROOT / 'dashboard.html').read_text()
        match = re.search(r'id="cognitionTool".*?</select>', html, re.S)
        self.assertIsNotNone(match)
        options = set(re.findall(r'value="([^"]+)"', match.group(0)))
        self.assertEqual(options, set(cognition_lab.TOOLS))

    def test_unknown_tool_rejected(self):
        with self.assertRaises(ValueError):
            cognition_lab.analyze_tool('nope', {})

    def test_dashboard_handler_round_trip(self):
        import dashboard_coding
        result = dashboard_coding.handle_coding(
            {'action': 'cognitionAnalyze', 'session': 's', 'tool': 'causal',
             'text': '{"operation":"effects","nodes":["a","b"],'
                     '"edges":[["a","b"]],"interventions":{"a":2}}'},
            code_workspace=SimpleNamespace(root=Path('.')), bot=None, preview=False)
        self.assertEqual(result['values'], {'a': 2.0, 'b': 2.0})

    def test_every_tool_answers_a_smoke_spec(self):
        smoke = {
            'causal': {'nodes': ['a'], 'edges': []},
            'analogy': {'operation': 'metaphor', 'concepts': {'x': ['a'], 'y': ['a']}},
            'belief': {'facts': [['atom', 'p']]},
            'probability': {'variables': ['v'], 'states': {'v': ['0', '1']},
                            'cpts': {'v': [{'0': 0.5, '1': 0.5}]}, 'query': ['v']},
            'logic': {'formulas': [['atom', 'p']]},
            'argument': {'arguments': ['a'], 'attacks': []},
            'temporal': {'a': [0, 1], 'b': [2, 3]},
            'physics': {'vessels': [{'name': 'v', 'height': 2, 'area': 1, 'level': 1}]},
            'meta': {'strategies': ['s'], 'records': []},
            'knowledge': {'operations': []},
            'episodic': {'episodes': [{'id': 'e', 'features': {}, 'sequence': []}],
                         'cue': {'id': 'q', 'features': {}, 'sequence': []}},
            'world': {'sequences': [['a', 'b']], 'current': ['a']},
            'ideation': {'operation': 'blend', 'first': {'a': 1}, 'second': {'b': 2}},
            'hypothesis': {'xs': [1, 2, 3], 'ys': [2, 4, 6]},
            'social': {'agents': ['a'], 'object': 'o', 'initial_location': 'x',
                       'events': []},
            'self': {'capabilities': [], 'limitations': [], 'values': []},
            'complexity': {'values': [1, 1, 2]},
            'design': {'operation': 'style', 'styles': {'s': {'warm': 0.5}},
                       'blend': {'s': 1}},
            'constitution': {},
            'capture': {'text': 'a neutral sentence about trains'},
            'evidence': {'operation': 'evidence_score',
                         'sources': [{'kind': 'primary_data'}]},
            'institution': {'metrics': {'funding_concentration': 0.5}},
            'values': {'text': 'care protect fairness equal rights freedom'},
            'policy': {'mean': 100, 'sd': 15, 'cutoff': 115},
            'benchmarks': {'operation': 'generate_cases', 'count': 1},
            'live': {'operation': 'settings_changes'},
        }
        self.assertEqual(set(smoke), set(cognition_lab.TOOLS))
        for tool, spec in sorted(smoke.items()):
            with self.subTest(tool=tool):
                result = cognition_lab.analyze_tool(tool, spec)
                self.assertIn('operation', result)


if __name__ == '__main__':
    unittest.main()
