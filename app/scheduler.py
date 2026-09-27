import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .stream import start_stream, stop_stream
from .ptz import recall_preset
from .settings import settings

DAYS={"mon":0,"tue":1,"wed":2,"thu":3,"fri":4,"sat":5,"sun":6}
PATH=Path("/app/config/schedule.json")
_last=None

def _minutes(s):
    h,m=map(int,s.split(":")); return h*60+m

def tick():
    global _last
    now=datetime.now(ZoneInfo(settings.tz)); minute=now.hour*60+now.minute
    cfg=json.loads(PATH.read_text())
    active=None
    for e in cfg["events"]:
        if e.get("enabled") and DAYS[e["weekday"]]==now.weekday() and _minutes(e["start"]) <= minute < _minutes(e["end"]):
            active=e; break
    key=(now.date().isoformat(), active["name"] if active else None)
    if active:
        if _last != key:
            recall_preset(int(active.get("preset",settings.startup_preset)))
        start_stream()
    else:
        stop_stream()
    _last=key
