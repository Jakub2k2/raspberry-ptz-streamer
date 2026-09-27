import json, threading
from pathlib import Path
from datetime import datetime, timezone
PATH=Path("/app/data/state.json")
LOCK=threading.Lock()

def load():
    with LOCK:
        if not PATH.exists(): return {"broadcasts":[]}
        return json.loads(PATH.read_text())

def save(data):
    with LOCK:
        PATH.parent.mkdir(parents=True,exist_ok=True)
        tmp=PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data,indent=2))
        tmp.replace(PATH)

def utcnow(): return datetime.now(timezone.utc).isoformat()
