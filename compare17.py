"""Repeat the v0.16 routing experiment with learned ranking."""
import json
import sys
from pathlib import Path
import compare16
import rank17

if __name__ == '__main__':
    print(json.dumps(compare16.run(Path(sys.argv[1]), retrieve=rank17.ranked), indent=2))
