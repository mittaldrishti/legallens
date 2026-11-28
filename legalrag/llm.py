"""Optional LLM access via plain HTTPS (OpenAI-compatible or Anthropic). No SDK needed."""
import json
import os
import urllib.request
import urllib.error
from typing import Dict, List, Optional


def provider(override: Optional[Dict] = None) -> Optional[Dict]:
    """override = {"name": "openai"|"anthropic", "model", "base_url", "api_key"} lets scripts target any
    OpenAI-compatible endpoint (OpenAI, Ollama, vLLM, LM Studio...) or Anthropic without touching env vars."""
    if override:
        return dict(override, name=override.get("name", "openai"))
    if os.getenv("ANTHROPIC_API_KEY"):
        return {"name": "anthropic", "model": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")}
    if os.getenv("OPENAI_API_KEY"):
        return {"name": "openai", "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini")}
    return None


def _post(url: str, headers: Dict, body: Dict, timeout: int = 120) -> Dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=dict(headers, **{"Content-Type": "application/json"}))
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def complete(system: str, messages: List[Dict], max_tokens: int = 900, override: Optional[Dict] = None) -> str:
    p = provider(override)
    if not p:
        raise RuntimeError("No LLM configured")
    if p["name"] == "anthropic":
        data = _post(p.get("base_url", "https://api.anthropic.com").rstrip("/") + "/v1/messages",
                     {"x-api-key": p.get("api_key") or os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                     {"model": p["model"], "max_tokens": max_tokens, "temperature": 0.1, "system": system, "messages": messages})
        return "".join(b.get("text", "") for b in data.get("content", []))
    base = (p.get("base_url") or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
    data = _post(f"{base}/chat/completions", {"Authorization": "Bearer " + (p.get("api_key") or os.environ.get("OPENAI_API_KEY", "none"))},
                 {"model": p["model"], "temperature": 0.1, "max_tokens": max_tokens,
                  "messages": [{"role": "system", "content": system}] + messages})
    return data["choices"][0]["message"]["content"]
