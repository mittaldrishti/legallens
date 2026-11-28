"""LegalLens AI — Starlette API + single-page web app.  Run:  python server.py  (or  uvicorn server:app)"""
import os
import re
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

from legalrag import study as study_mod, neural, answering, auth, draft as draft_mod, graph as graph_mod, india, evaluation, keydates, llm, playbook as pb, report
from legalrag.ingestion import ocr_available
from legalrag.retrieval import embedding_backend
from legalrag.db import DB
from legalrag.workspace import Workspace, DATA_DIR

ROOT = Path(__file__).resolve().parent
MAX_BYTES = int(os.getenv("LEGALRAG_MAX_MB", "25")) * 1024 * 1024
db = DB(DATA_DIR / "legallens.db")
_registry = {}


class _WS:
    """Resolves to the signed-in user's workspace (or the single local one) for the current request."""
    def _cur(self):
        u = auth.current_user.get() or {"id": "local"}
        key = str(u["id"])
        if key not in _registry:
            _registry[key] = Workspace(user_id=key, db=db)
        return _registry[key]

    def __getattr__(self, name):
        return getattr(self._cur(), name)


ws = _WS()


def who():
    u = auth.current_user.get()
    return u["username"] if u else "local"


async def auth_register(request):
    b = await request.json()
    name, pw = (b.get("username") or "").strip(), b.get("password") or ""
    if not auth.valid_username(name):
        return err("Username: 3-32 letters, digits, . _ -")
    if len(pw) < 8:
        return err("Password must be at least 8 characters.")
    if db.get_user(name):
        return err("That username is taken.", 409)
    uid = db.add_user(name, auth.hash_password(pw))
    db.log(name, "register")
    return _login_response(uid, name)


def _login_response(uid, name):
    r = JSONResponse({"username": name})
    r.set_cookie(auth.COOKIE, auth.make_token(uid, request_key()), httponly=True, samesite="lax", max_age=auth.TTL)
    return r


def request_key():
    return _mw_key[0]


_mw_key = [b""]


async def auth_login(request):
    b = await request.json()
    name, pw = (b.get("username") or "").strip(), b.get("password") or ""
    if auth.throttled(name):
        return err("Too many attempts. Wait a minute.", 429)
    u = db.get_user(name)
    if not u or not auth.verify_password(pw, u["pw_hash"]):
        auth.note_failure(name)
        db.log(name or "?", "login_failed")
        return err("Wrong username or password.", 401)
    db.log(name, "login")
    return _login_response(u["id"], name)


async def auth_logout(request):
    r = JSONResponse({"ok": True})
    r.delete_cookie(auth.COOKIE)
    return r


async def auth_me(request):
    u = auth.current_user.get()
    return JSONResponse({"auth_enabled": auth.AUTH_ON, "user": u})


async def audit_log(request):
    u = auth.current_user.get() or {"username": "local", "admin": True}
    scope_all = request.query_params.get("all") == "1" and u.get("admin")
    return JSONResponse(db.audit(None if scope_all else u["username"]))


def err(msg, status=400):
    return JSONResponse({"error": msg}, status_code=status)


async def index(request):
    return FileResponse(ROOT / "static" / "index.html", headers={"Cache-Control": "no-store"})


def missing_packages():
    import importlib.util as iu

    def have(m):
        try:
            return iu.find_spec(m) is not None
        except Exception:
            return False
    miss = []
    if not any(have(m) for m in ("fitz", "pdfplumber", "pypdf")):
        miss.append("pypdf pdfplumber")
    for mod, pkg in (("docx", "python-docx"), ("sklearn", "scikit-learn"), ("numpy", "numpy"), ("multipart", "python-multipart")):
        if not have(mod):
            miss.append(pkg)
    return miss


async def status(request):
    p = llm.provider()
    return JSONResponse({
        "llm": p, "embeddings": embedding_backend() if ws.docs else ("sentence-transformers" if _has_st() else "TF-IDF + LSA (offline fallback)"),
        "ocr": ocr_available(), "documents": len(ws.docs) if auth.current_user.get() else 0, "max_mb": MAX_BYTES // 1024 // 1024,
        "missing": missing_packages(), "neural": neural.status(), "clause_backend": __import__("legalrag.mlclause", fromlist=["x"]).backend(),
        "auth": auth.AUTH_ON, "user": auth.current_user.get() if auth.AUTH_ON else None,
    })


def _has_st():
    try:
        import importlib.util
        return importlib.util.find_spec("sentence_transformers") is not None
    except Exception:
        return False


async def list_docs(request):
    return JSONResponse(ws.list())


async def upload(request):
    form = await request.form()
    files = [v for k, v in form.multi_items() if hasattr(v, "filename") and v.filename]
    if not files:
        return err("No files received.")
    results, errors = [], []
    for f in files:
        data = await f.read()
        if len(data) > MAX_BYTES:
            errors.append({"name": f.filename, "error": f"File larger than {MAX_BYTES // 1024 // 1024} MB."})
            continue
        try:
            results.append(await run_in_threadpool(ws.add, data, os.path.basename(f.filename)))
            db.log(who(), "upload", os.path.basename(f.filename))
        except Exception as exc:
            errors.append({"name": f.filename, "error": str(exc)})
    return JSONResponse({"added": results, "errors": errors})


async def load_samples(request):
    folder = ROOT / "sample_docs"
    added, errors = [], []
    for p in sorted(folder.glob("*")):
        if p.suffix.lower() in (".pdf", ".docx", ".txt"):
            try:
                added.append(await run_in_threadpool(ws.add, p.read_bytes(), p.name))
            except Exception as exc:
                errors.append({"name": p.name, "error": str(exc)[:300]})
    db.log(who(), "load_samples", f"{len(added)} ok, {len(errors)} failed")
    return JSONResponse({"added": added, "errors": errors})


async def delete_doc(request):
    db.log(who(), "delete_document", request.path_params["id"])
    return JSONResponse({"ok": ws.delete(request.path_params["id"])})


async def clear_docs(request):
    db.log(who(), "delete_all_documents")
    ws.clear()
    return JSONResponse({"ok": True})


async def doc_content(request):
    d = ws.get(request.path_params["id"])
    if not d:
        return err("Document not found.", 404)
    return JSONResponse({"doc": ws.public(d), "chunks": [{k: c[k] for k in ("chunk_id", "page", "page_estimated", "section", "text", "idx")} for c in d["chunks"]]})


def _persp(request):
    p = request.query_params.get("perspective", "neutral")
    return p if p in ("neutral", "provider", "client") else "neutral"


async def doc_analysis(request):
    did = request.path_params["id"]
    if not ws.get(did):
        return err("Document not found.", 404)
    return JSONResponse(await run_in_threadpool(ws.analysis, did, _persp(request)))


async def playbook_default(request):
    return JSONResponse(pb.DEFAULT_PLAYBOOK)


async def doc_playbook(request):
    did = request.path_params["id"]
    if not ws.get(did):
        return err("Document not found.", 404)
    body = await request.json()
    rules = body.get("rules")
    if not isinstance(rules, list) or not all(isinstance(r, dict) and "name" in r and "type" in r for r in rules):
        return err("Playbook must be a JSON list of rules with 'name' and 'type'.")
    a = await run_in_threadpool(ws.analysis, did, "neutral", rules)
    return JSONResponse(a["playbook"])


async def doc_india(request):
    did = request.path_params["id"]
    d = ws.get(did)
    if not d:
        return err("Document not found.", 404)
    a = await run_in_threadpool(ws.analysis, did)
    return JSONResponse(await run_in_threadpool(india.check, d["chunks"], d["type"]["type"], a["facts"]))


async def doc_graph(request):
    did = request.path_params["id"]
    d = ws.get(did)
    if not d:
        return err("Document not found.", 404)
    a = await run_in_threadpool(ws.analysis, did)
    g = graph_mod.build(a, d["chunks"])
    return JSONResponse({"graph": g, "svg": graph_mod.to_svg(g)})


async def doc_draft(request):
    did = request.path_params["id"]
    if not ws.get(did):
        return err("Document not found.", 404)
    try:
        body = await request.json()
    except Exception:
        body = {}
    a = await run_in_threadpool(ws.analysis, did, _persp(request))
    db.log(who(), "draft_negotiation", did)
    return JSONResponse(draft_mod.build(a, sender=(body.get("sender") or "[Your name]")[:80], counterparty=(body.get("counterparty") or "")[:120]))


async def study_tasks_ep(request):
    return JSONResponse(study_mod.tasks())


async def study_record(request):
    try:
        row = study_mod.validate(await request.json())
    except (ValueError, TypeError) as e:
        return err(str(e))
    db.study_add(row)
    db.log(who(), "study_record", f"{row['participant']}/{row['condition']}/{row['task']}")
    return JSONResponse({"ok": True})


async def study_results(request):
    rows = db.study_all()
    return JSONResponse({"rows": rows, "analysis": study_mod.analyse(rows)})


async def study_csv(request):
    from starlette.responses import Response
    return Response(study_mod.to_csv(db.study_all()), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=study_results.csv"})


async def study_clear(request):
    u = auth.current_user.get() or {}
    if auth.AUTH_ON and not u.get("admin"):
        return err("Only an admin can clear study data.", 403)
    db.study_clear()
    db.log(who(), "study_clear")
    return JSONResponse({"ok": True})


async def doc_calendar(request):
    did = request.path_params["id"]
    d = ws.get(did)
    if not d:
        return err("Document not found.", 404)
    a = await run_in_threadpool(ws.analysis, did)
    name = re.sub(r"[^\w.-]+", "_", d["name"].rsplit(".", 1)[0]) + "_key_dates.ics"
    ics = keydates.to_ics(d["name"], a["keydates"]["events"])
    return Response(ics, media_type="text/calendar", headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def portfolio(request):
    ids = [i for i in request.query_params.get("doc_ids", "").split(",") if i]
    if not ws.docs:
        return err("Upload documents first.")
    return JSONResponse(await run_in_threadpool(ws.portfolio, ids, _persp(request)))


async def clause_search(request):
    ids = [i for i in request.query_params.get("doc_ids", "").split(",") if i]
    name = request.query_params.get("name", "")
    return JSONResponse(await run_in_threadpool(ws.clause_search, name, ids, _persp(request)))


async def eval_run(request):
    def work():
        return {"retrieval": evaluation.retrieval_ablation(5), "clauses": evaluation.clause_eval()}
    return JSONResponse(await run_in_threadpool(work))


async def doc_redacted(request):
    did = request.path_params["id"]
    d = ws.get(did)
    if not d:
        return err("Document not found.", 404)
    text = await run_in_threadpool(ws.redacted, did)
    name = re.sub(r"[^\w.-]+", "_", d["name"].rsplit(".", 1)[0]) + "_redacted.txt"
    return PlainTextResponse(text, headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def chunk_context(request):
    cid = request.query_params.get("chunk_id", "")
    if ":" not in cid:
        return err("chunk_id required")
    ctx = ws.context(cid, radius=int(request.query_params.get("radius", 1)))
    return JSONResponse(ctx) if ctx else err("Not found", 404)


def _do_chat(body):
    q = (body.get("question") or "").strip()
    if not q:
        return {"error": "Question is empty."}
    idx = ws.index()
    if idx is None:
        return {"error": "Upload a document first."}
    doc_ids = [d for d in (body.get("doc_ids") or []) if d in ws.docs] or None
    opts = body.get("options") or {}
    history = body.get("history") or []
    t0 = time.time()
    rq = answering.rewrite_followup(q, history)
    res = idx.search(rq, top_k=max(2, min(12, int(opts.get("top_k", 5)))), doc_ids=doc_ids, mode=opts.get("mode", "hybrid"),
                     expand=opts.get("expand", True), rerank=opts.get("rerank", True), mmr=opts.get("mmr", True))
    if rq != q:
        res["trace"]["steps"].insert(0, {"name": "Follow-up rewrite", "detail": f"Search query made self-contained: “{rq[:140]}”"})
    ans = answering.answer(q, res["hits"], res["trace"], history=history, use_llm=opts.get("use_llm", True))
    hits = [{k: h[k] for k in ("chunk_id", "doc_id", "document", "page", "page_estimated", "section", "text", "score", "coverage", "matched_terms")} for h in res["hits"]]
    res["trace"]["total_ms"] = round(1000 * (time.time() - t0))
    return {"question": q, **ans, "sources": hits, "trace": res["trace"]}


async def chat(request):
    body = await request.json()
    out = await run_in_threadpool(_do_chat, body)
    db.log(who(), "ask", f"{len(body.get('question',''))} chars, {len(body.get('doc_ids') or [])} docs")
    return JSONResponse(out, status_code=400 if "error" in out else 200)


async def compare(request):
    body = await request.json()
    a, b = body.get("a"), body.get("b")
    if a not in ws.docs or b not in ws.docs:
        return err("Pick two uploaded documents.")
    if a == b:
        return err("Pick two different documents.")
    return JSONResponse(await run_in_threadpool(ws.compare, a, b))


async def export_report(request):
    ids = [i for i in request.query_params.get("doc_ids", "").split(",") if i in ws.docs]
    if not ids:
        return err("No documents selected.")
    analyses = [await run_in_threadpool(ws.analysis, i, _persp(request)) for i in ids]
    fmt = request.query_params.get("format", "md")
    db.log(who(), "export_report", fmt)
    if fmt == "html":
        return Response(report.to_html(analyses), media_type="text/html",
                        headers={"Content-Disposition": 'attachment; filename="legallens_report.html"'})
    return Response(report.to_markdown(analyses), media_type="text/markdown",
                    headers={"Content-Disposition": 'attachment; filename="legallens_report.md"'})


routes = [
    Route("/", index),
    Route("/api/status", status),
    Route("/api/documents", list_docs, methods=["GET"]),
    Route("/api/documents", upload, methods=["POST"]),
    Route("/api/documents", clear_docs, methods=["DELETE"]),
    Route("/api/samples", load_samples, methods=["POST"]),
    Route("/api/documents/{id}", delete_doc, methods=["DELETE"]),
    Route("/api/documents/{id}/content", doc_content),
    Route("/api/documents/{id}/analysis", doc_analysis),
    Route("/api/documents/{id}/redacted", doc_redacted),
    Route("/api/documents/{id}/playbook", doc_playbook, methods=["POST"]),
    Route("/api/documents/{id}/calendar.ics", doc_calendar),
    Route("/api/playbook/default", playbook_default),
    Route("/api/portfolio", portfolio),
    Route("/api/clauses", clause_search),
    Route("/api/eval", eval_run),
    Route("/api/documents/{id}/india", doc_india),
    Route("/api/documents/{id}/graph", doc_graph),
    Route("/api/documents/{id}/draft", doc_draft, methods=["POST"]),
    Route("/api/study/tasks", study_tasks_ep),
    Route("/api/study/record", study_record, methods=["POST"]),
    Route("/api/study/results", study_results),
    Route("/api/study/export.csv", study_csv),
    Route("/api/study/clear", study_clear, methods=["POST"]),
    Route("/api/auth/register", auth_register, methods=["POST"]),
    Route("/api/auth/login", auth_login, methods=["POST"]),
    Route("/api/auth/logout", auth_logout, methods=["POST"]),
    Route("/api/auth/me", auth_me),
    Route("/api/audit", audit_log),
    Route("/api/context", chunk_context),
    Route("/api/chat", chat, methods=["POST"]),
    Route("/api/compare", compare, methods=["POST"]),
    Route("/api/report", export_report),
    Mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static"),
]
app = Starlette(routes=routes)
_mw = auth.AuthMiddleware(app, db, DATA_DIR)
_mw_key[0] = _mw.key
app = _mw

if __name__ == "__main__":
    _m = missing_packages()
    if _m:
        print("\n!! Missing packages: " + ", ".join(_m) + "\n!! Fix with:  pip install --no-cache-dir " + " ".join(_m) + "   (or: pip install -r requirements.txt)\n")
    import uvicorn
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    print(f"\n  LegalLens AI running at http://{host}:{port}\n")
    uvicorn.run(app, host=host, port=port, log_level="warning")
