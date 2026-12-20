import json, math, bisect, itertools, unicodedata
from urllib.request import Request,urlopen
from urllib.parse import urlencode

def fetch(url, **params):
    req=Request(url+'?'+urlencode(params),headers={'User-Agent':'FogWindow/3.0 (student commute planner)'})
    with urlopen(req,timeout=12) as stream:
        return json.load(stream)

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

def route(raw):
    a,b=coords(raw,2)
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
