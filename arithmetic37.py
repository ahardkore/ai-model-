"""Read exact decimal source literals without changing the frozen v0.12 benchmark."""

import ast, re
from fractions import Fraction
import arithmetic12


def calculate(source):
    if len(source) > 2048:
        raise ValueError("Too long")
    source = re.sub(r"(?<![\w.])0+(?=[0-9])", "", source)
    env = {}

    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            literal = ast.get_source_segment(source, n).replace("_", "")
            if not re.fullmatch(
                r"(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d{1,3})?", literal
            ):
                raise ValueError("Expected decimal number")
            v = Fraction(literal)
        elif isinstance(n, ast.Name) and n.id in env:
            v = env[n.id]
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.UAdd):
            v = visit(n.operand)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            v = -visit(n.operand)
        elif isinstance(n, ast.BinOp) and type(n.op) in arithmetic12.OPS:
            v = Fraction(arithmetic12.OPS[type(n.op)](visit(n.left), visit(n.right)))
        else:
            raise ValueError("Unsupported arithmetic")
        if max(v.numerator.bit_length(), v.denominator.bit_length()) > 8192:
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


def respond(engine, q):
    source = arithmetic12.generate(engine, q)
    try:
        value = calculate(source)
    except (ArithmeticError, ValueError, SyntaxError, RecursionError):
        return "Could not interpret the arithmetic. Try /program."
    return f"Estimated answer: {value}\nInferred steps (check the interpretation):\n{source}"
