"""Recover an interrupted two-file publication of a staged document index."""
import json
import os
from pathlib import Path
import shutil


def recover_index(job):
    """Finish or discard a journaled publication after its worker stops."""
    job = Path(job)
    journal = job / 'publication.json'
    if journal.exists():
        entry = json.loads(journal.read_text(encoding='utf8'))
        staged_index = job / 'staging' / 'index.db'
        staged_document = job / 'staging' / 'documents' / entry['name']
        # Before the index rename, neither live file was changed. Afterwards,
        # finish the document rename if it was interrupted between the two.
        if not staged_index.exists() and (staged_document.exists() or staged_document.is_symlink()):
            os.replace(staged_document, Path(entry['document']))
        journal.unlink()
    staging = job / 'staging'
    if staging.exists():
        shutil.rmtree(staging)

    # A prior supervisor may have recorded a transient publication error.
    result = job / 'result.json'
    if result.exists():
        try:
            previous = json.loads(result.read_text(encoding='utf8'))
            if previous.get('error', '').startswith('Document publication pending'):
                tmp = job / 'result.tmp'
                tmp.write_text(json.dumps({'message': 'Document publication recovered'}), encoding='utf8')
                tmp.replace(result)
        except (OSError, ValueError, AttributeError):
            pass
