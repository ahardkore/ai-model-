"""Tool-assisted algebra with a local ChatML model and verified linear solutions."""

from pathlib import Path
import re
import teacher11

NAME = "Qwen2.5 Math 1.5B Instruct · local GGUF"
MODEL = Path(__file__).resolve().parent / "models/qwen2.5-math-1.5b-instruct.gguf"


def solve(text):
    from math07 import expr, X, sp

    if (
        len(text) > 256
        or text.count("=") != 1
        or not re.fullmatch(r"[0-9 x.+*/()=-]+", text)
        or "**" in text
        or "//" in text
    ):
        raise ValueError("Expected a linear equation")
    import ast

    normalized = re.sub(r"(?<=\d)(?=x|\()", "*", text)
    for side in normalized.split("="):
        for node in ast.walk(ast.parse(side.strip(), mode="eval")):
            if (
                isinstance(node, ast.BinOp)
                and isinstance(node.op, ast.Div)
                and any(isinstance(n, ast.Name) for n in ast.walk(node.right))
            ):
                raise ValueError("Variable denominator")
    a, b = map(expr, text.split("="))
    p = sp.Poly(a - b, X)
    if p.degree() != 1:
        raise ValueError("Expected a unique linear solution")
    slope, offset = p.all_coeffs()
    answer = -offset / slope
    if not answer.is_Rational or a.subs(X, answer) != b.subs(X, answer):
        raise ValueError("Substitution failed")
    return f"x = {answer}\nEquation: {text}\nReduced: {p.as_expr()} = 0\nSubstitution: {a.subs(X,answer)} = {b.subs(X,answer)}"


def respond(engine, q):
    direct = "=" in q
    if not direct and engine is None:
        return "Enter an equation or select the local coder or math GGUF for word problems."
    messages = [
        dict(
            role="system",
            content="Let x be the requested number. Translate into one linear equation in x. Output only the equation with decimal numbers, + - * / and parentheses.",
        ),
        dict(
            role="user",
            content="A taxi costs $4 plus $3 per mile. How many miles for $25?",
        ),
        dict(role="assistant", content="4 + 3*x = 25"),
        dict(role="user", content=q),
    ]
    for attempt in range(1 if direct else 2):
        eq = q if direct else teacher11.complete(engine, messages, 64).strip()
        try:
            return (
                "Parsed equation:\n"
                if direct
                else "Inferred equation; check the translation.\n"
            ) + solve(eq)
        except (ValueError, SyntaxError, ArithmeticError, RecursionError):
            messages.extend(
                [
                    dict(role="assistant", content=eq),
                    dict(
                        role="user",
                        content="The solver could not verify a unique linear answer. Return only a corrected linear equation with one equals sign.",
                    ),
                ]
            )
    return "No verified linear solution. Example: /equation 4 + 3*x = 25"
