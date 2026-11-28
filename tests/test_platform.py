"""Auth, per-user isolation, audit log, DB persistence and study endpoints, driven through the real ASGI app (no httpx needed)."""
import asyncio, json, uuid
import pytest
from pathlib import Path
from legalrag import auth, db as dbmod

ROOT = Path(__file__).resolve().parent.parent


def call(app, method, path, body=None, cookie=None, files=None):
    headers = [(b"host", b"t")]
    payload = b""
    if files:
        b = "XBOUNDARY"
        parts = []
        for name, fn, data in files:
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{name}"; filename="{fn}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n")
        payload = b"".join(parts) + f"--{b}--\r\n".encode()
        headers.append((b"content-type", f"multipart/form-data; boundary={b}".encode()))
    elif body is not None:
        payload = json.dumps(body).encode()
        headers.append((b"content-type", b"application/json"))
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    path_, _, qs = path.partition("?")
    scope = {"type": "http", "method": method, "path": path_, "raw_path": path_.encode(), "query_string": qs.encode(), "headers": headers,
             "http_version": "1.1", "scheme": "http", "server": ("t", 80), "client": ("c", 1), "root_path": ""}
    out = {"status": None, "headers": {}, "body": b""}

    async def run():
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": payload, "more_body": False}
            await asyncio.sleep(3600)

        async def send(m):
            if m["type"] == "http.response.start":
                out["status"] = m["status"]
                for k, v in m["headers"]:
                    out["headers"].setdefault(k.decode().lower(), []).append(v.decode())
            elif m["type"] == "http.response.body":
                out["body"] += m.get("body", b"")
        await app(scope, receive, send)
    asyncio.run(run())
    try:
        out["json"] = json.loads(out["body"])
    except Exception:
        out["json"] = None
    return out


def cookie_of(r):
    for h in r["headers"].get("set-cookie", []):
        if h.startswith(auth.COOKIE):
            return h.split(";")[0]


@pytest.fixture(scope="module")
def server():
    import server as srv
    old = auth.AUTH_ON
    auth.AUTH_ON = True
    yield srv
    auth.AUTH_ON = old


def test_password_hash_roundtrip_and_token_tamper():
    h = auth.hash_password("correct horse")
    assert auth.verify_password("correct horse", h) and not auth.verify_password("wrong", h)
    key = b"k" * 32
    t = auth.make_token(7, key)
    assert auth.parse_token(t, key) == 7 and auth.parse_token(t + "x", key) is None and auth.parse_token(t, b"z" * 32) is None
    assert auth.parse_token(auth.make_token(7, key, ttl=-5), key) is None


def test_unauthenticated_api_is_rejected_and_forged_cookie_too(server):
    assert call(server.app, "GET", "/api/documents")["status"] == 401
    assert call(server.app, "GET", "/api/documents", cookie="ll_session=abc.def")["status"] == 401
    assert call(server.app, "GET", "/api/status")["status"] == 200      # open path


def test_register_login_isolation_audit(server):
    a, b = "alice" + uuid.uuid4().hex[:5], "bob" + uuid.uuid4().hex[:5]
    ra = call(server.app, "POST", "/api/auth/register", {"username": a, "password": "correct horse"})
    rb = call(server.app, "POST", "/api/auth/register", {"username": b, "password": "battery staple"})
    assert ra["status"] == 200 and rb["status"] == 200
    ca, cb = cookie_of(ra), cookie_of(rb)
    assert call(server.app, "POST", "/api/auth/register", {"username": a, "password": "x" * 9})["status"] == 409
    assert call(server.app, "POST", "/api/auth/register", {"username": "x", "password": "x" * 9})["status"] == 400
    assert call(server.app, "POST", "/api/auth/register", {"username": "okname", "password": "short"})["status"] == 400
    nda = (ROOT / "sample_docs" / "Mutual_NDA_Northwind_Bluepeak.docx").read_bytes()
    up = call(server.app, "POST", "/api/documents", cookie=ca, files=[("files", "nda.docx", nda)])
    assert up["status"] == 200, up["body"][:200]
    assert len(call(server.app, "GET", "/api/documents", cookie=ca)["json"]) == 1
    assert call(server.app, "GET", "/api/documents", cookie=cb)["json"] == []          # isolation
    did = call(server.app, "GET", "/api/documents", cookie=ca)["json"][0]["id"]
    assert call(server.app, "GET", f"/api/documents/{did}/analysis", cookie=cb)["status"] == 404
    acts = [e["action"] for e in call(server.app, "GET", "/api/audit", cookie=ca)["json"]]
    assert "upload" in acts and "register" in acts
    assert all(e["user"] == a for e in call(server.app, "GET", "/api/audit", cookie=ca)["json"])
    # a non-admin cannot read everyone's log by asking
    third = call(server.app, "POST", "/api/auth/register", {"username": "carol" + uuid.uuid4().hex[:5], "password": "long enough pw"})
    users_in_log = {e["user"] for e in call(server.app, "GET", "/api/audit?all=1", cookie=cookie_of(third))["json"]}
    assert users_in_log == {third["json"]["username"]}


def test_login_throttle_and_wrong_password(server):
    n = "thr" + uuid.uuid4().hex[:5]
    call(server.app, "POST", "/api/auth/register", {"username": n, "password": "correct horse"})
    codes = [call(server.app, "POST", "/api/auth/login", {"username": n, "password": "nope"})["status"] for _ in range(8)]
    assert codes[0] == 401 and 429 in codes
    auth._attempts.clear()
    assert call(server.app, "POST", "/api/auth/login", {"username": n, "password": "correct horse"})["status"] == 200


def test_documents_persist_in_sqlite_across_workspace_instances(tmp_path):
    from legalrag.workspace import Workspace
    d = dbmod.DB(tmp_path / "x.db")
    w1 = Workspace(user_id="u1", db=d)
    w1.add((ROOT / "sample_docs" / "Mutual_NDA_Northwind_Bluepeak.docx").read_bytes(), "nda.docx")
    w2 = Workspace(user_id="u1", db=d)       # simulates a server restart
    assert len(w2.docs) == 1 and len(Workspace(user_id="u2", db=d).docs) == 0
    w2.delete(next(iter(w2.docs)))
    assert len(Workspace(user_id="u1", db=d).docs) == 0


def test_vector_cache_roundtrip(tmp_path):
    import numpy as np
    d = dbmod.DB(tmp_path / "v.db")
    d.vec_put({"k1": np.arange(4, dtype=np.float32)}, "m")
    got = d.vec_get(["k1", "k2"], "m")
    assert list(got) == ["k1"] and got["k1"].tolist() == [0, 1, 2, 3] and d.vec_get(["k1"], "other") == {}


def test_study_endpoints(server):
    n = "st" + uuid.uuid4().hex[:5]
    c = cookie_of(call(server.app, "POST", "/api/auth/register", {"username": n, "password": "long enough pw"}))
    bad = call(server.app, "POST", "/api/study/record", {"participant": "", "condition": "tool", "seconds": 5, "found": 1, "total": 5}, cookie=c)
    assert bad["status"] == 400
    for cond, sec in (("tool", 100), ("manual", 300)):
        assert call(server.app, "POST", "/api/study/record", {"participant": "PX", "condition": cond, "task": "A", "seconds": sec, "found": 4, "total": 5}, cookie=c)["status"] == 200
    r = call(server.app, "GET", "/api/study/results", cookie=c)["json"]
    assert r["analysis"]["paired"] >= 1
    csv = call(server.app, "GET", "/api/study/export.csv", cookie=c)
    assert csv["body"].decode().startswith("participant,condition")
    assert call(server.app, "POST", "/api/study/clear", cookie=c)["status"] in (200, 403)


def test_india_graph_draft_endpoints(server):
    n = "ig" + uuid.uuid4().hex[:5]
    c = cookie_of(call(server.app, "POST", "/api/auth/register", {"username": n, "password": "long enough pw"}))
    data = (ROOT / "sample_docs" / "Master_Services_Agreement_v2_Draft.docx").read_bytes()
    call(server.app, "POST", "/api/documents", cookie=c, files=[("files", "msa.docx", data)])
    did = call(server.app, "GET", "/api/documents", cookie=c)["json"][0]["id"]
    ind = call(server.app, "GET", f"/api/documents/{did}/india", cookie=c)
    assert ind["status"] == 200 and ind["json"]["flags"] and "disclaimer" in ind["json"]
    g = call(server.app, "GET", f"/api/documents/{did}/graph", cookie=c)["json"]
    assert g["svg"].startswith("<svg") and g["graph"]["nodes"]
    d = call(server.app, "POST", f"/api/documents/{did}/draft", {"sender": "Asha"}, cookie=c)["json"]
    assert d["count"] > 0 and d["email"].rstrip().endswith("Asha")
    assert call(server.app, "GET", "/api/documents/nope/india", cookie=c)["status"] == 404
