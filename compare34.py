from typo34 import Path, sys, hashlib, SHA, json, Counter, re, m, run, tally
import correct34

path = Path(sys.argv[1])
assert hashlib.sha256(path.read_bytes()).hexdigest() == SHA
d = json.loads(path.read_bytes())
correct34.DATA.write_text(
    json.dumps(
        Counter(w for q, _ in d["train"] for w in re.findall("[a-z]{4,40}", q.lower())),
        sort_keys=True,
        indent=1,
    )
    + "\n"
)
noisy = run(path, correct34.predict)
seen = {tuple(m.base.words(q)) for q, _ in d["train"] + d["val"]}
clean = Counter()
for q, t in d["test"]:
    key = tuple(m.base.words(q))
    if key in seen:
        continue
    seen.add(key)
    tally(clean, m.base.predict(q) == t, correct34.predict(q) == t)
print(json.dumps(dict(clean=clean, noisy=noisy), indent=2))
