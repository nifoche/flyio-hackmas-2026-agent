#!/usr/bin/env python3
import json
import subprocess
import urllib.error
import urllib.request
import uuid

out = subprocess.check_output(["sprite-env", "connectors", "find", "box"], text=True)
base = json.loads(out)["connector"]["gateway_base_url"].rstrip("/")


def req(method, path):
    r = urllib.request.Request(base + path, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(raw or "{}")
        except json.JSONDecodeError:
            return e.code, {"raw": raw}


status, root = req("GET", "/2.0/folders/0/items?limit=1000")
folder = next(e for e in root["entries"] if e.get("name") == "Year-End Defense Sweater FAKE")
status, listing = req("GET", f"/2.0/folders/{folder['id']}/items?limit=1000")
deleted = []
for e in listing.get("entries", []):
    if e.get("name") == "year-end-defense-status-FAKE.json":
        payload = json.dumps({
            "fake_data": True,
            "warning": "FAKE DATA — fictional Hack-mas demo status only.",
            "app": "Year-End Defense Sweater",
            "processed_task_ids": [],
            "last_approved_task_id": None,
        }, indent=2, sort_keys=True).encode()
        boundary = "----reset-" + uuid.uuid4().hex
        body_bytes = b"".join([
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="attributes"\r\n\r\n',
            json.dumps({"name": "year-end-defense-status-FAKE.json"}).encode(),
            b"\r\n",
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="file"; filename="year-end-defense-status-FAKE.json"\r\n',
            b"Content-Type: application/json\r\n\r\n",
            payload,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ])
        r = urllib.request.Request(
            base + f"/upload/files/{e['id']}/content",
            data=body_bytes,
            method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                s = resp.status
                body = json.loads(resp.read().decode() or "{}")
        except urllib.error.HTTPError as exc:
            s = exc.code
            body = {"raw": exc.read().decode(errors="replace")}
        deleted.append({"id": e["id"], "status": s, "body": body})
status, final = req("GET", f"/2.0/folders/{folder['id']}/items?limit=1000")
print(json.dumps({"deleted": deleted, "final_names": sorted(e["name"] for e in final.get("entries", []))}, indent=2))
