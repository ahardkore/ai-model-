"""Persistent session library. Index complete text, not only recognized facts."""
import database
import argparse
from contextlib import closing
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import reader
import book_graph


class Chapter(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts=[]
        self.skip=0

    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','head'):
            self.skip+=1
        if tag in ('br','p','div','li','h1','h2','h3','tr'):
            self.parts.append('\n')

    def handle_endtag(self,tag):
        if tag in ('script','style','head'):
            self.skip=max(0,self.skip-1)
        if tag in ('p','div','li','h1','h2','h3','tr'):
            self.parts.append('\n')

    def handle_data(self,data):
        if not self.skip:
            self.parts.append(data)


class _PrologGuard:
    """Stream wrapper that rejects a DOCTYPE before the XML parser sees it.

    Observed bytes are scanned until the root element opens; a DOCTYPE is
    only legal in the prolog, so comment/PI padding cannot hide one from
    the scan. Rejecting internal entities removes the billion-laughs
    expansion vector from stdlib XML parsing of book/pack files.
    """

    def __init__(self, stream):
        self._stream = stream
        self._carry = b''
        self._done = False

    def read(self, size=-1):
        chunk = self._stream.read(size)
        if chunk and not self._done:
            data = chunk.encode('utf-8', 'ignore') if isinstance(chunk, str) else chunk
            buf = self._carry + data
            if b'<!DOCTYPE' in buf:
                raise ValueError('XML declares a DOCTYPE; entity declarations are not accepted')
            if re.search(rb'<[A-Za-z_:\xc2-\xf4]', buf):
                self._done = True
            else:
                self._carry = buf[-8:]
        return chunk

    def close(self):
        self._stream.close()


def _reject_doctype(data):
    if b'<!DOCTYPE' in data:
        raise ValueError('XML declares a DOCTYPE; entity declarations are not accepted')


def sections(path,name,archive_limit=256*1024*1024):
    # Limit uncompressed archive contents before parsing, including repeated EPUB
    # spine references. Compressed upload size alone is not a memory bound.
    used = 0
    def member(archive, name):
        nonlocal used
        info = archive.getinfo(name)
        used += info.file_size
        if used > archive_limit:
            raise ValueError('Uncompressed book exceeds archive size limit')
        return info

    ext=Path(name).suffix.lower()
    if ext in ('.txt','.md','.csv'):
        with path.open(encoding='utf-8-sig') as stream:
            while block:=stream.read(65536):
                yield 'text',block
    elif ext=='.pdf':
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError('Install pypdf to read PDFs') from None
        with path.open('rb') as stream:
            pdf=PdfReader(stream)
            limit = int(os.environ.get('GROVE_PDF_PAGE_LIMIT', '0'))
            if limit and len(pdf.pages) > limit:
                raise ValueError(f'PDF exceeds the {limit}-page import limit')
            for i,page in enumerate(pdf.pages,1):
                yield f'page {i}',page.extract_text() or ''
    elif ext=='.docx':
        with ZipFile(path) as archive:
            info = member(archive, 'word/document.xml')
            with archive.open(info) as stream:
                yield from docx_sections(stream)
    elif ext=='.epub':
        with ZipFile(path) as archive:
            container=archive.read(member(archive, 'META-INF/container.xml'))
            _reject_doctype(container)
            root=ET.fromstring(container)
            package=root.find('.//{*}rootfile').attrib['full-path']
            opf_data=archive.read(member(archive, package))
            _reject_doctype(opf_data)
            opf=ET.fromstring(opf_data)
            files={n.attrib['id']:n.attrib['href'] for n in opf.findall('.//{*}manifest/{*}item')}
            for i,item in enumerate(opf.findall('.//{*}spine/{*}itemref'),1):
                href=unquote(files[item.attrib['idref']].split('#')[0])
                member_name=posixpath.normpath(posixpath.join(posixpath.dirname(package),href))
                parser=Chapter()
                parser.feed(archive.read(member(archive, member_name)).decode('utf-8-sig'))
                parser.close()
                yield f'section {i}',''.join(parser.parts)
    else:
        raise ValueError('Choose TXT, Markdown, CSV, PDF, EPUB or DOCX')


def docx_sections(stream):
    parents = []
    for event, node in ET.iterparse(_PrologGuard(stream), events=('start', 'end')):
        if event == 'start':
            parents.append(node)
            continue
        if node.tag.endswith('}p'):
            yield 'body',''.join(t.text or '' for t in node.iter() if t.tag.endswith('}t'))+'\n'
            if len(parents) > 1:
                parents[-2].remove(node)
            node.clear()
        parents.pop()



def chunks(parts):
    """Lossless subdivision; prefer paragraphs and sentence boundaries."""
    previous=None
    buf=''
    for label,part in parts:
        if previous!=label and buf:
            yield previous,buf
            buf=''
        previous=label
        buf+=part.replace('\x00',' ')
        while len(buf)>=1600:
            end=max(buf.rfind(sep,800,1600) for sep in ('\n','. ','! ','? '))+1
            if not end:
                end=buf.rfind(' ',800,1600)+1 or 1600
            yield label,buf[:end]
            buf=buf[end:]
    if buf:
        yield previous,buf


def init(db):
    db.execute('''CREATE TABLE IF NOT EXISTS books(id INTEGER PRIMARY KEY AUTOINCREMENT,
        session TEXT,name TEXT,digest TEXT,parts INTEGER,chars INTEGER,examples INTEGER,UNIQUE(session,digest))''')
    db.execute('''CREATE VIRTUAL TABLE IF NOT EXISTS book_text USING fts5(
        session UNINDEXED,book UNINDEXED,seq UNINDEXED,label UNINDEXED,body,tokenize='porter unicode61')''')


def invalidate(db,session):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='book_words'").fetchone():
        from library_vectors import clear
        clear(db,session)


def learn(path,session,file,name=None,max_chars=None,ocr=False,expected_generation=None):
    name=name or file.name
    digest=hashlib.sha256()
    with file.open('rb') as stream:
        while block:=stream.read(65536):
            digest.update(block)
    with closing(database.connect(path)) as db,db:
        if expected_generation is not None:
            from session_state import generation
            db.execute('BEGIN IMMEDIATE')
            if generation(db, session) != expected_generation:
                raise ValueError('Workspace was cleared after this import was accepted')
        init(db)
        cur=db.execute('INSERT OR IGNORE INTO books(session,name,digest) VALUES(?,?,?)',(session,name,digest.hexdigest()))
        if not cur.rowcount:
            return 'Already indexed in this session.'
        book=cur.lastrowid
        total=count=examples=0
        readable=False
        if ocr:
            from scan_book import scan
            parts=scan(file,name)
        else:
            parts=sections(file,name,archive_limit=32*1024*1024 if max_chars else 256*1024*1024)
        for label,body in chunks(parts):
            count+=1
            total+=len(body)
            if max_chars and total>max_chars:
                raise ValueError('Extracted text exceeds preview size')
            readable=readable or bool(body.strip())
            db.execute('INSERT INTO book_text VALUES (?,?,?,?,?)',(session,book,count,label,body))
            examples+=sum(1 for _ in pairs(body))
        if not readable:
            raise ValueError('No readable text. Scanned pages need OCR first.')
        db.execute('UPDATE books SET parts=?,chars=?,examples=? WHERE id=?',(count,total,examples,book))
        book_graph.index(db,session,book)
        invalidate(db,session)
        return f'Book {book}: {name} · {total:,} characters · {count:,} passages · {examples:,} study examples'


def pairs(body):
    for sentence in reader.sentences(body):
        if len(sentence)>600:
            continue
        for questions,value in reader.extract(sentence):
            for q in dict.fromkeys(questions):
                yield q,value,sentence


def export(path,session,stream):
    import linked
    with closing(database.connect(path)) as db,db:
        init(db)
        for row in linked.examples(db,session):
            print(json.dumps(row,ensure_ascii=False),file=stream)
        rows=db.execute('''SELECT b.name,t.seq,t.label,t.body FROM book_text t JOIN books b ON t.book=b.id
                           WHERE t.session=? AND b.session=?''',(session,session))
        for name,seq,label,body in rows:
            for q,value,s in pairs(body):
                if re.match(r'^(?:He|She|It) ',s):
                    continue
                print(json.dumps(dict(user=q,assistant=value,source=f'{name}, {label} #{seq}',evidence=s),ensure_ascii=False),file=stream)


def concept(word):
    # Group equivalent forms inside each FTS term rather than broadening AND to OR.
    canonical=reader.SYN.get(word,word)
    forms={word,canonical}|{k for k,v in reader.SYN.items() if v==canonical}
    return '('+' OR '.join('"'+w+'"' for w in sorted(forms))+')'


def candidates(path,session,question,book=None,*,expanded=False):
    words=list(dict.fromkeys(w for w in re.findall(r'\w+',question.casefold()) if w not in reader.STOP))[:20]
    if not words:
        return []
    with closing(database.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='books'").fetchone():
            return []
        sql='''SELECT b.name,t.book,t.seq,t.label,t.body FROM book_text t JOIN books b ON t.book=b.id
               WHERE book_text MATCH ? AND t.session=? AND b.session=?'''
        args=[session,session]
        if book is not None:
            sql+=' AND b.id=?'
            args.append(book)
        sql+=' ORDER BY rank LIMIT 24' if expanded else ' ORDER BY rank LIMIT 12'
        if expanded:
            expr=' OR '.join(concept(w) for w in words)
            return db.execute(sql,[expr,*args]).fetchall()
        for op in (' AND ',' OR '):
            expr=op.join(concept(w) for w in words)
            rows=db.execute(sql,[expr,*args]).fetchall()
            if rows:
                break
    return rows


def search(path,session,question,book=None):
    rows=candidates(path,session,question,book)
    hits=[]
    terms=reader.tokens(question)
    for name,num,seq,label,body in rows:
        source=f'{name} · book {num} · {label} #{seq}'
        for q,value,s in pairs(body):
            if reader.tokens(q)==terms and reader.kind(q)==reader.kind(question):
                hits.append((1000,source,f'{value} — {s}'))
        for s in reader.sentences(body):
            score=len(terms & reader.tokens(s))
            if score:
                hits.append((score,source,s))
        if not hits:
            hits.append((0,source,body.strip()))
    best=[]
    exact=any(item[0]==1000 for item in hits)
    for score,source,text in sorted(hits,key=lambda x:-x[0]):
        if exact and score<1000:
            break
        if not any(text in previous for _,previous in best):
            best.append((source,text))
        if len(best)==3:
            break
    return best


def reply(path,session,query,book=None,automatic=False):
    if book is None:
        with closing(database.connect(path)) as db,db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='books'").fetchone():
                result=book_graph.solve(db,session,query)
                if result:
                    return result
    hits=search(path,session,query,book)
    if automatic:
        terms=reader.tokens(query)
        hits=[(source,text) for source,text in hits if terms and terms<=reader.tokens(text)]
    return '\n'.join(f'[{source}] {text}' for source,text in hits)


def command(path,session,text):
    cmd,_,arg=text.partition(' ')
    if cmd=='/quiz':
        from book_quiz import page
        return page(path,session,arg.strip())
    if cmd=='/findanswer':
        from book73 import choose
        num,_,question=arg.partition(' ')
        book=None
        if num.isdecimal() and question:
            book=int(num)
        else:
            question=arg
        rows=candidates(path,session,question,book)
        if not rows:
            return 'No matching book text.'
        hit=choose(question,rows)
        if not hit:
            return 'No answer found in matching book text.'
        value,evidence,(name,num,seq,label,_)=hit
        return f'{value} [{name} · book {num} · {label} #{seq}] “{evidence}”'
    if cmd=='/semantic':
        from library_vectors import find
        with closing(database.connect(path)) as db:
            return find(db,session,arg)
    if cmd in ('/trace','/steps','/outline','/digest','/connect','/timeline','/conflicts'):
        with closing(database.connect(path)) as db,db:
            init(db)
            return book_graph.browse(db,session,cmd,arg.strip())
    if cmd not in ('/books','/book','/removebook','/passage'):
        return None
    if cmd=='/book':
        num,_,question=arg.partition(' ')
        if num.isdecimal() and question:
            return reply(path,session,question,int(num)) or 'No matching book text.'
        return reply(path,session,arg) or 'No matching book text.'
    with closing(database.connect(path)) as db,db:
        init(db)
        if cmd=='/passage':
            if not re.fullmatch(r'\d+ +\d+',arg):
                return 'Use /passage BOOK_NUMBER PASSAGE_NUMBER'
            book,seq=map(int,arg.split())
            row=db.execute('SELECT label,body FROM book_text WHERE session=? AND book=? AND seq=?',
                           (session,book,seq)).fetchone()
            return f'[book {book} · {row[0]} #{seq}] {row[1]}' if row else 'Passage not found.'
        if cmd=='/removebook':
            num=int(arg)
            deleted=db.execute('DELETE FROM books WHERE session=? AND id=?',(session,num)).rowcount
            db.execute('DELETE FROM book_text WHERE session=? AND book=?',(session,num))
            if deleted:
                invalidate(db,session)
            book_graph.schema(db)
            for table in ('chapters','edges'):
                db.execute(f'DELETE FROM {table} WHERE session=? AND book=?',(session,num))
            return 'Book removed.' if deleted else 'Book not found.'
        rows=db.execute('SELECT id,name,parts,chars,examples FROM books WHERE session=?',(session,))
        return '\n'.join(f'{n}: {name} · {parts:,} passages · {chars:,} characters · {examples:,} examples' for n,name,parts,chars,examples in rows) or 'No books in this session.'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files',nargs='*',type=Path)
    parser.add_argument('--db',type=Path,default=Path('assistant.db'))
    parser.add_argument('--session',default='default')
    parser.add_argument('--export',type=Path)
    parser.add_argument('--ask')
    parser.add_argument('--embed',action='store_true')
    parser.add_argument('--ocr',action='store_true')
    args=parser.parse_args()
    for file in args.files:
        print(learn(args.db,args.session,file,ocr=args.ocr and file.suffix.lower() in ('.pdf','.png','.jpg','.jpeg','.tiff','.tif')))
    if args.embed:
        from library_vectors import build
        with closing(database.connect(args.db)) as db,db:
            init(db)
            print(build(db,args.session))
    if args.export:
        with args.export.open('x',encoding='utf8') as out:
            export(args.db,args.session,out)
    print(command(args.db,args.session,'/book '+args.ask if args.ask else '/books'))
