import os, sys
from pathlib import Path
os.environ["LEGALRAG_PERSIST"] = "0"
os.environ["LEGALRAG_EMBEDDINGS"] = "lsa"
import tempfile
os.environ["LEGALRAG_DATA"] = tempfile.mkdtemp(prefix="ll_test_")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import pytest
from legalrag.workspace import Workspace

@pytest.fixture(scope="session")
def ws():
    w = Workspace()
    for p in sorted((ROOT / "sample_docs").glob("*")):
        if p.suffix in (".pdf", ".docx"):
            w.add(p.read_bytes(), p.name)
    return w

@pytest.fixture(scope="session")
def ids(ws):
    return {d["name"]: d["id"] for d in ws.list()}
