"""Optional local OCR. Load native dependencies only for explicit scan imports."""
from contextlib import closing
from pathlib import Path
import os


def scan(path,name,page_limit=None):
    from PIL import Image,ImageOps
    from tesserocr import PyTessBaseAPI
    with PyTessBaseAPI(path=os.environ.get('TESSDATA_PREFIX','/usr/share/tesseract-ocr/5/tessdata'),lang='eng') as api:
        if Path(name).suffix.lower()!='.pdf':
            with Image.open(path) as image:
                api.SetImage(ImageOps.exif_transpose(image).convert('RGB'))
                yield 'image OCR',api.GetUTF8Text()
            return
        import pypdfium2 as pdfium
        with closing(pdfium.PdfDocument(str(path))) as pdf:
            if page_limit and len(pdf)>page_limit:
                raise ValueError(f'PDF exceeds the {page_limit}-page OCR limit; split it into smaller files.')
            for n in range(len(pdf)):
                with closing(pdf[n]) as page:
                    with closing(page.get_textpage()) as layer:
                        text=layer.get_text_bounded()
                    if text.strip():
                        yield f'page {n+1}',text
                    else:
                        width,height = page.get_size()
                        if width*height*2.5**2 > 30000000:
                            raise ValueError(f'Page {n+1} is too large for OCR; downsample the PDF locally.')
                        with closing(page.render(scale=2.5)) as bitmap:
                            api.SetImage(bitmap.to_pil().convert('RGB'))
                            yield f'page {n+1} OCR',api.GetUTF8Text()
