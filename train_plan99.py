"""Fit small intent models without using any evaluation answers or question IDs as features."""

from pathlib import Path
import sys, json, hashlib, re
from collections import Counter
import numpy as np
from sklearn.linear_model import LogisticRegression
import planner99 as p, semantic41, geo32

HASH = {
    "trainmodel": "eef8b21e5b65697b643f3904c4f1122f077a8afdf3dc91a2058d3cf7d34baa50",
    "d-freebase-brp": "842734c5c5a1ede77dece3e0e72d38cec9553cdcb8e2d954da6dd9a8cc764a7f",
    "val": "eece8cddb324972d55bae4ac05eb06d728bc6e4111585509391efcff5c29e063",
    "test": "de320953700cd08300b9bcd2e60399da43b458a1be02db3f93c40344729fed39",
}


def read(folder, split):
    raw = (folder / ("web99" + split)).read_bytes()
    if hashlib.sha256(raw).hexdigest() != HASH[split]:
        raise ValueError(split)
    return json.loads(raw)


SAMPLES = {
    "capital": "capital of X|what city is the seat of government in X|name the capital city of X|which city serves as capital for X|what is the national capital where X is located|find the capital of the country where X was born|what is the capital in the homeland of X recipients",
    "language": "what official languages does X have|which languages are official where X was born|what do people speak near X|what language is used in X|what languages are spoken where the winners of X were born",
    "currency": "what money can i spend where X is located|name the currency in the country of X|what currency is used in the homeland of the X winners|what do they pay with in X|local currency near X|what cash should i carry in X|what is legal tender in X|type of money accepted at X|what money circulates where X was born",
    "currency code": "what is the three letter currency code in X|iso currency abbreviation for X|currency code where X is located|what is the monetary code in the birth country of X|which currency code do the winners of X have in their birth countries",
    "country": "what country is X in|what country was X born in|which nation contains X|what nation has X as capital|name the birth countries of X recipients|where is X airport located|X is the capital of which nation",
    "region": "which region is X in|where is X by region|give the world region of X|in which region of the world is X located",
    "neighbor": "list countries that border X|nations neighboring X|land borders of X|what countries touch the country of X",
    "company": "which company has the stock symbol X|what firm trades under X|what company is X|who uses ticker X|which corporation does X stand for",
    "headquarters": "where is X based|where does X have its head office|X corporate base|where is the headquarters of X|where is X headquartered|give me the main office address for X|where are the corporate headquarters of X|which city is home to X headquarters|where is the company trading as X based|location of X head office",
    "sector": "which economic sector is X in|sector for X|what sector does X belong to|which GICS sector is assigned to X|what is the market sector for the company trading as X",
    "industry": "what industry is X in|what line of business is X in|X sub industry|how is X classified by industry|what industry does X operate in",
    "founded": "when was X founded|year X was established|when did X start as a business|what year was company X formed|when did X begin operations",
    "exchange": "on which exchange is X traded|where is X listed|what stock exchange lists X|where can i trade X shares|what market is X listed on",
    "ticker": "what is the symbol for X stock|how is X abbreviated on the stock market|give me the ticker for X|under which symbol does X trade|what is X stock symbol",
    "winner": "who won X|who received X|list recipients of X|who got X|who was awarded X",
    "award": "which nobel did X receive|what awards did X win|what prize did X get|which nobel went to X|X won which prize",
    "other": "how expensive is X|when did X die|is X famous|tell me about X|how long ago was X born|how many languages are spoken in X|how much does X stock cost|who founded X|does X pay dividends|what happened in X|history of X|population of X|what is the largest city in X|what currency did X use in the past|was X a capital in 1920|who runs X|how many people work for X|what is the weather in X|what is the largest airport in X|who is the leader of X|when is the next flight to X|where does X live|what time is it in X|why did X win|who is X|where can i buy X products|is X an airport|which currency was used before the euro in X|what is X worth|what is the capital gains tax in X",
}


def examples(folder):
    ymap = {
        "/location/country/currency_used": "currency",
        "/location/country/languages_spoken": "language",
        "/location/adjoining_relationship/adjoins": "neighbor",
        "/location/country/capital": "capital",
    }
    labels = {
        r["qId"]: (
            ymap.get(r["relPaths"][0][0][-1], "other") if r["relPaths"] else "other"
        )
        for r in read(folder, "d-freebase-brp")
    }
    for r in read(folder, "trainmodel"):
        hit = p.locate(r["qText"])
        if hit:
            label = labels[r["qId"]]
            signal = {
                "capital": "capital|parliament",
                "neighbor": "border|surround|touch|neighbor|neighbour",
                "currency": "currency|currencies|money|dollar",
                "language": "language|speak|tongue|spoken",
            }
            if label in signal and not re.search(signal[label], hit[-1]):
                label = "other"
            yield hit[-1], label
    for label, examples in SAMPLES.items():
        for template in examples.split("|"):
            base = geo32.key(template.replace("X", "entity"))
            yield base, label
            if label == "other":
                continue
            yield "can you tell me " + base, label
            if label in (
                "language",
                "capital",
                "currency",
                "currency code",
                "region",
                "neighbor",
            ):
                for context in [
                    "the country that contains entity",
                    "the nation of birth of entity",
                    "the birth countries of the people awarded entity",
                    "the country served by entity",
                ]:
                    if len(base.split()) <= 8:
                        yield base.replace("entity", context), label
            if label in ("industry", "sector", "headquarters", "founded", "exchange"):
                yield base.replace(
                    "entity", "the company with stock symbol entity"
                ), label


def train(folder):
    texts, labels = zip(*examples(folder))
    lex = np.stack([p.lexical(t) for t in texts])
    emb = np.vstack(
        [semantic41.embed(texts[i : i + 16]) for i in range(0, len(texts), 16)]
    )
    out = {}
    freq = Counter(labels)
    for key, x in [("lex", lex), ("both", np.column_stack([lex, 1.5 * emb]))]:
        clf = LogisticRegression(
            C=18,
            max_iter=250,
            class_weight={
                k: min(4, 30 / v) if k != "other" else 1 for k, v in freq.items()
            },
        ).fit(x, labels)
        out[key + "W"] = clf.coef_.astype("f")
        out[key + "B"] = clf.intercept_.astype("f")
        out["classes"] = clf.classes_
    np.savez_compressed(p.MODEL, **out)
    print(json.dumps(dict(rows=len(labels), counts=freq), indent=2))


if __name__ == "__main__":
    train(Path(sys.argv[1]))
