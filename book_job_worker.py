"""Isolated dashboard book importer. Invoked only by book_jobs.py."""
import json
import os
from pathlib import Path
import resource
import sys
from cpu_policy import configure_cpu_threads, lower_background_priority
import pi_zero


def main():
    configure_cpu_threads()
    lower_background_priority()
    database, session, upload, name, preview, generation, result = sys.argv[1:]
    preview = preview == '1'
    zero = pi_zero.enabled()
    # Apply limits before importing the PDF parser or handling untrusted input.
    # On the Pi Zero W the service is capped at 384 MB in total, so a 768 MB
    # address-space limit would let the cgroup OOM-kill the import instead of
    # the import failing cleanly. Keep well under the board's 512 MB.
    memory = (192 if zero else 512 if preview else 768) * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    cpu = 120 if preview else 600
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    os.environ['GROVE_PDF_PAGE_LIMIT'] = '200' if zero else ('500' if preview else '2000')
    try:
        from books import learn
        message = learn(database, session, Path(upload), name, 5000000 if preview else None, expected_generation=int(generation))
        response = {'message': message}
    except Exception as error:
        response = {'error': str(error) or type(error).__name__}
    Path(result).write_text(json.dumps(response), encoding='utf8')


if __name__ == '__main__':
    main()
