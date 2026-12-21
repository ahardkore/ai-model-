"""Isolated dashboard book importer. Invoked only by book_jobs.py."""
import json
import os
from pathlib import Path
if os.name != 'nt':
    import resource
import sys
from cpu_policy import configure_cpu_threads, lower_background_priority


def main():
    if os.name == 'nt':
        # The manager applies limits and containment before authorizing us.
        from windows_job import wait_for_authorization
        wait_for_authorization()
    configure_cpu_threads()
    lower_background_priority()
    database, session, upload, name, preview, result = sys.argv[1:]
    preview = preview == '1'
    # Apply limits before importing the PDF parser or handling untrusted input.
    memory = (512 if preview else 768) * 1024 * 1024
    cpu = 120 if preview else 600
    if os.name != 'nt':
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    os.environ['GROVE_PDF_PAGE_LIMIT'] = '500' if preview else '2000'
    try:
        from books import learn
        message = learn(database, session, Path(upload), name, 5000000 if preview else None)
        response = {'message': message}
    except Exception as error:
        response = {'error': str(error) or type(error).__name__}
    Path(result).write_text(json.dumps(response), encoding='utf8')


if __name__ == '__main__':
    main()
