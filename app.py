import routing
import json, math, threading, time
from http.client import HTTPException
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qsl

IST = timezone(timedelta(hours=5, minutes=30))
CITIES = {'Pune':(18.52,73.86),'Phaltan':(17.99,74.43),'Delhi':(28.61,77.21),
          'Lucknow':(26.85,80.95),'Jaipur':(26.91,75.79),'Chandigarh':(30.73,76.78)}
PAGE = Path(__file__).with_name('city.html').read_text(encoding='utf8').replace(
    '<!--cities-->', ''.join(f'<option>{name}</option>' for name in CITIES))

def response(status, data):
    html = isinstance(data,str)
    return dict(statusCode=status, headers={
        'Content-Type':('text/html' if html else 'application/json')+'; charset=utf-8',
        'Cache-Control':'no-store',
        'X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
    }, body=data if html else json.dumps(data))


# This is a best-effort per-warm-instance limit. Use API Gateway or AWS WAF
# for a shared limit across Lambda instances.
RATE_LIMIT = 20
RATE_WINDOW_SECONDS = 60
RATE_MAX_CLIENTS = 4096
_rate_lock = threading.Lock()
_rate_buckets = {}

def allowed(event):
    request_context = event.get('requestContext') or {}
    client_ip = (request_context.get('http') or {}).get('sourceIp')
    if not client_ip:
        client_ip = (request_context.get('identity') or {}).get('sourceIp')
    client_ip = client_ip or 'local'
    window = int(time.monotonic() // RATE_WINDOW_SECONDS)
    with _rate_lock:
        expired = [ip for ip, (seen_window, _) in _rate_buckets.items()
                   if seen_window != window]
        for ip in expired:
            del _rate_buckets[ip]
        bucket = _rate_buckets.get(client_ip)
        if bucket is None:
            if len(_rate_buckets) >= RATE_MAX_CLIENTS:
                return False
            bucket = (window, 0)
        count = bucket[1] + 1
        _rate_buckets[client_ip] = (window, count)
        return count <= RATE_LIMIT

ROUTES=json.loads(Path(__file__).with_name('routes.json').read_text())
HOME=Path(__file__).with_name('index.html').read_text(encoding='utf8')
PLANNER=Path(__file__).with_name('planner.html').read_text(encoding='utf8')
style=Path(__file__).with_name('dashboard.css').read_text(encoding='utf8')
HOME=HOME.replace('/*DASHBOARD*/',style)
PLANNER=PLANNER.replace('/*DASHBOARD*/',style)
def journey(routes=ROUTES):
    points=[p for route in routes for p in route['points']]
    params=urlencode(dict(latitude=','.join(str(p[1]) for p in points),longitude=','.join(str(p[0]) for p in points),hourly='visibility',timezone='Asia/Kolkata',forecast_days=4))
    try:
        data=routing.fetch('https://api.open-meteo.com/v1/forecast', **dict(parse_qsl(params)))
        if len(data)!=len(points):
            raise ValueError
        forecasts=[]
        for loc in data:
            if loc['hourly_units']['visibility']!='m' or loc['utc_offset_seconds']!=19800:
                raise ValueError
            hourly=loc['hourly']
            forecasts.append({t:v for t,v in zip(hourly['time'],hourly['visibility'],strict=True)
                              if type(v) in (int,float) and math.isfinite(v) and v>=0})
        return response(200,dict(routes=routes,forecasts=forecasts,fetched=datetime.now(IST).isoformat()))
    except (OSError,HTTPException,TypeError,ValueError,KeyError):
        return response(502,dict(error='Forecast service unavailable. Please retry.'))

def handler(event, context):
    path = event.get('rawPath','/')
    query=event.get('queryStringParameters') or {}
    if path in ('/places','/road','/weather','/journey','/forecast') and not allowed(event):
        return response(429,{'error':'Too many requests. Try again shortly.'})
    if path=='/': return response(200,PLANNER)
    if path=='/demo': return response(200,HOME)
    try:
        if path=='/places': return response(200,routing.places(query.get('q','').strip()))
        if path=='/road': return response(200,routing.route(query.get('points','')))
        if path=='/weather': return journey([{'points':routing.coords(query.get('points',''),8)}])
    except (ValueError,TypeError,KeyError,IndexError,OSError,HTTPException,OverflowError):
        return response(422,{'error':'Location or road data unavailable.'})
    if path == '/journey': return journey()
    if path == '/city':
        return response(200,PAGE)
    if path != '/forecast':
        return response(404,{})
    query = event.get('queryStringParameters') or {}
    city = query.get('city')
    if city not in CITIES:
        return response(400,{'error':'Choose a listed city.'})
    lat,lon = CITIES[city]
    params = urlencode(dict(latitude=lat,longitude=lon,hourly='visibility',timezone='Asia/Kolkata',forecast_days=4))
    try:
        data = routing.fetch('https://api.open-meteo.com/v1/forecast', **dict(parse_qsl(params)))
        if data['hourly_units']['visibility']!='m' or data['utc_offset_seconds']!=19800:
            raise ValueError
        now = datetime.now(IST)
        hourly = data['hourly']
        values = {}
        for stamp,m in zip(hourly['time'],hourly['visibility'],strict=True):
            t = datetime.strptime(stamp,'%Y-%m-%dT%H:%M').replace(tzinfo=IST)
            if t>=now and t.minute==0 and type(m) in (int,float) and math.isfinite(m) and m>=0:
                values[t]=m
    except (OSError,HTTPException,ValueError,KeyError,TypeError,OverflowError):
        return response(502,{'error':'Forecast unavailable. Check your connection and retry.'})
    windows = {}
    for start,base in values.items():
        rows = []
        for i in range(3):
            hour = start+timedelta(hours=i)
            if hour in values:
                delta = values[hour]-base
                rows.append(dict(time=hour.isoformat(timespec='minutes'),m=values[hour],delta=delta,
                    trend='Similar' if abs(delta)<=100 else 'Higher' if delta>0 else 'Lower'))
        windows[rows[0]['time']]=rows
    if not windows:
        return response(503,{'error':'No upcoming visibility forecasts for this city. Try another city.'})
    return response(200,dict(city=city,fetched=now.isoformat(),windows=windows))

if __name__=='__main__':
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    class Local(BaseHTTPRequestHandler):
        def do_GET(self):
            url=urlsplit(self.path)
            result=handler(dict(rawPath=url.path,queryStringParameters=dict(parse_qsl(url.query))),None)
            self.send_response(result['statusCode'])
            for key,value in result['headers'].items():
                self.send_header(key,value)
            self.end_headers()
            self.wfile.write(result['body'].encode())
    print('Open http://127.0.0.1:8080',flush=True)
    ThreadingHTTPServer(('127.0.0.1',8080),Local).serve_forever()
