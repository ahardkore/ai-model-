"""Worked-example prompting with the v0.12 arithmetic interpreter."""

import teacher11, arithmetic12

EXAMPLES = [
    (
        "A shop buys 6 boxes of 8 pens and sells 15 pens. How many remain?",
        "received = 6 * 8\nanswer = received - 15",
    ),
    (
        "Lea earns $18 per hour. How much for 50 minutes?",
        "rate = 18 / 60\nanswer = rate * 50",
    ),
    (
        "A bike costs $240 before a 15% discount. What is the final price?",
        "discount = 240 * 15 / 100\nanswer = 240 - discount",
    ),
    (
        "Sam has 7 cards. Jo has twice as many as Sam plus 3. How many together?",
        "sam = 7\njo = 2 * sam + 3\nanswer = sam + jo",
    ),
]


def predict(engine, q):
    messages = [
        dict(
            role="system",
            content="Translate each math problem into concise Python variable assignments. Use arithmetic expressions only. End with answer = expression. No prose or comments.",
        )
    ]
    for question, code in EXAMPLES:
        messages.extend(
            [dict(role="user", content=question), dict(role="assistant", content=code)]
        )
    messages.append(dict(role="user", content=q))
    source = (
        teacher11.complete(engine, messages, 144)
        .strip()
        .removeprefix("```python")
        .removeprefix("```")
        .removesuffix("```")
        .strip()
    )
    try:
        return arithmetic12.calculate(source), source
    except (SyntaxError, ArithmeticError, ValueError, RecursionError):
        return None


def respond(engine, q):
    result = predict(engine, q)
    if not result:
        return "Could not interpret the generated arithmetic. Try /word."
    value, source = result
    return f"Estimated answer: {value}\nInferred steps (check the interpretation):\n{source}"
