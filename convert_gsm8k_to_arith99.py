"""Convert GSM8K train solutions to Grove's explicit arithmetic-program format.

Only annotations in each training solution are used. Unsupported expressions are
skipped rather than guessed; this module never reads a test split by itself.
"""

import argparse
import ast
import csv
import json
import re
from collections import Counter
from fractions import Fraction
from pathlib import Path

import math67
from number_words import normalize_number_words

NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
EQUATION_RE = re.compile(r"<<\s*(.*?)\s*=\s*([^<>]+?)\s*>>")
OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}


def fraction(text):
    return Fraction(str(text).replace(",", "").strip())


def prefix(node, inputs, computed):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        value = fraction(node.value)
        for i, n in enumerate(inputs):
            if n == value:
                return f"number{i}"
        if value in computed:
            return computed[value]
        return str(value.numerator) if value.denominator == 1 else str(float(value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = prefix(node.operand, inputs, computed)
        return value if isinstance(node.op, ast.UAdd) else f"- 0 {value}"
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return f"{OPS[type(node.op)]} {prefix(node.left, inputs, computed)} {prefix(node.right, inputs, computed)}"
    raise ValueError("unsupported expression node")


def evaluate(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return fraction(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = evaluate(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        a, b = evaluate(node.left), evaluate(node.right)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        return a / b
    raise ValueError("unsupported expression node")


def parse_expression(text):
    clean = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.strip())
    tree = ast.parse(clean, mode="eval").body
    return tree, evaluate(tree)


def convert_record(record):
    question = normalize_number_words(record.get("question", ""))
    answer = record.get("answer", "")
    tokens, inputs = math67.parse(question)
    if not inputs:
        raise ValueError("no input numbers")
    computed = {}
    final = re.search(r"####\s*([-+]?\d[\d,]*(?:\.\d+)?)\s*$", answer.strip())
    if not final:
        raise ValueError("missing final answer")
    target = fraction(final.group(1))
    programs = []
    for expr_text, result_text in EQUATION_RE.findall(answer):
        try:
            tree, result = parse_expression(expr_text)
            declared = fraction(result_text)
            if result != declared:
                continue
            code = prefix(tree, inputs, computed)
            # Verify the generated Grove program exactly reproduces this step.
            predicted, _ = math67.execute(code, inputs)
            if predicted != result:
                continue
            computed[result] = code
            if result == target:
                programs.append(code)
        except (SyntaxError, ValueError, ZeroDivisionError, TypeError):
            continue
    if not programs:
        raise ValueError("no target equation expressible from question numbers/constants")
    program = programs[-1]
    # Each question numeral is replaced in-place while preserving surrounding text.
    i = 0
    def placeholder(match):
        nonlocal i
        value = match.group(0)
        out = f"number{i}"
        i += 1
        return out
    templated = NUMBER_RE.sub(placeholder, question)
    if i != len(inputs):
        raise ValueError("question number tokenization mismatch")
    numbers = " ".join(str(x.numerator) if x.denominator == 1 else str(float(x)) for x in inputs)
    return {"Question": templated, "Numbers": numbers, "Equation": program}


def convert(source, destination):
    counts = Counter()
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with Path(source).open(encoding="utf-8") as inp, destination.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=("Question", "Numbers", "Equation"))
        writer.writeheader()
        for line in inp:
            if not line.strip():
                continue
            counts["records"] += 1
            try:
                row = convert_record(json.loads(line))
            except (ValueError, KeyError, TypeError):
                counts["skipped"] += 1
                continue
            writer.writerow(row)
            counts["converted"] += 1
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="GSM8K training JSONL only")
    parser.add_argument("destination", type=Path, help="Grove-format CSV output outside Git")
    args = parser.parse_args()
    print(json.dumps(convert(args.source, args.destination), indent=2))
