"""Interpret only numeric assignments; never execute model output."""

import ast, operator
from fractions import Fraction
import teacher11

OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}


def calculate(source):
    if len(source) > 2048:
        raise ValueError("Too long")
    env = {}

    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            v = Fraction(str(n.value))
        elif isinstance(n, ast.Name) and n.id in env:
            v = env[n.id]
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            v = -visit(n.operand)
        elif isinstance(n, ast.BinOp) and type(n.op) in OPS:
            v = OPS[type(n.op)](visit(n.left), visit(n.right))
        else:
            raise ValueError("Unsupported arithmetic")
        if max(v.numerator.bit_length(), v.denominator.bit_length()) > 256:
            raise ValueError("Overflow")
        return v

    for line in ast.parse(source).body:
        if (
            not isinstance(line, ast.Assign)
            or len(line.targets) != 1
            or not isinstance(line.targets[0], ast.Name)
        ):
            raise ValueError("Expected assignment")
        env[line.targets[0].id] = visit(line.value)
    if "answer" not in env:
        raise ValueError("No answer")
    return env["answer"]


def generate(engine, q):
    content = (
        "Solve the word problem using Python arithmetic. Write only short variable assignments with + - * / and parentheses. No imports, print, comments or explanation. End with answer = expression.\n"
        + q
    )
    text = teacher11.prompt([dict(role="user", content=content)]) + "```python\n"
    ids = engine.tokenize(text.encode(), add_bos=False, special=True)
    if len(ids) + 144 > engine.n_ctx():
        raise ValueError("Shorten the problem")
    result = engine(ids, max_tokens=144, temperature=0, stop=["```", "<|im_end|>"])[
        "choices"
    ][0]
    if result["finish_reason"] == "length":
        return ""
    return result["text"].strip()


def predict(engine, q):
    source = generate(engine, q)
    try:
        return calculate(source), source
    except (SyntaxError, ArithmeticError, ValueError, RecursionError):
        return None


def respond(engine, q):
    result = predict(engine, q)
    if result is None:
        return "Could not verify the arithmetic format. Try /program for the lightweight solver."
    value, source = result
    return f"Estimated answer: {value}\nInferred steps (check the interpretation):\n{source}"
