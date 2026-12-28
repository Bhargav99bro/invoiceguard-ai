from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import json, base64, webbrowser
from threading import Timer
from .engine import analyze,load_document,load_demo_orders
ROOT=Path(__file__).resolve().parent.parent
class Server(BaseHTTPRequestHandler):
    def _reply(self,code,data,mime="application/json; charset=utf-8"):
        content=json.dumps(data,ensure_ascii=False).encode() if isinstance(data,(dict,list)) else data
        self.send_response(code);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(content)))
        self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'")
        self.end_headers(); self.wfile.write(content)
    def log_message(self,*args): pass
    def valid_host(self):
        port=self.server.server_address[1]
        return self.headers.get("Host","") in {f"localhost:{port}",f"127.0.0.1:{port}"}
    def do_GET(self):
        if not self.valid_host(): return self._reply(403,{"error":"Local host required"})
        path=urlparse(self.path).path
        if path=="/api/samples":
            return self._reply(200,json.loads((ROOT/"demo"/"samples.json").read_text(encoding="utf-8")))
        if path=="/api/orders": return self._reply(200,load_demo_orders())
        if path=="/api/benchmark":
            return self._reply(200,json.loads((ROOT/"docs"/"benchmark.json").read_text(encoding="utf-8")))
        assets={"/":"index.html","/style.css":"style.css","/app.js":"app.js"}
        if path not in assets:return self._reply(404,{"error":"Not found"})
        mime={".html":"text/html",".css":"text/css",".js":"application/javascript"}
        file=ROOT/"web"/assets[path]
        return self._reply(200,file.read_bytes(),mime[file.suffix]+"; charset=utf-8")
    def do_POST(self):
        if not self.valid_host(): return self._reply(403,{"error":"Local host required"})
        port=self.server.server_address[1]
        origin=self.headers.get("Origin")
        if origin and origin not in {f"http://localhost:{port}",f"http://127.0.0.1:{port}"}:
            return self._reply(403,{"error":"Cross-origin requests blocked"})
        try:
            length=int(self.headers.get("Content-Length","0"))
            if length<1 or length>3_000_000:return self._reply(413,{"error":"Request too large"})
            body=json.loads(self.rfile.read(length))
            if not isinstance(body,dict):raise ValueError("Expected a JSON object")
            path=urlparse(self.path).path
            if path=="/api/document":
                return self._reply(200,{"text":load_document(body["name"],base64.b64decode(body["content"],validate=True))})
            if path=="/api/analyze":
                orders=body.get("orders")
                return self._reply(200,analyze(body["text"],orders,body.get("mode","hybrid"),body.get("edits")))
            return self._reply(404,{"error":"Not found"})
        except (ValueError,TypeError,KeyError) as exc:
            return self._reply(400,{"error":str(exc)})
        except Exception:
            return self._reply(500,{"error":"Unexpected extraction error"})
def run(port=8767,open_browser=False):
    with ThreadingHTTPServer(("127.0.0.1",port),Server) as httpd:
        url=f"http://127.0.0.1:{port}"
        print(f"InvoiceGuard AI · {url}\nPress Ctrl+C to stop",flush=True)
        if open_browser:Timer(.8,lambda:webbrowser.open(url)).start()
        try:httpd.serve_forever()
        except KeyboardInterrupt:pass
