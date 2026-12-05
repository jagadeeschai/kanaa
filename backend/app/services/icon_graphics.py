"""Original line icons drawn in Pillow (stickers, and the tech set for diagram boxes); no downloaded assets or licences."""
import math
from PIL import Image, ImageDraw
from app.services.chart_graphics import _frame, _partial, _smooth

ICONS = ('pin','warning','tick','cross','question','star','heart','trend-up','trend-down')
# For diagram boxes and explainers about software: what a box is, at a glance.
TECH = ('database','lock','shield','cloud','key','user','clock','server','layers','bolt','gear','chart','share','search','snowflake','globe','money','code')


def arc(cx,cy,rx,ry,start,end,count=48):
    return [(cx+rx*math.cos(math.radians(start+(end-start)*i/count)),cy+ry*math.sin(math.radians(start+(end-start)*i/count))) for i in range(count+1)]


def paths(kind):
    if kind == 'tick': return [[(.18,.52),(.4,.75),(.82,.25)]]
    if kind == 'cross': return [[(.24,.24),(.76,.76)],[(.76,.24),(.24,.76)]]
    if kind == 'warning': return [[(.5,.16),(.87,.8),(.13,.8),(.5,.16)],[(.5,.37),(.5,.57)],[(.5,.68),(.5,.69)]]
    if kind == 'question': return [arc(.5,.37,.2,.19,180,365)+[(.52,.61)],[(.5,.76),(.5,.77)]]
    if kind == 'pin': return [arc(.5,.38,.24,.24,150,390)+[(.5,.86),(.292,.5)],arc(.5,.38,.075,.075,0,360)]
    if kind == 'star':
        p=[(.5+(.36 if i%2==0 else .16)*math.cos(-math.pi/2+i*math.pi/5),.5+(.36 if i%2==0 else .16)*math.sin(-math.pi/2+i*math.pi/5)) for i in range(10)]
        return [p+[p[0]]]
    if kind == 'heart':
        p=[]
        for i in range(97):
            t=i*math.pi*2/96; p.append((.5+16*math.sin(t)**3*.021,.47-(13*math.cos(t)-5*math.cos(2*t)-2*math.cos(3*t)-math.cos(4*t))*.021))
        return [p]
    if kind in ('trend-up','trend-down'):
        p=[(.16,.74),(.4,.49),(.56,.6),(.84,.26)]
        arrow=[(.6,.26),(.84,.26),(.84,.51)]
        if kind=='trend-down': p=[(x,1-y) for x,y in p]; arrow=[(x,1-y) for x,y in arrow]
        return [p,arrow]
    raise ValueError('Choose a built-in icon.')


def _box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


def tech_paths(kind):
    if kind == 'database':
        return [arc(.5,.24,.3,.1,0,360), [(.2,.24),(.2,.76)], [(.8,.24),(.8,.76)], arc(.5,.5,.3,.1,0,180), arc(.5,.76,.3,.1,0,180)]
    if kind == 'lock':
        return [_box(.24,.46,.76,.86), [(.34,.46)] + arc(.5,.34,.16,.17,180,360) + [(.66,.46)], [(.5,.6),(.5,.72)]]
    if kind == 'shield':
        return [[(.5,.12),(.82,.24),(.82,.48),(.76,.64),(.64,.78),(.5,.88),(.36,.78),(.24,.64),(.18,.48),(.18,.24),(.5,.12)], [(.36,.5),(.46,.6),(.65,.4)]]
    if kind == 'cloud':
        return [arc(.3,.56,.16,.16,90,270) + arc(.5,.44,.2,.2,195,345) + arc(.72,.58,.14,.14,270,450) + [(.3,.72)]]
    if kind == 'key':
        return [arc(.3,.5,.14,.14,0,360), [(.44,.5),(.86,.5)], [(.72,.5),(.72,.64)], [(.82,.5),(.82,.6)]]
    if kind == 'user':
        return [arc(.5,.32,.14,.14,0,360), arc(.5,.86,.28,.3,180,360)]
    if kind == 'clock':
        return [arc(.5,.5,.34,.34,0,360), [(.5,.28),(.5,.5),(.66,.6)]]
    if kind == 'server':
        return [_box(.18,.18,.82,.46), _box(.18,.54,.82,.82), [(.3,.32),(.31,.32)], [(.3,.68),(.31,.68)], [(.5,.32),(.7,.32)], [(.5,.68),(.7,.68)]]
    if kind == 'layers':
        return [[(.5,.16),(.84,.34),(.5,.52),(.16,.34),(.5,.16)], [(.16,.5),(.5,.68),(.84,.5)], [(.16,.66),(.5,.84),(.84,.66)]]
    if kind == 'bolt':
        return [[(.58,.1),(.24,.56),(.5,.56),(.42,.9),(.76,.44),(.5,.44),(.58,.1)]]
    if kind == 'gear':
        teeth = []
        for k in range(8):
            a = math.radians(k * 45)
            for da, r in ((-14, .27), (-9, .36), (9, .36), (14, .27)):
                teeth.append((.5 + r * math.cos(a + math.radians(da)), .5 + r * math.sin(a + math.radians(da))))
        return [teeth + [teeth[0]], arc(.5,.5,.11,.11,0,360)]
    if kind == 'chart':
        return [[(.18,.16),(.18,.82),(.84,.82)], [(.34,.82),(.34,.58)], [(.52,.82),(.52,.4)], [(.7,.82),(.7,.24)]]
    if kind == 'share':
        return [arc(.72,.26,.1,.1,0,360), arc(.28,.5,.1,.1,0,360), arc(.72,.74,.1,.1,0,360), [(.37,.45),(.63,.31)], [(.37,.55),(.63,.69)]]
    if kind == 'search':
        return [arc(.44,.44,.24,.24,0,360), [(.61,.61),(.84,.84)]]
    if kind == 'snowflake':
        arms = []
        for k in range(6):
            a = math.radians(k * 60 - 90)
            tip = (.5 + .36 * math.cos(a), .5 + .36 * math.sin(a))
            arms.append([(.5,.5), tip])
            mid = (.5 + .22 * math.cos(a), .5 + .22 * math.sin(a))
            for side in (-1, 1):
                b = a + side * math.radians(40)
                arms.append([mid, (mid[0] + .1 * math.cos(b), mid[1] + .1 * math.sin(b))])
        return arms
    if kind == 'globe':
        return [arc(.5,.5,.34,.34,0,360), [(.16,.5),(.84,.5)], arc(.5,.5,.15,.34,0,360)]
    if kind == 'money':
        return [_box(.14,.3,.86,.7), arc(.5,.5,.1,.1,0,360), [(.24,.4),(.25,.4)], [(.75,.6),(.76,.6)]]
    if kind == 'code':
        return [[(.36,.3),(.16,.5),(.36,.7)], [(.64,.3),(.84,.5),(.64,.7)], [(.56,.22),(.44,.78)]]
    raise ValueError('Choose a built-in icon.')


def draw_icon(draw, kind, x, y, size, colour, stroke=None):
    """A line icon `size` across with its top left at (x, y), drawn whole."""
    stroke = stroke or max(2, round(size * .07))
    for shape in (tech_paths(kind) if kind in TECH else paths(kind)):
        points = [(round(x + u * size), round(y + v * size)) for u, v in shape]
        draw.line(points, fill=colour, width=stroke, joint='curve')
        r = stroke / 2
        for px, py in (points[0], points[-1]):
            draw.ellipse((px - r, py - r, px + r, py + r), fill=colour)


def _draw_icon(item,fmt,progress):
    graphic,_,_,(left,top,right,bottom),panel,main,accent=_frame(item,fmt)
    image=Image.new('RGBA',(fmt.width,fmt.height)); draw=ImageDraw.Draw(image)
    size=min(right-left,bottom-top); x=(left+right-size)/2; y=(top+bottom-size)/2
    if graphic.icon_badge:
        draw.ellipse((x+size*.02,y+size*.02,x+size*.98,y+size*.98),fill=panel or (24,27,32,220),outline=accent if graphic.style in ('documentary','bold-colour') else main,width=max(2,round(size*.025)))
    stroke=max(3,round(size*.065)); shapes=tech_paths(graphic.icon) if graphic.icon in TECH else paths(graphic.icon); count=len(shapes)
    for index,shape in enumerate(shapes):
        q=max(0,min(1,progress*count-index))
        if q<=0: continue
        points=[(round(x+u*size),round(y+v*size)) for u,v in shape]
        shown=_partial(points,q)
        if len(shown)>1:
            draw.line(shown,fill=main,width=stroke,joint='curve')
            r=stroke/2
            for px,py in (shown[0],shown[-1]): draw.ellipse((px-r,py-r,px+r,py+r),fill=main)
    return image


def render_icon(item,fmt,progress): return _smooth(_draw_icon,item,fmt,progress)
