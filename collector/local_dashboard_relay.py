from __future__ import annotations
import json, logging, os, sys, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
APP = Path(os.environ['LOCALAPPDATA']) / 'CodexKindle'
CONFIG = json.loads((APP / 'local-dashboard-relay.json').read_text(encoding='utf-8-sig'))
LOG = APP / 'local-dashboard-relay.log'
logging.basicConfig(filename=LOG, level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
REPO = Path(r'E:\Kindel Codex\codex-kindle-dashboard-v2')
PIPELINE = Path(r'E:\Kindel Codex\codex-kindle-pipeline')
sys.path.insert(0, str(PIPELINE)); sys.path.insert(0, str(REPO))
from epd.bridge_credentials import read_bridge_credentials
import render
PATH = CONFIG['path']; WEBROOT = Path(CONFIG['webroot']) / PATH; OUTPUT = WEBROOT / 'dash.png'
WEBROOT.mkdir(parents=True, exist_ok=True)
ALLOWED = {'dash-loop.sh': REPO/'kindle'/'dash-loop.sh', 'dash-autostart.sh': REPO/'kindle'/'dash-autostart.sh', 'dash-autostart.env': WEBROOT/'dash-autostart.env'}
def refresh():
    script_url, token = read_bridge_credentials()
    url = script_url + ('&' if '?' in script_url else '?') + urllib.parse.urlencode({'token': token})
    request = urllib.request.Request(url, headers={'Cache-Control':'no-cache','User-Agent':'CodexKindleLocalRelay/1.0'})
    with urllib.request.urlopen(request, timeout=60) as response: data=json.loads(response.read().decode('utf-8'))
    if not isinstance(data,dict) or not data.get('ok',True): raise RuntimeError('Apps Script response invalid')
    tmp=OUTPUT.with_suffix('.tmp'); render.render(data,tmp)
    if not tmp.exists() or tmp.stat().st_size<1000: raise RuntimeError('Rendered image invalid')
    os.replace(tmp,OUTPUT); logging.info('dashboard refreshed (%d bytes)',OUTPUT.stat().st_size)
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path=urllib.parse.urlsplit(self.path).path
        item=OUTPUT if path=='/'+PATH+'/dash.png' else ALLOWED.get(path.rsplit('/',1)[-1]) if path.startswith('/'+PATH+'/') else None
        if item is None or not item.is_file(): self.send_error(404); return
        try:
            body=item.read_bytes(); self.send_response(200)
            self.send_header('Content-Type','image/png' if item.suffix=='.png' else 'text/plain; charset=utf-8')
            self.send_header('Content-Length',str(len(body))); self.send_header('Cache-Control','no-store, no-cache, must-revalidate')
            self.end_headers(); self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError): pass
    def log_message(self,fmt,*args): logging.info('http request served')
REFRESH_SECONDS = 60

def refresher():
    while True:
        started = time.monotonic()
        try: refresh()
        except Exception as exc: logging.exception('dashboard refresh failed: %s',type(exc).__name__)
        time.sleep(max(0.0, REFRESH_SECONDS - (time.monotonic() - started)))
try: refresh()
except Exception as exc: logging.exception('initial refresh failed: %s',type(exc).__name__)
threading.Thread(target=refresher,name='refresh',daemon=True).start()
server=ThreadingHTTPServer((CONFIG['bind'],int(CONFIG['port'])),Handler)
logging.info('relay serving on %s:%s',CONFIG['bind'],CONFIG['port']); server.serve_forever()
