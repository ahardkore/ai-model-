import sys, json, re, gzip, hashlib
from pathlib import Path
from fractions import Fraction
from arithmetic38 import BANK, arithmetic37


def compile_steps(answer):
    steps = re.findall(r"<<([^=<>]+)=([^<>]+)>>", answer)
    if not steps:
        return None
    env = {}
    lines = []
    for i, (expr, y) in enumerate(steps):
        name = "answer" if i == len(steps) - 1 else f"step{i+1}"
        expr = re.sub(r"\d+(?:\.\d+)?", lambda m: env.get(m[0], m[0]), expr)
        if arithmetic37.calculate("answer=" + steps[i][0]) != Fraction(y):
            return None
        lines.append(f"{name} = {expr}")
        env[y] = name
    code = "\n".join(lines)
    if arithmetic37.calculate(code) == Fraction(
        answer.split("####")[-1].strip().replace(",", "")
    ):
        return code


def build(path):
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != "17f347dc51477c50d4efb83959dbb7c56297aba886e5544ee2aaed3024813465"
    ):
        raise ValueError("Expected pinned GSM8K training file")
    bank = []
    for line in path.read_text().splitlines():
        row = json.loads(line)
        try:
            code = compile_steps(row["answer"])
        except (ValueError, ArithmeticError, SyntaxError):
            continue
        if code:
            bank.append((row["question"], code))
    BANK.write_bytes(gzip.compress(json.dumps(bank).encode(), mtime=0))
    print(len(bank))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
