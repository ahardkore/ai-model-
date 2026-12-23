"""Sound bounded inference without execution or model dependencies."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from logic_reasoning import answer


class LogicReasoning(unittest.TestCase):
    def test_multistep_and_conjunction(self):
        result = answer('/reason fact: rain; fact: cold; if rain and cold then snow; if snow then delay; query: delay')
        self.assertIn('Supported', result)
        self.assertIn('rain and cold → snow', result)
        self.assertIn('snow → delay', result)

    def test_missing_premise_does_not_fire(self):
        self.assertIn('Unknown', answer('/reason fact: rain; if rain and cold then snow; query: snow'))

    def test_no_converse_or_contraposition(self):
        for fact in ('fact: wet', 'fact: not wet'):
            self.assertIn('Unknown', answer('/reason '+fact+'; if rain then wet; query: rain'))

    def test_explicit_negation_and_conflicts_do_not_explode(self):
        result = answer('/reason fact: rain; fact: not rain; query: rain')
        self.assertIn('Both', result)
        self.assertIn('Conflicting labels: rain', result)
        self.assertIn('Unknown', answer('/reason fact: rain; fact: not rain; query: snow'))
        self.assertIn('negation follows', answer('/reason fact: not rain; query: rain'))
        self.assertIn('Supported', answer('/reason fact: not rain; query: not rain'))

    def test_cycles_terminate_with_and_without_seed(self):
        self.assertIn('Unknown', answer('/reason if a then b; if b then a; query: a'))
        self.assertIn('Supported', answer('/reason fact: a; if a then b; if b then a; query: b'))

    def test_syntax_limits_and_no_execution(self):
        for body in ('fact: a', 'query: a; query: b', 'fact: __import__("os"); query: a',
                     'fact: '+ 'a'*49+'; query: a', ';'.join(['fact: a']*81)+'; query: a',
                     'if '+ ' and '.join(['a']*9)+' then b; query: b', 'x'*8001):
            with self.subTest(body=body[:100]), self.assertRaises(ValueError):
                answer('/reason '+body)

    def test_case_and_help(self):
        self.assertIn('Supported', answer('/reason FACT: Rain; IF rain THEN Wet; QUERY: wet'))
        self.assertIn('Use /reason', answer('/reason help'))

    def test_assistant_records_explicit_logic_without_loading_model(self):
        from assistant import Assistant
        from memory import history
        with TemporaryDirectory() as directory:
            bot = Assistant(dict(models={}, profiles={'Default':''}), Path(directory)/'assistant.db')
            with patch.object(bot, 'load_engine') as load:
                route, result = bot.ask('/reason fact: a; if a then b; query: b', 'owner', 'Local tools', 'Default')
            load.assert_not_called()
            self.assertIn('Logic checker', route)
            self.assertIn('Supported', result)
            self.assertEqual(len(history(bot.db,'owner')), 1)
            self.assertEqual(history(bot.db,'other'), [])

    def test_alternatives_and_mixed_operator_rejection(self):
        for seed in ('rain', 'snow'):
            result = answer('/reason fact: '+seed+'; if rain or snow then delay; query: delay')
            self.assertIn('Supported', result)
            self.assertIn(seed+' → delay', result)
        self.assertIn('Unknown', answer('/reason if rain or snow then delay; query: delay'))
        with self.assertRaisesRegex(ValueError, 'mix'):
            answer('/reason if a and b or c then d; query: d')
        with self.assertRaises(ValueError):
            answer('/reason if '+' or '.join('abcdefghi')+' then j; query: j')

    def test_unknown_reports_unmet_conditions_not_guessed_facts(self):
        result = answer('/reason fact: a; if a and b then c; query: c')
        self.assertIn('Unknown', result)
        self.assertIn('still needs: b', result)
        self.assertNotIn('still needs: a', result)
        self.assertIn('not a claim', result)
        self.assertIn('No supplied fact or rule', answer('/reason query: a'))

    def test_downstream_contradiction_cautions_even_if_query_not_conflicting(self):
        result = answer('/reason fact: a; fact: not a; if a then b; query: b')
        self.assertIn('Supported', result)
        self.assertIn('Caution: this derivation', result)

    def test_positive_inference_matches_exhaustive_truth_table(self):
        # Independent oracle: a conclusion follows iff every satisfying assignment
        # of the finite positive Horn theory makes it true. No model or network.
        import itertools
        import random
        rng = random.Random(7301)
        atoms = ('a', 'b', 'c', 'd')
        for case in range(60):
            facts = set(rng.sample(atoms, rng.randrange(5)))
            rules = [(tuple(rng.sample(atoms, rng.randrange(1,4))), rng.choice(atoms)) for _ in range(6)]
            worlds = []
            for bits in itertools.product((False, True), repeat=4):
                world = dict(zip(atoms, bits))
                if all(world[fact] for fact in facts) and all(not all(world[p] for p in premises) or world[conclusion] for premises, conclusion in rules):
                    worlds.append(world)
            self.assertTrue(worlds)
            source = ['fact: '+fact for fact in sorted(facts)] + ['if '+' and '.join(premises)+' then '+conclusion for premises, conclusion in rules]
            for query in atoms:
                result = answer('/reason '+'; '.join(source+['query: '+query]))
                self.assertEqual('Supported by' in result, all(world[query] for world in worlds), (case, query, result))
