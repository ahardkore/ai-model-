"""Dependency-free SVG chart generation (foundation audit #110/#116).

``build_svg`` renders a bar, line, scatter, histogram, box, pie, or donut chart from a
plain spec dict into a deterministic standalone SVG string; ``write_svg``
writes it mode 0600. No plotting library, no browser, no network. Charts
are data, never executed. Specs are bounded: at most 512 points, short
labels, finite numbers only.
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
    try:
        number=float(value)
    except OverflowError:
        raise ValueError('Chart values must be finite.') from None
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


def _span_delta(value):
    # A fixed +/-1.0 expansion is a no-op for large magnitudes (1e30 + 1 == 1e30),
    # which would leave a zero span and divide by zero when plotting.
    delta=abs(value)*0.05
    return delta if delta and math.isfinite(delta) else 1.0


def _checked(spec):
    if not isinstance(spec,dict):
        raise ValueError('Chart spec must be an object.')
    kind=spec.get('type')
    if kind not in ('bar','line','scatter','histogram','box','pie','donut'):
        raise ValueError("Chart type must be 'bar', 'line', 'scatter', 'histogram', 'box', 'pie', or 'donut'.")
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
        return kind,title,labels,pairs,{}
    values=spec.get('values')
    if not isinstance(values,list) or not values or len(values)>MAX_POINTS:
        raise ValueError('Bar/line/histogram/box charts need 1 to 512 values.')
    numbers=[_num(value) for value in values]
    if kind in ('pie','donut'):
        if any(value<0 for value in numbers) or sum(numbers)<=0:
            raise ValueError('Pie/donut charts need non-negative values with a positive total.')
        if labels is not None and len(labels)!=len(numbers):
            raise ValueError('Labels must match the number of values.')
        return kind,title,labels,numbers,{}
    if kind in ('histogram','box'):
        if labels is not None:
            raise ValueError('Histogram/box charts do not take labels.')
        options={}
        if kind=='histogram':
            bins=spec.get('bins',10)
            if isinstance(bins,bool) or not isinstance(bins,int) or not 1<=bins<=50:
                raise ValueError('Histogram bins must be an integer between 1 and 50.')
            options['bins']=bins
        return kind,title,None,numbers,options
    if labels is not None and len(labels)!=len(numbers):
        raise ValueError('Labels must match the number of values.')
    return kind,title,labels,numbers,{}


def build_svg(spec):
    """Render a chart spec dict to a deterministic SVG string."""
    kind,title,labels,data,options=_checked(spec)
    plot_w=_WIDTH-_LEFT-_RIGHT
    plot_h=_HEIGHT-_TOP-_BOTTOM
    bottom=_TOP+plot_h
    if kind=='scatter':
        xs=[x for x,_ in data]
        ys=[y for _,y in data]
    else:
        xs=list(range(len(data)))
        ys=list(data)
    if kind=='histogram':
        bins=options['bins']
        lo_v,hi_v=min(data),max(data)
        if lo_v==hi_v:
            lo_v-=0.5
            hi_v+=0.5
        width=(hi_v-lo_v)/bins
        counts=[0]*bins
        for value in data:
            counts[min(int((value-lo_v)/width),bins-1)]+=1
        labels=[_tick(lo_v+width*i) for i in range(bins)]
        data=counts
        xs=list(range(bins))
        ys=list(counts)
    barlike=kind in ('bar','histogram')
    y_lo=min(0.0,min(ys)) if barlike else min(ys)
    y_hi=max(0.0,max(ys)) if barlike else max(ys)
    if y_lo==y_hi:
        delta=_span_delta(y_lo)
        y_lo-=delta
        y_hi+=delta
    pad=(y_hi-y_lo)*0.05
    if not barlike:
        y_lo-=pad
        y_hi+=pad
    x_lo,x_hi=min(xs),max(xs)
    if x_lo==x_hi:
        delta=_span_delta(x_lo)
        x_lo-=delta
        x_hi+=delta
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
    if barlike:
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
    elif kind=='box':
        ordered=sorted(data)
        def pct(p):
            if len(ordered)==1:
                return ordered[0]
            rank=p*(len(ordered)-1)
            lo=int(rank)
            hi=min(lo+1,len(ordered)-1)
            frac=rank-lo
            return ordered[lo]*(1-frac)+ordered[hi]*frac
        q1,med,q3=pct(0.25),pct(0.5),pct(0.75)
        iqr=q3-q1
        flo,fhi=q1-1.5*iqr,q3+1.5*iqr
        inside=[v for v in ordered if flo<=v<=fhi]
        outliers=[v for v in ordered if v<flo or v>fhi]
        cx=_LEFT+plot_w/2
        bw=plot_w*0.3
        yq1,ymed,yq3=ypix(q1),ypix(med),ypix(q3)
        y_lo_w,y_hi_w=ypix(inside[-1]),ypix(inside[0])
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.5"/>' % (_coord(cx),_coord(y_hi_w),_coord(cx),_coord(y_lo_w),_LINE_COLOR))
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.5"/>' % (_coord(cx-bw/4),_coord(y_hi_w),_coord(cx+bw/4),_coord(y_hi_w),_LINE_COLOR))
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="1.5"/>' % (_coord(cx-bw/4),_coord(y_lo_w),_coord(cx+bw/4),_coord(y_lo_w),_LINE_COLOR))
        out.append('<rect class="box" x="%s" y="%s" width="%s" height="%s" fill="none" stroke="%s" stroke-width="2"/>' % (_coord(cx-bw/2),_coord(min(yq1,yq3)),_coord(bw),_coord(max(1.0,abs(yq3-yq1))),_LINE_COLOR))
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" stroke-width="2"/>' % (_coord(cx-bw/2),_coord(ymed),_coord(cx+bw/2),_coord(ymed)))
        for value in outliers:
            out.append('<circle class="outlier" cx="%s" cy="%s" r="3" fill="%s"/>' % (_coord(cx),_coord(ypix(value)),_SCATTER_COLOR))
    elif kind in ('pie','donut'):
        import math as _math
        cx=_LEFT+plot_w/2
        cy=_TOP+plot_h/2
        radius=min(plot_w,plot_h)/2-10
        inner=radius*0.55 if kind=='donut' else 0.0
        total=sum(data)
        start=-90.0
        for index,value in enumerate(data):
            frac=value/total if total else 0.0
            sweep=frac*360.0
            end=start+sweep
            color=_BAR_COLORS[index%len(_BAR_COLORS)]
            if frac>=1.0:
                if kind=='donut':
                    out.append('<circle cx="%s" cy="%s" r="%s" fill="none" stroke="%s" stroke-width="%s"/>' % (_coord(cx),_coord(cy),_coord((radius+inner)/2),color,_coord(radius-inner)))
                else:
                    out.append('<circle cx="%s" cy="%s" r="%s" fill="%s"/>' % (_coord(cx),_coord(cy),_coord(radius),color))
            elif frac>0:
                large=1 if sweep>180 else 0
                a1=_math.radians(start)
                a2=_math.radians(end)
                x1,y1=cx+radius*_math.cos(a1),cy+radius*_math.sin(a1)
                x2,y2=cx+radius*_math.cos(a2),cy+radius*_math.sin(a2)
                if kind=='donut':
                    ix1,iy1=cx+inner*_math.cos(a1),cy+inner*_math.sin(a1)
                    ix2,iy2=cx+inner*_math.cos(a2),cy+inner*_math.sin(a2)
                    path=('M%s,%s A%s,%s 0 %d 1 %s,%s L%s,%s A%s,%s 0 %d 0 %s,%s Z' %
                          (_coord(x1),_coord(y1),_coord(radius),_coord(radius),large,_coord(x2),_coord(y2),
                           _coord(ix2),_coord(iy2),_coord(inner),_coord(inner),large,_coord(ix1),_coord(iy1)))
                else:
                    path=('M%s,%s L%s,%s A%s,%s 0 %d 1 %s,%s Z' %
                          (_coord(cx),_coord(cy),_coord(x1),_coord(y1),_coord(radius),_coord(radius),large,_coord(x2),_coord(y2)))
                out.append('<path d="%s" fill="%s"/>' % (path,color))
                if labels:
                    mid=_math.radians(start+sweep/2)
                    lx=cx+(radius+12)*_math.cos(mid)
                    ly=cy+(radius+12)*_math.sin(mid)
                    out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="10" fill="#444444" text-anchor="middle">%s</text>' % (_coord(lx),_coord(ly),_escape(labels[index])))
            start=end
    else:
        for x,y in data:
            out.append('<circle cx="%s" cy="%s" r="3" fill="%s"/>' % (_coord(xpix(x)),_coord(ypix(y)),_SCATTER_COLOR))
    out.append('</svg>')
    return '\n'.join(out)


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_svg(path,spec):
    """Write a chart SVG to path (mode 0600) and return its record."""
    svg=build_svg(spec)
    data=svg.encode('utf-8')
    target=Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name,size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                type=spec.get('type'),title=str(spec.get('title') or 'Chart')[:MAX_TITLE_CHARS])
