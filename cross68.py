from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import json, subprocess, sys, math68, train68, compare68


def run(root):
    total = Counter()
    report = {}
    with TemporaryDirectory() as tmp:
        original = math68.MODEL
        try:
            for fold in range(1, 5):
                folder = root / f"fold{fold}"
                folder.mkdir(parents=True, exist_ok=True)
                for part in ("train.csv", "dev.csv"):
                    path = folder / part
                    if not path.exists():
                        url = f"https://api.github.com/repos/arkilpatel/SVAMP/contents/data/cv_mawps/fold{fold}/{part}?ref=78e727689e1c1bebfc4be39c446898e8e10b0518"
                        subprocess.run(
                            [
                                "curl",
                                "-fsSL",
                                "-H",
                                "Accept: application/vnd.github.raw+json",
                                url,
                                "-o",
                                str(path),
                            ],
                            check=True,
                        timeout=900,
                        )
                math68.MODEL = Path(tmp) / "fold.npz"
                math68.load.cache_clear()
                train68.train(folder / "train.csv")
                report[fold] = compare68.run(folder)
                total.update(report[fold]["results"])
        finally:
            math68.MODEL = original
            math68.load.cache_clear()
    return dict(folds=report, total=total)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
