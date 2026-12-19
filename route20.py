"""Use exactly the v0.17 route decision; change only the final reader."""

import sys, json
from pathlib import Path
import rank17, mobile20, compare16


def read(q):
    body = rank17.ranked(q)[0][3]
    return mobile20.load().select(body, q)[0]


if __name__ == "__main__":
    print(
        json.dumps(
            compare16.run(Path(sys.argv[1]), retrieve=rank17.ranked, override=read),
            indent=2,
        )
    )
