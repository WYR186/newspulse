import os, json, time, hashlib
from datetime import datetime, timezone, timedelta
from typing import List, Tuple, Optional, Dict, Any

import feedparser
import psycopg2
import requests
import httpx
from rapidfuzz import fuzz
from dateutil import tz
from jinja2 import Environment, FileSystemLoader

DB_HOST = os.getenv("DB_HOST", "db")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "admin")
DB_PASS = os.getenv("DB_PASS", "password")
DB_NAME = os.getenv("DB_NAME", "newspulse")

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://host.docker.internal:1234/v1").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "lm-studio")
LLM_MODEL = os.getenv("LLM_MODEL", "local-model")
CHAT_URL = f"{LLM_BASE_URL}/chat/completions"

TEMPLATE_DIR = "/app/templates"
env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=True)

def conn():
    return psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)

def log(cur, run_id: int, level: str, msg: str):
    cur.execute("INSERT INTO run_logs (run_id, level, message) VALUES (%s,%s,%s)", (run_id, level, msg))

def send_telegram_alert(title: str, score: float, links: List[Dict], reason: str) -> bool:
    """发送 Telegram 推送"""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    
    if not token or not chat_id:
        print("❌ Telegram: Token or Chat ID not configured")
        return False
    
    try:
        # 构建消息
        msg = f"🔔 *{title}*\n"
        msg += f"📊 Score: `{score:.2f}`\n"
        msg += f"💡 Reason: {reason}\n\n"
        msg += "🔗 Links:\n"
        for i, link in enumerate(links[:3], 1):  # 最多 3 个链接
            source = link.get("source", "Unknown")
            url = link.get("url", "")
            msg += f"{i}. [{source}]({url})\n"
        
        # 通过 HTTP 发送
        api_url = f"https://api.telegram.org/bot{token}"
        resp = requests.post(
            f"{api_url}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": msg,
                "parse_mode": "Markdown"
            },
            timeout=10
        )
        
        if resp.status_code == 200:
            print(f"✅ Telegram message sent: {title}")
            return True
        else:
            print(f"❌ Telegram API error: {resp.text}")
            return False
    except Exception as e:
        print(f"❌ Telegram push failed: {str(e)}")
        return False

def get_single_user(cur) -> int:
    cur.execute("SELECT user_id FROM users WHERE handle='local' LIMIT 1;")
    return int(cur.fetchone()[0])

def get_config_interval(cur) -> int:
    cur.execute("SELECT v FROM kv_config WHERE k='job_interval_min';")
    row = cur.fetchone()
    try:
        return int(row[0]) if row else 5
    except Exception:
        return 5

def fetch_sources(cur) -> List[Dict[str, Any]]:
    cur.execute("SELECT source_id, name, url, weight FROM sources WHERE enabled=TRUE ORDER BY source_id;")
    out = []
    for r in cur.fetchall():
        out.append({"source_id": r[0], "name": r[1], "url": r[2], "weight": float(r[3])})
    return out

def fetch_prefs(cur, user_id: int) -> Dict[str, Any]:
    cur.execute("SELECT language_mode, keywords, negative_keywords, trigger_mode, min_sources, alert_daily_cap, quiet_hours FROM preferences WHERE user_id=%s", (user_id,))
    r = cur.fetchone()
    if not r:
        return {
            "language_mode": "zh",
            "keywords": {"global": [], "tech": [], "macro": []},
            "negative_keywords": {"global": [], "tech": [], "macro": []},
            "trigger_mode": "keyword",
            "min_sources": 3,
            "alert_daily_cap": 3,
            "quiet_hours": {"enabled": False, "start":"23:00","end":"08:00","tz":"America/Chicago"},
        }
    return {
        "language_mode": r[0],
        "keywords": r[1],
        "negative_keywords": r[2],
        "trigger_mode": r[3],
        "min_sources": int(r[4]),
        "alert_daily_cap": int(r[5]),
        "quiet_hours": r[6],
    }

def normalize_title(t: str) -> str:
    t = (t or "").strip().lower()
    for ch in ["—", "–", "-", "|", ":", "•"]:
        t = t.replace(ch, " ")
    t = " ".join(t.split())
    return t

def keyword_match(title: str, prefs: Dict[str, Any]) -> Tuple[bool, str]:
    title_l = (title or "").lower()
    pos = set([k.lower() for k in (prefs["keywords"].get("global", []) + prefs["keywords"].get("tech", []) + prefs["keywords"].get("macro", []))])
    neg = set([k.lower() for k in (prefs["negative_keywords"].get("global", []) + prefs["negative_keywords"].get("tech", []) + prefs["negative_keywords"].get("macro", []))])
    for nk in neg:
        if nk and nk in title_l:
            return (False, "neg_keyword")
    if not pos:
        return (True, "no_keywords_configured")
    for pk in pos:
        if pk and pk in title_l:
            return (True, "pos_keyword")
    return (False, "no_keyword_hit")

def upsert_article(cur, title: str, link: str, source_name: str, published_utc: Optional[datetime]) -> Optional[int]:
    h = hashlib.sha256(link.encode("utf-8")).hexdigest()
    cur.execute("""
        INSERT INTO articles (url_hash, title, link, source)
        VALUES (%s,%s,%s,%s)
        ON CONFLICT (url_hash) DO NOTHING
        RETURNING id;
    """, (h, title, link, source_name))
    row = cur.fetchone()
    return int(row[0]) if row else None

def find_or_create_event(cur, article_id: int, title: str, link: str, source_name: str) -> int:
    # Baseline clustering: compare with recent events (last 3 days) by title similarity
    norm = normalize_title(title)
    cur.execute("""
        SELECT event_id, representative_title
        FROM events
        WHERE last_seen_utc > NOW() - interval '3 days'
        ORDER BY last_seen_utc DESC
        LIMIT 200;
    """)
    best_id, best_score = None, 0
    for eid, rep in cur.fetchall():
        s = fuzz.token_set_ratio(norm, normalize_title(rep))
        if s > best_score:
            best_score, best_id = s, eid

    if best_id is not None and best_score >= 82:
        cur.execute("UPDATE events SET last_seen_utc=NOW() WHERE event_id=%s", (best_id,))
        # ensure source_set contains source_name
        cur.execute("SELECT source_set FROM events WHERE event_id=%s", (best_id,))
        ss = cur.fetchone()[0] or []
        if source_name not in ss:
            ss.append(source_name)
            cur.execute("UPDATE events SET source_set=%s::jsonb WHERE event_id=%s", (json.dumps(ss), best_id))
        cur.execute("INSERT INTO event_members (event_id, article_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (best_id, article_id))
        return int(best_id)

    # create new event
    cur.execute("""
        INSERT INTO events (representative_title, canonical_url, source_set)
        VALUES (%s,%s,%s::jsonb)
        RETURNING event_id;
    """, (title, link, json.dumps([source_name])))
    eid = int(cur.fetchone()[0])
    cur.execute("INSERT INTO event_members (event_id, article_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (eid, article_id))
    return eid

def score_event(cur, event_id: int, prefs: Dict[str, Any]) -> float:
    # Simple importance scoring baseline
    cur.execute("SELECT source_set, last_seen_utc, first_seen_utc, representative_title FROM events WHERE event_id=%s", (event_id,))
    ss, last_seen, first_seen, title = cur.fetchone()
    source_count = len(ss or [])
    age_min = max(1.0, (datetime.now(timezone.utc) - last_seen.replace(tzinfo=timezone.utc)).total_seconds() / 60.0)
    freshness = 1.0 / (1.0 + age_min / 60.0)  # ~1 in first hour, decays
    km, _ = keyword_match(title or "", prefs)
    kw = 0.15 if km else 0.0
    score = min(1.0, 0.25 * min(3, source_count) + 0.60 * freshness + kw)
    cur.execute("UPDATE events SET importance_score=%s WHERE event_id=%s", (float(score), event_id))
    return float(score)

def llm_summarize_event(event: Dict[str, Any], language: str) -> str:
    # Structured summary (schema-ish)
    links = event.get("links", [])
    prompt = f"""请根据给定的新闻标题与链接，生成结构化摘要（不要编造事实）。
输出字段（用 JSON，每个字段必填）：
title: string
summary: string (<= 5 bullet points, 简短)
sources: array (source name + url)
time_utc: string (ISO8601, 用 last_seen_utc)
tags: array (0-5)
language: "{language}"

输入：
representative_title: {event['title']}
last_seen_utc: {event['last_seen_utc']}
sources:
{json.dumps(links, ensure_ascii=False)}
"""
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role":"system","content":"你是新闻情报助手，严格根据输入生成摘要，信息不足就写“信息仍在发展”。"},
            {"role":"user","content":prompt},
        ],
        "temperature": 0.2,
    }
    headers = {"Content-Type":"application/json","Authorization":f"Bearer {LLM_API_KEY}"}
    r = requests.post(CHAT_URL, json=payload, headers=headers, timeout=180)
    r.raise_for_status()
    data = r.json()
    content = (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
    return content

def upsert_summary(cur, event_id: int, language: str, text: str):
    cur.execute("""
      INSERT INTO summaries (event_id, language, summary, updated_at)
      VALUES (%s,%s,%s,NOW())
      ON CONFLICT (event_id, language) DO UPDATE SET summary=EXCLUDED.summary, updated_at=NOW();
    """, (event_id, language, text))

def quiet_hours_blocked(prefs: Dict[str, Any]) -> bool:
    q = prefs.get("quiet_hours", {}) or {}
    if not q.get("enabled", False):
        return False
    tzname = q.get("tz", "America/Chicago")
    start = q.get("start", "23:00")
    end = q.get("end", "08:00")
    try:
        local_tz = tz.gettz(tzname)
        now_local = datetime.now(timezone.utc).astimezone(local_tz)
        sh, sm = [int(x) for x in start.split(":")]
        eh, em = [int(x) for x in end.split(":")]
        s = now_local.replace(hour=sh, minute=sm, second=0, microsecond=0)
        e = now_local.replace(hour=eh, minute=em, second=0, microsecond=0)
        if e <= s:
            # spans midnight
            return now_local >= s or now_local <= e
        return s <= now_local <= e
    except Exception:
        return False

def daily_cap_reached(cur, user_id: int, cap: int, tzname: str) -> bool:
    local_tz = tz.gettz(tzname)
    now_local = datetime.now(timezone.utc).astimezone(local_tz)
    day_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    day_start_utc = day_start_local.astimezone(timezone.utc)
    cur.execute("""
      SELECT COUNT(*) FROM send_history
      WHERE user_id=%s AND sent_at >= %s;
    """, (user_id, day_start_utc))
    cnt = int(cur.fetchone()[0])
    return cnt >= cap

def policy_decide(cur, user_id: int, event_id: int, prefs: Dict[str, Any]) -> Tuple[str, str]:
    # returns (decision, reason_code)
    if quiet_hours_blocked(prefs):
        return ("SKIP", "quiet_hours")
    q = prefs.get("quiet_hours", {}) or {}
    tzname = q.get("tz", "America/Chicago")
    if daily_cap_reached(cur, user_id, prefs.get("alert_daily_cap", 3), tzname):
        return ("SKIP", "daily_cap")
    cur.execute("SELECT 1 FROM send_history WHERE user_id=%s AND event_id=%s AND channel='push' LIMIT 1;", (user_id, event_id))
    if cur.fetchone():
        return ("SKIP", "idempotent")
    # trigger mode
    if prefs.get("trigger_mode") == "multisource":
        cur.execute("SELECT source_set FROM events WHERE event_id=%s", (event_id,))
        ss = cur.fetchone()[0] or []
        if len(ss) < int(prefs.get("min_sources", 3)):
            return ("SKIP", "min_sources")
    else:
        cur.execute("SELECT representative_title FROM events WHERE event_id=%s", (event_id,))
        title = cur.fetchone()[0] or ""
        ok, why = keyword_match(title, prefs)
        if not ok:
            return ("SKIP", f"keyword:{why}")
    return ("SEND", "ok")

def create_notification(cur, user_id: int, event_id: int, title: str, body: str):
    cur.execute("""
      INSERT INTO notifications (user_id, event_id, channel, title, body)
      VALUES (%s,%s,'dev',%s,%s);
    """, (user_id, event_id, title, body))

def build_digest_html(cur, user_id: int) -> str:
    # top events last 24h
    cur.execute("""
      SELECT event_id, representative_title, importance_score, last_seen_utc, source_set, canonical_url
      FROM events
      WHERE last_seen_utc > NOW() - interval '24 hours'
      ORDER BY importance_score DESC, last_seen_utc DESC
      LIMIT 20;
    """)
    items = []
    for eid, title, score, ts, ss, url in cur.fetchall():
        items.append({
            "event_id": eid, "title": title, "score": float(score),
            "time_utc": ts.isoformat(), "sources": ss or [], "url": url
        })
    tpl = env.get_template("digest.html")
    return tpl.render(items=items, generated_at=datetime.now(timezone.utc).isoformat())

def ingest_and_process() -> Dict[str, Any]:
    t0 = time.time()
    c = conn()
    cur = c.cursor()
    cur.execute("INSERT INTO runs (rss_sources, llm_model) VALUES (%s::jsonb, %s) RETURNING run_id;", (json.dumps([]), LLM_MODEL))
    run_id = int(cur.fetchone()[0])
    c.commit()

    user_id = get_single_user(cur)
    prefs = fetch_prefs(cur, user_id)

    try:
        sources = fetch_sources(cur)
        cur.execute("UPDATE runs SET rss_sources=%s::jsonb WHERE run_id=%s", (json.dumps([s["url"] for s in sources]), run_id))
        c.commit()

        log(cur, run_id, "INFO", f"Sources enabled: {len(sources)}")
        c.commit()

        fetched_entries = 0
        new_articles = 0
        affected_events = set()

        for s in sources:
            url = s["url"]
            name = s["name"]
            try:
                feed = feedparser.parse(url)
                entries = getattr(feed, "entries", []) or []
                fetched_entries += len(entries[:30])
                for e in entries[:30]:
                    link = getattr(e, "link", None)
                    title = getattr(e, "title", None)
                    if not link or not title:
                        continue
                    pub = None
                    if getattr(e, "published_parsed", None):
                        pub = datetime(*e.published_parsed[:6], tzinfo=timezone.utc)
                    art_id = upsert_article(cur, title, link, name, pub)
                    if art_id is not None:
                        new_articles += 1
                        eid = find_or_create_event(cur, art_id, title, link, name)
                        affected_events.add(eid)

                cur.execute("UPDATE sources SET last_ok_at=NOW(), last_error=NULL WHERE url=%s", (url,))
                c.commit()
            except Exception as ex:
                c.rollback()  # 清掉 aborted 状态
                cur.execute("UPDATE sources SET last_error=%s WHERE url=%s", (str(ex), url))
                log(cur, run_id, "WARN", f"Source failed: {name} {url} err={ex}")
                c.commit()





        log(cur, run_id, "INFO", f"Fetched entries (approx): {fetched_entries}, new_articles={new_articles}, affected_events={len(affected_events)}")
        c.commit()

        # score + summarize affected events
        lang = prefs.get("language_mode", "zh")
        if lang == "auto":
            lang = "zh"

        for eid in sorted(list(affected_events))[:50]:
            score_event(cur, eid, prefs)

            # gather links
            cur.execute("""
              SELECT a.source, a.link
              FROM event_members em
              JOIN articles a ON a.id=em.article_id
              WHERE em.event_id=%s
              ORDER BY a.id DESC
              LIMIT 5;
            """, (eid,))
            links = [{"source": r[0], "url": r[1]} for r in cur.fetchall()]

            cur.execute("SELECT representative_title, last_seen_utc FROM events WHERE event_id=%s", (eid,))
            title, last_seen = cur.fetchone()

            event_obj = {"event_id": eid, "title": title, "last_seen_utc": last_seen.isoformat(), "links": links}

            # summarize and cache
            try:
                s0 = time.time()
                summary = llm_summarize_event(event_obj, lang)
                upsert_summary(cur, eid, lang, summary)
                # best-effort cost usage
                cur.execute("INSERT INTO cost_usage (run_id, model, prompt_chars, completion_chars) VALUES (%s,%s,%s,%s)",
                            (run_id, LLM_MODEL, 0, len(summary or "")))
                log(cur, run_id, "INFO", f"Summarized event {eid} in {int((time.time()-s0)*1000)}ms")
                c.commit()
            except Exception as ex:
                log(cur, run_id, "ERROR", f"LLM summarize failed event {eid}: {ex}")
                c.commit()

            # policy + dev push notification
            decision, reason = policy_decide(cur, user_id, eid, prefs)
            if decision == "SEND":
                score = float(score_event(cur, eid, prefs))
                create_notification(cur, user_id, eid, title, f"score={score:.2f} reason={reason}")
                cur.execute("INSERT INTO send_history (user_id, event_id, channel, reason_code) VALUES (%s,%s,'push',%s)", (user_id, eid, reason))
                
                # 🆕 真实推送（Telegram/Discord/Pushover）
                push_channel = prefs.get("push_channel", "telegram")
                if push_channel:
                    try:
                        success = send_telegram_alert(title, score, links, reason)
                        if success:
                            log(cur, run_id, "INFO", f"✅ Push sent ({push_channel}): {title}")
                            cur.execute("INSERT INTO send_history (user_id, event_id, channel, reason_code) VALUES (%s,%s,%s,%s)", 
                                       (user_id, eid, push_channel, reason))
                        else:
                            log(cur, run_id, "WARN", f"❌ Push failed ({push_channel}): {title}")
                    except Exception as ex:
                        log(cur, run_id, "ERROR", f"❌ Push exception ({push_channel}): {str(ex)}")
                
                log(cur, run_id, "INFO", f"ALERT SEND eid={eid} reason={reason}")
            else:
                log(cur, run_id, "INFO", f"ALERT SKIP eid={eid} reason={reason}")
            c.commit()

        # digest preview cache + 🆕 邮件投递
        try:
            q = prefs.get("quiet_hours", {}) or {}
            tzname = q.get("tz", "America/Chicago")
            local_tz = tz.gettz(tzname)
            today_local = datetime.now(timezone.utc).astimezone(local_tz).date()
            html = build_digest_html(cur, user_id)
            cur.execute("""
              INSERT INTO digests (user_id, date_local, html) VALUES (%s,%s,%s)
              ON CONFLICT (user_id, date_local) DO UPDATE SET html=EXCLUDED.html, updated_at=NOW();
            """, (user_id, today_local, html))
            c.commit()
            
            # 🆕 每天晚上 20:00 发送日报邮件
            now_local = datetime.now(timezone.utc).astimezone(local_tz)
            if now_local.hour == 20 and now_local.minute < 10:
                try:
                    from mailer import mailer
                    user_email = os.getenv("USER_EMAIL", "")
                    if user_email:
                        if mailer.send_digest(user_email, str(today_local), html):
                            log(cur, run_id, "INFO", "Digest email sent successfully")
                            cur.execute("INSERT INTO send_history (user_id, channel, reason_code) VALUES (%s,'email',%s)", 
                                       (user_id, 'digest'))
                        else:
                            log(cur, run_id, "WARN", "Digest email failed to send")
                    c.commit()
                except Exception as ex:
                    log(cur, run_id, "WARN", f"Digest email error: {ex}")
                    c.commit()
        except Exception as ex:
            c.rollback()
            try:
                log(cur, run_id, "WARN", f"Digest build failed: {ex}")
                c.commit()
            except Exception:
                c.rollback()

        duration_ms = int((time.time()-t0)*1000)
        cur.execute("""
          UPDATE runs SET finished_at=NOW(), status='success', fetched_entries=%s, new_articles=%s, llm_ok=%s, duration_ms=%s
          WHERE run_id=%s
        """, (fetched_entries, new_articles, True, duration_ms, run_id))
        c.commit()

        return {"run_id": run_id, "status": "success", "new_articles": new_articles, "affected_events": len(affected_events)}

    except Exception as e:
        duration_ms = int((time.time()-t0)*1000)
        cur.execute("""
          UPDATE runs SET finished_at=NOW(), status='fail', error=%s, duration_ms=%s, llm_ok=%s
          WHERE run_id=%s
        """, (str(e), duration_ms, False, run_id))
        log(cur, run_id, "ERROR", f"Run failed: {e}")
        c.commit()
        return {"run_id": run_id, "status": "fail", "error": str(e)}

    finally:
        cur.close()
        c.close()
