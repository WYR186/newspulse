import os, json, csv, io
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional

import psycopg2
import psutil
import requests
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from redis import Redis
from rq import Queue
from dateutil import tz

DB_HOST = os.getenv("DB_HOST", "db")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "admin")
DB_PASS = os.getenv("DB_PASS", "password")
DB_NAME = os.getenv("DB_NAME", "newspulse")

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://host.docker.internal:1234/v1").rstrip("/")

app = FastAPI(title="NewsPulse Dev Console")
app.mount("/static", StaticFiles(directory="static"), name="static")

def conn():
    return psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)

def utc_now():
    return datetime.now(timezone.utc)

def get_local_user(cur) -> int:
    cur.execute("SELECT user_id FROM users WHERE handle='local' LIMIT 1;")
    return int(cur.fetchone()[0])

@app.get("/")
def root():
    return FileResponse("static/index.html")

# -------- Health (6) --------
@app.get("/api/health")
def health():
    out = {"time_utc": utc_now().isoformat(), "db": {}, "lm_studio": {}, "rss": {}}
    # DB
    try:
        c = conn(); cur = c.cursor()
        cur.execute("SELECT 1;")
        out["db"] = {"ok": True}
        cur.close(); c.close()
    except Exception as e:
        out["db"] = {"ok": False, "error": str(e)}

    # LM Studio
    try:
        r = requests.get(f"{LLM_BASE_URL}/models", timeout=5)
        out["lm_studio"] = {"ok": r.status_code == 200, "status": r.status_code}
    except Exception as e:
        out["lm_studio"] = {"ok": False, "error": str(e)}

    # RSS quick check (from sources)
    try:
        c = conn(); cur = c.cursor()
        cur.execute("SELECT url FROM sources WHERE enabled=TRUE ORDER BY source_id LIMIT 1;")
        row = cur.fetchone()
        cur.close(); c.close()
        if row:
            url = row[0]
            rr = requests.get(url, timeout=8)
            out["rss"] = {"ok": rr.status_code == 200, "status": rr.status_code, "sample_url": url}
        else:
            out["rss"] = {"ok": True, "note": "no enabled sources"}
    except Exception as e:
        out["rss"] = {"ok": False, "error": str(e)}

    return out

# -------- System Resources (Real-time monitoring) --------
@app.get("/api/system/resources")
def system_resources():
    try:
        # CPU usage (%)
        cpu_percent = psutil.cpu_percent(interval=0.1)
        cpu_count = psutil.cpu_count()
        
        # Memory usage
        mem = psutil.virtual_memory()
        mem_percent = mem.percent
        mem_used_gb = mem.used / (1024**3)
        mem_total_gb = mem.total / (1024**3)
        
        # Temperature (if available)
        temp_c = None
        try:
            temps = psutil.sensors_temperatures()
            if temps:
                # Try to get CPU temperature from common sources
                if 'coretemp' in temps:
                    temp_c = temps['coretemp'][0].current
                elif 'k10temp' in temps:
                    temp_c = temps['k10temp'][0].current
                elif temps:
                    # Fallback: get first available temperature
                    first_sensor = list(temps.values())[0]
                    if first_sensor:
                        temp_c = first_sensor[0].current
        except Exception:
            temp_c = None
        
        # Disk usage (root partition)
        disk = psutil.disk_usage('/')
        disk_percent = disk.percent
        disk_used_gb = disk.used / (1024**3)
        disk_total_gb = disk.total / (1024**3)
        
        return {
            "cpu": {
                "percent": round(cpu_percent, 1),
                "count": cpu_count,
                "status": "good" if cpu_percent < 50 else "warning" if cpu_percent < 80 else "critical"
            },
            "memory": {
                "percent": round(mem_percent, 1),
                "used_gb": round(mem_used_gb, 2),
                "total_gb": round(mem_total_gb, 2),
                "status": "good" if mem_percent < 50 else "warning" if mem_percent < 80 else "critical"
            },
            "temperature": {
                "celsius": round(temp_c, 1) if temp_c else None,
                "status": "good" if temp_c and temp_c < 60 else "warning" if temp_c and temp_c < 80 else "critical" if temp_c else "unknown"
            },
            "disk": {
                "percent": round(disk_percent, 1),
                "used_gb": round(disk_used_gb, 2),
                "total_gb": round(disk_total_gb, 2),
                "status": "good" if disk_percent < 70 else "warning" if disk_percent < 90 else "critical"
            }
        }
    except Exception as e:
        return {"error": str(e), "cpu": None, "memory": None, "temperature": None, "disk": None}

# -------- Dashboard Stats (aggregate endpoint) --------
@app.get("/api/stats/dashboard")
def stats_dashboard():
    c = conn(); cur = c.cursor()
    uid = get_local_user(cur)
    
    # Success rate & avg duration (last 24h)
    cur.execute("""
      SELECT COUNT(*) as total, 
             SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) as success,
             AVG(EXTRACT(EPOCH FROM (finished_at - started_at))) as avg_sec
      FROM runs 
      WHERE started_at > NOW() - interval '24 hours'
    """)
    r = cur.fetchone()
    total_runs = r[0] or 0
    success_runs = r[1] or 0
    avg_sec = float(r[2]) if r[2] else 0
    success_rate = (success_runs / total_runs * 100) if total_runs > 0 else 0
    
    # Today's new events
    cur.execute("""
      SELECT COUNT(*) FROM events 
      WHERE DATE(last_seen_utc AT TIME ZONE 'UTC') = CURRENT_DATE
    """)
    today_events = int(cur.fetchone()[0])
    
    # Sources health
    cur.execute("""
      SELECT source_id, name, enabled, last_ok_at, last_error, weight
      FROM sources ORDER BY source_id
    """)
    sources = []
    for r in cur.fetchall():
        now = utc_now()
        last_ok = r[3]
        if last_ok:
            # Ensure both timestamps are timezone-aware for comparison
            last_ok_utc = last_ok if last_ok.tzinfo else last_ok.replace(tzinfo=timezone.utc)
            minutes_ago = (now - last_ok_utc).total_seconds() / 60
        else:
            minutes_ago = 999999
        status = "ok" if (minutes_ago < 60 and not r[4]) else ("error" if r[4] else "stale")
        sources.append({
            "source_id": r[0], "name": r[1], "enabled": r[2], "status": status,
            "minutes_ago": int(minutes_ago), "last_error": r[4], "weight": float(r[5])
        })
    
    # User preferences
    cur.execute("""
      SELECT trigger_mode, alert_daily_cap, quiet_hours 
      FROM preferences WHERE user_id=%s
    """, (uid,))
    r = cur.fetchone()
    prefs = {
        "trigger_mode": r[0] or "keyword",
        "daily_cap": int(r[1]) if r[1] else 3,
        "quiet_hours": r[2]
    }
    
    # Today's alert count
    cur.execute("""
      SELECT COUNT(*) FROM send_history 
      WHERE user_id=%s AND DATE(sent_at AT TIME ZONE 'UTC') = CURRENT_DATE
    """, (uid,))
    today_alerts = int(cur.fetchone()[0])
    
    # Recent errors (last 24h)
    cur.execute("""
      SELECT run_id, error, finished_at FROM runs 
      WHERE error IS NOT NULL AND finished_at > NOW() - interval '24 hours'
      ORDER BY run_id DESC LIMIT 5
    """)
    errors = []
    for r in cur.fetchall():
        errors.append({
            "run_id": r[0],
            "error": r[1][:100],  # truncate
            "ts": r[2].isoformat() if r[2] else None
        })
    
    # Queue depth
    try:
        redis = Redis.from_url(REDIS_URL)
        q = Queue("default", connection=redis)
        queue_depth = q.count
    except Exception:
        queue_depth = 0
    
    # 24h throughput (per hour)
    cur.execute("""
      SELECT DATE_TRUNC('hour', started_at AT TIME ZONE 'UTC'), COUNT(*) 
      FROM runs 
      WHERE started_at > NOW() - interval '24 hours'
      GROUP BY DATE_TRUNC('hour', started_at AT TIME ZONE 'UTC')
      ORDER BY DATE_TRUNC('hour', started_at AT TIME ZONE 'UTC') DESC
    """)
    throughput = [{"ts": x[0].isoformat() if x[0] else "", "count": int(x[1])} for x in cur.fetchall()]
    
    cur.close(); c.close()
    
    return {
        "success_rate_pct": round(success_rate, 1),
        "avg_duration_sec": round(avg_sec, 1),
        "today_new_events": today_events,
        "queue_depth": queue_depth,
        "today_alerts_sent": today_alerts,
        "daily_cap": prefs["daily_cap"],
        "sources": sources,
        "preferences": prefs,
        "recent_errors": errors,
        "throughput_24h": throughput
    }

# -------- Manual trigger (1) + Queue (10) --------
@app.post("/api/trigger/ingest")
def trigger_ingest():
    redis = Redis.from_url(REDIS_URL)
    q = Queue("default", connection=redis)
    job = q.enqueue("tasks.ingest_and_process", job_timeout=600)
    return {"ok": True, "job_id": job.id}

# -------- Runs + Drill-down (3) --------
@app.get("/api/runs")
def runs(limit: int = Query(20, ge=1, le=200)):
    c = conn(); cur = c.cursor()
    cur.execute("""
      SELECT run_id, started_at, finished_at, status, fetched_entries, new_articles, llm_ok, llm_model, duration_ms, error
      FROM runs ORDER BY run_id DESC LIMIT %s;
    """, (limit,))
    items = []
    for r in cur.fetchall():
        items.append({
            "run_id": r[0],
            "started_at": r[1].isoformat(),
            "finished_at": r[2].isoformat() if r[2] else None,
            "status": r[3],
            "fetched_entries": r[4],
            "new_articles": r[5],
            "llm_ok": r[6],
            "llm_model": r[7],
            "duration_ms": r[8],
            "error": r[9],
        })
    cur.close(); c.close()
    return {"time_utc": utc_now().isoformat(), "items": items}

@app.get("/api/runs/{run_id}")
def run_detail(run_id: int):
    c = conn(); cur = c.cursor()
    cur.execute("SELECT run_id, started_at, finished_at, status, rss_sources, fetched_entries, new_articles, llm_ok, llm_model, duration_ms, summary, error FROM runs WHERE run_id=%s", (run_id,))
    r = cur.fetchone()
    if not r:
        cur.close(); c.close()
        return JSONResponse({"ok": False, "error": "run not found"}, status_code=404)

    cur.execute("SELECT ts, level, message FROM run_logs WHERE run_id=%s ORDER BY log_id DESC LIMIT 200", (run_id,))
    logs = [{"ts": x[0].isoformat(), "level": x[1], "message": x[2]} for x in cur.fetchall()]
    cur.close(); c.close()

    return {"ok": True, "run": {
        "run_id": r[0], "started_at": r[1].isoformat(), "finished_at": r[2].isoformat() if r[2] else None,
        "status": r[3], "rss_sources": r[4], "fetched_entries": r[5], "new_articles": r[6],
        "llm_ok": r[7], "llm_model": r[8], "duration_ms": r[9], "summary": r[10], "error": r[11]
    }, "logs": logs}

# -------- Live Logs via SSE (2) --------
@app.get("/api/logs/stream")
def logs_stream(run_id: int = Query(..., ge=1)):
    def gen():
        last = None
        while True:
            try:
                c = conn(); cur = c.cursor()
                if last is None:
                    cur.execute("SELECT log_id, ts, level, message FROM run_logs WHERE run_id=%s ORDER BY log_id DESC LIMIT 50", (run_id,))
                    rows = list(reversed(cur.fetchall()))
                else:
                    cur.execute("SELECT log_id, ts, level, message FROM run_logs WHERE run_id=%s AND log_id>%s ORDER BY log_id ASC LIMIT 200", (run_id, last))
                    rows = cur.fetchall()
                cur.close(); c.close()

                for log_id, ts0, lvl, msg in rows:
                    last = log_id
                    payload = {"run_id": run_id, "log_id": log_id, "ts": ts0.isoformat(), "level": lvl, "message": msg}
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"
            import time as _t
            _t.sleep(1.0)
    return StreamingResponse(gen(), media_type="text/event-stream")

# -------- Sources CRUD (4) --------
@app.get("/api/sources")
def sources():
    c = conn(); cur = c.cursor()
    cur.execute("SELECT source_id, name, url, kind, enabled, weight, last_ok_at, last_error FROM sources ORDER BY source_id;")
    items = []
    for r in cur.fetchall():
        items.append({
            "source_id": r[0], "name": r[1], "url": r[2], "kind": r[3], "enabled": r[4],
            "weight": float(r[5]), "last_ok_at": r[6].isoformat() if r[6] else None, "last_error": r[7]
        })
    cur.close(); c.close()
    return {"items": items}

@app.post("/api/sources")
def sources_add(payload: Dict[str, Any]):
    name = payload.get("name", "RSS")
    url = payload.get("url")
    if not url:
        return JSONResponse({"ok": False, "error": "missing url"}, status_code=400)
    c = conn(); cur = c.cursor()
    cur.execute("""
      INSERT INTO sources (name, url, kind, enabled, weight) VALUES (%s,%s,'rss',TRUE,%s)
      ON CONFLICT (url) DO UPDATE SET name=EXCLUDED.name;
    """, (name, url, float(payload.get("weight", 1.0))))
    c.commit(); cur.close(); c.close()
    return {"ok": True}

@app.patch("/api/sources/{source_id}")
def sources_patch(source_id: int, payload: Dict[str, Any]):
    fields = []
    vals = []
    for k in ["name", "enabled", "weight"]:
        if k in payload:
            fields.append(f"{k}=%s")
            v = payload[k]
            if k == "weight":
                v = float(v)
            vals.append(v)
    if not fields:
        return {"ok": True, "note": "no changes"}
    vals.append(source_id)
    c = conn(); cur = c.cursor()
    cur.execute(f"UPDATE sources SET {', '.join(fields)} WHERE source_id=%s", tuple(vals))
    c.commit(); cur.close(); c.close()
    return {"ok": True}

@app.delete("/api/sources/{source_id}")
def sources_del(source_id: int):
    c = conn(); cur = c.cursor()
    cur.execute("DELETE FROM sources WHERE source_id=%s", (source_id,))
    c.commit(); cur.close(); c.close()
    return {"ok": True}

# -------- Preferences + Config persistence (5,12) --------
@app.get("/api/prefs")
def prefs_get():
    c = conn(); cur = c.cursor()
    uid = get_local_user(cur)
    cur.execute("SELECT language_mode, keywords, negative_keywords, trigger_mode, min_sources, alert_daily_cap, quiet_hours FROM preferences WHERE user_id=%s", (uid,))
    r = cur.fetchone()
    cur.close(); c.close()
    return {"user_id": uid, "prefs": {
        "language_mode": r[0], "keywords": r[1], "negative_keywords": r[2],
        "trigger_mode": r[3], "min_sources": r[4], "alert_daily_cap": r[5], "quiet_hours": r[6]
    }}

@app.patch("/api/prefs")
def prefs_patch(payload: Dict[str, Any]):
    c = conn(); cur = c.cursor()
    uid = get_local_user(cur)
    # store only provided keys
    allowed = ["language_mode","keywords","negative_keywords","trigger_mode","min_sources","alert_daily_cap","quiet_hours"]
    sets, vals = [], []
    for k in allowed:
        if k in payload:
            sets.append(f"{k}=%s")
            vals.append(payload[k])
    if sets:
        vals.append(uid)
        cur.execute(f"UPDATE preferences SET {', '.join(sets)} WHERE user_id=%s", tuple(vals))
        c.commit()
    cur.close(); c.close()
    return {"ok": True}

@app.get("/api/config")
def config_get():
    c = conn(); cur = c.cursor()
    cur.execute("SELECT k, v, updated_at FROM kv_config ORDER BY k;")
    items = [{"k": r[0], "v": r[1], "updated_at": r[2].isoformat()} for r in cur.fetchall()]
    cur.close(); c.close()
    return {"items": items}

@app.put("/api/config/{k}")
def config_put(k: str, payload: Any):
    c = conn(); cur = c.cursor()
    cur.execute("INSERT INTO kv_config (k,v) VALUES (%s,%s::jsonb) ON CONFLICT (k) DO UPDATE SET v=EXCLUDED.v, updated_at=NOW()", (k, json.dumps(payload)))
    c.commit(); cur.close(); c.close()
    return {"ok": True}

# -------- Events + Summaries (for dashboard + query) --------
@app.get("/api/events")
def events(limit: int = Query(20, ge=1, le=200), q: str = Query("", max_length=200)):
    c = conn(); cur = c.cursor()
    if q:
        cur.execute("""
          SELECT event_id, representative_title, importance_score, last_seen_utc, source_set, canonical_url
          FROM events
          WHERE representative_title ILIKE %s
          ORDER BY last_seen_utc DESC
          LIMIT %s;
        """, (f"%{q}%", limit))
    else:
        cur.execute("""
          SELECT event_id, representative_title, importance_score, last_seen_utc, source_set, canonical_url
          FROM events ORDER BY last_seen_utc DESC LIMIT %s;
        """, (limit,))
    items=[]
    for r in cur.fetchall():
        items.append({
            "event_id": r[0], "title": r[1], "score": float(r[2]),
            "last_seen_utc": r[3].isoformat(), "sources": r[4], "url": r[5]
        })
    cur.close(); c.close()
    return {"items": items}

@app.get("/api/events/{event_id}")
def event_detail(event_id: int):
    c = conn(); cur = c.cursor()
    cur.execute("SELECT event_id, representative_title, importance_score, first_seen_utc, last_seen_utc, source_set, canonical_url FROM events WHERE event_id=%s", (event_id,))
    r = cur.fetchone()
    if not r:
        cur.close(); c.close()
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)

    cur.execute("""
      SELECT a.id, a.title, a.link, a.source, a.created_at
      FROM event_members em JOIN articles a ON a.id=em.article_id
      WHERE em.event_id=%s ORDER BY a.id DESC LIMIT 50
    """, (event_id,))
    arts = [{"id": x[0], "title": x[1], "link": x[2], "source": x[3], "created_at": x[4].isoformat()} for x in cur.fetchall()]

    cur.execute("SELECT language, summary, updated_at FROM summaries WHERE event_id=%s ORDER BY updated_at DESC", (event_id,))
    sums = [{"language": x[0], "summary": x[1], "updated_at": x[2].isoformat()} for x in cur.fetchall()]

    cur.close(); c.close()
    return {"ok": True, "event": {
        "event_id": r[0], "title": r[1], "score": float(r[2]),
        "first_seen_utc": r[3].isoformat(), "last_seen_utc": r[4].isoformat(),
        "sources": r[5], "url": r[6]
    }, "articles": arts, "summaries": sums}

# -------- Policy simulator (8) --------
@app.get("/api/policy/simulate")
def policy_simulate(event_id: int = Query(..., ge=1)):
    c = conn(); cur = c.cursor()
    uid = get_local_user(cur)
    cur.execute("SELECT language_mode, keywords, negative_keywords, trigger_mode, min_sources, alert_daily_cap, quiet_hours FROM preferences WHERE user_id=%s", (uid,))
    pref = cur.fetchone()
    prefs = {
        "language_mode": pref[0], "keywords": pref[1], "negative_keywords": pref[2],
        "trigger_mode": pref[3], "min_sources": int(pref[4]), "alert_daily_cap": int(pref[5]), "quiet_hours": pref[6]
    }
    # inline minimal policy check same as worker logic (simplified)
    decision = "SEND"
    reasons=[]
    qh = prefs.get("quiet_hours", {}) or {}
    if qh.get("enabled"):
        reasons.append("quiet_hours_enabled")
    cur.execute("SELECT representative_title, source_set FROM events WHERE event_id=%s", (event_id,))
    r = cur.fetchone()
    if not r:
        cur.close(); c.close()
        return JSONResponse({"ok": False, "error": "event not found"}, status_code=404)
    title, ss = r[0], (r[1] or [])
    if prefs["trigger_mode"] == "multisource" and len(ss) < prefs["min_sources"]:
        decision = "SKIP"; reasons.append("min_sources")
    cur.execute("SELECT 1 FROM send_history WHERE user_id=%s AND event_id=%s AND channel='push' LIMIT 1", (uid, event_id))
    if cur.fetchone():
        decision = "SKIP"; reasons.append("idempotent")
    cur.close(); c.close()
    return {"ok": True, "decision": decision, "reasons": reasons, "prefs": prefs}

# -------- Query Console + export (9) --------
@app.get("/api/search/articles")
def search_articles(q: str = Query("", max_length=200), source: str = Query("", max_length=200), limit: int = Query(50, ge=1, le=500)):
    c = conn(); cur = c.cursor()
    sql = "SELECT id, title, link, source, created_at FROM articles WHERE 1=1"
    params=[]
    if q:
        sql += " AND title ILIKE %s"; params.append(f"%{q}%")
    if source:
        sql += " AND source ILIKE %s"; params.append(f"%{source}%")
    sql += " ORDER BY id DESC LIMIT %s"; params.append(limit)
    cur.execute(sql, tuple(params))
    items=[{"id": r[0], "title": r[1], "link": r[2], "source": r[3], "created_at": r[4].isoformat()} for r in cur.fetchall()]
    cur.close(); c.close()
    return {"items": items}

@app.get("/api/export/articles.csv")
def export_articles_csv(limit: int = Query(500, ge=1, le=5000)):
    c = conn(); cur = c.cursor()
    cur.execute("SELECT id, title, link, source, created_at FROM articles ORDER BY id DESC LIMIT %s", (limit,))
    rows = cur.fetchall()
    cur.close(); c.close()

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id","title","link","source","created_at"])
    for r in rows:
        w.writerow([r[0], r[1], r[2], r[3], r[4].isoformat() if r[4] else ""])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv")

# -------- Metrics (11) --------
@app.get("/api/metrics")
def metrics():
    c = conn(); cur = c.cursor()
    cur.execute("SELECT COUNT(*) FROM articles;")
    articles_total = int(cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM events;")
    events_total = int(cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM runs WHERE status='success';")
    runs_ok = int(cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM runs;")
    runs_all = int(cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM notifications WHERE read=FALSE;")
    unread = int(cur.fetchone()[0])
    cur.close(); c.close()
    return {"articles_total": articles_total, "events_total": events_total, "runs_ok": runs_ok, "runs_all": runs_all, "unread_notifications": unread}

# -------- Notifications (dev push) --------
@app.get("/api/notifications")
def notifications(limit: int = Query(50, ge=1, le=200)):
    c = conn(); cur = c.cursor()
    uid = get_local_user(cur)
    cur.execute("""
      SELECT notif_id, event_id, title, body, created_at, read
      FROM notifications WHERE user_id=%s ORDER BY notif_id DESC LIMIT %s
    """, (uid, limit))
    items=[{"notif_id": r[0], "event_id": r[1], "title": r[2], "body": r[3], "created_at": r[4].isoformat(), "read": r[5]} for r in cur.fetchall()]
    cur.close(); c.close()
    return {"items": items}

@app.post("/api/notifications/{notif_id}/read")
def notif_read(notif_id: int):
    c = conn(); cur = c.cursor()
    cur.execute("UPDATE notifications SET read=TRUE WHERE notif_id=%s", (notif_id,))
    c.commit(); cur.close(); c.close()
    return {"ok": True}

# -------- Push History --------
@app.get("/api/push-history")
def push_history(limit: int = Query(50, ge=1, le=200)):
    c = conn(); cur = c.cursor()
    uid = get_local_user(cur)
    # Query send_history with event details
    cur.execute("""
      SELECT sh.send_id, sh.sent_at, sh.event_id, e.representative_title, sh.channel, sh.reason_code
      FROM send_history sh
      LEFT JOIN events e ON sh.event_id = e.event_id
      WHERE sh.user_id=%s 
      ORDER BY sh.sent_at DESC 
      LIMIT %s
    """, (uid, limit))
    items = []
    for r in cur.fetchall():
        items.append({
            "send_id": r[0],
            "created_at": r[1].isoformat() if r[1] else None,
            "event_id": r[2],
            "title": r[3] or "Unknown",
            "channel": r[4],
            "status": "success" if r[4] == "push" else "pending",
            "reason": r[5]
        })
    cur.close(); c.close()
    return {"items": items}

# -------- Digest preview (7) --------
@app.get("/api/digest/preview")
def digest_preview():
    c = conn(); cur = c.cursor()
    uid = get_local_user(cur)
    # latest digest row
    cur.execute("SELECT html FROM digests WHERE user_id=%s ORDER BY id DESC LIMIT 1", (uid,))
    r = cur.fetchone()
    cur.close(); c.close()
    if not r:
        return HTMLResponse("<h3>No digest yet. Trigger ingest first.</h3>", status_code=200)
    return HTMLResponse(r[0])

# -------- Jobs view (10, DLQ-ish) --------
@app.get("/api/jobs")
def jobs():
    redis = Redis.from_url(REDIS_URL)
    q = Queue("default", connection=redis)
    return {
        "queued": [j.id for j in q.jobs],
        "count": q.count
    }
