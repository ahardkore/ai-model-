"""Extend typed retrieval with contemporary title aliases and technical terms."""

from functools import lru_cache
import json, gzip, re
import geo32, reference85


@lru_cache(1)
def catalog():
    with gzip.open(reference85.ROOT.parent / "v0.86/catalog.json.gz") as f:
        return json.load(f)


def literature(q):
    m = re.fullmatch(
        r"(?:who (?:wrote|authored|is the author of|was the author of|penned)|(?:which|what) (?:author|writer|novelist) wrote|author of) (.+)",
        q,
    ) or re.fullmatch(
        r"(?:who (?:was|is) )?(.+) (?:was |is )?written by(?: whom| who)?", q
    )
    if not m:
        return
    title = re.sub(r"^(?:the )?(?:book|novel|play|poem|short story) ", "", m[1])
    key = geo32.key(title)
    entries = catalog().get(key)
    if not entries:
        return reference85.authors("who wrote " + title)
    names = [
        f"{author} [Goodbooks, first credited author · Goodreads #{num}]"
        for author, num in entries.items()
    ]
    if len(names) == 1:
        return names[0]
    return "Multiple catalog matches: " + "; ".join(names[:5])


TECH = {
    "python": "Python is a general-purpose programming language. A python can also mean a large constricting snake.",
    "artificial intelligence": "Artificial intelligence (AI) is the field of building systems that perform tasks such as learning, reasoning and interpreting language.",
    "machine learning": "Machine learning is a way to build models that learn patterns from examples and use them to make predictions or decisions.",
    "deep learning": "Deep learning uses neural networks with multiple layers to learn representations from data.",
    "large language model": "A large language model is a neural network trained on large amounts of text to model sequences of tokens. It can generate text by predicting successive tokens.",
    "neural network": "A neural network is a model made of connected computational units. Training adjusts the weights of their connections to improve its outputs.",
    "cpu": "A central processing unit (CPU) executes program instructions and coordinates a computer’s operations.",
    "gpu": "A graphics processing unit (GPU) performs many operations in parallel, useful for graphics and neural networks.",
    "ram": "Random-access memory (RAM) is working storage for programs and data in use. Typical computer RAM loses its contents without power.",
    "api": "An application programming interface (API) defines how software components request data or operations from each other.",
}


def route(text):
    if text.startswith("/") or len(text) > 500:
        return
    q = (
        " ".join(text.casefold().rstrip("?.! ").split())
        .replace("what’s ", "what is ")
        .replace("what's ", "what is ")
    )
    if author := literature(q):
        return "Literature", author
    if m := re.fullmatch(r"(?:what is|define|tell me about) (?:an? )?(.+)", q):
        term = {"ai": "artificial intelligence", "llm": "large language model"}.get(
            m[1], m[1]
        )
        if term in TECH:
            return "Computing", TECH[term]
    return reference85.route(text)
