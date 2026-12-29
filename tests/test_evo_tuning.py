"""Tranche 5: bounded evolutionary tuning search (#166) and its action."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import evo_tuning

GENES = [
    {'name': 'x', 'kind': 'int', 'low': -10, 'high': 10},
    {'name': 'mode', 'kind': 'choice', 'values': ['a', 'b', 'c']},
]


def bowl(genome):
    return -float((genome['x'] - 3) ** 2) - (0 if genome['mode'] == 'b' else 1)


class EngineTests(unittest.TestCase):
    def test_search_improves_and_stays_in_bounds(self):
        seen = []

        def tracked(genome):
            seen.append(dict(genome))
            self.assertTrue(-10 <= genome['x'] <= 10)
            self.assertIn(genome['mode'], ('a', 'b', 'c'))
            return bowl(genome)

        proposal = evo_tuning.evolve(
            tracked, GENES, base={'x': -8, 'mode': 'a'}, seed=42,
            population_size=10, generations=12, max_evaluations=160,
            time_budget_seconds=30)
        self.assertGreaterEqual(proposal['best_score'], -1.0)  # within 1 of optimum 0
        self.assertTrue(proposal['improved_vs_base'])
        self.assertEqual(proposal['insensitive'], [])
        self.assertTrue(seen)
        json.dumps(proposal)  # JSON-safe

    def test_deterministic_under_seed(self):
        kwargs = dict(seed=42, population_size=10, generations=12,
                      max_evaluations=160, time_budget_seconds=30)
        first = evo_tuning.evolve(bowl, GENES, base={'x': -8, 'mode': 'a'}, **kwargs)
        second = evo_tuning.evolve(bowl, GENES, base={'x': -8, 'mode': 'a'}, **kwargs)
        self.assertEqual(first['best_raw'], second['best_raw'])
        self.assertEqual(first['ledger'], second['ledger'])

    def test_evaluation_budget_respected(self):
        proposal = evo_tuning.evolve(bowl, GENES, base={'x': 0, 'mode': 'a'},
                                     seed=1, max_evaluations=6)
        evolution = [row for row in proposal['ledger'] if row['generation'] != 'sensitivity']
        self.assertLessEqual(len(evolution), 6)

    def test_time_budget_stops_search(self):
        clock_state = {'t': 0.0}

        def timed(genome):
            clock_state['t'] += 5.0
            return bowl(genome)

        proposal = evo_tuning.evolve(
            timed, GENES, base={'x': 0, 'mode': 'a'}, seed=1, generations=20,
            max_evaluations=500, time_budget_seconds=22, clock=lambda: clock_state['t'])
        self.assertLess(proposal['generations_run'], 20)

    def test_insensitive_gene_reset_to_base(self):
        def x_only(genome):
            return -float((genome['x'] - 3) ** 2)

        proposal = evo_tuning.evolve(
            x_only, GENES, base={'x': 0, 'mode': 'c'}, seed=7,
            population_size=8, generations=6, max_evaluations=80, time_budget_seconds=30)
        self.assertEqual(proposal['insensitive'], ['mode'])
        self.assertEqual(proposal['best']['mode'], 'c')  # base value, not drift

    def test_fitness_exceptions_become_json_safe_failures(self):
        def boom(genome):
            raise RuntimeError('kaboom')

        proposal = evo_tuning.evolve(boom, GENES, base={'x': 0, 'mode': 'a'},
                                     seed=1, max_evaluations=4)
        self.assertIsNone(proposal['best_score'])
        self.assertFalse(proposal['improved_vs_base'])
        json.dumps(proposal)


class FitnessTests(unittest.TestCase):
    def test_context_gene_is_unobserved(self):
        outcomes = iter([(True, 0.2)] * 9)
        fitness = evo_tuning.BenchmarkFitness(probe_runs=9, measure=lambda: next(outcomes))
        low = fitness({'benchmark_repetitions': 3, 'ollama_context': 2048})
        high = fitness({'benchmark_repetitions': 3, 'ollama_context': 32768})
        self.assertEqual(low, high)
        self.assertTrue(fitness.healthy)
        self.assertEqual(fitness.pass_rate, 1.0)

    def test_cost_grows_with_repetitions_on_flat_probe(self):
        outcomes = iter([(True, 0.5)] * 9)
        fitness = evo_tuning.BenchmarkFitness(probe_runs=9, measure=lambda: next(outcomes))
        scores = [fitness({'benchmark_repetitions': reps}) for reps in (2, 3, 5)]
        self.assertEqual(scores, sorted(scores, reverse=True))  # stability equal, cost decides

    def test_unhealthy_probe_flagged(self):
        outcomes = iter([(True, 0.1)] * 8 + [(False, 0.1)])
        fitness = evo_tuning.BenchmarkFitness(probe_runs=9, measure=lambda: next(outcomes))
        self.assertFalse(fitness.healthy)
        self.assertAlmostEqual(fitness.pass_rate, 8 / 9)


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        repo = Path(__file__).resolve().parents[1]
        for name in ('settings.json', 'improvement.json', 'commands.json'):
            (self.root / name).write_bytes((repo / name).read_bytes())

    def test_evo_tune_returns_proposal_without_applying(self):
        from dashboard_system import handle_system
        hardware = dict(board='B', architecture='x86_64', cores=8, available_cores=8,
                        memory_mib={'MemTotal': 32768, 'MemAvailable': 30000},
                        hailo_hat={'present': False, 'arch': None, 'llm_capable': False, 'ollama_port': 11434},
                        low_power={'name': 'default', 'enabled': False, 'modest_host': False})
        fitness = Mock()
        fitness.probe = [(True, 0.1)] * 5
        fitness.healthy = True
        fitness.pass_rate = 1.0
        canned = {'best': {'benchmark_repetitions': 4, 'ollama_context': 8192},
                  'evaluations': 9, 'tool': 'evo_tuning'}
        with patch('hardware.report', return_value=hardware), \
                patch('grove_doctor.collect', return_value=dict(host={}, grove={}, models={}, state={}, autonomy={})), \
                patch('evo_tuning.BenchmarkFitness', return_value=fitness) as fitness_cls, \
                patch('evo_tuning.evolve', return_value=dict(canned)) as evolve, \
                patch('system_tuning.apply') as apply:
            result = handle_system(dict(action='evoTune'), self.root, None, False)
        fitness_cls.assert_called_once_with(probe_runs=5)
        evolve.assert_called_once()
        apply.assert_not_called()  # proposal-only: the search never applies itself
        self.assertEqual(result['best']['benchmark_repetitions'], 4)
        self.assertIn('recommended', result)
        self.assertEqual(result['probe'], {'runs': 5, 'healthy': True, 'pass_rate': 1.0})
        with self.assertRaisesRegex(ValueError, 'local-only'):
            handle_system(dict(action='evoTune'), self.root, None, True)


if __name__ == '__main__':
    unittest.main()
