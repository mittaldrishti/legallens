"""SQLite storage: users, documents, embedding cache ("vector store"), audit log, study sessions.
One file (data/legallens.db). Thread-safe via a lock; every public method opens its own short transaction."""
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL, is_admin INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS documents(id TEXT, user_id TEXT, name TEXT, sha1 TEXT, added REAL, body TEXT, PRIMARY KEY(id, user_id));
CREATE TABLE IF NOT EXISTS vectors(key TEXT PRIMARY KEY, model TEXT, dim INTEGER, blob BLOB);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts REAL, user TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS study(id INTEGER PRIMARY KEY, ts REAL, participant TEXT, condition TEXT, task TEXT, seconds REAL, found INTEGER, total INTEGER, notes TEXT);
"""


class DB:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def _run(self, sql, args=(), fetch=False, one=False):
        with self.lock:
            cur = self.conn.execute(sql, args)
            rows = cur.fetchall() if fetch else None
            self.conn.commit()
            lastid = cur.lastrowid
        if fetch:
            return (rows[0] if rows else None) if one else rows
        return lastid

    # users
    def add_user(self, username, pw_hash) -> int:
        admin = int(self._run("SELECT COUNT(*) c FROM users", fetch=True, one=True)["c"] == 0)
        return self._run("INSERT INTO users(username,pw_hash,is_admin,created) VALUES(?,?,?,?)", (username, pw_hash, admin, time.time()))

    def get_user(self, username) -> Optional[Dict]:
        r = self._run("SELECT * FROM users WHERE username=?", (username,), fetch=True, one=True)
        return dict(r) if r else None

    def get_user_by_id(self, uid) -> Optional[Dict]:
        r = self._run("SELECT * FROM users WHERE id=?", (uid,), fetch=True, one=True)
        return dict(r) if r else None

    # documents (body = JSON of the parsed document: pages, chunks, meta, type)
    def save_doc(self, user_id, doc: Dict):
        self._run("INSERT OR REPLACE INTO documents(id,user_id,name,sha1,added,body) VALUES(?,?,?,?,?,?)",
                  (doc["id"], str(user_id), doc["name"], doc["sha1"], doc["added"], json.dumps(doc)))

    def load_docs(self, user_id) -> List[Dict]:
        return [json.loads(r["body"]) for r in self._run("SELECT body FROM documents WHERE user_id=? ORDER BY added", (str(user_id),), fetch=True)]

    def delete_doc(self, user_id, doc_id):
        self._run("DELETE FROM documents WHERE user_id=? AND id=?", (str(user_id), doc_id))

    def clear_docs(self, user_id):
        self._run("DELETE FROM documents WHERE user_id=?", (str(user_id),))

    # vector cache
    def vec_get(self, keys: List[str], model: str) -> Dict[str, np.ndarray]:
        out = {}
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            q = "SELECT key,blob FROM vectors WHERE model=? AND key IN (%s)" % ",".join("?" * len(part))
            for r in self._run(q, (model, *part), fetch=True):
                out[r["key"]] = np.frombuffer(r["blob"], dtype=np.float32)
        return out

    def vec_put(self, items: Dict[str, np.ndarray], model: str):
        with self.lock:
            self.conn.executemany("INSERT OR REPLACE INTO vectors(key,model,dim,blob) VALUES(?,?,?,?)",
                                  [(k, model, int(v.shape[0]), v.astype(np.float32).tobytes()) for k, v in items.items()])
            self.conn.commit()

    # audit
    def log(self, user: str, action: str, detail: str = ""):
        self._run("INSERT INTO audit(ts,user,action,detail) VALUES(?,?,?,?)", (time.time(), user, action, detail[:300]))

    def audit(self, user: Optional[str] = None, limit: int = 200) -> List[Dict]:
        if user:
            rows = self._run("SELECT * FROM audit WHERE user=? ORDER BY id DESC LIMIT ?", (user, limit), fetch=True)
        else:
            rows = self._run("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,), fetch=True)
        return [dict(r) for r in rows]

    # user study
    def study_add(self, row: Dict):
        self._run("INSERT INTO study(ts,participant,condition,task,seconds,found,total,notes) VALUES(?,?,?,?,?,?,?,?)",
                  (time.time(), row["participant"], row["condition"], row["task"], float(row["seconds"]), int(row["found"]), int(row["total"]), row.get("notes", "")[:500]))

    def study_all(self) -> List[Dict]:
        return [dict(r) for r in self._run("SELECT * FROM study ORDER BY id", fetch=True)]

    def study_clear(self):
        self._run("DELETE FROM study")
