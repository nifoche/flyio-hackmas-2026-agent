#!/usr/bin/env python3
import json
import re
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8080"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return r.read().decode()


def post(path, data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(BASE + path, data=body, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode()


def csrf(html):
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    if not m:
        raise RuntimeError("csrf not found")
    return m.group(1)


state0 = json.loads(get("/api/state"))
html0 = get("/")
reject_html = post("/reject", {"csrf": csrf(html0), "task_id": state0["proposal"]["task_id"]})
state1 = json.loads(get("/api/state"))
html1 = get("/")
approve_html = post("/approve", {"csrf": csrf(html1), "task_id": state1["proposal"]["task_id"]})
state2 = json.loads(get("/api/state"))
html2 = get("/")
refresh_html = post("/refresh", {"csrf": csrf(html2)})
state3 = json.loads(get("/api/state"))

print(json.dumps({
    "initial": {"source_mode": state0["source_mode"], "source_label": state0["source_label"], "files": len(state0["files_read"]), "open": state0["open_count"], "done": state0["done_count"], "fingerprint": state0["fingerprint"], "proposal": state0["proposal"]["task_id"]},
    "reject": {"open": state1["open_count"], "done": state1["done_count"], "fingerprint": state1["fingerprint"], "unchanged": state0["fingerprint"] == state1["fingerprint"], "html_has_unchanged": "unchanged" in reject_html.lower()},
    "approve": {"open": state2["open_count"], "done": state2["done_count"], "fingerprint": state2["fingerprint"], "proposal": state2["proposal"]["task_id"] if state2.get("proposal") else None, "html_has_box": "box" in approve_html.lower()},
    "refresh": {"source_mode": state3["source_mode"], "files": state3["files_read"], "open": state3["open_count"], "done": state3["done_count"], "fingerprint": state3["fingerprint"]},
}, indent=2))
