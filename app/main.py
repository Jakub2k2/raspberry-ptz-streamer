import socket
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from apscheduler.schedulers.background import BackgroundScheduler
from .settings import settings
from .stream import start_stream, stop_stream, status
from .ptz import recall_preset
from .scheduler import tick

app=FastAPI(title="Raspberry PTZ Streamer")
scheduler=BackgroundScheduler(timezone=settings.tz)

@app.on_event("startup")
def startup():
    scheduler.add_job(tick,"interval",seconds=15,max_instances=1,coalesce=True)
    scheduler.start(); tick()

@app.get("/health")
def health():
    camera=False
    try:
        with socket.create_connection((settings.camera_host,554),timeout=1): camera=True
    except OSError: pass
    return {"ok":True,"camera_rtsp_port":camera,"stream":status()}

@app.post("/api/stream/start")
def api_start(): start_stream(); return status()
@app.post("/api/stream/stop")
def api_stop(): stop_stream(); return status()
@app.post("/api/preset/{preset}")
def api_preset(preset:int):
    try: recall_preset(preset)
    except Exception as e: raise HTTPException(502,str(e))
    return {"ok":True,"preset":preset}

@app.get("/",response_class=HTMLResponse)
def home():
    s=status()
    return f"""<!doctype html><html><head><meta name=viewport content='width=device-width,initial-scale=1'><title>PTZ Streamer</title><style>body{{font-family:sans-serif;max-width:800px;margin:40px auto;padding:20px}}button{{font-size:20px;padding:14px;margin:6px}}</style></head><body><h1>Raspberry PTZ Streamer</h1><p>Stream: <b>{'LIVE' if s['running'] else 'STOPPED'}</b></p><button onclick="fetch('/api/stream/start',{{method:'POST'}}).then(()=>location.reload())">START</button><button onclick="fetch('/api/stream/stop',{{method:'POST'}}).then(()=>location.reload())">STOP</button><h2>Presety</h2><button onclick="fetch('/api/preset/1',{{method:'POST'}})">1</button><button onclick="fetch('/api/preset/2',{{method:'POST'}})">2</button><button onclick="fetch('/api/preset/3',{{method:'POST'}})">3</button><p><a href='/health'>Health</a></p></body></html>"""
