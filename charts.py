"""Dependency-free SVG chart generation (foundation audit #110).

``build_svg`` renders a bar, line, or scatter chart from a plain spec dict
into a deterministic standalone SVG string; ``write_svg`` writes it mode
0600. No plotting library, no browser, no network. Charts are data, never
executed. Specs are bounded: at most 512 points, short labels, finite
numbers only.
"""
import hashlib
import math
import os
from pathlib import Path

MAX_POINTS=512
MAX_LABEL_CHARS=60
MAX_TITLE_CHARS=120
_WIDTH=640
_HEIGHT=360
_LEFT=48
_RIGHT=16
_TOP=28
_BOTTOM=32
_BAR_COLORS=('#4a6fa5','#7a4a8f','#3f7d5a','#b0772a')
_LINE_COLOR='#4a6fa5'
_SCATTER_COLOR='#b04a5a'



def _clean(text):
    # XML 1.0 cannot represent most control characters, lone surrogates, or
    # the U+xFFFE/U+xFFFF noncharacters; replace them so markup always parses.
    def _valid(char):
        code = ord(char)
        return char in '\t\n\r' or (0x20 <= code and not 0xD800 <= code <= 0xDFFF
                                       and code & 0xFFFE != 0xFFFE)
    return ''.join(char if _valid(char) else '?' for char in str(text))

def _escape(text):
    return (_clean(text).replace('&','&amp;').replace('<','&lt;')
            .replace('>','&gt;').replace('"','&quot;'))


def _num(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):
        raise ValueError('Chart values must be numbers.')
    number=float(value)
    if not math.isfinite(number):
        raise ValueError('Chart values must be finite.')
    return number


def _coord(value):
    if value==0:
        value=0.0
    return ('%.2f' % value).rstrip('0').rstrip('.') or '0'


def _tick(value):
    if value==0:
        value=0.0
    return '%.4g' % value


def _checked(spec):
    if not isinstance(spec,dict):
        raise ValueError('Chart spec must be an object.')
    kind=spec.get('type')
    if kind not in ('bar','line','scatter'):
        raise ValueError("Chart type must be 'bar', 'line', or 'scatter'.")
    title=str(spec.get('title') or 'Chart')[:MAX_TITLE_CHARS]
    labels=spec.get('labels')
    if labels is not None:
        if not isinstance(labels,list) or len(labels)>MAX_POINTS:
            raise ValueError('Chart labels are invalid.')
        labels=[str(label)[:MAX_LABEL_CHARS] for label in labels]
    if kind=='scatter':
        points=spec.get('points')
        if not isinstance(points,list) or not points or len(points)>MAX_POINTS:
            raise ValueError('Scatter charts need 1 to 512 [x, y] points.')
        pairs=[]
        for point in points:
            if not isinstance(point,(list,tuple)) or len(point)!=2:
                raise ValueError('Each scatter point must be [x, y].')
            pairs.append((_num(point[0]),_num(point[1])))
        return kind,title,labels,pairs
    values=spec.get('values')
    if not isinstance(values,list) or not values or len(values)>MAX_POINTS:
        raise ValueError('Bar/line charts need 1 to 512 values.')
    numbers=[_num(value) for value in values]
    if labels is not None and len(labels)!=len(numbers):
        raise ValueError('Labels must match the number of values.')
    return kind,title,labels,numbers


def build_svg(spec):
    """Render a chart spec dict to a deterministic SVG string."""
    kind,title,labels,data=_checked(spec)
    plot_w=_WIDTH-_LEFT-_RIGHT
    plot_h=_HEIGHT-_TOP-_BOTTOM
    top=_TOP
    bottom=_TOP+plot_h
    if kind=='scatter':
        xs=[x for x,_ in data]
        ys=[y for _,y in data]
    else:
        xs=list(range(len(data)))
        ys=list(data)
    y_lo=min(0.0,min(ys)) if kind=='bar' else min(ys)
    y_hi=max(0.0,max(ys)) if kind=='bar' else max(ys)
    if y_lo==y_hi:
        y_lo-=1.0
        y_hi+=1.0
    pad=(y_hi-y_lo)*0.05
    if kind!='bar':
        y_lo-=pad
        y_hi+=pad
    x_lo,x_hi=min(xs),max(xs)
    if x_lo==x_hi:
        x_lo-=1.0
        x_hi+=1.0
    x_pad=(x_hi-x_lo)*0.05
    if kind=='scatter':
        x_lo-=x_pad
        x_hi+=x_pad

    def xpix(x):
        if kind=='scatter':
            return _LEFT+plot_w*(x-x_lo)/(x_hi-x_lo)
        if len(data)==1:
            return _LEFT+plot_w/2
        return _LEFT+plot_w*x/(len(data)-1)

    def ypix(y):
        return bottom-plot_h*(y-y_lo)/(y_hi-y_lo)

    out=['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
         'viewBox="0 0 %d %d" role="img">' % (_WIDTH,_HEIGHT,_WIDTH,_HEIGHT),
         '<title>%s</title>' % _escape(title),
         '<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (_WIDTH,_HEIGHT)]
    for step in range(5):
        tick=y_lo+(y_hi-y_lo)*step/4
        y=ypix(tick)
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#dddddd" stroke-width="1"/>' % (_coord(_LEFT),_coord(y),_coord(_LEFT+plot_w),_coord(y)))
        out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="10" fill="#444444" text-anchor="end">%s</text>' % (_coord(_LEFT-6),_coord(y+3),_escape(_tick(tick))))
    out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" stroke-width="1"/>' % (_coord(_LEFT),_coord(bottom),_coord(_LEFT+plot_w),_coord(bottom)))
    if kind=='bar':
        slot=plot_w/len(data)
        width=max(1.0,slot*0.7)
        zero=ypix(0.0)
        for index,value in enumerate(data):
            x=_LEFT+slot*index+(slot-width)/2
            y=ypix(value)
            rect_y=min(y,zero)
            height=abs(zero-y)
            out.append('<rect class="bar" x="%s" y="%s" width="%s" height="%s" fill="%s"/>' % (_coord(x),_coord(rect_y),_coord(width),_coord(height),_BAR_COLORS[index%len(_BAR_COLORS)]))
            if labels:
                out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="10" fill="#444444" text-anchor="middle">%s</text>' % (_coord(x+width/2),_coord(bottom+14),_escape(labels[index])))
    elif kind=='line':
        points=' '.join('%s,%s' % (_coord(xpix(i)),_coord(ypix(v))) for i,v in enumerate(data))
        out.append('<polyline fill="none" stroke="%s" stroke-width="2" points="%s"/>' % (_LINE_COLOR,points))
        for i,value in enumerate(data):
            out.append('<circle cx="%s" cy="%s" r="2.5" fill="%s"/>' % (_coord(xpix(i)),_coord(ypix(value)),_LINE_COLOR))
    else:
        for x,y in data:
            out.append('<circle cx="%s" cy="%s" r="3" fill="%s"/>' % (_coord(xpix(x)),_coord(ypix(y)),_SCATTER_COLOR))
    out.append('</svg>')
    return '\n'.join(out)


def write_svg(path,spec):
    """Write a chart SVG to path (mode 0600) and return its record."""
    svg=build_svg(spec)
    data=svg.encode('utf-8')
    target=Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(data)
    try:os.chmod(target,0o600)
    except OSError:pass
    return dict(name=target.name,size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                type=spec.get('type'),title=str(spec.get('title') or 'Chart')[:MAX_TITLE_CHARS])
