"""Fit a compact multinomial naive Bayes intent model from local examples."""
import argparse
import json
from collections import Counter
from math import log
from pathlib import Path

from pi_ai import features


def train(data):
    if not isinstance(data, dict) or len(data) < 2:
        raise ValueError('Provide at least two intents')
    counts = {}
    vocabulary = set()
    for label, phrases in data.items():
        if not isinstance(phrases, list) or not phrases:
            raise ValueError(f'Expected example list for {label}')
        counts[label] = Counter()
        for phrase in phrases:
            if not isinstance(phrase, str) or not features(phrase):
                raise ValueError(f'Invalid example for {label}')
            counts[label].update(features(phrase))
        vocabulary.update(counts[label])
    classes = {}
    for label, terms in counts.items():
        classes[label] = {
            'base': -log(sum(terms.values()) + len(vocabulary)),
            'weights': {term: log(1 + n) for term, n in terms.items()},
        }
    return {'format': 'intent-v1', 'classes': classes}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('examples', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    model = train(json.loads(args.examples.read_text()))
    with args.output.open('x') as output:
        json.dump(model, output, ensure_ascii=False)
