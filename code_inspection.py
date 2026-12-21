"""Bounded static inspection of project files; never import, execute or extract them."""
import ast
import codecs
import json
from pathlib import PurePosixPath
import re
import struct

SAMPLE_LIMIT = 256 * 1024
PYTHON_PARSE_LIMIT = 64 * 1024
SOURCE_LIMIT = 12 * 1024
ZIP_DIRECTORY_LIMIT = 4 * 1024 * 1024
ZIP_ENTRY_LIMIT = 5000


def zip_directory(stream, size):
    """Read only bounded ZIP central-directory metadata, never member data."""
    tail_size = min(size, 65557)
    stream.seek(size - tail_size)
    tail = stream.read(tail_size)
    at = tail.rfind(b'PK\x05\x06')
    if at < 0 or len(tail) - at < 22:
        return {'error': 'ZIP end record not found or incomplete.'}
    _, disk, cd_disk, count_disk, count, cd_size, cd_start, comment = struct.unpack_from('<4s4H2IH', tail, at)
    if at + 22 + comment != len(tail):
        return {'error': 'ZIP end record is inconsistent; archive was not listed.'}
    if disk or cd_disk or count_disk != count or count == 0xffff or cd_size == 0xffffffff or cd_start == 0xffffffff:
        return {'error': 'Multi-disk and ZIP64 archives are not supported.'}
    if count > ZIP_ENTRY_LIMIT or cd_size > ZIP_DIRECTORY_LIMIT:
        return {'error': 'Archive directory exceeds the inspection limit.'}
    if cd_start + cd_size > size - tail_size + at:
        return {'error': 'ZIP directory points outside the archive.'}
    stream.seek(cd_start)
    directory = stream.read(cd_size)
    if len(directory) != cd_size:
        return {'error': 'ZIP directory is incomplete.'}
    entries, cursor, seen = [], 0, 0
    while cursor < len(directory):
        if len(directory) - cursor < 46 or directory[cursor:cursor+4] != b'PK\x01\x02':
            return {'error': 'Invalid ZIP directory; archive was not listed.'}
        flags = struct.unpack_from('<H', directory, cursor + 8)[0]
        compressed, expanded = struct.unpack_from('<II', directory, cursor + 20)
        nlen, extra, comment_len = struct.unpack_from('<HHH', directory, cursor + 28)
        end = cursor + 46 + nlen + extra + comment_len
        if end > len(directory) or compressed == 0xffffffff or expanded == 0xffffffff:
            return {'error': 'Invalid or ZIP64 entry; archive was not listed.'}
        seen += 1
        if seen > ZIP_ENTRY_LIMIT:
            return {'error': 'Archive directory exceeds the inspection limit.'}
        if len(entries) < 80:
            raw = directory[cursor+46:cursor+46+nlen]
            name = raw.decode('utf-8' if flags & 0x800 else 'cp437', errors='replace')
            # Names are data, not paths to open; sanitize control characters for display.
            name = ''.join(c if c.isprintable() else '?' for c in name)[:200]
            entries.append({'name': name, 'compressed_bytes': compressed, 'uncompressed_bytes': expanded})
        cursor = end
    if seen != count:
        return {'error': 'ZIP entry count is inconsistent; archive was not listed.'}
    return {'entry_count': seen, 'entries': entries, 'list_truncated': seen > len(entries),
            'note': 'Directory metadata only; entries were not extracted or decompressed.'}


def elf_sections(stream, size, sample):
    """Read bounded ELF section headers and names; never load or execute sections."""
    bits, order = sample[4], sample[5]
    if bits not in (1, 2) or order not in (1, 2):
        return {'error': 'Unknown ELF class or byte order.'}
    prefix = '<' if order == 1 else '>'
    required = 64 if bits == 2 else 52
    if len(sample) < required:
        return {'error': 'Incomplete ELF header.'}
    if bits == 2:
        table_offset = struct.unpack_from(prefix+'Q', sample, 40)[0]
        entry_size, count, name_index = struct.unpack_from(prefix+'HHH', sample, 58)
        entry_min = 64
    else:
        table_offset = struct.unpack_from(prefix+'I', sample, 32)[0]
        entry_size, count, name_index = struct.unpack_from(prefix+'HHH', sample, 46)
        entry_min = 40
    if not count and not table_offset:
        return {'section_count': 0, 'sections': []}
    if not count or count > 2048 or entry_size < entry_min or entry_size > 256 or name_index >= count:
        return {'error': 'Extended, invalid or oversized ELF section tables are not supported.'}
    table_size = entry_size * count
    if table_size > 512 * 1024 or table_offset + table_size > size:
        return {'error': 'ELF section table is outside the file or exceeds the limit.'}
    stream.seek(table_offset)
    table = stream.read(table_size)
    if len(table) != table_size:
        return {'error': 'Incomplete ELF section table.'}
    def entry(index):
        at = index * entry_size
        name, kind = struct.unpack_from(prefix+'II', table, at)
        offset, length = struct.unpack_from(prefix+('QQ' if bits == 2 else 'II'), table, at+(24 if bits == 2 else 16))
        return name, kind, offset, length
    _, _, names_offset, names_size = entry(name_index)
    if names_size > 256 * 1024 or names_offset + names_size > size:
        return {'error': 'ELF section names are outside the file or exceed the limit.'}
    stream.seek(names_offset)
    names = stream.read(names_size)
    if len(names) != names_size:
        return {'error': 'Incomplete ELF section names.'}
    sections = []
    for index in range(min(count, 80)):
        name_offset, kind, _, length = entry(index)
        if name_offset >= len(names):
            label = '' if name_offset == 0 and not names else '(invalid name offset)'
        else:
            end = names.find(b'\x00', name_offset, min(len(names), name_offset + 201))
            if end < 0:
                end = min(len(names), name_offset + 200)
            label = names[name_offset:end].decode('utf-8', errors='replace')
            label = ''.join(c if c.isprintable() else '?' for c in label)
        sections.append({'name': label, 'type_code': kind, 'size_bytes': length})
    return {'section_count': count, 'sections': sections, 'list_truncated': count > len(sections),
            'note': 'Section header metadata only; contents were not disassembled.'}


def python_structure(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError) as exc:
        return {'error': 'Could not parse complete Python source: ' + str(exc)[:300]}
    imports, definitions = [], []
    # Source is bounded before parsing; counts and output are separately capped.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append('.' * node.level + (node.module or ''))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            definitions.append({'name': node.name, 'kind': 'class' if isinstance(node, ast.ClassDef) else 'function', 'line': node.lineno})
    return {'imports': imports[:60], 'definitions': definitions[:60],
            'truncated': len(imports) > 60 or len(definitions) > 60,
            'note': 'Static syntax only; dynamic imports and runtime behavior may differ.'}


def inspect(stream, name, include_strings=False, include_source=False):
    """Inspect a regular open file. The caller must enforce its filesystem boundary."""
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(0)
    sample = stream.read(SAMPLE_LIMIT)
    result = {'path': name, 'size_bytes': size, 'sampled_bytes': len(sample),
              'sample_truncated': size > len(sample),
              'note': 'Static inspection only. The file was not executed; results may be incomplete.'}
    if sample.startswith(b'\x7fELF'):
        result['format'] = 'ELF executable or object'
        if len(sample) >= 20:
            bits = {1:'32-bit', 2:'64-bit'}.get(sample[4], 'unknown')
            byteorder = {1:'little', 2:'big'}.get(sample[5])
            result['elf'] = {'class': bits, 'byte_order': byteorder or 'unknown'}
            if byteorder:
                prefix = '<' if byteorder == 'little' else '>'
                kind, machine = struct.unpack_from(prefix+'HH', sample, 16)
                result['elf'].update(type_code=kind, machine_code=machine)
            result['elf']['section_table'] = elf_sections(stream, size, sample)
    elif sample.startswith(b'MZ'):
        result['format'] = 'DOS/PE executable (signature only)'
        if len(sample) >= 64:
            offset = struct.unpack_from('<I', sample, 60)[0]
            if offset <= len(sample)-6 and sample[offset:offset+4] == b'PE\x00\x00':
                result['pe'] = {'machine_code': struct.unpack_from('<H', sample, offset+4)[0]}
            else:
                result['pe'] = {'note': 'PE header not found in the sampled bytes.'}
    elif sample.startswith(b'\x00asm'):
        result['format'] = 'WebAssembly module (signature only)'
    elif sample.startswith((b'PK\x03\x04', b'PK\x05\x06')):
        result['format'] = 'ZIP archive'
        result['archive'] = zip_directory(stream, size)
    elif sample.startswith(b'%PDF-'):
        result['format'] = 'PDF (signature only)'
    elif sample.startswith(b'\x89PNG\r\n\x1a\n'):
        result['format'] = 'PNG image (signature only)'
    else:
        try:
            text = codecs.getincrementaldecoder('utf-8-sig')().decode(sample, final=size == len(sample))
            if '\x00' in text:
                raise ValueError('Binary data')
        except (UnicodeDecodeError, ValueError):
            result['format'] = 'Binary or non-UTF-8 data'
        else:
            result['format'] = 'UTF-8 text'
            result['sample_lines'] = text.count('\n') + bool(text and not text.endswith('\n'))
            suffix = PurePosixPath(name).suffix.lower()
            if suffix == '.py':
                result['python'] = python_structure(text) if size <= PYTHON_PARSE_LIMIT and size <= len(sample) else {'note': 'Python file exceeds the 64 KiB parse limit; syntax was not parsed.'}
            elif suffix in ('.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx'):
                matches = re.findall(r'^[ \t]*(?:import|export)[ \t]+[^\n]{1,200}', text, re.MULTILINE)
                result['javascript'] = {'imports_exports': matches[:40], 'truncated': len(matches) > 40,
                                        'note': 'Heuristic matching, not a JavaScript parser.'}
            elif suffix == '.json' and size <= len(sample):
                try:
                    data = json.loads(text)
                    result['json'] = {'top_level_type': type(data).__name__, 'keys': list(data)[:50] if isinstance(data, dict) else []}
                except (ValueError, RecursionError):
                    result['json'] = {'error': 'Could not parse JSON.'}
            if include_source:
                excerpt = sample[:SOURCE_LIMIT].decode('utf-8-sig', errors='ignore')
                result['source_excerpt'] = excerpt
                result['source_excerpt_truncated'] = size > SOURCE_LIMIT
    if include_source and result['format'] != 'UTF-8 text':
        result['source_note'] = 'Source excerpt not included for binary or non-UTF-8 files.'
    if include_strings and result['format'] != 'UTF-8 text':
        matches = re.finditer(rb'[\x20-\x7e]{6,}', sample)
        strings = []
        for match in matches:
            if len(strings) >= 40:
                break
            strings.append(match.group().decode('ascii')[:160])
        result['readable_strings'] = strings
        result['strings_note'] = 'Up to 40 ASCII strings from the first 256 KiB; strings may contain sensitive data.'
    return result
