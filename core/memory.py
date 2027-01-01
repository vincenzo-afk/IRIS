"""
IRIS — Persistent Memory
=========================
A local SQLite full-text store: no server, no extra model calls, works with
any provider. Uses Mem0 Cloud instead when MEM0_API_KEY is set.
"""

import logging
import os
import re
import sqlite3
import threading
from typing import List, Optional

from config import DATA_DIR, MEM0_API_KEY, MEMORY_TOP_K, USER_ID, settings

logger = logging.getLogger(__name__)
DB_FILE = os.path.join(DATA_DIR, "memory.db")

_lock = threading.Lock()
_cloud = None


def _get_cloud():
    global _cloud
    with _lock:
        if _cloud is None:
            from mem0 import MemoryClient
            _cloud = MemoryClient(api_key=MEM0_API_KEY)
        return _cloud


def _query(sql: str, args: tuple = ()) -> List[str]:
    with _lock:
        db = sqlite3.connect(DB_FILE)
        try:
            with db:
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memories USING fts5(text)")
                return [row[0] for row in db.execute(sql, args).fetchall()]
        finally:
            db.close()


def add_memory(text: str, metadata: Optional[dict] = None) -> bool:
    try:
        if MEM0_API_KEY:
            _get_cloud().add([{"role": "user", "content": text}], user_id=USER_ID,
                             **({"metadata": metadata} if metadata else {}))
        else:
            _query("INSERT INTO memories(text) VALUES (?)", (text,))
        return True
    except Exception as exc:
        logger.error("add_memory failed: %s", exc)
        return False


def add_memory_async(text: str):
    """Store without making the user wait."""
    if settings.use_memory:
        threading.Thread(target=add_memory, args=(text,), daemon=True).start()


def search_memory(query: str, top_k: int = MEMORY_TOP_K) -> List[str]:
    try:
        if MEM0_API_KEY:
            found = _get_cloud().search(query, filters={"user_id": USER_ID}, top_k=top_k)
            hits = found.get("results", []) if isinstance(found, dict) else found
            return [h["memory"] for h in hits if h.get("memory")]
        words = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 2}
        if not words:
            return []
        match = " OR ".join(f'"{w}"' for w in words)
        return _query("SELECT text FROM memories WHERE memories MATCH ? ORDER BY rank LIMIT ?",
                      (match, top_k))
    except Exception as exc:
        logger.error("search_memory failed: %s", exc)
        return []


def get_all_memories() -> List[str]:
    if MEM0_API_KEY:
        found = _get_cloud().get_all(filters={"user_id": USER_ID})
        hits = found.get("results", []) if isinstance(found, dict) else found
        return [h.get("memory", "") for h in hits]
    return _query("SELECT text FROM memories")


def build_memory_context(query: str) -> str:
    memories = search_memory(query) if settings.use_memory else []
    if not memories:
        return ""
    return "[Possibly relevant notes from earlier sessions]\n" + "\n".join(f"- {m}" for m in memories)
