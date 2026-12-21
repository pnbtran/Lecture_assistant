"""Single local transport. No proxy, redirect, cloud fallback or remote download."""
import os

for flag in ("HF_HUB_OFFLINE", "HF_HUB_DISABLE_TELEMETRY", "TRANSFORMERS_OFFLINE",
             "DO_NOT_TRACK", "OLLAMA_NO_CLOUD"):
    os.environ[flag] = "1"

BASE = "http://127.0.0.1:11434"
MODELS = frozenset({"qwen3.5:9b", "bge-m3", "bge-m3:latest", "gemma3:4b"})


def host():
    if os.getenv("OLLAMA_HOST", BASE) not in (BASE, "127.0.0.1:11434"):
        raise ValueError("OFFLINE: chỉ cho phép Ollama 127.0.0.1:11434")
    return BASE


def request(route, *, timeout, json=None):
    import requests
    base = host()
    if route not in ("/api/version", "/api/embed", "/api/generate"):
        raise ValueError("OFFLINE: API chưa duyệt")
    with requests.Session() as client:
        client.trust_env = False

        def send(path, payload=None):
            response = client.request("GET" if payload is None else "POST",
                                      base + path, json=payload, timeout=timeout,
                                      allow_redirects=False)
            if 300 <= response.status_code < 400:
                raise RuntimeError("OFFLINE: từ chối chuyển hướng")
            return response

        if route == "/api/version":
            if json is not None:
                raise ValueError("OFFLINE: yêu cầu không hợp lệ")
            return send(route)
        model = json["model"]
        if model not in MODELS:
            raise ValueError("OFFLINE: model chưa duyệt")
        info = send("/api/show", {"model": model})
        info.raise_for_status()
        meta = info.json()
        if (not meta.get("model_info") or meta.get("remote_host")
                or meta.get("remote_model") or meta.get("details", {}).get("remote_host")):
            raise RuntimeError("OFFLINE: không xác nhận được model cục bộ")
        return send(route, json)
