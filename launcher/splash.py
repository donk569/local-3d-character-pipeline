"""启动等待页：一个窗口先显示进度，就绪后自动跳到目标地址

由启动器在后台起一个临时本地服务（127.0.0.1:8198）：
    /            → 等待页（同源轮询 /ready，规避跨域）
    /ready?to=x  → {"ok":true/false}
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

_state = {"ready": False}
PORT = 8198

PAGE = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>正在启动…</title><style>
  html,body{height:100%;margin:0}
  body{background:#101114;color:#e6e8ec;display:flex;align-items:center;justify-content:center;
       font:14px/1.7 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;user-select:none}
  .box{text-align:center;max-width:420px;padding:0 24px}
  .ring{width:54px;height:54px;margin:0 auto 22px;border-radius:50%;
        border:3px solid #262a33;border-top-color:#5b9dff;animation:spin 900ms linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}
  h1{font-size:16px;font-weight:600;margin:0 0 8px}
  p{margin:0;color:#8b93a1;font-size:13px}
  .bar{height:3px;background:#21242a;border-radius:3px;overflow:hidden;margin-top:20px}
  .bar i{display:block;height:100%;width:35%;background:#5b9dff;animation:slide 1.6s ease-in-out infinite}
  @keyframes slide{0%{margin-left:-35%}100%{margin-left:100%}}
  .t{margin-top:16px;font-size:11.5px;color:#5a6172}
</style></head><body>
<div class="box">
  <div class="ring"></div>
  <h1>__TITLE__</h1>
  <p id="msg">__MSG__</p>
  <div class="bar"><i></i></div>
  <div class="t" id="t">已等待 0 秒</div>
  <a id="manual" href="#" style="display:none;margin-top:14px;padding:7px 16px;border-radius:8px;
     background:#5b9dff;color:#08121f;font-weight:600;text-decoration:none;font-size:12.5px">手动进入 →</a>
</div>
<script>
const to = new URLSearchParams(location.search).get('to') || 'http://127.0.0.1:8199/';
let sec = 0, fails = 0, done = false;
setInterval(()=>{ sec++; document.getElementById('t').textContent = '已等待 ' + sec + ' 秒'; }, 1000);

function enter(){
  if(done) return; done = true;
  document.title = '进入中…';
  location.href = to;                     // 同一窗口切换
  setTimeout(()=>{                        // 万一没跳走，给个可点的入口
    if(!done) return;
    const a = document.getElementById('manual');
    a.style.display = 'inline-block';
    a.href = to;
  }, 2500);
}

async function tick(){
  if(done) return;
  try{
    const r = await fetch('/ready', {cache:'no-store'});
    const j = await r.json();
    fails = 0;
    if(j.ok){ document.getElementById('msg').textContent = (j.msg||'就绪，正在进入…'); enter(); return; }
    if(j.msg) document.getElementById('msg').textContent = j.msg;
  }catch(e){
    fails++;
    // 等待服务（启动器）已经退出时，别无限转圈
    if(fails === 8){
      document.getElementById('msg').textContent = '启动器已结束，若服务已就绪请点下面按钮';
      document.getElementById('manual').style.display = 'inline-block';
      document.querySelector('.ring').style.animationPlayState = 'paused';
    }
  }
  setTimeout(tick, 700);
}
tick();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/ready":
            body = json.dumps({"ok": _state["ready"], "msg": _state.get("msg", "")}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        q = parse_qs(u.query)
        title = (q.get("title") or ["正在启动…"])[0]
        msg = (q.get("msg") or ["首次启动要加载模型，请稍候"])[0]
        html = PAGE.replace("__TITLE__", title).replace("__MSG__", msg).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)


def start(title, msg):
    """后台起等待页服务（端口由系统分配，避免多实例抢 8198），返回 (url, set_ready, stop)"""
    _state["ready"] = False
    _state["msg"] = msg

    class Server(ThreadingHTTPServer):
        allow_reuse_address = False      # 关键：不允许端口复用，防止旧实例残留把页面挂住

    srv = Server(("127.0.0.1", 0), Handler)   # 0 = 让系统挑空闲端口
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    from urllib.parse import urlencode
    qs = urlencode({"title": title, "msg": msg})
    url = f"http://127.0.0.1:{port}/?{qs}"

    def set_ready(v=True, m=""):
        _state["ready"] = v
        if m:
            _state["msg"] = m

    def stop():
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass

    return url, set_ready, stop
