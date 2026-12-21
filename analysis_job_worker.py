"""Run dashboard comparison and library embedding jobs outside the server."""
from contextlib import closing
import json
from pathlib import Path
import resource
import sqlite3
import sys
from cpu_policy import configure_cpu_threads, lower_background_priority


def main():
    configure_cpu_threads()
    lower_background_priority()
    mode, result, *args = sys.argv[1:]
    resource.setrlimit(resource.RLIMIT_CPU, (600, 600))
    memory = 1536 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    try:
        if mode == 'compare':
            from compare import compare
            text = Path(args[0]).read_text(encoding='utf8')
            scores = compare([Path(path) for path in args[1:]], text)
            for score in scores:
                score['model'] = Path(score['model']).stem
            response = {'scores': scores}
        elif mode == 'embeddings':
            from books import init
            from library_vectors import build
            database, session = args
            with closing(sqlite3.connect(database, timeout=5)) as db, db:
                # Prevent a concurrent import or deletion from changing the
                # corpus between sampling and publishing the resulting vectors.
                db.execute('BEGIN IMMEDIATE')
                init(db)
                response = {'message': build(db, session)}
        else:
            raise ValueError('Unknown analysis job')
    except Exception as error:
        response = {'error': str(error) or type(error).__name__}
    Path(result).write_text(json.dumps(response), encoding='utf8')


if __name__ == '__main__':
    main()
