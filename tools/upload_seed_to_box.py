#!/usr/bin/env python3
"""Upload the six FAKE seed files to Box through the Sprites gateway."""
from __future__ import annotations

import json
import mimetypes
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

FOLDER_NAME = "Year-End Defense Sweater FAKE"


def gateway_base() -> str:
    out = subprocess.check_output(["sprite-env", "connectors", "find", "box"], text=True)
    data = json.loads(out)
    if data.get("match") != "connected":
        raise RuntimeError(f"Box connector match={data.get('match')}")
    return data["connector"]["gateway_base_url"].rstrip("/")


def request_json(method: str, url: str, payload: dict | None = None) -> tuple[int, dict]:
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"} if body else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")
        try:
            return exc.code, json.loads(raw or "{}")
        except json.JSONDecodeError:
            return exc.code, {"raw": raw}


def upload_file(base: str, folder_id: str, path: Path) -> dict:
    boundary = "----year-end-sweater-" + uuid.uuid4().hex
    attrs = json.dumps({"name": path.name, "parent": {"id": folder_id}})
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    body = b"".join(
        [
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="attributes"\r\n\r\n',
            attrs.encode(),
            b"\r\n",
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'.encode(),
            f"Content-Type: {mime}\r\n\r\n".encode(),
            path.read_bytes(),
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
    )
    req = urllib.request.Request(
        f"{base}/upload/files/content",
        data=body,
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return {"status": resp.status, "body": json.loads(resp.read().decode() or "{}")}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")
        try:
            parsed = json.loads(raw or "{}")
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return {"status": exc.code, "body": parsed}


def main() -> int:
    base = gateway_base()
    status, root = request_json("GET", f"{base}/2.0/folders/0/items?limit=1000")
    if status >= 400:
        print(json.dumps({"ok": False, "step": "list_root", "status": status, "body": root}, indent=2))
        return 1
    folder = next(
        (e for e in root.get("entries", []) if e.get("type") == "folder" and e.get("name") == FOLDER_NAME),
        None,
    )
    if folder is None:
        status, created = request_json(
            "POST", f"{base}/2.0/folders", {"name": FOLDER_NAME, "parent": {"id": "0"}}
        )
        if status >= 400:
            print(json.dumps({"ok": False, "step": "create_folder", "status": status, "body": created}, indent=2))
            return 1
        folder = created
    folder_id = str(folder["id"])

    status, listing = request_json("GET", f"{base}/2.0/folders/{folder_id}/items?limit=1000")
    if status >= 400:
        print(json.dumps({"ok": False, "step": "list_folder", "status": status, "body": listing}, indent=2))
        return 1
    existing = {e.get("name"): e for e in listing.get("entries", []) if e.get("type") == "file"}

    seed_dir = Path(__file__).resolve().parent.parent / "seed"
    if not seed_dir.exists():
        seed_dir = Path("/home/sprite/seed")
    results = []
    for path in sorted(seed_dir.iterdir()):
        if not path.is_file():
            continue
        if path.name in existing:
            results.append({"name": path.name, "action": "exists", "id": existing[path.name].get("id")})
            continue
        result = upload_file(base, folder_id, path)
        entries = result["body"].get("entries") or []
        results.append(
            {
                "name": path.name,
                "action": "uploaded" if result["status"] < 400 else "failed",
                "status": result["status"],
                "id": entries[0].get("id") if entries else None,
                "error": None if result["status"] < 400 else result["body"],
            }
        )

    status, final = request_json("GET", f"{base}/2.0/folders/{folder_id}/items?limit=1000")
    names = sorted(e.get("name") for e in final.get("entries", []))
    ok = status < 400 and all(r["action"] in {"uploaded", "exists"} for r in results) and len(results) == 6
    print(
        json.dumps(
            {"ok": ok, "folder": {"id": folder_id, "name": FOLDER_NAME}, "results": results, "final_names": names},
            indent=2,
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
