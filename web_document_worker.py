"""Internal bounded text parser. Invoked in a subprocess, never imports documents."""
import io
import json
import sys
import math
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
import zipfile
from xml.etree import ElementTree
# Invoked with python -I (isolated): the script directory is not on
# sys.path, so add it explicitly before importing the shared guard.
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import xmlsafe


def extract_pdf(raw):
    """Layout-aware text, bounded local OCR for image-only/sparse scanned pages."""
    from pypdf import PdfReader
    import pypdfium2 as pdfium
    pages=[];warnings=[];engine=None;ocr_pages=0
    reader=PdfReader(io.BytesIO(raw),strict=True)
    if reader.is_encrypted:raise ValueError('Encrypted document')
    with pdfium.PdfDocument(raw) as raster:
        count=len(reader.pages);limited=count>10
        for number in range(min(count,10)):
            page=reader.pages[number]
            native=(page.extract_text(extraction_mode='layout') or '').strip()
            text=native;method='native';status='not_needed';confidence=None
            # Blank pages should not initialize the comparatively expensive OCR engine.
            scanned=len(native)<40 and bool(page.get('/Resources',{}).get('/XObject'))
            if scanned:
                if ocr_pages>=3:
                    status='page_budget_exhausted';limited=True
                else:
                    ocr_pages+=1
                    try:
                        import numpy as np
                        if engine is None:
                            from rapidocr import RapidOCR
                            engine=RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads':1,'EngineConfig.onnxruntime.inter_op_num_threads':1,'Global.log_level':'error'})
                        width,height=raster[number].get_size()
                        if not all(math.isfinite(v) and v>0 for v in (width,height)):raise ValueError('Invalid page size')
                        scale=min(2.0,1600/max(width,height))
                        bitmap=raster[number].render(scale=scale)
                        try:result=engine(np.array(bitmap.to_pil().convert('RGB')))
                        finally:bitmap.close()
                        lines=list(zip(result.txts,result.scores, strict=False)) if result.txts else []
                        if lines:
                            recognized='\n'.join(str(line[0]) for line in lines)
                            scores=[float(line[1]) for line in lines]
                            if len(recognized.strip())>len(native):
                                text=recognized;method='ocr';confidence=round(sum(scores)/len(scores),3)
                            status='completed'
                        else:status='no_text_detected';limited=True
                    except Exception:
                        # Preserve the readable pages and native text if one scan fails.
                        status='failed';warnings.append('OCR failed on page '+str(number+1));limited=True
            if len(text)>12000:limited=True
            pages.append(dict(page=number+1,text=text[:12000],method=method,ocr_status=status,ocr_confidence=confidence))
    return pages,count,limited,warnings


def main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(2*1024*1024*1024,2*1024*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(45,45))
    except (ImportError,AttributeError,OSError,ValueError):pass
    with open(sys.argv[1],'rb') as stream:raw=stream.read(4*1024*1024+1)
    if len(raw)>4*1024*1024:raise ValueError('Oversized document')
    pages=[];limited=False;warnings=[]
    if sys.argv[2]=='pdf':
        pages,count,limited,warnings=extract_pdf(raw)
    else:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if len(archive.infolist())>200:raise ValueError('Too many document entries')
            member=archive.getinfo('word/document.xml')
            if member.file_size>2*1024*1024 or member.file_size>max(member.compress_size,1)*100:raise ValueError('Document XML exceeds extraction limits')
            text=archive.read(member)
            text=xmlsafe.require_no_doctype(text,'Document XML declares a DOCTYPE; entity declarations are not accepted')
        root=ElementTree.fromstring(text)
        paragraphs=[''.join(element.itertext()) for element in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')]
        value='\n'.join(paragraphs);limited=len(value)>12000
        pages=[dict(section='document body; original pagination unavailable',text=value[:12000])]
        count=None
    budget=12000;parts=[]
    for row in pages:
        prefix=('\n\n' if parts else '')+('Page '+str(row['page'])+':\n' if 'page' in row else '')
        available=max(0,budget-len(prefix))
        if len(row['text'])>available:limited=True
        row['text']=row['text'][:available]
        if row['text']:
            part=prefix+row['text'];parts.append(part);budget-=len(part)
    combined=''.join(parts)
    print(json.dumps(dict(text=combined[:12000],pages=pages,total_pages=count,limited=limited,
                         warnings=warnings,limitation='Up to ten pages and three locally OCR-scanned pages; 12,000 characters. OCR may misread text; confidence is not factual verification. No macros or linked documents. Layout/tables may be lost.'),ensure_ascii=True))


if __name__=='__main__':main()
