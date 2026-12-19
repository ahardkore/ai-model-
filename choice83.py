"""Combine paragraph BM25 relevance with distinct option mentions."""

import paragraph83, choice82


def select(path, session, q, options):
    rows = paragraph83.candidates(path, session, q)
    return choice82.score(path, session, q, options, rows)
