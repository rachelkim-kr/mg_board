"""PC-only dashboard. Run: python server.py"""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import json, threading, webbrowser, os
from crawler import ROOT, run, save
HOST='127.0.0.1'; PORT=8765
lock=threading.Lock(); state={'running':False,'error':None}
def job():
 try: save(run(),ROOT/'local-data.json')
 except Exception as e: state['error']=str(e)[:200]
 finally:
  with lock: state['running']=False
class Handler(BaseHTTPRequestHandler):
 def allowed(self):
  return self.headers.get('Host')==f'{HOST}:{PORT}'
 def respond(self,body,kind='application/json',code=200):
  self.send_response(code); self.send_header('Content-Type',kind+'; charset=utf-8')
  self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
  self.send_header('Referrer-Policy','no-referrer'); self.end_headers(); self.wfile.write(body)
 def obj(self,obj,code=200): self.respond(json.dumps(obj,ensure_ascii=False).encode(),code=code)
 def do_GET(self):
  if not self.allowed(): return self.obj({'error':'Invalid host'},403)
  if self.path=='/api/status': return self.obj(state)
  files={'/':'index.html','/index.html':'index.html','/sources.json':'sources.json','/local-data.json':'local-data.json'}
  name=files.get(self.path)
  if not name or not (ROOT/name).is_file(): return self.obj({'error':'Not found'},404)
  self.respond((ROOT/name).read_bytes(),'text/html' if name.endswith('.html') else 'application/json')
 def do_POST(self):
  if not self.allowed() or self.headers.get('Origin')!=f'http://{HOST}:{PORT}' or self.headers.get('X-Board-Request')!='1': return self.obj({'error':'Forbidden'},403)
  if self.path!='/api/crawl': return self.obj({'error':'Not found'},404)
  with lock:
   if state['running']: return self.obj(state,409)
   state.update(running=True,error=None)
   threading.Thread(target=job,daemon=True).start()
  self.obj(state,202)
if __name__=='__main__':
 print(f'문경 게시판 모니터링: http://{HOST}:{PORT}')
 server=ThreadingHTTPServer((HOST,PORT),Handler)
 if not os.environ.get('NO_BROWSER'): threading.Timer(.5,lambda:webbrowser.open(f'http://{HOST}:{PORT}')).start()
 server.serve_forever()
