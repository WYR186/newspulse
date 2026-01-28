import os
import time
import json
import hashlib
from datetime import datetime, timezone

import feedparser
import psycopg2
import requests
import schedule

DB_HOST = os.getenv("DB_HOST", "db")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "admin")
DB_PASS = os.getenv("DB_PASS", "password")
DB_NAME = os.getenv("DB_NAME", "newspulse")

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://host.docker.internal:1234/v1").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "lm-studio")
LLM_MODEL = os.getenv("LLM_MODEL", "local-model")
CHAT_URL = f"{LLM_BASE_URL}/chat/completions"

JOB_INTERVAL_MIN = int(os.getenv("JOB_INTERVAL_MIN", "5"))

RSS_SOURCES_ENV = os.getenv("RSS_SOURCES", "https://feeds.bbci.co.uk/news/technology/rss.xml")
RSS_SOURCES = [s.strip() for s in RSS_SOURCES_ENV.split(",") if s.strip()]

def get_conn():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASS,
        dbname=DB_NAME,
    )

def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()

def llm_summarize_titles(titles):
    prompt = "用中文用要点简述以下新闻标题，每条一行，不要编造事实：\n" + "\n".join([f"- {t}" for t in titles])
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": "你是新闻助手，只根据标题做简短总结，不要引入未经标题支持的事实。"},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {LLM_API_KEY}",
    }
    r = requests.post(CHAT_URL, json=payload, headers=headers, timeout=180)
    r.raise_for_status()
    data = r.json()
    return (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()

def create_run(cur):
    cur.execute(
        "INSERT INTO runs (rss_sources, llm_model) VALUES (%s::jsonb, %s) RETURNING run_id;",
        (json.dumps(RSS_SOURCES), LLM_MODEL),
    )
    return int(cur.fetchone()[0])

def finish_run(cur, run_id, new_articles, llm_ok=None, summary=None, error=None):
    cur.execute(
        """
        UPDATE runs
        SET finished_at = NOW(),
            new_articles = %s,
            llm_ok = %s,
            summary = %s,
            error = %s
        WHERE run_id = %s;
        """,
        (int(new_articles), llm_ok, summary, error, int(run_id)),
    )

def fetch_and_store():
    print(f"\n[{datetime.now()}] 🚀 启动采集...", flush=True)
    titles = []
    run_id = None

    try:
        conn = get_conn()
        cur = conn.cursor()

        # 开始记录 run
        run_id = create_run(cur)
        conn.commit()

        # 拉 RSS + 去重入库
        for url in RSS_SOURCES:
            feed = feedparser.parse(url)
            for e in feed.entries[:5]:
                link = getattr(e, "link", None)
                title = getattr(e, "title", None)
                if not link or not title:
                    continue

                h = hashlib.sha256(link.encode("utf-8")).hexdigest()
                cur.execute(
                    """
                    INSERT INTO articles (url_hash, title, link, source)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (url_hash) DO NOTHING
                    RETURNING id
                    """,
                    (h, title, link, "RSS"),
                )
                if cur.fetchone():
                    titles.append(title)

        conn.commit()

        if not titles:
            print("💤 无更新", flush=True)
            finish_run(cur, run_id, new_articles=0, llm_ok=None, summary=None, error=None)
            conn.commit()
            cur.close()
            conn.close()
            return

        # LLM 总结
        print("🧠 思考中...", flush=True)
        summary = llm_summarize_titles(titles) or "LLM 无返回"
        print(f"\n📢 简报:\n{summary}\n", flush=True)

        finish_run(cur, run_id, new_articles=len(titles), llm_ok=True, summary=summary, error=None)
        conn.commit()

        cur.close()
        conn.close()

    except Exception as e:
        msg = str(e)
        print(f"❌ Error: {msg}", flush=True)
        try:
            if run_id is not None:
                conn = get_conn()
                cur = conn.cursor()
                finish_run(cur, run_id, new_articles=len(titles), llm_ok=False, summary=None, error=msg)
                conn.commit()
                cur.close()
                conn.close()
        except Exception:
            pass

def main():
    fetch_and_store()
    schedule.every(JOB_INTERVAL_MIN).minutes.do(fetch_and_store)
    while True:
        schedule.run_pending()
        time.sleep(1)

if __name__ == "__main__":
    main()
