"""Maintainer conversion of upstream snapshots to independently distributable packs."""

import ast, csv, gzip, hashlib, html, json, re, sys
from pathlib import Path
from xml.etree import ElementTree as ET
import yaml
from libzim.reader import Archive
import scipy.constants as sc
import astropy.constants as astro
import CoolProp.CoolProp as cp
import periodictable as pt
from science07 import FORMULAS
from extra08 import add

out = Path("packs")
catalog = {}


def clean(s):
    return " ".join(str(s).split())


def pack(key, title, origin, license, rows):
    path = out / (key + ".jsonl.gz")
    count = 0
    with gzip.GzipFile(str(path), "wb", mtime=0) as f:
        for subject, relation, value, *refs in rows:
            if not subject or not value:
                continue
            item = dict(
                subject=clean(subject),
                relation=clean(relation),
                value=clean(value),
                ref=clean(refs[0]) if refs else "",
            )
            f.write((json.dumps(item, ensure_ascii=False) + "\n").encode())
            count += 1
    assert count, key
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    catalog[key] = dict(
        title=title,
        source=origin if ":" in origin else "https://github.com/" + origin,
        license=license,
        version="08-" + digest[:10],
        sha256=digest,
        rows=count,
    )
    print(key, count, flush=True)


def wordnet():
    for p in sorted((src / "english-wordnet-main/src/yaml").glob("*.*.yaml")):
        if p.name.startswith("entries"):
            continue
        for sid, d in yaml.load(p.read_text(), Loader=yaml.CSafeLoader).items():
            head, *others = d["members"]
            yield head, "definition", "; ".join(map(str, d["definition"])), sid
            for other in others:
                yield other, "synonym", head, sid


def obo(file):
    for stanza in (src / file).read_text().split("\n[Term]\n")[1:]:
        if "is_obsolete: true" in stanza:
            continue
        fields = dict(re.findall(r"^(id|name|def): (.*)", stanza, re.M))
        if "name" not in fields:
            continue
        if "def" in fields:
            yield fields["name"], "definition", fields["def"], fields["id"]
        for parent in re.findall(r"^is_a: \S+ ! (.+)", stanza, re.M):
            yield fields["name"], "is a", parent, fields["id"]


def wiki():
    for entry in Archive(str(src / "climate.zim")):
        if entry.is_redirect:
            continue
        item = entry.get_item()
        if not item.mimetype.startswith("text/html"):
            continue
        text = bytes(item.content).decode("utf8", "replace")
        paras = re.findall(r"<p(?: [^>]*)?>(.*?)</p>", text, re.S)
        lead = clean(html.unescape(re.sub("<[^>]+>", "", " ".join(paras))))
        if lead:
            yield entry.title, "summary", lead[:1800], "https://en.wikipedia.org/wiki/" + entry.path


def dbpedia():
    for e in ET.parse(src / "dbo.owl").findall("./{*}Class"):
        name = e.findtext('{*}label[@{http://www.w3.org/XML/1998/namespace}lang="en"]')
        for p in e.findall("{*}subClassOf"):
            yield name, "is a", next(iter(p.attrib.values()), "").split("/")[-1].split("#")[-1]


def concepts():
    path = src / "conceptnet5-master/testdata/reference/assertions/assertions.csv"
    for line in path.read_text().splitlines():
        _, r, a, b, meta = line.split("\t")
        if a.startswith("/c/en/") and b.startswith("/c/en/"):
            yield a.split("/")[3].replace("_", " "), r[3:], b.split("/")[3].replace(
                "_", " "
            ), json.loads(meta)["dataset"]


def pages():
    for folder in ["common", "linux"]:
        for p in sorted((src / "tldr-main/pages" / folder).glob("*.md")):
            yield p.stem, "command", p.read_text().split("\n", 1)[-1][:1200], folder + "/" + p.name


def topics():
    for p in sorted(src.glob("*.adoc")):
        for section in re.split(r"^==+ ", p.read_text(), flags=re.M):
            head, _, body = section.partition("\n")
            if body.strip():
                yield head, "documentation", body[:1400], p.name


def docs(folder):
    for p in sorted((src / folder).glob("*.py")):
        try:
            tree = ast.parse(p.read_text())
        except SyntaxError:
            continue
        for obj in tree.body:
            if isinstance(obj, (ast.FunctionDef, ast.ClassDef)) and not obj.name.startswith("_"):
                yield obj.name, "documentation", (ast.get_docstring(obj) or "")[:500], p.name


def physics():
    for p in sorted(src.glob("m*.xml")):
        doc = ET.parse(p)
        for node in doc.findall(".//{*}section"):
            title = node.findtext("{*}title")
            body = " ".join("".join(v.itertext()) for v in node.findall("{*}para"))
            yield title, "physics", body[:1600], p.stem


def glossary():
    for part in re.split(r"(?m)(?=^   \S)", (src / "py-gloss").read_text())[1:]:
        name, _, body = part.strip().partition("\n")
        yield name, "Python", body[:800]


def oeis():
    for p in sorted(src.glob("A*.seq")):
        data = p.read_text()
        yield p.stem, "sequence", " ".join(
            re.findall(r"^%[NS] A\d+ (.*)", data, re.M)[::-1]
        ), " ".join(re.findall(r"^%A A\d+ (.*)", data, re.M))


def materials():
    data = json.load(gzip.open(src / "pymat.gz"))
    for d in data.values():
        if "Name" not in d:
            continue
        for field in [
            "Bulk modulus",
            "Melting point",
            "Boiling point",
            "Thermal conductivity",
            "Density of solid",
            "Atomic radius",
        ]:
            if field in d:
                yield d["Name"], field, str(d[field]) + " " + data["_unit"].get(field, "")


def fluids():
    for fluid in sorted(cp.FluidsList()):
        for k, unit in [("Tcrit", "K"), ("pcrit", "Pa")]:
            try:
                val = cp.PropsSI(k, fluid)
            except ValueError:
                continue
            yield fluid, k, f"{val:.8g} {unit}"


def lean():
    for file in ("arithmetic", "algebra", "geom"):
        for name, stmt in re.findall(
            r"(?:theorem|lemma) (\S+) (.{1,300}?) :=", (src / file).read_text()
        ):
            yield name, "Lean statement", stmt, file


def mdn():
    for p in sorted(src.glob("*.md")):
        if p.name == "uno.md":
            continue
        s = p.read_text()
        t = re.search(r"^title: (.*)", s, re.M)
        url = re.search(r"^slug: (.*)", s, re.M)
        if t and url:
            yield t[1], "web glossary", s.split("---", 2)[-1].strip()[
                :650
            ], "https://developer.mozilla.org/en-US/docs/" + url[1]


def orbital():
    for node in ast.walk(ast.parse((src / "poli").read_text())):
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", "") == "Constant"
            and len(node.args) >= 4
        ):
            try:
                key, name, n, unit = map(ast.literal_eval, node.args[:4])
            except (ValueError, TypeError):
                continue
            yield name, "constant", f"{n} {unit}", key


if __name__ == "__main__":
    src = Path(sys.argv[1])
    if len(sys.argv) > 2:
        out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    by = "CC BY 4.0"
    sa = "CC BY-SA 4.0"
    sa3 = "CC BY-SA 3.0"
    countries = json.loads(Path("countries.json").read_text())
    pack(
        "geonames",
        "GeoNames · country capitals",
        "https://www.geonames.org/",
        by,
        ((n, "capital", v, k) for k, (n, v) in countries.items()),
    )
    pack(
        "wikidata",
        "Wikidata via datasets/country-codes · country identifiers",
        "datasets/country-codes",
        "CC0 + GeoNames country labels CC BY 4.0",
        (
            (countries[c][0], "Wikidata ID", r["wikidata_id"].split("/")[-1], r["wikidata_id"])
            for r in csv.DictReader((src / "country-codes-main/data/country-codes.csv").open())
            if (c := r["ISO3166-1-Alpha-2"]) in countries
        ),
    )
    pack(
        "dbpedia",
        "DBpedia contributors · ontology classes",
        "dbpedia/ontology-tracker",
        sa3,
        dbpedia(),
    )
    pack(
        "conceptnet",
        "ConceptNet · English test fixtures, not production assertions",
        "commonsense/conceptnet5",
        sa,
        concepts(),
    )
    pack(
        "wiki",
        "Wikipedia contributors via openZIM · climate mini leads June 2024",
        "openzim/zim-testing-suite",
        sa,
        wiki(),
    )
    pack(
        "tldr",
        "tldr-pages team and contributors · Linux and common excerpts",
        "tldr-pages/tldr",
        by,
        pages(),
    )
    pack(
        "pi",
        "Raspberry Pi Ltd · processors and GPIO excerpts",
        "raspberrypi/documentation",
        sa,
        topics(),
    )
    pack(
        "gpiozero",
        "GPIO Zero contributors · device docstrings",
        "gpiozero/gpiozero",
        "BSD-3-Clause",
        docs("gpiozero-main/gpiozero"),
    )
    pack(
        "algorithms",
        "TheAlgorithms contributors · Python maths docstrings",
        "TheAlgorithms/Python",
        "MIT",
        docs("Python-master/maths"),
    )
    pack(
        "physics",
        "OpenStax, Rice University · Physics section excerpts",
        "https://openstax.org/details/books/physics",
        by,
        physics(),
    )
    pack(
        "python",
        "Python Software Foundation · CPython 3.11 glossary excerpts",
        "python/cpython",
        "PSF-2.0",
        glossary(),
    )
    pack("oeis", "OEIS Foundation, Inc. · selected sequences", "oeis/oeisdata", sa, oeis())
    pack(
        "materials",
        "pymatgen-core · selected properties",
        "materialsproject/pymatgen-core",
        "MIT",
        materials(),
    )
    pack(
        "fluids",
        "CoolProp 8.1.0 · critical points",
        "CoolProp/CoolProp",
        "MIT · computed values",
        fluids(),
    )
    pack(
        "mathlib",
        "Lean mathlib4 · selected theorem signatures",
        "leanprover-community/mathlib4",
        "Apache-2.0",
        lean(),
    )
    pack(
        "mdn", "MDN contributors · selected glossary excerpts", "mdn/content", "CC BY-SA 2.5", mdn()
    )
    pack("poliastro", "poliastro · numeric constants", "poliastro/poliastro", "MIT", orbital())
    pack(
        "skyfield",
        "Skyfield / JPL · mass parameters",
        "skyfielders/python-skyfield",
        "MIT",
        (
            (f"NAIF {k}", "GM", str(v) + " km³/s²")
            for k, v in ast.literal_eval(ast.parse((src / "sky").read_text()).body[0].value).items()
        ),
    )
    pack(
        "chemicals",
        "Caleb Bell · chemicals inorganic identifiers",
        "CalebBell/chemicals",
        "MIT",
        (
            (x[8], "formula", x[2], x[1])
            for x in csv.reader((src / "chem.tsv").open(), delimiter="\t")
            if len(x) > 8
        ),
    )
    pack(
        "elements",
        "periodictable 2.0.2 · symbols",
        "https://pypi.org/project/periodictable/",
        "public domain",
        ((e.name, "symbol", e.symbol) for e in pt.elements),
    )
    pack(
        "elementwiki",
        "Wikipedia contributors via Bowserinator · element leads",
        "Bowserinator/Periodic-Table-JSON",
        sa3,
        (
            (d["name"], "summary", d["summary"], d["source"])
            for d in json.load((src / "Periodic-Table-JSON-master/PeriodicTableJSON.json").open())[
                "elements"
            ]
            if d["number"] <= 118
        ),
    )
    pack(
        "formulas",
        "Grove 0.7 · calculator rules",
        "ahardkore/ai-model-",
        "Grove project",
        ((k, "formula", f"{r} → {u} ({args})") for k, (args, u, r, _) in FORMULAS.items()),
    )
    pack(
        "scipy",
        "SciPy 1.15.3 · physical constants",
        "scipy/scipy",
        "BSD-3-Clause / CODATA values",
        (
            (k, "constant", f"{v} {u} (uncertainty {unc})")
            for k, (v, u, unc) in sorted(sc.physical_constants.items())
        ),
    )
    pack(
        "astropy",
        "Astropy 6.1.7 · constants",
        "astropy/astropy",
        "BSD-3-Clause / IAU and CODATA values",
        (
            (v.name, "constant", f"{v.value} {v.unit}", k)
            for k, v in vars(astro).items()
            if isinstance(v, astro.Constant)
        ),
    )
    pack(
        "kicad",
        "KiCad contributors · Device symbols",
        "KiCad/kicad-symbols",
        sa,
        (
            (a, "component", b)
            for a, b in re.findall(r"\$CMP (.*)\nD (.*)", (src / "ki-components").read_text())
        ),
    )
    pack(
        "footprints",
        "KiCad contributors · SMD resistor footprint names",
        "KiCad/kicad-footprints",
        sa,
        (
            (r["name"].split(".kicad_mod")[0], "footprint", "SMD resistor", r["html_url"])
            for r in json.load((src / "kifoot").open())
        ),
    )
    pack(
        "arduino",
        "Arduino contributors · UNO feature excerpt",
        "arduino/docs-content",
        sa,
        [
            (
                "Arduino UNO",
                "hardware",
                (src / "uno.md")
                .read_text()
                .split("</FeatureDescription>")[0]
                .split("<FeatureDescription>")[-1],
            )
        ],
    )
    pack(
        "adafruit",
        "Kattni Rembor for Adafruit Industries 2021 · Pico example",
        "adafruit/Adafruit_Learning_System_Guides",
        "MIT",
        [
            (
                "Pico button and LED",
                "example",
                ast.get_docstring(ast.parse((src / "picocode").read_text())),
            )
        ],
    )
    pack(
        "linux",
        "Linux kernel contributors · parameter index",
        "torvalds/linux",
        "GPL-2.0-only",
        (
            (s, "kernel parameter", "Documentation/admin-guide/kernel-parameters.txt")
            for s in sorted(set(re.findall(r"^\t([\w.-]+)=", (src / "linux").read_text(), re.M)))
        ),
    )
    pack(
        "uberon",
        "Uberon contributors · active OBO definitions and parents",
        "obophenotype/uberon",
        "CC BY 3.0",
        obo("uberon-edit.obo"),
    )
    pack(
        "go",
        "Gene Ontology Consortium · active OBO definitions and parents",
        "geneontology/go-ontology",
        by,
        obo("go-edit.obo"),
    )
    pack(
        "wordnet",
        "Princeton WordNet and Open English Wordnet team · synsets and synonyms",
        "globalwordnet/english-wordnet",
        "WordNet + CC BY 4.0",
        wordnet(),
    )
    add(src, out, pack)
    (out / "catalog.json").write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n")
