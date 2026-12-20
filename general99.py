"""Isolated GGUF comparison, using explicit ChatML rather than vendor templates."""

from pathlib import Path
from unittest.mock import patch
import fetch_general99, teacher11


def load(path):
    from llama_cpp import Llama
    from llama_cpp.llama_chat_format import Jinja2ChatFormatter

    fetch_general99.verify(path)

    # The packaged Jinja generation blocks are not supported in llama-cpp-python 0.3.16.
    def basic(**kwargs):
        kwargs["template"] = "{{ messages }}"
        return Jinja2ChatFormatter(**kwargs)

    with patch("llama_cpp.llama_chat_format.Jinja2ChatFormatter", basic):
        return Llama(
            model_path=str(path),
            n_ctx=1024,
            n_threads=2,
            n_threads_batch=2,
            verbose=False,
        )


def complete(engine, messages):
    engine.reset()
    engine._ctx.kv_cache_clear()
    prompt = teacher11.prompt(messages) + "<think>\n\n</think>\n\n"
    ids = [engine.token_bos()] + engine.tokenize(
        prompt.encode(), add_bos=False, special=True
    )
    return engine(ids, max_tokens=32, temperature=0, stop=["<|im_end|>"])["choices"][0][
        "text"
    ].strip()
