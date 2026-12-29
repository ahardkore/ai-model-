"""Minimal PPTX (PresentationML) slide generation (foundation audit #102).

``build_pptx`` packs slides into a valid OOXML presentation archive
(content types, presentation, one slide master/layout/theme, and one
slide part per slide) using only ``zipfile``; entries carry a fixed 1980
timestamp so output is deterministic. Slides are ``{'title': str,
'bullets': [str, ...]}`` dicts (a bare string is a title-only slide).
``write_pptx`` writes mode 0600. Presentations are data, never executed.
This covers text slides (title + bullets); charts/images/animations are
out of scope, as are PPTX import paths elsewhere in Grove.
"""
import hashlib
import io
import os
from pathlib import Path
import zipfile

MAX_SLIDES = 100
MAX_BULLETS = 50
MAX_TEXT_CHARS = 2000
MAX_TOTAL_CHARS = 1_000_000
_STAMP = (1980, 1, 1, 0, 0, 0)
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'
_A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
_R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'
_CT_NS = 'http://schemas.openxmlformats.org/package/2006/content-types'
_SLIDE_SIZE = (12192000, 6858000)  # 16:9 EMU

_THEME = (_XML +
    '<a:theme xmlns:a="%s" name="Grove"><a:themeElements>'
    '<a:clrScheme name="Grove">'
    '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
    '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
    '<a:dk2><a:srgbClr val="1F497D"/></a:dk2>'
    '<a:lt2><a:srgbClr val="EEECE1"/></a:lt2>'
    '<a:accent1><a:srgbClr val="4F81BD"/></a:accent1>'
    '<a:accent2><a:srgbClr val="C0504D"/></a:accent2>'
    '<a:accent3><a:srgbClr val="9BBB59"/></a:accent3>'
    '<a:accent4><a:srgbClr val="8064A2"/></a:accent4>'
    '<a:accent5><a:srgbClr val="4BACC6"/></a:accent5>'
    '<a:accent6><a:srgbClr val="F79646"/></a:accent6>'
    '<a:hlink><a:srgbClr val="0000FF"/></a:hlink>'
    '<a:folHlink><a:srgbClr val="800080"/></a:folHlink>'
    '</a:clrScheme>'
    '<a:fontScheme name="Grove">'
    '<a:majorFont><a:latin typeface="Calibri"/></a:majorFont>'
    '<a:minorFont><a:latin typeface="Calibri"/></a:minorFont>'
    '</a:fontScheme>'
    '<a:fmtScheme name="Grove">'
    '<a:fillStyleLst>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '</a:fillStyleLst>'
    '<a:lnStyleLst><a:ln><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    '<a:ln><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    '<a:ln><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
    '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle>'
    '<a:effectStyle><a:effectLst/></a:effectStyle>'
    '<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
    '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
    '</a:fmtScheme></a:themeElements></a:theme>') % _A_NS

_GROUP_PROPS = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/>'
                '<p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
                '<a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
                '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/>'
                '</a:xfrm></p:grpSpPr>')

_LAYOUT = (_XML +
    '<p:sldLayout xmlns:a="%s" xmlns:p="%s" xmlns:r="%s" type="blank">'
    '<p:cSld name="Blank"><p:spTree>%s</p:spTree></p:cSld>'
    '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>') % (
        _A_NS, _P_NS, _R_NS, _GROUP_PROPS)

_LAYOUT_RELS = (_XML +
    '<Relationships xmlns="%s">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
    '</Relationships>') % _REL_NS

_CLR_MAP = ('bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
            'accent2="accent2" accent3="accent3" accent4="accent4" '
            'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"')


def _tx_styles():
    levels = ''.join('<a:lvl%dpPr><a:defRPr sz="1800"/></a:lvl%dpPr>' % (i, i)
                     for i in range(1, 10))
    return ('<p:txStyles><p:titleStyle>%s</p:titleStyle>'
            '<p:bodyStyle>%s</p:bodyStyle>'
            '<p:otherStyle>%s</p:otherStyle></p:txStyles>') % (levels, levels, levels)


_MASTER = (_XML +
    '<p:sldMaster xmlns:a="%s" xmlns:p="%s" xmlns:r="%s">'
    '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>'
    '<a:effectLst/></p:bgPr></p:bg>'
    '<p:spTree>%s</p:spTree>'
    '<p:clrMap %s/>'
    '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
    '%s</p:sldMaster>') % (_A_NS, _P_NS, _R_NS, _GROUP_PROPS, _CLR_MAP, _tx_styles())

_MASTER_RELS = (_XML +
    '<Relationships xmlns="%s">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
    '</Relationships>') % _REL_NS

_SLIDE_RELS = (_XML +
    '<Relationships xmlns="%s">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
    '</Relationships>') % _REL_NS


def _clean(text):
    # XML 1.0 cannot represent most control characters, lone surrogates, or
    # the U+xFFFE/U+xFFFF noncharacters; replace them so markup always parses.
    def _valid(char):
        code = ord(char)
        return char in '\t\n\r' or (0x20 <= code and not 0xD800 <= code <= 0xDFFF
                                       and code & 0xFFFE != 0xFFFE)
    return ''.join(char if _valid(char) else '?' for char in str(text))


def _escape(text):
    return _clean(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _checked_slides(slides):
    if isinstance(slides, str) or not isinstance(slides, (list, tuple)):
        raise ValueError('Slides must be a list of slide objects.')
    if not 1 <= len(slides) <= MAX_SLIDES:
        raise ValueError('A presentation needs 1 to %d slides.' % MAX_SLIDES)
    checked = []
    total = 0
    for slide in slides:
        if isinstance(slide, str):
            slide = {'title': slide, 'bullets': []}
        if not isinstance(slide, dict):
            raise ValueError('Each slide must be an object or a title string.')
        title = slide.get('title', '')
        bullets = slide.get('bullets', [])
        if not isinstance(title, str):
            raise ValueError('Slide titles must be strings.')
        if not isinstance(bullets, (list, tuple)) or len(bullets) > MAX_BULLETS:
            raise ValueError('Slide bullets must be a list of at most %d strings.' % MAX_BULLETS)
        for text in [title] + list(bullets):
            if not isinstance(text, str):
                raise ValueError('Slide text must be strings.')
            if len(text) > MAX_TEXT_CHARS:
                raise ValueError('Slide text exceeds the per-item limit.')
            total += len(text)
        if total > MAX_TOTAL_CHARS:
            raise ValueError('Presentation text exceeds the total size limit.')
        checked.append((title, list(bullets)))
    return checked


def _shape(shape_id, name, placeholder_type, off, ext, paragraphs):
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/>'
            '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
            '<p:nvPr><p:ph type="%s" idx="0"/></p:nvPr></p:nvSpPr>'
            '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>') % (
                shape_id, name, placeholder_type, off[0], off[1], ext[0], ext[1],
                ''.join(paragraphs))


def _slide_xml(title, bullets):
    title_par = ('<a:p><a:r><a:rPr lang="en-US" sz="3200" b="1"/>'
                 '<a:t>%s</a:t></a:r></a:p>') % _escape(title)
    shapes = [_shape(2, 'Title', 'title', (457200, 228600), (10972800, 1143000), [title_par])]
    if bullets:
        paras = ['<a:p><a:pPr lvl="0"/><a:r><a:rPr lang="en-US" sz="1800"/>'
                 '<a:t>%s</a:t></a:r></a:p>' % _escape(bullet) for bullet in bullets]
        shapes.append(_shape(3, 'Body', 'body', (457200, 1463040), (10972800, 4663440), paras))
    return (_XML +
        '<p:sld xmlns:a="%s" xmlns:p="%s" xmlns:r="%s">'
        '<p:cSld><p:spTree>%s%s</p:spTree></p:cSld>'
        '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>') % (
            _A_NS, _P_NS, _R_NS, _GROUP_PROPS, ''.join(shapes))


def _content_types(count):
    overrides = [
        ('/ppt/presentation.xml', 'application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml'),
        ('/ppt/slideMasters/slideMaster1.xml', 'application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml'),
        ('/ppt/slideLayouts/slideLayout1.xml', 'application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml'),
        ('/ppt/theme/theme1.xml', 'application/vnd.openxmlformats-officedocument.theme+xml'),
    ] + [('/ppt/slides/slide%d.xml' % i,
          'application/vnd.openxmlformats-officedocument.presentationml.slide+xml')
         for i in range(1, count + 1)]
    body = ''.join('<Override PartName="%s" ContentType="%s"/>' % pair for pair in overrides)
    return (_XML +
        '<Types xmlns="%s">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '%s</Types>') % (_CT_NS, body)


def _presentation_xml(count):
    slide_ids = ''.join('<p:sldId id="%d" r:id="rId%d"/>' % (255 + i, i + 1)
                        for i in range(1, count + 1))
    return (_XML +
        '<p:presentation xmlns:a="%s" xmlns:p="%s" xmlns:r="%s">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst>%s</p:sldIdLst>'
        '<p:sldSz cx="%d" cy="%d" type="screen16x9"/>'
        '</p:presentation>') % (_A_NS, _P_NS, _R_NS, slide_ids, _SLIDE_SIZE[0], _SLIDE_SIZE[1])


def _presentation_rels(count):
    rels = ['<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>']
    rels += ['<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide%d.xml"/>' % (i + 1, i)
             for i in range(1, count + 1)]
    return (_XML + '<Relationships xmlns="%s">%s</Relationships>') % (
        _REL_NS, ''.join(rels))


def build_pptx(slides):
    """Build PPTX bytes from a list of {'title', 'bullets'} slides."""
    checked = _checked_slides(slides)
    count = len(checked)
    parts = [
        ('[Content_Types].xml', _content_types(count)),
        ('_rels/.rels', _XML +
         '<Relationships xmlns="%s">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
         '</Relationships>' % _REL_NS),
        ('ppt/presentation.xml', _presentation_xml(count)),
        ('ppt/_rels/presentation.xml.rels', _presentation_rels(count)),
        ('ppt/slideMasters/slideMaster1.xml', _MASTER),
        ('ppt/_rels/slideMaster1.xml.rels', _MASTER_RELS),
        ('ppt/slideLayouts/slideLayout1.xml', _LAYOUT),
        ('ppt/_rels/slideLayout1.xml.rels', _LAYOUT_RELS),
        ('ppt/theme/theme1.xml', _THEME),
    ]
    for index, (title, bullets) in enumerate(checked, start=1):
        parts.append(('ppt/slides/slide%d.xml' % index, _slide_xml(title, bullets)))
        parts.append(('ppt/_rels/slide%d.xml.rels' % index, _SLIDE_RELS))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts:
            info = zipfile.ZipInfo(name, date_time=_STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content.encode('utf-8'))
    return buffer.getvalue()


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_pptx(path, slides):
    """Write a PPTX to path (mode 0600) and return its record."""
    data = build_pptx(slides)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(), slides=len(slides))
