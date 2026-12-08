import sqlite3, time, threading, ssl, socket, urllib.request, urllib.error, json, csv, io, webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse
ROOT=Path(__file__).parent
SITES=['https://www.python.org','https://www.wikipedia.org','https://www.mozilla.org','https://www.iana.org','https://www.w3.org','https://www.nasa.gov','https://www.bbc.com','https://www.gnu.org','https://www.debian.org','https://www.kernel.org','https://www.cloudflare.com','https://www.openstreetmap.org']
lock=threading.Lock()
def db():
    c=sqlite3.connect(ROOT/'sentinel.db',timeout=20); c.row_factory=sqlite3.Row; return c
with db() as c:
    c.executescript('CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY, site TEXT, ts TEXT, code INTEGER, ms REAL, ok INTEGER, error TEXT, tls_days INTEGER); CREATE INDEX IF NOT EXISTS idx ON checks(site,id);')
def probe(site):
    start=time.monotonic(); code=0; error=''; days=None
    try:
        with urllib.request.urlopen(urllib.request.Request(site,headers={'User-Agent':'WebSentinel educational monitor/1.0'}),timeout=10) as r: code=r.status
    except urllib.error.HTTPError as e: code=e.code; error=str(e)
    except Exception as e: error=str(e)
    ms=round((time.monotonic()-start)*1000,1)
    try:
        host=urlparse(site).hostname
        with socket.create_connection((host,443),timeout=5) as raw:
            with ssl.create_default_context().wrap_socket(raw,server_hostname=host) as s:
                days=int((ssl.cert_time_to_seconds(s.getpeercert()['notAfter'])-time.time())/86400)
    except Exception: pass
    return (site,datetime.now(timezone.utc).isoformat(),code,ms,int(200<=code<400),error,days)
def cycle():
    if not lock.acquire(False): return
    try:
        with ThreadPoolExecutor(max_workers=6) as pool: rows=list(pool.map(probe,SITES))
        with db() as c: c.executemany('INSERT INTO checks(site,ts,code,ms,ok,error,tls_days) VALUES(?,?,?,?,?,?,?)',rows)
    finally: lock.release()
def loop():
    while True:
        try: cycle()
        except Exception as e: print(e)
        time.sleep(300)
def snapshot():
    with db() as c:
        rows=[dict(r) for r in c.execute('SELECT site,COUNT(*) samples,ROUND(AVG(ok)*100,2) uptime,ROUND(AVG(CASE WHEN ok=1 THEN ms END),1) avg_ms,SUM(1-ok) failures FROM checks GROUP BY site')]
        latest={r['site']:dict(r) for r in c.execute('SELECT * FROM checks WHERE id IN (SELECT MAX(id) FROM checks GROUP BY site)')}
        stats={r['site']:r for r in rows}
        sites=[dict(site=s,**{k:v for k,v in stats.get(s,{}).items() if k!='site'},latest=latest.get(s)) for s in SITES]
        hours=[dict(r) for r in c.execute("SELECT substr(ts,12,2) hour, ROUND(AVG(CASE WHEN ok=1 THEN ms END),1) latency, SUM(1-ok) failures FROM checks GROUP BY hour ORDER BY hour")]
        incidents=[dict(r) for r in c.execute('SELECT * FROM checks WHERE ok=0 AND NOT EXISTS (SELECT 1 FROM checks p WHERE p.id=(SELECT MAX(q.id) FROM checks q WHERE q.site=checks.site AND q.id<checks.id) AND p.ok=0) ORDER BY id DESC LIMIT 100')]
    return dict(sites=sites,hours=hours,incidents=incidents,running=lock.locked())
class Handler(BaseHTTPRequestHandler):
    def send(self,data,typ):
        self.send_response(200); self.send_header('Content-Type',typ); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path=='/': self.send((ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
        elif self.path=='/api': self.send(json.dumps(snapshot()).encode(),'application/json')
        elif self.path=='/report.csv':
            out=io.StringIO(); w=csv.writer(out); w.writerow(['site','UTC timestamp','HTTP code','response ms','success','error','TLS days'])
            with db() as c: w.writerows(c.execute('SELECT site,ts,code,ms,ok,error,tls_days FROM checks ORDER BY id'))
            self.send(out.getvalue().encode(),'text/csv')
        else: self.send_error(404)
    def do_POST(self):
        if self.path!='/check': self.send_error(404); return
        threading.Thread(target=cycle,daemon=True).start(); self.send(b'{}','application/json')
if __name__=='__main__':
    server=ThreadingHTTPServer(('127.0.0.1',8767),Handler)
    threading.Thread(target=loop,daemon=True).start(); webbrowser.open('http://127.0.0.1:8767'); server.serve_forever()
