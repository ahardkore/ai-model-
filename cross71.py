"""ASDiv-A cross-validation without training on the evaluation fold."""

from pathlib import Path
import sys, json, subprocess
from collections import Counter
from tempfile import TemporaryDirectory
import school70, train70, compare71, accuracy22


def run(root, **options):
    folds = {}
    total = {k: Counter() for k in ("all", "single", "multiple")}
    with TemporaryDirectory() as tmp:
        original = school70.MODEL
        try:
            school70.MODEL = Path(tmp) / "check.npz"
            for fold in range(1, 5):
                sub = root / f"asdiv{fold}"
                sub.mkdir(exist_ok=True)
                for filename in ("train.csv", "dev.csv"):
                    path = sub / filename
                    if not path.exists():
                        url = f"https://api.github.com/repos/arkilpatel/SVAMP/contents/data/cv_asdiv-a/fold{fold}/{filename}?ref=78e727689e1c1bebfc4be39c446898e8e10b0518"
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
                paths = [root / "train.csv", sub / "train.csv", sub / "dev.csv"]
                school70.load.cache_clear()
                train70.train(*paths[:2])
                folds[fold] = compare71.run(paths, **options)
                for k, s in total.items():
                    s.update(folds[fold]["results"][k])
        finally:
            school70.MODEL = original
            school70.load.cache_clear()
    return dict(
        folds=folds, summary={k: accuracy22.audit(s, 75) for k, s in total.items()}
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
