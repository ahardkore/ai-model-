"""Watchdog-managed, explicitly requested document-to-training preparation."""
import json
import os
from pathlib import Path
import resource
import sys
from cpu_policy import configure_cpu_threads, lower_background_priority


def main():
    configure_cpu_threads()
    lower_background_priority()
    upload, name, options, result = sys.argv[1:]
    for kind, limit in ((resource.RLIMIT_AS, 1024**3), (resource.RLIMIT_CPU, 300)):
        resource.setrlimit(kind, (limit, limit))
    os.environ['GROVE_PDF_PAGE_LIMIT'] = '2000'
    try:
        from training_data import prepare_file
        response = prepare_file(Path(upload), name, **json.loads(options))
    except Exception as error:
        response = {'error':str(error) or type(error).__name__}
    Path(result).write_text(json.dumps(response), encoding='utf8')


if __name__ == '__main__':
    main()
