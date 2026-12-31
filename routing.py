import json, math, bisect, itertools, unicodedata, time, threading
from collections import OrderedDict
from urllib.request import Request,urlopen
from urllib.parse import urlencode

CACHE_TTL_SECONDS = 900
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_CACHE_BYTES = 8 * 1024 * 1024
MAX_CACHE_ENTRIES = 32
_cache = OrderedDict()
_cache_bytes = 0
_cache_lock = threading.Lock()

def fetch(url, **params):
    global _cache_bytes
    target = url + '?' + urlencode(params)
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(target)
        if cached is not None:
            expires, payload = cached
            if expires > now:
                _cache.move_to_end(target)
                return json.loads(payload)
            _cache_bytes -= len(payload)
            del _cache[target]

    req=Request(target,headers={'User-Agent':'FogWindow/3.0 (student commute planner)'})
    with urlopen(req,timeout=12) as stream:
        payload = stream.read(MAX_RESPONSE_BYTES + 1)
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError('Upstream response is too large.')
    data = json.loads(payload)

    if len(payload) <= MAX_CACHE_BYTES:
        with _cache_lock:
            previous = _cache.pop(target, None)
            if previous is not None:
                _cache_bytes -= len(previous[1])
            while _cache and (_cache_bytes + len(payload) > MAX_CACHE_BYTES
                              or len(_cache) >= MAX_CACHE_ENTRIES):
                _, (_, evicted) = _cache.popitem(last=False)
                _cache_bytes -= len(evicted)
            _cache[target] = (time.monotonic() + CACHE_TTL_SECONDS, payload)
            _cache_bytes += len(payload)
    return data

def _place_key(value):
    value=unicodedata.normalize('NFKD',str(value or '').casefold())
    return ' '.join(''.join(ch for ch in value if not unicodedata.combining(ch)).split())

def places(name):
    if not 2<=len(name)<=70:
        return []
    data=fetch('https://geocoding-api.open-meteo.com/v1/search',name=name,countryCode='IN',count=10)
    results=[p for p in data.get('results',[])
             if p.get('country_code')=='IN' and p.get('feature_code','').startswith(('PPL','ADM'))]
    exact=[p for p in results if ' '.join(str(p.get('name','')).casefold().split())==' '.join(name.casefold().split())]
    if not exact:
        exact=[p for p in results if _place_key(p.get('name'))==_place_key(name)]
    if exact:
        results=exact
    places=[]
    seen=set()
    for p in results:
        label=', '.join(filter(None,[p.get('name'),p.get('admin2'),p.get('admin1')]))
        coords=[p['longitude'],p['latitude']]
        key=(label,round(coords[0],5),round(coords[1],5))
        if key not in seen:
            seen.add(key)
            places.append(dict(label=label,coords=coords))
    return places

def coords(raw,n):
    if len(raw)>650:
        raise ValueError
    pts=[tuple(map(float,p.split(','))) for p in raw.split(';')]
    if len(pts)!=n or not all(67<=x<=98 and 6<=y<=38 for x,y in pts):
        raise ValueError
    return pts

def _great_circle_km(a, b):
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlon, dlat = lon2 - lon1, lat2 - lat1
    h = (math.sin(dlat / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2)
    return 12742 * math.asin(math.sqrt(min(1.0, h)))

def route(raw):
    a,b=coords(raw,2)
    if _great_circle_km(a, b) > 660:
        raise ValueError('Route endpoints are too far apart.')
    path=';'.join(f'{x:.6f},{y:.6f}' for x,y in [a,b])
    d=fetch('https://router.project-osrm.org/route/v1/driving/'+path,overview='full',geometries='geojson',annotations='duration')
    if any(p['distance']>5000 for p in d['waypoints']):
        raise ValueError
    r=d['routes'][0]
    c=r['geometry']['coordinates']
    t=list(itertools.accumulate(r['legs'][0]['annotation']['duration'],initial=0))
    if len(t)!=len(c) or not 5000<=r['distance']<=650000 or t[-1]<=0:
        raise ValueError
    def at(f):
        target=t[-1]*f
        i=min(len(t)-1,max(1,bisect.bisect_left(t,target)))
        frac=(target-t[i-1])/(t[i]-t[i-1] or 1)
        return [round(x+(y-x)*frac,6) for x,y in zip(c[i-1],c[i])]
    bounds=[at(i/8) for i in range(9)]
    idx=[bisect.bisect_left(t,t[-1]*i/8) for i in range(9)]
    segments=[[bounds[i]]+c[idx[i]:idx[i+1]:max(1,len(c)//1600)]+[bounds[i+1]] for i in range(8)]
    return dict(km=round(r['distance']/1000,1),minutes=math.ceil(r['duration']/60),
                segments=segments,points=[at((i+.5)/8) for i in range(8)])
