import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict
import numpy as np

DB_PATH = Path("abed_memory.db")


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db() -> None:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT,
                start_time TEXT NOT NULL,
                end_time TEXT,
                status TEXT DEFAULT 'active'
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS screen_captures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                window_title TEXT,
                process_name TEXT,
                extracted_text TEXT NOT NULL,
                image_hash TEXT NOT NULL,
                dwell_seconds INTEGER DEFAULT 2,
                session_id INTEGER,
                embedding TEXT,
                FOREIGN KEY (session_id) REFERENCES study_sessions(id)
            )
        """)
        # Ø¥Ø¶Ø§ÙØ© Ø¹Ù…ÙˆØ¯ embedding ØªÙ„Ù‚Ø§Ø¦ÙŠØ§Ù‹ Ø¥Ø°Ø§ ÙƒØ§Ù†Øª Ø§Ù„Ù‚Ø§Ø¹Ø¯Ø© Ù‚Ø¯ÙŠÙ…Ø©
        cols = [r["name"] for r in cursor.execute("PRAGMA table_info(screen_captures)").fetchall()]
        if "embedding" not in cols:
            cursor.execute("ALTER TABLE screen_captures ADD COLUMN embedding TEXT")

        cursor.execute("CREATE INDEX IF NOT EXISTS idx_captures_time ON screen_captures(timestamp DESC)")
        conn.commit()


def start_study_session(topic: str = "General Study") -> int:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE study_sessions SET status = 'closed', end_time = ? WHERE status = 'active'", (datetime.now().isoformat(),))
        cursor.execute("INSERT INTO study_sessions (topic, start_time, status) VALUES (?, ?, 'active')", (topic, datetime.now().isoformat()))
        conn.commit()
        return cursor.lastrowid


def get_active_session_id() -> Optional[int]:
    with get_connection() as conn:
        row = conn.execute("SELECT id FROM study_sessions WHERE status = 'active' ORDER BY id DESC LIMIT 1").fetchone()
        return row["id"] if row else None


def end_study_session(session_id: int) -> List[Dict]:
    with get_connection() as conn:
        conn.execute("UPDATE study_sessions SET status = 'completed', end_time = ? WHERE id = ?", (datetime.now().isoformat(), session_id))
        rows = conn.execute("""
            SELECT window_title, extracted_text, dwell_seconds, timestamp
            FROM screen_captures WHERE session_id = ? ORDER BY dwell_seconds DESC
        """, (session_id,)).fetchall()
        conn.commit()
        return [dict(row) for row in rows]


def save_or_update_capture(
    window_title: str,
    process_name: str,
    extracted_text: str,
    image_hash: str,
    interval_seconds: int = 3,
    embedding_vec: Optional[List[float]] = None
) -> str:
    session_id = get_active_session_id()
    with get_connection() as conn:
        last = conn.execute("SELECT id, image_hash FROM screen_captures ORDER BY id DESC LIMIT 1").fetchone()
        if last and last["image_hash"] == image_hash:
            conn.execute("UPDATE screen_captures SET dwell_seconds = dwell_seconds + ? WHERE id = ?", (interval_seconds, last["id"]))
            conn.commit()
            return "updated_dwell"

        emb_json = json.dumps(embedding_vec) if embedding_vec else None
        conn.execute("""
            INSERT INTO screen_captures 
            (timestamp, window_title, process_name, extracted_text, image_hash, dwell_seconds, session_id, embedding)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (datetime.now().isoformat(), window_title, process_name, extracted_text, image_hash, interval_seconds, session_id, emb_json))
        conn.commit()
        return "inserted_new"


def semantic_search_memory(query_vec: Optional[List[float]], keyword: str, limit: int = 5) -> List[Dict]:
    """Ø¨Ø­Ø« Ù‡Ø¬ÙŠÙ†: ÙŠØ¯Ù…Ø¬ Ø§Ù„ØªØ´Ø§Ø¨Ù‡ Ø§Ù„Ø¯Ù„Ø§Ù„ÙŠ (Cosine Similarity) Ù…Ø¹ Ø§Ù„Ø¨Ø­Ø« Ø§Ù„Ù†ØµÙŠ."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT timestamp, window_title, extracted_text, dwell_seconds, embedding
            FROM screen_captures
            ORDER BY id DESC LIMIT 300
        """).fetchall()

    if not rows:
        return []

    scored = []
    q_arr = np.array(query_vec, dtype=np.float32) if query_vec else None
    q_norm = np.linalg.norm(q_arr) if q_arr is not None else 0.0
    kw_lower = keyword.lower().strip()

    for r in rows:
        item = dict(r)
        score = 0.0
        if q_arr is not None and q_norm > 0 and item.get("embedding"):
            try:
                v = np.array(json.loads(item["embedding"]), dtype=np.float32)
                v_norm = np.linalg.norm(v)
                if v_norm > 0:
                    score += float(np.dot(q_arr, v) / (q_norm * v_norm))
            except Exception:
                pass
        if kw_lower and (kw_lower in item["extracted_text"].lower() or kw_lower in (item["window_title"] or "").lower()):
            score += 0.35
        item.pop("embedding", None)
        scored.append((score, item))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for sc, item in scored[:limit] if sc > 0.22]
