"""Local, review-first document preparation. No model-generated facts or answers.

The split is a same-document holdout, not an independent factual benchmark.
Cleanup is intentionally conservative; PDFs can still have incorrect reading order.
"""
from collections import Counter
import math
from pathlib import Path
import re
import unicodedata

MAX_TEXT = 1024 * 1024  # Combined UTF-8 train + validation, not upload size.
MAX_PAGES = 2000
LIGATURES = str.maketrans({'ﬀ':'ff','ﬁ':'fi','ﬂ':'fl','ﬃ':'ffi','ﬄ':'ffl','\u00ad':''})


def pdf_pages(path, *, layout=False, ocr=False):
    if ocr:
        try:
            from scan_book import scan
            yield from scan(path, 'document.pdf', page_limit=MAX_PAGES)
        except ImportError as error:
            raise ValueError('OCR is optional and not installed. Install the OCR dependencies in README, or OCR the PDF locally first.') from error
        return
    from pypdf import PdfReader
    with Path(path).open('rb') as stream:
        pdf = PdfReader(stream)
        if pdf.is_encrypted and not pdf.decrypt(''):
            raise ValueError('This PDF is password-protected. Export an unlocked copy locally before uploading.')
        if len(pdf.pages) > MAX_PAGES:
            raise ValueError(f'PDF exceeds the {MAX_PAGES}-page preparation limit; split it into smaller files.')
        for i, page in enumerate(pdf.pages, 1):
            try:
                text = page.extract_text(extraction_mode='layout' if layout else 'plain') or ''
            except Exception as error:
                raise ValueError(f'Could not extract page {i}; repair or OCR this PDF locally first.') from error
            yield f'page {i}', text


def _key(text):
    return ' '.join(text.split()).casefold()


def prepare(parts, *, remove_headers=True, rejoin=False):
    """Bound input before processing; return editable corpora and source diagnostics."""
    pages, total = [], 0
    for label, text in parts:
        if not isinstance(text, str):
            raise ValueError('Expected extracted document text')
        total += len(text.encode('utf-8'))
        if total > MAX_TEXT:
            raise ValueError('Extracted text exceeds the 1 MiB preparation limit. Split the document into smaller files.')
        if len(pages) >= MAX_PAGES:
            raise ValueError('Too many pages or text sections; split the document.')
        pages.append((label, text))
    if not pages:
        raise ValueError('Document has no pages or text sections')
    warnings = []
    edges = Counter()
    for _, text in pages:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) >= 5:
            edges.update(set(lines[:2] + lines[-2:]))
    repeated = {line for line, count in edges.items()
                if remove_headers and len(pages) >= 3 and count >= max(3, math.ceil(len(pages)*.6)) and len(line) <= 180}
    cleaned, seen_pages = [], set()
    blank, sparse, duplicates, removed, joined, suspicious = [], [], 0, 0, 0, 0
    for label, text in pages:
        suspicious += int(bool(re.search(r'\S[ \t]{3,}\S', text)))
        text = unicodedata.normalize('NFC', text.translate(LIGATURES)).replace('\r\n','\n').replace('\r','\n')
        text = ''.join(c for c in text if c in '\n\t' or unicodedata.category(c) != 'Cc')
        lines = text.splitlines()
        nonempty = [i for i,line in enumerate(lines) if line.strip()]
        edge_indices = set(nonempty[:2] + nonempty[-2:])
        for index in edge_indices:
            line = lines[index].strip()
            physical = re.fullmatch(r'page (\d+)(?: OCR)?', label)
            page_number = bool(re.fullmatch(r'Page\s+\d+(?:\s+of\s+\d+)?', line, re.I))
            page_number |= bool(physical and len(nonempty)>=5 and index in nonempty[-2:] and line==physical[1])
            if remove_headers and ((len(nonempty) >= 5 and line in repeated) or page_number):
                lines[index] = ''
                removed += 1
        text = '\n'.join(lines)
        if rejoin:
            text, count = re.subn(r'([a-z]{3,})-\n\s*([a-z]{3,})', r'\1\2', text)
            joined += count
        paragraphs = [' '.join(p.split()) for p in re.split(r'\n\s*\n', text)]
        text = '\n\n'.join(p for p in paragraphs if p)
        if not text.strip():
            blank.append(label)
            continue
        if len(text.strip()) < 80:
            sparse.append(label)
        if '\ufffd' in text or sum(c.isalnum() for c in text)/max(1,len(text)) < .35:
            warnings.append(f'{label}: unusual extraction; inspect symbols, encoding and reading order.')
        key = _key(text)
        if key in seen_pages:
            duplicates += 1
            continue
        seen_pages.add(key)
        cleaned.append((label, text))
    if not cleaned:
        raise ValueError('No readable text found. This may be a scanned PDF; enable optional OCR or OCR it locally first.')
    if blank:
        warnings.append(f'{len(blank)} empty page(s) were omitted. They may need OCR; the dataset is incomplete if they contain material.')
    if sparse:
        warnings.append(f'{len(sparse)} page(s) contain fewer than 80 characters. Check for missing or scanned text.')
    if suspicious:
        warnings.append('Possible columns/tables or layout spacing detected. Check reading order; try layout extraction if needed.')
    if joined:
        warnings.append(f'Joined {joined} line-end hyphen(s). This can change legitimate hyphenated words; review carefully.')
    # Hold out entire pages whenever possible. For one/two-page documents,
    # separate paragraphs rather than random characters or overlapping windows.
    units = cleaned if len(cleaned) >= 3 else [(label,p) for label,text in cleaned for p in text.split('\n\n') if p.strip()]
    train_units, validation_units = units, []
    if len(units) >= 3:
        n = max(1, len(units)//5)
        train_units, validation_units = units[:-n], units[-n:]
    seen, train, validation = set(), [], []
    overlap = 0
    for group, output in ((train_units, train), (validation_units, validation)):
        for label, text in group:
            unique = []
            for paragraph in text.split('\n\n'):
                key = _key(paragraph)
                if key in seen:
                    overlap += 1
                    continue
                seen.add(key)
                unique.append(paragraph)
            if unique:
                output.append((label, '\n\n'.join(unique)))
    corpus = '\n\n'.join(text for _,text in train)
    heldout = '\n\n'.join(text for _,text in validation)
    if len(corpus) < 80:
        raise ValueError('Too little readable training text after cleanup (need at least 80 characters). Use a larger or better-scanned document.')
    if len(heldout) < 80:
        # Return unused tiny validation blocks to training, without duplication.
        corpus = '\n\n'.join(filter(None, [corpus, heldout]))
        train += validation
        validation, heldout = [], ''
        warnings.append('Not enough separate material for validation. Add a separate validation file before judging generalization.')
    warnings.append('Same-document validation loss measures text prediction, not factual answer accuracy. Verify answers against source pages.')
    return dict(content=corpus, validation=heldout, encoding='byte',
                report=dict(pages=len(pages), readable_pages=len(cleaned), empty_pages=blank[:30], sparse_pages=sparse[:30],
                            duplicate_pages=duplicates, duplicate_paragraphs=overlap, removed_edge_lines=removed,
                            train_bytes=len(corpus.encode()), validation_bytes=len(heldout.encode()),
                            train_sources=list(dict.fromkeys(label for label,_ in train)),
                            validation_sources=list(dict.fromkeys(label for label,_ in validation)),
                            split='pages' if len(cleaned)>=3 else 'paragraphs', warnings=list(dict.fromkeys(warnings)),
                            samples=[dict(source=label,text=text[:800]) for label,text in cleaned[:3]]))


def prepare_file(path, name, **options):
    ocr_used = False
    if Path(name).suffix.lower() == '.pdf':
        ocr_used = options.pop('ocr',False)
        parts = pdf_pages(path, layout=options.pop('layout',False), ocr=ocr_used)
    else:
        options.pop('layout',None)
        options.pop('ocr',None)
        from books import sections
        parts = sections(Path(path),name)
    result = prepare(parts, **options)
    if ocr_used:
        result['report']['warnings'].insert(0, 'OCR only renders pages without native text. Page-number-only or mixed image/text pages may still lose content; layout mode is ignored with OCR.')
    return result


if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('document', type=Path)
    parser.add_argument('output', type=Path, help='Fresh JSON output; contains private plaintext')
    parser.add_argument('--ocr', action='store_true', help='Optional local OCR for PDF pages without text')
    parser.add_argument('--layout', action='store_true', help='Try pypdf layout extraction; ignored with OCR')
    parser.add_argument('--keep-headers', action='store_true')
    parser.add_argument('--rejoin', action='store_true', help='Join line-end hyphens; review for altered words')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a fresh output file; existing files are never overwritten')
    result = prepare_file(args.document, args.document.name, ocr=args.ocr, layout=args.layout,
                          remove_headers=not args.keep_headers, rejoin=args.rejoin)
    # The dashboard worker adds process resource limits; CLI runs in this process.
    with args.output.open('x',encoding='utf8') as output:
        json.dump(dict(format='grove-training-1', **result), output, ensure_ascii=False, indent=2)
    print(f'Prepared {result["report"]["train_bytes"]} training bytes and {result["report"]["validation_bytes"]} validation bytes. Review {args.output} before use.')
