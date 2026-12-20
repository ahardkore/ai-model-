"""Hold out sentence forms; answers from the existing graph evaluation snapshots."""

from pathlib import Path
from collections import Counter, defaultdict
from unittest.mock import patch
import random, json, sys, tempfile, re
import validate_graph99, train_plan99, planner99
from benchmark09 import tally
from assistant import Assistant

FORMS = {
    "sector": [
        "In which sector would you classify the stock {}?",
        "Show the business sector corresponding to {}.",
        "Which GICS sector contains the firm listed as {}?",
        "Find out what sector {} operates within.",
        "Which part of the economy does {} belong to?",
    ],
    "headquarters": [
        "In which city is the headquarters for {} situated?",
        "Tell me where the company represented by {} has its headquarters.",
        "Where does the business using {} have its main office?",
        "What is the corporate HQ location for {}?",
        "Where is the head office of the firm listed as {}?",
    ],
    "airport": [
        "Name the national capital for travelers landing at {} airport.",
        "Which capital city belongs to the nation with airport {}?",
        "Tell me the capital of the nation served by airport {}.",
        "I am arriving at {} airport. What is the national capital?",
        "Which city serves as the seat of government in the country with airport {}?",
    ],
    "airport_currency": [
        "I am arriving at {} airport. What is the local currency code?",
        "What ISO currency code applies in the nation with airport {}?",
        "Tell me the three-letter currency code used around airport {}.",
        "What currency code should I look for when flying into {} airport?",
        "Identify the monetary abbreviation used in the nation hosting airport {}.",
    ],
    "award_currency": [
        "List the currency codes used in the birth nations of the recipients of the {}.",
        "For the {} winners, what is the currency code where they were born?",
        "What currency codes apply in the countries where the {} laureates were born?",
        "Give the ISO currency code for each birthplace country of the {} winners.",
        "What monetary codes correspond to the nations of birth of the people who won the {}?",
    ],
}


def run(folder):
    pools = defaultdict(list)
    stats = defaultdict(Counter)
    rnd = random.Random(470)
    training = {q for q, _ in train_plan99.examples(folder)}
    for key, q, refs, _ in validate_graph99.cases(folder, Counter()):
        if key not in FORMS:
            continue
        name = (
            q[:-1].split("winners of the ")[-1]
            if key == "award_currency"
            else q[:-1].split()[-1]
        )
        pools[key].append((name, refs))
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs"),
            Path(d) / "db",
        )
        for key, forms in FORMS.items():
            for i, (name, refs) in enumerate(rnd.sample(pools[key], 100)):
                q = forms[i % 5].format(name)
                match = planner99.locate(q)
                if match:
                    assert match[-1] not in training, q

                def ask(tag):
                    route, answer = app.ask(
                        q, key + tag + str(i), "Local tools", "Default"
                    )
                    if route == "Semantic planner":
                        stats[key]["planned"] += 1
                    return set(answer.split("\n")[0].split("; ")) == refs

                with patch("planner99.answer", return_value=None):
                    old = ask("old")
                tally(stats[key], old, ask("new"))
    return stats


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
