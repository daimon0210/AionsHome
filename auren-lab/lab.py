"""AurenHome text-only lab. Start this file; never import the upstream app."""
from __future__ import annotations
import argparse, asyncio, contextlib, hashlib, json, os, shutil, socket, sqlite3, stat, sys, time
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse

SOURCE = Path(__file__).resolve().parent
HOST, PORT = "127.0.0.1", 8767
UPSTREAM = "f35c9a50e1443ebea4a2031edbd0e338ad27ff39"

# This client can only send one fixed, fictional text request. No clipboard/history input.
PROMPT = "This is an isolated fictional text-only test. Without tools, answer exactly: Hello, paper moon."
DEV = "Return only plain text. Never use tools, read files, access devices or perform actions."
PAGE = r"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AurenHome · 隔离文字验证</title>
<style>body{max-width:52ch;margin:8vh auto;padding:0 1.2rem;font:18px system-ui;color:#153930;background:#f6f7ef}button{background:#204d3b;color:white;padding:.65em 1em;border:0;border-radius:.6em;font:inherit}pre{white-space:pre-wrap;background:white;padding:1.2em;border-radius:.7em}</style>
<h1>隔离文字验证</h1><p id="mode"></p><p>只发一条固定虚构文字，不接入聊天记录或设备。</p><button id="run" type="button">发送测试</button><pre id="out" aria-live="polite"></pre>
<script>
const btn=document.querySelector('#run'), out=document.querySelector('#out');
fetch('/health').then(r=>r.json()).then(x=>document.querySelector('#mode').textContent='运行模式：'+x.mode);
btn.onclick=async()=>{
 btn.disabled=true; out.textContent='';
 try {
  const r=await fetch('/api/smoke',{method:'POST',headers:{'Content-Type':'application/json','X-Lab-Intent':'synthetic'},body:'{}'});
  if(!r.ok) throw Error('HTTP '+r.status);
  const reader=r.body.getReader(), decoder=new TextDecoder();let buf='';
  while(true){const {done,value}=await reader.read();if(done)break;
   buf+=decoder.decode(value,{stream:true});let i;
   while((i=buf.indexOf('\n\n'))>=0){const frame=buf.slice(0,i);buf=buf.slice(i+2);
    if(frame.startsWith('data: ')){const e=JSON.parse(frame.slice(6));
     if(e.type==='text')out.textContent+=e.text;
     if(e.type==='done')out.textContent+='\n首段可见文字：'+e.first_text_ms+' ms；完成：'+e.elapsed_ms+' ms';
     if(e.type==='error')out.textContent+='\n未完成：'+e.code;}}}
 } catch(e){out.textContent='请求未完成。';} finally{btn.disabled=false;}
};
</script></html>"""

def fresh_child(root: Path, name: str) -> Path:
    target = root / name
    if target.is_symlink() or target.resolve() != target:
        raise ValueError("runtime_path_redirected")
    if target.exists():
        row = target.lstat()
        if stat.S_ISREG(row.st_mode) and row.st_nlink != 1:
            raise ValueError("shared_file_refused")
    return target

def create_state(root: Path, mode: str, model: str | None) -> tuple[Path,Path,Path]:
    if root.is_symlink() or root.resolve() != root.absolute():
        raise ValueError("state_root_redirected")
    root.mkdir(parents=True,exist_ok=True)
    profile=fresh_child(root,"codex-home")
    profile.mkdir(exist_ok=True)
    cfg=fresh_child(root,"lab-settings.json")
    db=fresh_child(root,"lab-chat.sqlite3")
    for suffix in ("-wal","-shm","-journal"):
        fresh_child(root,"lab-chat.sqlite3"+suffix)
    if cfg.exists():
        if json.loads(cfg.read_text(encoding="utf-8")).get("schema") != "auren-isolated-v1":
            raise ValueError("unexpected_config_refused")
    else:
        with cfg.open("x",encoding="utf-8") as f:
            json.dump({"schema":"auren-isolated-v1","bind":HOST,"port":PORT,"evidence":False,"device_features":False},f)
    with contextlib.closing(sqlite3.connect(db)) as c:
        aid=c.execute("PRAGMA application_id").fetchone()[0]
        if aid!=0x41555232 and (aid!=0 or c.execute("SELECT name FROM sqlite_master").fetchone()):
            raise ValueError("foreign_database_refused")
        with c:
            c.execute("PRAGMA application_id=0x41555232")
            c.execute("CREATE TABLE IF NOT EXISTS smoke_runs(id INTEGER PRIMARY KEY, mode TEXT, status TEXT, first_ms INTEGER, elapsed_ms INTEGER)")
    return cfg, db, profile

def aions_client():
    vendor=SOURCE/"upstream"
    pins=json.loads((vendor/"source-sha256.json").read_text(encoding="utf-8"))
    for name, value in pins.items():
        if hashlib.sha256((vendor/name).read_bytes()).hexdigest()!=value:
            raise ValueError("upstream_source_hash_mismatch")
    sys.path.insert(0,str(vendor))
    from codex_app_server import stream_codex_app_server
    return stream_codex_app_server

def codex_command(explicit: str | None) -> list[str]:
    path=explicit or shutil.which("codex.exe" if os.name=="nt" else "codex")
    cmd=[]
    if path:
        p=Path(path).resolve(strict=True)
        if os.name=="nt" and p.suffix.lower()!=".exe":
            raise ValueError("use_a_verified_codex_exe")
        cmd=[str(p)]
    elif os.name=="nt":
        # npm installation: node executes the official package entry; no cmd.exe.
        shim=shutil.which("codex.cmd")
        node=shutil.which("node.exe")
        if shim and node:
            js=Path(shim).resolve().parent/"node_modules"/"@openai"/"codex"/"bin"/"codex.js"
            if js.is_file():
                manifest=json.loads((js.parent.parent/"package.json").read_text(encoding="utf-8"))
                if manifest.get("name")=="@openai/codex":
                    cmd=[str(Path(node).resolve(strict=True)),str(js.resolve(strict=True))]
    if not cmd:
        raise ValueError("codex_not_found")
    return cmd

def lab_env(profile: Path) -> dict[str,str]:
    allowed={"PATH","PATHEXT","SYSTEMROOT","WINDIR","COMSPEC","TMP","TEMP","LANG","LC_ALL",
             "HTTPS_PROXY","HTTP_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR"}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    env["CODEX_HOME"]=str(profile)
    home=fresh_child(profile,"runtime-home");home.mkdir(exist_ok=True)
    local=fresh_child(home,"local");local.mkdir(exist_ok=True)
    env.update({"HOME":str(home),"USERPROFILE":str(home),"LOCALAPPDATA":str(local),"APPDATA":str(local),
                "XDG_CONFIG_HOME":str(home),"XDG_DATA_HOME":str(home),"XDG_CACHE_HOME":str(home)})
    return env

def event(*,event_type: str,**fields):
    return "data: "+json.dumps({"type":event_type,**fields},ensure_ascii=True)+"\n\n"

def make_app(root: Path, *, mode="stub", model=None, command=None, gate=None, evidence_query="paper moon", timeout=80, boot=None):
    cfg,db,profile=create_state(root, mode, model)
    from evidence import EvidenceGate, render_evidence
    gate=gate if gate is not None else EvidenceGate()
    bridge=aions_client() if command else None
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    lock=asyncio.Lock()
    startup_ms=round((time.perf_counter()-(boot or time.perf_counter()))*1000)
    cwd=fresh_child(root,"model-cwd");cwd.mkdir(exist_ok=True)

    @app.middleware("http")
    async def local_only(request, call_next):
        if request.headers.get("host") not in {f"{HOST}:{PORT}",HOST}:
            from fastapi.responses import PlainTextResponse
            return PlainTextResponse("loopback only",400)
        return await call_next(request)

    @app.get("/",response_class=HTMLResponse)
    async def page():
        return PAGE

    @app.get("/health")
    async def health():
        return {"mode":mode,"listen":f"{HOST}:{PORT}","upstream":UPSTREAM,"pid":os.getpid(),
                "config":str(cfg),"database":str(db),"app_init_ms":startup_ms}

    @app.post("/api/smoke")
    async def smoke(request: Request):
        if (request.headers.get("x-lab-intent")!="synthetic"
            or request.headers.get("origin") not in {None,f"http://{HOST}:{PORT}"}
            or request.headers.get("sec-fetch-site") not in {None,"same-origin"}):
            raise HTTPException(403)
        if request.headers.get("content-length") != "2" or await request.body() != b"{}":
            raise HTTPException(400,"only the fixed synthetic test is permitted")
        if lock.locked():
            raise HTTPException(409,"test already running")
        async def response():
            async with lock:
                start=time.perf_counter();first=None;status="closed"
                try:
                    result=await gate.retrieve(evidence_query)
                    evidence=render_evidence(result)
                    prompt=PROMPT + ("\n"+evidence if evidence else "")
                    finished=False;length=0
                    async with asyncio.timeout(timeout):
                        async def fake():
                            from types import SimpleNamespace
                            yield SimpleNamespace(kind="text_delta",text="Hello, paper moon. [offline stub]")
                            yield SimpleNamespace(kind="completed",text="")
                        source=(bridge(command,env=lab_env(profile),cwd=str(cwd),model=model,prompt=prompt,
                              image_paths=(),audio_paths=(),reasoning_summary="none",developer_instructions=DEV)
                              if bridge else fake())
                        async with contextlib.aclosing(source) as stream:
                            async for item in stream:
                                if item.kind=="text_delta" and item.text:
                                    length+=len(item.text)
                                    if length>3000:
                                        raise ValueError("output_limit")
                                    if first is None:
                                        first=round((time.perf_counter()-start)*1000)
                                    yield event(event_type="text",text=item.text)
                                elif item.kind=="completed":
                                    finished=True
                    if not finished or first is None:
                        raise ValueError("no_complete_text")
                    status="ok"
                    yield event(event_type="done",first_text_ms=first,elapsed_ms=round((time.perf_counter()-start)*1000),evidence=result.status)
                except TimeoutError:
                    status="timeout"
                    yield event(event_type="error",code="timeout")
                except Exception:
                    status="failed"
                    yield event(event_type="error",code="provider_failed")
                finally:
                    with contextlib.closing(sqlite3.connect(db)) as c, c:
                        c.execute("INSERT INTO smoke_runs(mode,status,first_ms,elapsed_ms) VALUES(?,?,?,?)",(mode,status,first,round((time.perf_counter()-start)*1000)))
        return StreamingResponse(response(),media_type="text/event-stream",headers={"Cache-Control":"no-store"})

    return app

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--codex-exe")
    p.add_argument("--model",choices=["gpt-6.2-sol","gpt-6.3-astra"])
    p.add_argument("--login",action="store_true",help="interactive lab-only authentication")
    args=p.parse_args()
    state=SOURCE.parent/"lab-state"
    if (args.model or args.login) and args.login and args.model:
        p.error("--login and --model are separate steps")
    if args.codex_exe and not (args.login or args.model):
        p.error("--codex-exe requires --login or --model")
    overrides=["--disable","shell_tool","--disable","apps","--disable","plugins","-c",'web_search="disabled"']
    if args.login:
        import subprocess
        _,_,profile=create_state(state,"codex",None)
        return subprocess.call([*codex_command(args.codex_exe),*overrides,"login"],env=lab_env(profile),cwd=str(state))
    t=time.perf_counter()
    import uvicorn
    sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    try:
        if os.name=="nt":
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        sock.bind((HOST,PORT)); sock.listen(16)
        argv=[*codex_command(args.codex_exe),*overrides,"app-server","--stdio"] if args.model else None
        app=make_app(state,mode="codex" if argv else "stub",model=args.model,command=argv,boot=t)
        print(f"Lab: http://{HOST}:{PORT}  mode={'codex' if argv else 'stub'}  pid={os.getpid()}",flush=True)
        uvicorn.Server(uvicorn.Config(app,host=HOST,port=PORT,access_log=False,timeout_graceful_shutdown=4)).run(sockets=[sock])
        return 0
    finally:
        sock.close()

if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (OSError,ValueError) as e:
        print("Lab stopped:",type(e).__name__,str(e) if isinstance(e,ValueError) else "loopback, executable or local file unavailable",file=sys.stderr)
        raise SystemExit(1)
