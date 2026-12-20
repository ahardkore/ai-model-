"""Illustrate short response format without retrieving any test answers."""

EXAMPLES = (
    ("Who wrote Middlemarch?", "George Eliot"),
    ("Which country contains the city of Kyoto?", "Japan"),
    (
        "What is the name of the process by which a liquid becomes a gas at its surface?",
        "Evaporation",
    ),
    ("How many edges does a cube have?", "12"),
    ("When did the Berlin Wall fall?", "1989"),
)


def augment(messages):
    pairs = [
        dict(role=role, content=value)
        for pair in EXAMPLES
        for role, value in zip(("user", "assistant"), pair)
    ]
    return messages[:-1] + pairs + messages[-1:]
