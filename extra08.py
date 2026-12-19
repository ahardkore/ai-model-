"""Additional reference indexes; called by build08 after core packs."""

import ast
import gzip
import json
import re
import sympy
import mpmath

# Only public symbol names and argument lists, never execute upstream scripts.
APIS = [
    ("thermo", "CalebBell/thermo", "Chemical", "MIT"),
    ("pym", "pymeasure/pymeasure", "Keithley 2400", "MIT"),
    ("skidl", "devbisme/skidl", "Part", "MIT"),
    ("sage", "sagemath/sage", "calculus", "GPL-3.0"),
    ("pub", "mcs07/PubChemPy", "PubChemPy", "MIT"),
    ("wiktex", "tatuylonen/wiktextract", "Wiktextract English parser", "MIT"),
    ("rdkit", "rdkit/rdkit", "descriptors", "BSD-3-Clause"),
    ("hf", "huggingface/datasets", "Arrow dataset", "Apache-2.0"),
    ("pyspice", "PySpice-org/PySpice", "basic elements", "GPL-3.0+"),
    ("deep", "google-deepmind/mathematics_dataset", "arithmetic generators", "Apache-2.0"),
]


def signatures(file):
    tree = ast.parse(file.read_text())
    for item in tree.body:
        if isinstance(item, ast.ClassDef) and not item.name.startswith("_"):
            yield item.name, "class", ", ".join(map(ast.unparse, item.bases)) or "object"
            for method in item.body:
                if isinstance(method, ast.FunctionDef) and not method.name.startswith("_"):
                    yield method.name, "API", f"{item.name}.{method.name}({ast.unparse(method.args)})"
        elif isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
            yield item.name, "API", f"{item.name}({ast.unparse(item.args)})"


def hp_labels(path):
    pattern = re.compile(
        r'AnnotationAssertion\(rdfs:label <http://purl.obolibrary.org/obo/(HP_\d+)> "([^"\\]+)"\)'
    )
    with path.open() as f:
        for line in f:
            match = pattern.fullmatch(line.rstrip())
            if match:
                yield match[2], "HPO identifier", match[1].replace("_", ":"), "2026-12-18"


def add(src, out, pack):
    for k, repo, section, license in APIS:
        pack(k, repo + " · " + section + " API index", repo, license, signatures(src / (k + ".py")))
    for mod in (sympy, mpmath):
        name = mod.__name__
        pack(
            name,
            name + " " + mod.__version__ + " · callable reference",
            name + "/" + name,
            "BSD-3-Clause",
            (
                (k, "API", (v.__doc__ or "").strip()[:300])
                for k, v in sorted(vars(mod).items())
                if not k.startswith("_")
                and callable(v)
                and getattr(v, "__module__", "")
                and v.__module__.startswith(name)
            ),
        )
    for key, repo, label, license in [
        ("ngspice", "ngspice/ngspice", "device model", "mixed; index only"),
        ("devdocs", "freeCodeCamp/devdocs", "documentation scraper", "MPL-2.0"),
        ("rosetta", "acmeism/RosettaCodeData", "Rosetta Code task", "GFDL; index only"),
    ]:
        pack(
            key,
            repo + " · " + label + " directory index",
            repo,
            license,
            (
                (item["name"].removesuffix(".rb"), label, item["html_url"])
                for item in json.loads((src / key).read_text())
                if item["type"] == "dir" or item["name"].endswith(".rb")
            ),
        )
    hp = src / "hpo"
    with gzip.GzipFile(str(out / "hp-edit.owl.gz"), "wb", mtime=0) as f:
        f.write(hp.read_bytes())
    pack(
        "hpo",
        "Human Phenotype Ontology Consortium · label index 2026-12-18",
        "obophenotype/human-phenotype-ontology",
        "HPO https://hpo.jax.org/app/license · unmodified source included",
        hp_labels(hp),
    )
    pack(
        "nq",
        "Natural Questions / NQ-Open · original train, Google and Lee et al.",
        "google-research-datasets/natural-questions",
        "CC BY-SA 3.0",
        (
            (r["question"], "answer", r["answer"][0], str(i))
            for i, line in enumerate((src / "nqtrain").open(), 1)
            if (r := json.loads(line))["answer"]
        ),
    )
    pack(
        "mathqa",
        "Hendrycks et al. MATH minus MATH-500 via Sebastian Raschka · training solutions",
        "rasbt/math_full_minus_math500",
        "Apache-2.0 / original MIT",
        (
            (r["problem"], "worked solution", r["solution"], str(r["unique_id"]))
            for r in json.loads((src / "fullmath").read_text())
        ),
    )
