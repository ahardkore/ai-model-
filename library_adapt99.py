"""Prepare a local book with only evaluation prose, never annotations."""

from pathlib import Path
import sys, books, hybrid92, train_adapt99


def prepare(file, folder):
    folder.mkdir(parents=True, exist_ok=True)
    book = folder / "Library.txt"
    path = folder / "books.db"
    if path.exists():
        raise FileExistsError("Use an empty evaluation directory")
    rows, _ = train_adapt99.dataset(file, False)
    book.write_text("\n\n".join(b for _, b in rows))
    print(books.learn(path, "test", book))
    print(hybrid92.build(path, "test"))


if __name__ == "__main__":
    prepare(*map(Path, sys.argv[1:]))
