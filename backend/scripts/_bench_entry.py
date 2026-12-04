"""Bench entry APIs used by the today page; no secrets printed."""
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def call(method, path, body=None, token=None, timeout=90):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            ms = round((time.perf_counter() - t0) * 1000)
            return r.status, json.loads(raw) if raw.strip() else {}, ms
    except Exception as e:
        return 0, {"err": f"{type(e).__name__}: {e}"}, round((time.perf_counter() - t0) * 1000)


code, data, ms = call("POST", "/api/auth/login", {"username": "demo", "password": "demo1234"})
print("login", code, f"{ms}ms")
token = data.get("access_token")
if not token:
    print(data)
    raise SystemExit(1)

paths = [
    "/api/health",
    "/api/meta",
    "/api/goals",
    "/api/dashboard",
    "/api/dashboard?goal_id=1",
    "/api/commitments?goal_id=1",
    "/api/commitments/stats?goal_id=1",
    "/api/goals/1/cognitive-load",
    "/api/goals/1/flashcards",
]
for path in paths:
    c, p, ms = call("GET", path, token=None if path in ("/api/health", "/api/meta") else token)
    note = ""
    if isinstance(p, dict) and p.get("err"):
        note = p["err"][:120]
    elif path.startswith("/api/dashboard") and isinstance(p, dict):
        note = f"tasks={len(p.get('today_tasks') or [])}"
    elif path == "/api/goals" and isinstance(p, list):
        note = f"n={len(p)}"
    print(f"{c} {ms:>6}ms {path} {note}")
