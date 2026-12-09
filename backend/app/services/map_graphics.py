"""Natural Earth documentary maps on the same cached PNG/GPU path as other graphics."""
import json
import math
from functools import lru_cache
from PIL import Image,ImageDraw
from app.core.config import settings
from app.services.chart_graphics import _frame,_fit,_smooth,_partial,least

def projection(lon,lat):return (lon+180)/360,.5-math.log(math.tan(math.pi/4+math.radians(max(-85,min(85,lat)))/2))/(2*math.pi)

@lru_cache(maxsize=4)
def outlines(path,mtime):
    data=json.loads(path.read_text());answer=[]
    for feature in data['features']:
        geometry=feature.get('geometry') or {};kind=geometry.get('type');coords=geometry.get('coordinates') or []
        polygons=coords if kind=='MultiPolygon' else [coords] if kind=='Polygon' else []
        properties=feature.get('properties') or {};name=properties.get('ADMIN') or properties.get('name') or ''
        for polygon in polygons:
            for ring in polygon:
                if len(ring)<3:continue
                stride=max(1,len(ring)//700);points=[projection(float(lon),float(lat)) for lon,lat,*_ in ring[::stride]]
                if points[-1]!=points[0]:points.append(points[0])
                answer.append((name,points,(min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points))))
    return answer

def bounds(graphic,progress):
    region={'world':(-180,-60,180,80),'india':(66,5,99,38),'tamil-nadu':(75.8,7.5,81,14)}[graphic.map_region]
    lon0,lat0,lon1,lat1=region
    if graphic.map_region!='world':
        for place in graphic.map_places:
            lon0=min(lon0,place.lon-1);lon1=max(lon1,place.lon+1);lat0=min(lat0,place.lat-1);lat1=max(lat1,place.lat+1)
    x0,y1=projection(lon0,lat0);x1,y0=projection(lon1,lat1);target=(x0,y0,x1,y1)
    start_region=(66,5,99,38) if graphic.map_region=='tamil-nadu' else (-180,-60,180,80)
    a,b,c,d=start_region;u0,v1=projection(a,b);u1,v0=projection(c,d)
    q=min(1,progress/.58) if graphic.map_zoom else 1;q=1-(1-q)**3
    return tuple(a+(b-a)*q for a,b in zip((u0,v0,u1,v1),target))

def _draw_map(item,fmt,progress):
    graphic,image,draw,(left,top,right,bottom),_,main,accent=_frame(item,fmt)
    path=settings.data_dir/'maps'/'countries.geojson'
    if not path.is_file():raise ValueError('Install map outlines in Travel map first. This graphic never downloads data automatically.')
    country=outlines(path,path.stat().st_mtime_ns)
    states_path=path.with_name('states.geojson');states=outlines(states_path,states_path.stat().st_mtime_ns) if states_path.is_file() else []
    x0,y0,x1,y1=bounds(graphic,progress);pad=max(10,round(fmt.height*.035));plot=(left+pad,top+pad,right-pad,bottom-pad)
    scale=min((plot[2]-plot[0])/(x1-x0),(plot[3]-plot[1])/(y1-y0));cx=(plot[0]+plot[2])/2;cy=(plot[1]+plot[3])/2
    def xy(p):return (round(cx+(p[0]-(x0+x1)/2)*scale),round(cy+(p[1]-(y0+y1)/2)*scale))
    land=Image.new('RGBA',image.size);pen=ImageDraw.Draw(land)
    for name,points,box in country+states:
        if box[2]<x0 or box[0]>x1 or box[3]<y0 or box[1]>y1:continue
        pixels=[xy(p) for p in points];important=name in ('India','Tamil Nadu')
        pen.polygon(pixels,fill=(*main[:3],35 if important else 14))
        pen.line(pixels,fill=accent if name=='Tamil Nadu' and graphic.map_region=='tamil-nadu' else (*main[:3],220 if important else 100),width=max(1,round(fmt.height*(.002 if important else .001))))
    # Crop outlines and labels to the graphic itself, including when zoomed deeply into a region.
    positions=[xy(projection(p.lon,p.lat)) for p in graphic.map_places]
    if graphic.map_route and len(positions)>1:
        route=_partial(positions,max(0,min(1,(progress-.55)/.4)))
        if len(route)>1:pen.line(route,fill=accent,width=max(3,round(graphic.line_width*fmt.height)),joint='curve')
    size=max(18,least(fmt),round(item.size*fmt.height/1080));radius=max(5,round(fmt.height*.009))
    for index,(place,(x,y)) in enumerate(zip(graphic.map_places,positions)):
        q=max(0,min(1,(progress-.5-index*.035)/.18))
        if not q or not plot[0]<=x<=plot[2] or not plot[1]<=y<=plot[3]:continue
        r=max(1,round(radius*q));pen.ellipse((x-r,y-r,x+r,y+r),fill=main)
        room=max(20,min((right-left)*.38,plot[2]-plot[0]));font,box,label=_fit(pen,place.name,size,int(room),round(fmt.height*.08),max(18,least(fmt)))
        tw,th=box[2]-box[0],box[3]-box[1];tx=max(plot[0],min(plot[2]-tw,x+radius*2));ty=max(plot[1],min(plot[3]-th,y-th-radius*2 if index%2==0 else y+radius*2))
        pen.rounded_rectangle((tx-3,ty-2,tx+tw+3,ty+th+2),radius=3,fill=(16,20,27,220))
        pen.text((tx-box[0],ty-box[1]),label,font=font,fill=main)
    cropped=land.crop((left,top,right+1,bottom+1));image.alpha_composite(cropped,(left,top))
    return image


# The map as parts (sprite_parts), so the GPU engine lays it from sprites and draws no whole picture per state. The land
# (countries and states) is drawn once per zoom level, levels a quarter apart in scale (ZOOM_STEP): a state draws the
# level at or below its own scale, enlarged by at most that quarter and moved to its place ('scaled' clip). The route is
# the polyline drawn whole up to its last full corner, and the segment it is drawing cut where it has reached (a sweep
# about the tip); each place's dot and label is drawn once and moved. A level drawn at exactly a state's scale (the
# settled map, and a map without the zoom) lays as _draw_map draws it.
ZOOM_STEP = 1.25


def _view(graphic, fmt, progress):
    """Where the map is drawn for `progress`: its bounds, the plot box, the scale (pixels per projected unit) and the
    plot's centre."""
    from types import SimpleNamespace
    from app.services.chart_graphics import panel_box
    left, top, right, bottom = panel_box(SimpleNamespace(graphic=graphic), fmt)
    x0, y0, x1, y1 = bounds(graphic, progress)
    pad = max(10, round(fmt.height * .035)); plot = (left + pad, top + pad, right - pad, bottom - pad)
    scale = min((plot[2] - plot[0]) / (x1 - x0), (plot[3] - plot[1]) / (y1 - y0))
    return (x0, y0, x1, y1), plot, scale, ((plot[0] + plot[2]) / 2, (plot[1] + plot[3]) / 2)


def _level(graphic, fmt, scale):
    """The zoom level a state at `scale` draws from: its number and the progress whose view it is drawn at."""
    settled = _view(graphic, fmt, 1)[2]
    if scale >= settled * (1 - 1e-9):
        return 0, 1.0
    number = math.ceil(math.log(settled / scale) / math.log(ZOOM_STEP) - 1e-9)
    wanted = settled / ZOOM_STEP ** number
    low, high = 0.0, .58  # The view's scale grows with progress until the zoom settles at .58 (bounds).
    if _view(graphic, fmt, low)[2] >= wanted:
        return number, low
    for _ in range(48):
        middle = (low + high) / 2
        if _view(graphic, fmt, middle)[2] < wanted: low = middle
        else: high = middle
    return number, high


def _land(graphic, fmt, progress, main, accent):
    """Paints the countries and states as _draw_map does for the view at `progress`."""
    path = settings.data_dir / 'maps' / 'countries.geojson'
    if not path.is_file(): raise ValueError('Install map outlines in Travel map first. This graphic never downloads data automatically.')
    country = outlines(path, path.stat().st_mtime_ns)
    states_path = path.with_name('states.geojson'); states = outlines(states_path, states_path.stat().st_mtime_ns) if states_path.is_file() else []
    (x0, y0, x1, y1), _, scale, (cx, cy) = _view(graphic, fmt, progress)
    def xy(p): return (round(cx + (p[0] - (x0 + x1) / 2) * scale), round(cy + (p[1] - (y0 + y1) / 2) * scale))
    def paint(layer):
        pen = ImageDraw.Draw(layer)
        for name, points, box in country + states:
            if box[2] < x0 or box[0] > x1 or box[3] < y0 or box[1] > y1: continue
            pixels = [xy(p) for p in points]; important = name in ('India', 'Tamil Nadu')
            pen.polygon(pixels, fill=(*main[:3], 35 if important else 14))
            pen.line(pixels, fill=accent if name == 'Tamil Nadu' and graphic.map_region == 'tamil-nadu' else (*main[:3], 220 if important else 100), width=max(1, round(fmt.height * (.002 if important else .001))))
    return paint


def _map_parts(item, fmt, progress):
    graphic, image, _, (left, top, right, bottom), panel, main, accent = _frame(item, fmt)
    parts = []
    if panel:
        parts.append((('panel',), lambda layer: layer.alpha_composite(image), 1.0, 0, 0))
    (x0, y0, x1, y1), plot, scale, (cx, cy) = _view(graphic, fmt, progress)
    number, at = _level(graphic, fmt, scale)
    (u0, v0, u1, v1), _, drawn, _ = _view(graphic, fmt, at)
    k = scale / drawn
    # Where the level's pixel q lands: q·k + t (pixel numbers), so t + (1-k)/2 in edge coordinates.
    tx = cx * (1 - k) + ((u0 + u1) / 2 - (x0 + x1) / 2) * scale + (1 - k) / 2
    ty = cy * (1 - k) + ((v0 + v1) / 2 - (y0 + y1) / 2) * scale + (1 - k) / 2
    still = abs(k - 1) < 1e-9 and abs(tx) < 1e-6 and abs(ty) < 1e-6
    parts.append((('land', number, at), _land(graphic, fmt, at, main, accent), 1.0, 0, 0, None if still else ('scaled', k, tx, ty)))
    def xy(p): return (round(cx + (p[0] - (x0 + x1) / 2) * scale), round(cy + (p[1] - (y0 + y1) / 2) * scale))
    positions = [xy(projection(p.lon, p.lat)) for p in graphic.map_places]
    width = max(3, round(graphic.line_width * fmt.height))
    if graphic.map_route and len(positions) > 1:
        route = _partial(positions, max(0, min(1, (progress - .55) / .4)))
        if len(route) > 1:
            full = 0
            while full < len(route) and full < len(positions) and route[full] == positions[full]: full += 1
            def line(points):
                return lambda layer: ImageDraw.Draw(layer).line(points, fill=accent, width=width, joint='curve')
            if full == len(route):
                parts.append((('route', tuple(route)), line(route), 1.0, 0, 0))
            else:
                base, tip = route[:full], route[-1]
                if len(base) > 1:
                    parts.append((('route', tuple(base)), line(base), 1.0, 0, 0))
                # The segment being drawn, with the corner before it as a whole route draws it, cut across at the tip.
                segment = base[-2:] + [positions[full]]
                a, b = base[-1], positions[full]
                direction = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
                parts.append((('route', tuple(segment)), line(segment), 1.0, 0, 0, ('sweep', tip[0] + .5, tip[1] + .5, direction + 90, 180)))
    size = max(18, least(fmt), round(item.size * fmt.height / 1080)); radius = max(5, round(fmt.height * .009))
    home = fmt.width // 4 * 2, fmt.height // 4 * 2
    measure = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    for index, (place, (x, y)) in enumerate(zip(graphic.map_places, positions)):
        q = max(0, min(1, (progress - .5 - index * .035) / .18))
        if not q or not plot[0] <= x <= plot[2] or not plot[1] <= y <= plot[3]: continue
        # Each dot and label drawn once at a fixed spot and moved there, in whole pixels of the finished frame.
        r = max(1, round(radius * q))
        def dot(layer, r=r): ImageDraw.Draw(layer).ellipse((home[0] - r, home[1] - r, home[0] + r, home[1] + r), fill=main)
        parts.append((('dot', r), dot, 1.0, round((x - home[0]) / 2) * 2, round((y - home[1]) / 2) * 2))
        room = max(20, min((right - left) * .38, plot[2] - plot[0])); font, box, label = _fit(measure, place.name, size, int(room), round(fmt.height * .08), max(18, least(fmt)))
        tw, th = box[2] - box[0], box[3] - box[1]; tx_ = max(plot[0], min(plot[2] - tw, x + radius * 2)); ty_ = max(plot[1], min(plot[3] - th, y - th - radius * 2 if index % 2 == 0 else y + radius * 2))
        def tag(layer, font=font, box=box, label=label, tw=tw, th=th):
            pen = ImageDraw.Draw(layer)
            pen.rounded_rectangle((home[0] - 3, home[1] - 2, home[0] + tw + 3, home[1] + th + 2), radius=3, fill=(16, 20, 27, 220))
            pen.text((home[0] - box[0], home[1] - box[1]), label, font=font, fill=main)
        parts.append((('label', index, label, size), tag, 1.0, round((tx_ - home[0]) / 2) * 2, round((ty_ - home[1]) / 2) * 2))
    return parts


def crop_box(item, fmt):
    """What of the map shows (left, top, right, bottom; frame pixels): its own box, as render_map crops it."""
    from app.services.chart_graphics import panel_box
    left, top, right, bottom = panel_box(item, fmt)
    return left, top, right + 1, bottom + 1


def render_map(item, fmt, progress):
    """The CPU picture, from the same parts the engine lays (_map_parts), cut to the map's own box so the clean
    style's shadow cannot leak outside it."""
    from app.services.sprite_parts import smooth
    image = smooth(_map_parts, item, fmt, progress)
    result = Image.new('RGBA', image.size); result.alpha_composite(image.crop(crop_box(item, fmt)), crop_box(item, fmt)[:2])
    return result
