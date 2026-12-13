"""Original line icons drawn in Pillow (stickers, and the tech set for diagram boxes); no downloaded assets or licences."""
import math
from PIL import Image, ImageDraw
from app.services.chart_graphics import _frame, _partial, _smooth

ICONS = ('pin','warning','tick','cross','question','star','heart','trend-up','trend-down','bag','tag','calendar','plate','record','headphones','quote','scoreboard','trophy')
# For diagram boxes and explainers about software: what a box is, at a glance.
TECH = ('database','lock','shield','cloud','key','user','clock','server','layers','bolt','gear','chart','share','search','snowflake','globe','money','code',
        'table','warehouse','stream','task','pipe','stage','bucket','queue','api','function','container','ai','dashboard','laptop','file','network','sync','firewall','mobile','mail',
        # Agentic AI.
        'agent','llm','tool','memory','vector-store','retrieval','mcp','guardrail','prompt','orchestrator','human-review','evaluation','embedding')


def arc(cx,cy,rx,ry,start,end,count=48):
    return [(cx+rx*math.cos(math.radians(start+(end-start)*i/count)),cy+ry*math.sin(math.radians(start+(end-start)*i/count))) for i in range(count+1)]


def paths(kind):
    if kind == 'bag':
        return [_box(.2,.33,.8,.82), arc(.5,.34,.14,.18,180,360)]
    if kind == 'tag':
        return [[(.16,.18),(.52,.18),(.86,.52),(.52,.86),(.16,.5),(.16,.18)], arc(.34,.34,.045,.045,0,360)]
    if kind == 'calendar':
        return [_box(.17,.24,.83,.8),[(.17,.42),(.83,.42)],[(.34,.15),(.34,.3)],[(.66,.15),(.66,.3)],[(.36,.59),(.46,.68),(.65,.51)]]
    if kind == 'plate':
        # A plate between a fork and a knife, so it reads as food rather than a target.
        return [arc(.52,.52,.19,.19,0,360),arc(.52,.52,.1,.1,0,360),
                [(.16,.3),(.16,.42)],[(.21,.3),(.21,.74)],[(.26,.3),(.26,.42)],[(.16,.42),(.26,.42)],
                [(.83,.74),(.83,.3),(.88,.38),(.88,.52),(.83,.54)]]
    if kind == 'record':
        return [arc(.5,.5,.35,.35,0,360),arc(.5,.5,.1,.1,0,360),arc(.5,.5,.24,.24,190,265),arc(.5,.5,.24,.24,10,85)]
    if kind == 'headphones':
        return [arc(.5,.51,.33,.34,180,360),_box(.17,.51,.31,.78),_box(.69,.51,.83,.78)]
    if kind == 'quote':
        # A speech bubble with two lines of words: something a customer said.
        return [[(.24,.2),(.76,.2)]+arc(.76,.31,.1,.11,270,360)+arc(.76,.55,.1,.11,0,90)+[(.46,.66),(.3,.82),(.32,.66),(.24,.66)]
                +arc(.24,.55,.1,.11,90,180)+arc(.24,.31,.1,.11,180,270)+[(.24,.2)],[(.32,.36),(.68,.36)],[(.32,.5),(.58,.5)]]
    if kind == 'scoreboard':
        return [_box(.13,.25,.87,.75),[(.5,.25),(.5,.75)],[(.26,.46),(.32,.4),(.32,.6)],_box(.62,.4,.74,.6)]
    if kind == 'trophy':
        return [[(.28,.2),(.72,.2)]+arc(.5,.39,.22,.21,0,180)+[(.28,.2)],[(.5,.6),(.5,.8)],[(.33,.8),(.67,.8)],[(.28,.26),(.14,.26),(.2,.44),(.3,.47)],[(.72,.26),(.86,.26),(.8,.44),(.7,.47)]]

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
    # Architecture: data objects, pipelines, compute, apps and networks.
    if kind == 'table':
        return [_box(.16,.2,.84,.8), [(.16,.38),(.84,.38)], [(.16,.59),(.84,.59)], [(.4,.2),(.4,.8)]]
    if kind == 'warehouse':  # Compute: a box of three bars with a bolt-like vent on top.
        return [_box(.16,.36,.84,.84), [(.16,.36),(.5,.16),(.84,.36)], [(.32,.84),(.32,.56)], [(.5,.84),(.5,.56)], [(.68,.84),(.68,.56)]]
    if kind == 'stream':  # Changes flowing: three waves.
        return [[(.14 + .72 * k / 24, y + .06 * math.sin(k / 24 * math.pi * 3)) for k in range(25)] for y in (.3, .5, .7)]
    if kind == 'task':  # A checklist page with a clock hand.
        return [_box(.2,.16,.7,.84), [(.3,.34),(.36,.4),(.46,.28)], [(.3,.56),(.36,.62),(.46,.5)], arc(.72,.7,.16,.16,0,360), [(.72,.62),(.72,.7),(.78,.74)]]
    if kind == 'pipe':  # A pipe with a flow arrow.
        return [[(.12,.38),(.7,.38)], [(.12,.62),(.7,.62)], arc(.7,.5,.05,.12,270,450), [(.76,.5),(.9,.5)], [(.82,.42),(.9,.5),(.82,.58)]]
    if kind == 'stage':  # A folder with an up arrow.
        return [[(.14,.28),(.38,.28),(.46,.36),(.86,.36),(.86,.8),(.14,.8),(.14,.28)], [(.5,.72),(.5,.48)], [(.41,.57),(.5,.48),(.59,.57)]]
    if kind == 'bucket':
        return [arc(.5,.26,.32,.08,0,360), [(.18,.26),(.28,.8)], [(.82,.26),(.72,.8)], arc(.5,.8,.22,.06,0,180)]
    if kind == 'queue':  # Messages in a row, moving right.
        return [_box(.1,.36,.3,.64), _box(.36,.36,.56,.64), _box(.62,.36,.82,.64), [(.86,.5),(.94,.5)], [(.89,.44),(.94,.5),(.89,.56)]]
    if kind == 'api':  # Braces around a dot.
        return [[(.34,.2),(.26,.24),(.26,.44),(.18,.5),(.26,.56),(.26,.76),(.34,.8)], [(.66,.2),(.74,.24),(.74,.44),(.82,.5),(.74,.56),(.74,.76),(.66,.8)], arc(.5,.5,.06,.06,0,360)]
    if kind == 'function':  # f(x) as a lambda-like stroke in a rounded box.
        return [_box(.16,.2,.84,.8), [(.36,.68),(.5,.32)], [(.44,.32),(.6,.32)], [(.5,.32),(.64,.68)]]
    if kind == 'container':  # A cube.
        return [[(.5,.14),(.84,.3),(.84,.7),(.5,.86),(.16,.7),(.16,.3),(.5,.14)], [(.16,.3),(.5,.46),(.84,.3)], [(.5,.46),(.5,.86)]]
    if kind == 'ai':  # A spark: a four-point star with a small one.
        big = [(.42,.16),(.5,.42),(.76,.5),(.5,.58),(.42,.84),(.34,.58),(.08,.5),(.34,.42),(.42,.16)]
        return [big, [(.76,.14),(.79,.24),(.88,.27),(.79,.3),(.76,.4),(.73,.3),(.64,.27),(.73,.24),(.76,.14)]]
    if kind == 'dashboard':
        return [_box(.12,.18,.88,.82), [(.12,.34),(.88,.34)], [(.24,.72),(.24,.56)], [(.36,.72),(.36,.46)], [(.48,.72),(.48,.6)], arc(.7,.6,.1,.1,0,360)]
    if kind == 'laptop':
        return [_box(.22,.24,.78,.64), [(.1,.76),(.9,.76),(.84,.64),(.16,.64),(.1,.76)]]
    if kind == 'file':
        return [[(.26,.12),(.6,.12),(.76,.28),(.76,.88),(.26,.88),(.26,.12)], [(.6,.12),(.6,.28),(.76,.28)], [(.36,.48),(.66,.48)], [(.36,.62),(.66,.62)], [(.36,.76),(.56,.76)]]
    if kind == 'network':  # A hub and three connected nodes.
        return [arc(.5,.5,.09,.09,0,360), arc(.2,.24,.08,.08,0,360), arc(.8,.24,.08,.08,0,360), arc(.5,.86,.08,.08,0,360),
                [(.27,.29),(.43,.44)], [(.73,.29),(.57,.44)], [(.5,.59),(.5,.78)]]
    if kind == 'sync':  # Two arrows in a circle (replication).
        return [arc(.5,.5,.3,.3,200,340), [(.74,.3),(.78,.4),(.68,.42)], arc(.5,.5,.3,.3,20,160), [(.26,.7),(.22,.6),(.32,.58)]]
    if kind == 'firewall':  # A brick wall.
        return [_box(.14,.22,.86,.78), [(.14,.41),(.86,.41)], [(.14,.6),(.86,.6)], [(.5,.22),(.5,.41)], [(.32,.41),(.32,.6)], [(.68,.41),(.68,.6)], [(.5,.6),(.5,.78)]]
    if kind == 'mobile':
        return [_box(.32,.12,.68,.88), [(.46,.78),(.54,.78)]]
    if kind == 'mail':
        return [_box(.14,.26,.86,.74), [(.14,.26),(.5,.54),(.86,.26)]]
    if kind == 'agent':  # A robot head with an antenna.
        return [_box(.22,.32,.78,.8), [(.5,.32),(.5,.2)], arc(.5,.15,.05,.05,0,360), [(.38,.52),(.39,.52)], [(.61,.52),(.62,.52)], [(.4,.66),(.6,.66)],
                [(.22,.5),(.14,.5),(.14,.62)], [(.78,.5),(.86,.5),(.86,.62)]]
    if kind == 'llm':  # A small neural network: three layers of nodes.
        ins, mid, out = [(.18,.34),(.18,.66)], [(.5,.2),(.5,.5),(.5,.8)], [(.82,.34),(.82,.66)]
        lines = [[a, b] for a in ins for b in mid] + [[b, c] for b in mid for c in out]
        return lines + [arc(x,y,.05,.05,0,360) for x, y in ins + mid + out]
    if kind == 'tool':  # A wrench.
        return [arc(.32,.32,.18,.18,255,555) , [(.27,.15),(.3,.3),(.15,.27)], [(.42,.47),(.78,.84)], [(.47,.42),(.84,.78)], [(.78,.84),(.84,.78)]]
    if kind == 'memory':  # A chip with pins.
        pins = [[(x,.14),(x,.26)] for x in (.36,.5,.64)] + [[(x,.74),(x,.86)] for x in (.36,.5,.64)] + \
               [[(.14,y),(.26,y)] for y in (.36,.5,.64)] + [[(.74,y),(.86,y)] for y in (.36,.5,.64)]
        return [_box(.26,.26,.74,.74), _box(.39,.39,.61,.61)] + pins
    if kind == 'vector-store':  # A database holding arrows (vectors).
        return [arc(.5,.22,.3,.09,0,360), [(.2,.22),(.2,.78)], [(.8,.22),(.8,.78)], arc(.5,.78,.3,.09,0,180),
                [(.34,.66),(.6,.42)], [(.5,.42),(.6,.42),(.6,.52)], [(.34,.66),(.66,.66)]]
    if kind == 'retrieval':  # A page under a magnifier (RAG).
        return [[(.14,.1),(.44,.1),(.56,.22),(.56,.5)], [(.14,.1),(.14,.84),(.4,.84)], [(.24,.34),(.44,.34)], [(.24,.48),(.38,.48)],
                arc(.62,.64,.16,.16,0,360), [(.74,.76),(.88,.9)]]
    if kind == 'mcp':  # A plug: a tool or data source plugged into the model.
        return [[(.4,.1),(.4,.3)], [(.6,.1),(.6,.3)], [(.26,.3),(.74,.3),(.74,.5),(.6,.66),(.4,.66),(.26,.5),(.26,.3)], [(.5,.66),(.5,.9)]]
    if kind == 'guardrail':  # A railing.
        return [[(.2,.2),(.2,.84)], [(.8,.2),(.8,.84)], [(.5,.3),(.5,.84)], [(.1,.34),(.9,.34)], [(.1,.58),(.9,.58)], [(.1,.84),(.9,.84)]]
    if kind == 'prompt':  # A window with a typing prompt.
        return [_box(.12,.2,.88,.8), [(.12,.32),(.88,.32)], [(.26,.46),(.38,.56),(.26,.66)], [(.46,.68),(.66,.68)]]
    if kind == 'orchestrator':  # One box handing work to three.
        return [_box(.36,.12,.64,.34), [(.5,.34),(.5,.5)], [(.2,.5),(.8,.5)], [(.2,.5),(.2,.64)], [(.5,.5),(.5,.64)], [(.8,.5),(.8,.64)],
                _box(.1,.64,.3,.84), _box(.4,.64,.6,.84), _box(.7,.64,.9,.84)]
    if kind == 'human-review':  # A person and a tick (human in the loop).
        return [arc(.38,.32,.13,.13,0,360), arc(.38,.86,.26,.3,180,360), [(.62,.5),(.71,.6),(.88,.38)]]
    if kind == 'evaluation':  # A gauge.
        return [arc(.5,.66,.36,.36,180,360), [(.14,.66),(.86,.66)], [(.5,.66),(.7,.42)], [(.5,.3),(.5,.36)], [(.24,.4),(.28,.44)], [(.76,.4),(.72,.44)]]
    if kind == 'embedding':  # Words become a column of numbers.
        return [[(.1,.3),(.4,.3)], [(.1,.5),(.34,.5)], [(.1,.7),(.38,.7)], [(.46,.5),(.56,.5)], [(.52,.44),(.58,.5),(.52,.56)],
                [(.7,.14),(.64,.14),(.64,.86),(.7,.86)], [(.84,.14),(.9,.14),(.9,.86),(.84,.86)], [(.77,.3),(.78,.3)], [(.77,.5),(.78,.5)], [(.77,.7),(.78,.7)]]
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
