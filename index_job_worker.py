"""Build a replacement document index away from the live dashboard."""
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import sys
from cpu_policy import configure_cpu_threads, lower_background_priority


def main():
    configure_cpu_threads()
    lower_background_priority()
    result, upload, root, database, name, semantic = sys.argv[1:]
    result, upload, root, database = map(Path, (result, upload, root, database))
    job = result.parent
    resource.setrlimit(resource.RLIMIT_CPU, (600, 600))
    memory = 1536 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    try:
        from knowledge import rebuild
        docs = root / 'documents'
        docs.mkdir(exist_ok=True)
        work = job / 'staging'
        work.mkdir()
        staged_docs = work / 'documents'
        shutil.copytree(docs, staged_docs, symlinks=True)
        staged_file = staged_docs / name
        staged_file.unlink(missing_ok=True)
        shutil.copyfile(upload, staged_file)
        staged_index = work / 'index.db'
        count = rebuild(staged_docs, staged_index, semantic == '1')
        target = docs / name
        # Once the journal is present, an interrupted two-file publication can
        # be completed (or discarded if the first rename has not happened).
        journal_tmp = job / 'publication.tmp'
        journal_tmp.write_text(json.dumps({'name': name, 'document': str(target)}), encoding='utf8')
        journal_tmp.replace(job / 'publication.json')
        previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
        try:
            os.replace(staged_index, database)
            os.replace(staged_file, target)
            (job / 'publication.json').unlink()
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
        response = {'message': f'Document indexed · {count} passages'}
    except Exception as error:
        response = {'error': str(error) or type(error).__name__}
    result.write_text(json.dumps(response), encoding='utf8')


if __name__ == '__main__':
    main()
