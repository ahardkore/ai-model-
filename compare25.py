"""Evaluate a frozen controlled-English solver on three external bAbI test splits."""

import hashlib, json, sys
from pathlib import Path
import compare24, logic25

TASKS = ["qa15_basic-deduction", "qa16_basic-induction", "qa18_size-reasoning"]
if __name__ == "__main__":
    digest = hashlib.sha256(Path(logic25.__file__).read_bytes()).hexdigest()
    result = compare24.run(Path(sys.argv[1]), TASKS, logic25.solve)
    result["solver_sha256"] = digest
    print(json.dumps(result, indent=2))
