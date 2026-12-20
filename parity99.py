"""Compare shipped prompt bytes with checkpoint metadata, using one pinned runtime."""

import json, re, sys, hashlib
from pathlib import Path
from jinja2.sandbox import ImmutableSandboxedEnvironment
import qwen09, teacher11, general99, compare89


def render(template, messages):
    # Hugging Face generation tags annotate token masks, not rendered text.
    template = re.sub(r"{%-? (?:end)?generation -?%}", "", template)
    return (
        ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        .from_string(template)
        .render(
            messages=messages,
            add_generation_prompt=True,
            enable_thinking=False,
            bos_token="",
        )
    )


def prompts(q):
    user = dict(role="user", content=q)
    return {
        "default": [user],
        "short": [dict(role="system", content=compare89.PROFILE), user],
        "multi": [
            dict(role="user", content="What is 2 + 2?"),
            dict(role="assistant", content="4"),
            user,
        ],
    }


def run(path):
    import llama_cpp

    result = dict(runtime=llama_cpp.__version__)
    for mod in [teacher11, qwen09, general99]:
        m = mod.load(path) if mod == general99 else mod.load()
        try:
            t = m.metadata["tokenizer.chat_template"]
            report = result[mod.__name__] = dict(
                template_sha256=hashlib.sha256(t.encode()).hexdigest(),
                bos=m.token_bos(),
                eos=m.token_eos(),
            )
            for name, msg in prompts("Where is São Paulo?").items():
                native = render(t, msg)
                actual = (
                    mod.prompt(msg)
                    if mod != general99
                    else teacher11.prompt(msg) + "<think>\n\n</think>\n\n"
                )

                def tokens(text):
                    return ([m.token_bos()] if mod == general99 else []) + m.tokenize(
                        text.encode(), add_bos=False, special=True
                    )

                a, b = tokens(native), tokens(actual)
                report[name] = dict(
                    native=len(a),
                    grove=len(b),
                    identical=a == b,
                    automatic_bos_matches=m.tokenize(actual.encode(), special=True)
                    == b,
                )
                if mod == teacher11:
                    m.reset()
                    reference = m.create_chat_completion(
                        messages=msg, max_tokens=32, temperature=0
                    )["choices"][0]["message"]["content"].strip()
                    m.reset()
                    answer = mod.complete(m, msg, limit=32)
                    report[name]["same_output"] = reference == answer
            assert m.tokenize(b"<|im_end|>", special=True, add_bos=False) == [
                m.token_eos()
            ]
        finally:
            m.close()
    return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
