from compare46 import (
    Counter,
    web46,
    packs08,
    rank13,
    normalize,
    tally,
    json,
    facts14,
    music15,
)
import hashlib, subprocess


def run():
    raw = subprocess.check_output(
        [
            "curl",
            "-fsSL",
            "-H",
            "Accept: application/vnd.github.raw+json",
            web46.URL.replace("trainmodel.json", "val.json"),
        ], timeout=900)
    if (
        hashlib.sha256(raw).hexdigest()
        != "eece8cddb324972d55bae4ac05eb06d728bc6e4111585509391efcff5c29e063"
    ):
        raise ValueError("Source mismatch")
    scores = Counter()
    seen = {tuple(x[0]) for x in web46.bank()[1]}
    with packs08.connect(packs08.DEFAULT) as db:
        seen.update(
            tuple(web46.words(r[0]))
            for r in db.execute("select subject from facts where pack='nq'")
        )
        for row in json.loads(raw):
            q = row["qText"]
            key = tuple(web46.words(q))
            if len(row["answers"]) != 1 or not row["answers"][0]:
                scores["outside_single"] += 1
                continue
            if key in seen:
                scores["overlap"] += 1
                continue
            seen.add(key)
            gold = normalize(row["answers"][0])
            lex = rank13.candidates(db, q)
            extra = web46.candidates(q)
            match = facts14.movie(q) or music15.lookup(q)

            def answer(rows):
                return match[0] if match else rows[0]["value"] if rows else ""

            a = answer(rank13.rank(q, lex))
            b = answer(web46.rank(q, lex, extra))
            tally(scores, normalize(a) == gold, normalize(b) == gold)
            scores["attempts"] += bool(b)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
