#!/usr/bin/env python3
"""Year-End Defense Sweater.

A deliberately loud, approval-first personal agent for Fly.io Hack-mas.
Python standard library only.

Safety model:
* Demo data is fictional and marked FAKE DATA.
* Reading Box never changes Box.
* Rejecting the agent's proposal changes no task and writes nothing.
* Approving exactly one proposal is the only write path. In Box mode the
  status file is written first; the in-memory task is marked done only after
  Box accepts that write.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import math
import os
import re
import secrets
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterable

APP_DIR = Path(__file__).resolve().parent
SEED_DIR = APP_DIR / "seed"
STATUS_FILENAME = "year-end-defense-status-FAKE.json"
MAX_BOX_FILE_BYTES = 256 * 1024
TEXT_EXTENSIONS = {".csv", ".txt", ".md", ".json"}
CATEGORY_WEIGHT = {
    "invoice": 15,
    "expense": 14,
    "commerce": 13,
    "personal": 10,
    "home": 8,
    "sweepstakes": 6,
}


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def parse_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value).replace(",", "").strip()))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Task:
    task_id: str
    title: str
    category: str
    due_date: date | None
    amount_jpy: int
    age_days: int
    status: str
    next_action: str
    evidence: str
    source_name: str
    source_file_id: str | None = None
    score: int = 0
    reasons: tuple[str, ...] = ()

    @property
    def is_open(self) -> bool:
        return self.status.lower() not in {"done", "processed", "closed", "complete", "completed"}


@dataclass
class SourceSnapshot:
    mode: str  # "box" or "seed"
    label: str
    tasks: list[Task]
    detail: str
    gateway_base_url: str | None = None
    status_file_id: str | None = None
    status_parent_id: str = "0"
    processed_ids: set[str] = field(default_factory=set)
    files_read: list[str] = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        payload = [
            {
                "id": task.task_id,
                "status": task.status,
                "title": task.title,
                "due": task.due_date.isoformat() if task.due_date else None,
                "amount": task.amount_jpy,
            }
            for task in sorted(self.tasks, key=lambda item: item.task_id)
        ]
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(raw).hexdigest()[:12]


def task_from_mapping(row: dict[str, Any], source_name: str, source_file_id: str | None = None) -> Task | None:
    title = str(row.get("title") or row.get("task") or "").strip()
    task_id = str(row.get("task_id") or row.get("id") or "").strip()
    if not title or not task_id:
        return None
    return Task(
        task_id=task_id,
        title=title,
        category=str(row.get("category") or "general").strip().lower(),
        due_date=parse_date(str(row.get("due_date") or row.get("due") or "")),
        amount_jpy=max(0, parse_int(row.get("amount_jpy") or row.get("amount") or 0)),
        age_days=max(0, parse_int(row.get("age_days") or row.get("age") or 0)),
        status=str(row.get("status") or "open").strip().lower(),
        next_action=str(row.get("next_action") or row.get("action") or "Review this item").strip(),
        evidence=str(row.get("evidence") or "FAKE DATA").strip(),
        source_name=source_name,
        source_file_id=source_file_id,
    )


def parse_csv_tasks(text: str, source_name: str, source_file_id: str | None = None) -> list[Task]:
    # Allow a leading FAKE DATA comment line in uploaded copies.
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    if not reader.fieldnames:
        return []
    tasks: list[Task] = []
    for row in reader:
        task = task_from_mapping({str(k).strip(): v for k, v in row.items() if k}, source_name, source_file_id)
        if task:
            tasks.append(task)
    return tasks


def parse_text_tasks(text: str, source_name: str, source_file_id: str | None = None) -> list[Task]:
    tasks: list[Task] = []
    for block in re.split(r"\n---\s*\n", text):
        row: dict[str, str] = {}
        for line in block.splitlines():
            match = re.match(r"^([a-z_]+):\s*(.+)$", line.strip())
            if match:
                row[match.group(1)] = match.group(2).strip()
        task = task_from_mapping(row, source_name, source_file_id)
        if task:
            tasks.append(task)
    return tasks


def parse_task_file(name: str, content: bytes, source_file_id: str | None = None) -> list[Task]:
    text = content.decode("utf-8-sig", errors="replace")
    suffix = Path(name).suffix.lower()
    if suffix == ".csv":
        return parse_csv_tasks(text, name, source_file_id)
    if suffix in {".txt", ".md"}:
        return parse_text_tasks(text, name, source_file_id)
    if suffix == ".json" and name != STATUS_FILENAME:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        rows = data if isinstance(data, list) else data.get("tasks", []) if isinstance(data, dict) else []
        return [
            task
            for row in rows
            if isinstance(row, dict)
            for task in [task_from_mapping(row, name, source_file_id)]
            if task
        ]
    return []


def score_task(task: Task, today: date) -> Task:
    reasons: list[str] = []
    score = 0

    if task.due_date is None:
        score += 4
        reasons.append("no due date found, so it needs a human decision")
    else:
        days = (task.due_date - today).days
        if days < 0:
            due_points = 40
            reasons.append(f"{abs(days)} day(s) overdue")
        elif days == 0:
            due_points = 38
            reasons.append("due today")
        elif days == 1:
            due_points = 34
            reasons.append("due tomorrow")
        elif days <= 3:
            due_points = 28
            reasons.append(f"due in {days} days")
        elif days <= 7:
            due_points = 20
            reasons.append(f"due in {days} days")
        elif days <= 14:
            due_points = 12
            reasons.append(f"due in {days} days")
        else:
            due_points = 5
            reasons.append(f"due in {days} days")
        score += due_points

    if task.amount_jpy > 0:
        amount_points = min(25, round(math.log10(task.amount_jpy + 1) * 5))
        score += amount_points
        reasons.append(f"¥{task.amount_jpy:,} is tied to the outcome")
    else:
        reasons.append("no money attached, but the deadline still matters")

    age_points = min(20, task.age_days)
    score += age_points
    if task.age_days >= 14:
        reasons.append(f"waiting {task.age_days} days — this is becoming sweater lint")
    elif task.age_days > 0:
        reasons.append(f"waiting {task.age_days} day(s)")

    category_points = CATEGORY_WEIGHT.get(task.category, 7)
    score += category_points
    reasons.append(f"{task.category} work gets {category_points} category points")

    return replace(task, score=min(100, score), reasons=tuple(reasons))


def rank_tasks(tasks: Iterable[Task], today: date, processed_ids: set[str] | None = None) -> list[Task]:
    processed = processed_ids or set()
    scored = []
    for task in tasks:
        if task.task_id in processed and task.is_open:
            task = replace(task, status="done")
        scored.append(score_task(task, today))
    return sorted(
        scored,
        key=lambda task: (
            not task.is_open,
            -task.score,
            task.due_date or date.max,
            -task.amount_jpy,
            task.task_id,
        ),
    )


def load_seed_snapshot(today: date, detail: str = "Local seed files are in use.") -> SourceSnapshot:
    tasks: list[Task] = []
    files: list[str] = []
    for path in sorted(SEED_DIR.iterdir()):
        if path.is_file() and path.suffix.lower() in TEXT_EXTENSIONS:
            parsed = parse_task_file(path.name, path.read_bytes())
            if parsed:
                tasks.extend(parsed)
                files.append(path.name)
    if not tasks:
        raise RuntimeError(f"No seed tasks found in {SEED_DIR}")
    return SourceSnapshot(
        mode="seed",
        label="SEED FALLBACK",
        tasks=rank_tasks(tasks, today),
        detail=detail,
        files_read=files,
    )


class BoxError(RuntimeError):
    pass


def _walk_dicts(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def extract_box_gateway(payload: Any) -> str | None:
    """Extract a connected Box gateway_base_url from sprite-env/list JSON."""
    if isinstance(payload, dict) and payload.get("match") not in {None, "connected"}:
        # A restricted/available result must not be treated as usable.
        if payload.get("match") in {"restricted", "available", "none", "unsupported"}:
            return None
    candidates: list[str] = []
    for item in _walk_dicts(payload):
        gateway = item.get("gateway_base_url") or item.get("gatewayBaseUrl")
        if not isinstance(gateway, str) or not gateway.startswith(("http://", "https://")):
            continue
        identity = " ".join(
            str(item.get(key) or "")
            for key in ("provider", "provider_name", "name", "service", "display_name", "slug")
        ).lower()
        if "box" in identity or "/gateway/box/" in gateway:
            candidates.append(gateway.rstrip("/"))
    return candidates[0] if candidates else None


def discover_box_gateway(
    *,
    opener: Callable[..., Any] = urllib.request.urlopen,
    runner: Callable[..., Any] = subprocess.run,
) -> tuple[str | None, str]:
    """Find the Box connector without ever handling a Box credential.

    Order:
    1. BOX_GATEWAY_BASE_URL explicit override.
    2. SPRITES_GATEWAY_BASE_URL + BOX_CONNECTION_ID (Sprites 1 or 2 base).
    3. `sprite-env connectors find box` inside Sprites 2.
    4. Gateway list HTTP endpoints for Sprites 2, then Sprites 1.
    """
    explicit = os.environ.get("BOX_GATEWAY_BASE_URL", "").strip().rstrip("/")
    if explicit:
        return explicit, "BOX_GATEWAY_BASE_URL override"

    gateway_root = os.environ.get("SPRITES_GATEWAY_BASE_URL", "").strip().rstrip("/")
    connection_id = os.environ.get("BOX_CONNECTION_ID", "").strip()
    if gateway_root and connection_id:
        return f"{gateway_root}/box/{urllib.parse.quote(connection_id, safe='')}", "gateway root + connection id"

    errors: list[str] = []
    commands = [
        ["sprite-env", "connectors", "find", "box"],
        ["/.sprite/bin/sprite-env", "connectors", "find", "box"],
    ]
    custom_command = os.environ.get("SPRITE_ENV_COMMAND", "").strip()
    if custom_command:
        commands.insert(0, [custom_command, "connectors", "find", "box"])

    for command in commands:
        try:
            result = runner(command, capture_output=True, text=True, timeout=8, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            errors.append(f"{command[0]}: {exc.__class__.__name__}")
            continue
        if getattr(result, "returncode", 1) != 0:
            errors.append(f"{command[0]} exited {getattr(result, 'returncode', '?')}")
            continue
        try:
            payload = json.loads(result.stdout)
        except (TypeError, json.JSONDecodeError):
            errors.append(f"{command[0]} returned non-JSON")
            continue
        gateway = extract_box_gateway(payload)
        if gateway:
            return gateway, "sprite-env connectors find box"
        match = payload.get("match") if isinstance(payload, dict) else None
        errors.append(f"sprite-env match={match or 'unknown'}")

    list_urls = []
    configured_list = os.environ.get("SPRITES_GATEWAY_LIST_URL", "").strip()
    if configured_list:
        list_urls.append(configured_list)
    # Avoid surprise external calls during ordinary local runs. Inside a
    # Sprite, /home/sprite or sprite-env is present; operators can also opt
    # in explicitly for Sprites 1.
    in_sprite = Path("/home/sprite").exists() or Path("/.sprite/bin/sprite-env").exists()
    if in_sprite or env_bool("ENABLE_SPRITES_GATEWAY_LIST"):
        list_urls.extend(
            [
                "http://sprite.internal/v1/gateway/list?provider=box",
                "https://api.sprites.dev/v1/gateway/list?provider=box",
            ]
        )
    for url in dict.fromkeys(list_urls):
        try:
            request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "year-end-defense-sweater/1.0"})
            with opener(request, timeout=8) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # Discovery failure is expected locally.
            errors.append(f"gateway list {urllib.parse.urlparse(url).netloc}: {exc.__class__.__name__}")
            continue
        gateway = extract_box_gateway(payload)
        if gateway:
            return gateway, f"gateway list at {urllib.parse.urlparse(url).netloc}"
        errors.append(f"gateway list {urllib.parse.urlparse(url).netloc}: no connected Box entry")

    return None, "; ".join(errors[-4:]) or "Box connector not discovered"


class BoxGatewayClient:
    """Small Box client for the Sprites connector gateway.

    The gateway attaches OAuth credentials. This code intentionally sends no
    Authorization header and never sees a Box token.

    Gateway paths verified for the Sprites Box connector:
    * GET  {gateway}/2.0/folders/{folder_id}/items
    * GET  {gateway}/2.0/files/{file_id}/content
    * POST {gateway}/upload/files/content
    * POST {gateway}/upload/files/{file_id}/content
    """

    def __init__(
        self,
        gateway_base_url: str,
        *,
        opener: Callable[..., Any] = urllib.request.urlopen,
        timeout: float = 20,
    ) -> None:
        self.gateway_base_url = gateway_base_url.rstrip("/")
        self.opener = opener
        self.timeout = timeout
        self.api_prefix = os.environ.get("BOX_API_PREFIX", "/2.0").strip()
        if self.api_prefix and not self.api_prefix.startswith("/"):
            self.api_prefix = "/" + self.api_prefix
        self.upload_path = os.environ.get("BOX_UPLOAD_PATH", "/upload/files/content").strip()
        if not self.upload_path.startswith("/"):
            self.upload_path = "/" + self.upload_path

    def _url(self, path: str) -> str:
        return self.gateway_base_url + "/" + path.lstrip("/")

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        request_headers = {
            "Accept": "application/json, text/plain, text/csv;q=0.9, */*;q=0.5",
            "User-Agent": "year-end-defense-sweater/1.0",
        }
        if headers:
            request_headers.update(headers)
        request = urllib.request.Request(self._url(path), data=body, headers=request_headers, method=method)
        try:
            with self.opener(request, timeout=self.timeout) as response:
                status = int(getattr(response, "status", 200))
                response_headers = {str(k).lower(): str(v) for k, v in response.headers.items()}
                return status, response_headers, response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise BoxError(f"Box gateway {method} {path} returned HTTP {exc.code}: {detail}") from exc
        except Exception as exc:
            raise BoxError(f"Box gateway {method} {path} failed: {exc.__class__.__name__}: {exc}") from exc

    def list_folder_items(self, folder_id: str = "0") -> list[dict[str, Any]]:
        query = urllib.parse.urlencode(
            {
                "limit": "1000",
                "fields": "id,type,name,size,modified_at,parent",
            }
        )
        path = f"{self.api_prefix}/folders/{urllib.parse.quote(folder_id, safe='')}/items?{query}"
        status, _headers, body = self._request("GET", path)
        if status != 200:
            raise BoxError(f"Box folder listing returned HTTP {status}")
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BoxError("Box folder listing was not JSON") from exc
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            raise BoxError("Box folder listing had no entries array")
        return [entry for entry in entries if isinstance(entry, dict)]

    def download_file(self, file_id: str) -> bytes:
        path = f"{self.api_prefix}/files/{urllib.parse.quote(file_id, safe='')}/content"
        status, _headers, body = self._request("GET", path)
        if status != 200:
            raise BoxError(f"Box download returned HTTP {status}")
        if len(body) > MAX_BOX_FILE_BYTES:
            raise BoxError(f"Box file is larger than the {MAX_BOX_FILE_BYTES}-byte demo limit")
        return body

    def upload_status(
        self,
        *,
        content: bytes,
        parent_id: str,
        existing_file_id: str | None,
    ) -> dict[str, Any]:
        """Upload the small FAKE status JSON. Attributes must precede file."""
        boundary = "----YearEndDefenseSweater" + uuid.uuid4().hex
        attributes: dict[str, Any] = {"name": STATUS_FILENAME}
        if not existing_file_id:
            attributes["parent"] = {"id": parent_id}
        chunks: list[bytes] = []
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(b'Content-Disposition: form-data; name="attributes"\r\n')
        chunks.append(b"Content-Type: application/json\r\n\r\n")
        chunks.append(json.dumps(attributes, separators=(",", ":")).encode())
        chunks.append(b"\r\n")
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(
            f'Content-Disposition: form-data; name="file"; filename="{STATUS_FILENAME}"\r\n'.encode()
        )
        chunks.append(b"Content-Type: application/json\r\n\r\n")
        chunks.append(content)
        chunks.append(b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode())
        body = b"".join(chunks)

        if existing_file_id:
            path = f"/upload/files/{urllib.parse.quote(existing_file_id, safe='')}/content"
            configured = os.environ.get("BOX_UPLOAD_VERSION_PATH", "").strip()
            if configured:
                path = configured.replace("{file_id}", urllib.parse.quote(existing_file_id, safe=""))
                if not path.startswith("/"):
                    path = "/" + path
        else:
            path = self.upload_path

        status, _headers, response_body = self._request(
            "POST",
            path,
            body=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        if status not in {200, 201}:
            raise BoxError(f"Box status upload returned HTTP {status}")
        try:
            payload = json.loads(response_body.decode("utf-8")) if response_body else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = {}
        return payload if isinstance(payload, dict) else {}


def _parent_id(entry: dict[str, Any]) -> str:
    parent = entry.get("parent")
    if isinstance(parent, dict) and parent.get("id") is not None:
        return str(parent["id"])
    return "0"


def load_box_snapshot(gateway_base_url: str, today: date, discovery_detail: str) -> SourceSnapshot:
    client = BoxGatewayClient(gateway_base_url)
    root_entries = client.list_folder_items("0")

    folders = [entry for entry in root_entries if entry.get("type") == "folder"]
    # Prefer an obviously named demo folder, but also inspect a few root
    # folders so manually uploaded seed files are easy to find.
    folders.sort(
        key=lambda entry: (
            0
            if any(word in str(entry.get("name", "")).lower() for word in ("year-end", "sweater", "fake", "demo", "hack"))
            else 1,
            str(entry.get("name", "")).lower(),
        )
    )

    entries: list[dict[str, Any]] = list(root_entries)
    for folder in folders[:10]:
        folder_id = str(folder.get("id") or "")
        if folder_id:
            entries.extend(client.list_folder_items(folder_id))

    tasks: list[Task] = []
    files_read: list[str] = []
    processed_ids: set[str] = set()
    status_file_id: str | None = None
    status_parent_id = "0"
    seen_file_ids: set[str] = set()

    for entry in entries:
        if entry.get("type") != "file":
            continue
        file_id = str(entry.get("id") or "")
        name = str(entry.get("name") or "")
        if not file_id or file_id in seen_file_ids:
            continue
        seen_file_ids.add(file_id)
        if parse_int(entry.get("size") or 0) > MAX_BOX_FILE_BYTES:
            continue
        if name == STATUS_FILENAME:
            status_file_id = file_id
            status_parent_id = _parent_id(entry)
            content = client.download_file(file_id)
            try:
                payload = json.loads(content.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = {}
            raw_processed = payload.get("processed_task_ids", []) if isinstance(payload, dict) else []
            if isinstance(raw_processed, list):
                processed_ids.update(str(item) for item in raw_processed)
            files_read.append(name)
            continue
        if Path(name).suffix.lower() not in TEXT_EXTENSIONS:
            continue
        content = client.download_file(file_id)
        parsed = parse_task_file(name, content, file_id)
        if parsed:
            tasks.extend(parsed)
            files_read.append(name)
            if status_parent_id == "0":
                status_parent_id = _parent_id(entry)

    if not tasks:
        raise BoxError("Box was reachable, but no parseable FAKE task files were found in root or first-level folders")

    return SourceSnapshot(
        mode="box",
        label="BOX CONNECTED",
        tasks=rank_tasks(tasks, today, processed_ids),
        detail=f"Box connector discovered via {discovery_detail}; read {len(files_read)} file(s).",
        gateway_base_url=gateway_base_url,
        status_file_id=status_file_id,
        status_parent_id=status_parent_id,
        processed_ids=processed_ids,
        files_read=files_read,
    )


def load_snapshot(today: date) -> SourceSnapshot:
    if env_bool("FORCE_SEED_FALLBACK"):
        return load_seed_snapshot(today, "FORCE_SEED_FALLBACK=1, so Box was not contacted.")
    gateway, discovery_detail = discover_box_gateway()
    if not gateway:
        return load_seed_snapshot(
            today,
            f"Box connector was not usable from this process ({discovery_detail}). Seed fallback is active.",
        )
    try:
        return load_box_snapshot(gateway, today, discovery_detail)
    except Exception as exc:
        return load_seed_snapshot(
            today,
            f"Box read failed safely ({exc.__class__.__name__}: {exc}). Seed fallback is active; nothing was written.",
        )


@dataclass
class DecisionResult:
    action: str
    task_id: str | None
    message: str
    before_fingerprint: str
    after_fingerprint: str
    before_open: int
    after_open: int
    changed: bool
    box_write: str


class SweaterAgent:
    """Approval-first state machine.

    The agent can rank and propose. It cannot process a task until a human
    approves that exact proposal. Rejection is intentionally a no-op for
    task state, which makes the safety property visible in the demo.
    """

    def __init__(
        self,
        snapshot: SourceSnapshot,
        *,
        today: date,
        box_client_factory: Callable[[str], BoxGatewayClient] = BoxGatewayClient,
    ) -> None:
        self.snapshot = snapshot
        self.today = today
        self.box_client_factory = box_client_factory
        self.lock = threading.RLock()
        self.log: list[dict[str, str]] = []
        self.last_decision: DecisionResult | None = None
        self._add_log("scan", f"{snapshot.label}: ranked {len(snapshot.tasks)} fictional task(s).")

    @property
    def open_tasks(self) -> list[Task]:
        return [task for task in self.snapshot.tasks if task.is_open]

    @property
    def done_tasks(self) -> list[Task]:
        return [task for task in self.snapshot.tasks if not task.is_open]

    @property
    def proposal(self) -> Task | None:
        open_tasks = self.open_tasks
        return open_tasks[0] if open_tasks else None

    def _add_log(self, event: str, message: str) -> None:
        self.log.append(
            {
                "time": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
                "event": event,
                "message": message,
            }
        )
        self.log = self.log[-30:]

    def refresh(self, snapshot: SourceSnapshot) -> None:
        with self.lock:
            self.snapshot = snapshot
            self.last_decision = None
            self._add_log("refresh", f"{snapshot.label}: re-scanned {len(snapshot.tasks)} fictional task(s).")

    def reject(self, task_id: str) -> DecisionResult:
        with self.lock:
            before = self.snapshot.fingerprint
            before_open = len(self.open_tasks)
            proposal = self.proposal
            if proposal is None or proposal.task_id != task_id:
                result = DecisionResult(
                    action="reject",
                    task_id=task_id,
                    message="That proposal is no longer current. Nothing changed.",
                    before_fingerprint=before,
                    after_fingerprint=before,
                    before_open=before_open,
                    after_open=before_open,
                    changed=False,
                    box_write="none",
                )
            else:
                result = DecisionResult(
                    action="reject",
                    task_id=task_id,
                    message="Rejected. The defense line is byte-for-byte unchanged and nothing was written to Box.",
                    before_fingerprint=before,
                    after_fingerprint=self.snapshot.fingerprint,
                    before_open=before_open,
                    after_open=len(self.open_tasks),
                    changed=False,
                    box_write="none",
                )
            self.last_decision = result
            self._add_log("reject", result.message)
            return result

    def approve(self, task_id: str) -> DecisionResult:
        with self.lock:
            before = self.snapshot.fingerprint
            before_open = len(self.open_tasks)
            proposal = self.proposal
            if proposal is None or proposal.task_id != task_id:
                result = DecisionResult(
                    action="approve",
                    task_id=task_id,
                    message="That proposal is no longer current. Nothing changed.",
                    before_fingerprint=before,
                    after_fingerprint=before,
                    before_open=before_open,
                    after_open=before_open,
                    changed=False,
                    box_write="none",
                )
                self.last_decision = result
                self._add_log("approve-blocked", result.message)
                return result

            new_processed = set(self.snapshot.processed_ids)
            new_processed.add(task_id)
            box_write = "seed mode: local state only, no Box write"

            if self.snapshot.mode == "box":
                if not self.snapshot.gateway_base_url:
                    raise BoxError("Box mode has no gateway_base_url")
                status_payload = {
                    "fake_data": True,
                    "warning": "FAKE DATA — fictional Hack-mas demo status only.",
                    "app": "Year-End Defense Sweater",
                    "processed_task_ids": sorted(new_processed),
                    "last_approved_task_id": task_id,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                client = self.box_client_factory(self.snapshot.gateway_base_url)
                # Critical ordering: write first, mutate memory second.
                response = client.upload_status(
                    content=json.dumps(status_payload, indent=2, sort_keys=True).encode(),
                    parent_id=self.snapshot.status_parent_id,
                    existing_file_id=self.snapshot.status_file_id,
                )
                entries = response.get("entries") if isinstance(response, dict) else None
                if isinstance(entries, list) and entries and isinstance(entries[0], dict) and entries[0].get("id"):
                    self.snapshot.status_file_id = str(entries[0]["id"])
                box_write = f"wrote {STATUS_FILENAME} through the Box connector"

            updated_tasks = [
                replace(task, status="done") if task.task_id == task_id else task
                for task in self.snapshot.tasks
            ]
            self.snapshot.tasks = rank_tasks(updated_tasks, self.today, new_processed)
            self.snapshot.processed_ids = new_processed
            result = DecisionResult(
                action="approve",
                task_id=task_id,
                message=f"Approved and processed exactly one item: {proposal.title}",
                before_fingerprint=before,
                after_fingerprint=self.snapshot.fingerprint,
                before_open=before_open,
                after_open=len(self.open_tasks),
                changed=True,
                box_write=box_write,
            )
            self.last_decision = result
            self._add_log("approve", f"{result.message} ({box_write}).")
            return result

    def public_state(self) -> dict[str, Any]:
        with self.lock:
            proposal = self.proposal
            return {
                "app": "Year-End Defense Sweater",
                "fake_data": True,
                "source_mode": self.snapshot.mode,
                "source_label": self.snapshot.label,
                "source_detail": self.snapshot.detail,
                "files_read": list(self.snapshot.files_read),
                "fingerprint": self.snapshot.fingerprint,
                "open_count": len(self.open_tasks),
                "done_count": len(self.done_tasks),
                "proposal": task_public_dict(proposal) if proposal else None,
                "tasks": [task_public_dict(task) for task in self.snapshot.tasks],
                "demo_date": self.today.isoformat(),
                "agent_loop": agent_loop(self),
                "last_decision": asdict(self.last_decision) if self.last_decision else None,
                "log": list(self.log),
            }


def task_public_dict(task: Task) -> dict[str, Any]:
    data = asdict(task)
    # Box file IDs are internal identifiers; filenames are enough evidence
    # for the public demo and avoid exposing account object IDs.
    data.pop("source_file_id", None)
    data["due_date"] = task.due_date.isoformat() if task.due_date else None
    data["reasons"] = list(task.reasons)
    return data


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def money(amount: int) -> str:
    return f"¥{amount:,}" if amount else "¥0"


def due_label(task: Task, today: date) -> str:
    if task.due_date is None:
        return "No due date"
    days = (task.due_date - today).days
    if days < 0:
        return f"{task.due_date.isoformat()} · {abs(days)}d overdue"
    if days == 0:
        return f"{task.due_date.isoformat()} · today"
    if days == 1:
        return f"{task.due_date.isoformat()} · tomorrow"
    return f"{task.due_date.isoformat()} · in {days}d"


def score_components(task: Task, today: date) -> dict[str, int]:
    if task.due_date is None:
        due = 4
    else:
        days = (task.due_date - today).days
        due = 40 if days < 0 else 38 if days == 0 else 34 if days == 1 else 28 if days <= 3 else 20 if days <= 7 else 12 if days <= 14 else 5
    amount = min(25, round(math.log10(task.amount_jpy + 1) * 5)) if task.amount_jpy > 0 else 0
    return {"deadline": due, "amount": amount, "waiting": min(20, task.age_days),
            "category": CATEGORY_WEIGHT.get(task.category, 7)}


def agent_loop(agent: "SweaterAgent") -> dict[str, Any]:
    """Visible plan/compare/counterfactual/verify reasoning, all deterministic."""
    open_tasks = [t for t in agent.snapshot.tasks if t.is_open]
    proposal = agent.proposal
    plan = (f"Read {len(agent.snapshot.files_read)} file(s), scored {len(open_tasks)} open item(s) "
            f"by deadline, amount, waiting time and category, then picked the highest defense score.")
    if not proposal:
        return {"plan": plan, "compare": "No open item remains.", "counterfactual": "Nothing would change the decision.",
                "verify": "No write path is available."}
    runner = open_tasks[1] if len(open_tasks) > 1 else None
    if runner:
        pc, rc = score_components(proposal, agent.today), score_components(runner, agent.today)
        edges = [f"{k} {pc[k]} vs {rc[k]}" for k in pc if pc[k] != rc[k]]
        compare = (f"Runner-up is '{runner.title}' at {runner.score}/100; margin is {proposal.score - runner.score} point(s). "
                   f"Component edges: {', '.join(edges) if edges else 'tie broken by earlier deadline'}.")
        # Counterfactual: smallest single change that flips the ranking.
        flips = []
        if runner.due_date:
            for shift in range(1, 31):
                trial = score_task(replace(runner, due_date=runner.due_date - timedelta(days=shift)), agent.today)
                if trial.score > proposal.score:
                    flips.append(f"if the runner-up deadline moved {shift} day(s) earlier (to {(runner.due_date - timedelta(days=shift)).isoformat()}), it would score {trial.score} and win")
                    break
        for extra in range(1, 31):
            trial = score_task(replace(runner, age_days=runner.age_days + extra), agent.today)
            if trial.score > proposal.score:
                flips.append(f"if the runner-up had waited {extra} more day(s), it would score {trial.score} and win")
                break
        for mult in (2, 3, 5, 10, 20, 50, 100):
            if runner.amount_jpy > 0:
                trial = score_task(replace(runner, amount_jpy=runner.amount_jpy * mult), agent.today)
                if trial.score > proposal.score:
                    flips.append(f"if the runner-up amount were {mult}x larger (¥{runner.amount_jpy * mult:,}), it would score {trial.score} and win")
                    break
        if not flips and runner.due_date:
            for shift in range(0, 8):
                for extra in range(0, 21):
                    if shift == 0 and extra == 0:
                        continue
                    trial = score_task(replace(runner, due_date=runner.due_date - timedelta(days=shift),
                                               age_days=runner.age_days + extra), agent.today)
                    if trial.score > proposal.score:
                        flips.append(f"no single change flips it, but together a deadline {shift} day(s) earlier and {extra} more waiting day(s) would make the runner-up score {trial.score} and win")
                        break
                if flips:
                    break
        counterfactual = ("What would change my mind: " + "; ".join(flips) + ".") if flips else \
            "What would change my mind: no tested change flips this ranking; the margin is structural."
    else:
        compare = "No runner-up; this is the only open item."
        counterfactual = "What would change my mind: a new open item scoring above this one."
    verify = ("Reject is a no-op: fingerprint stays identical and nothing is written. "
              "Approve writes the Box status file first and processes exactly one item; "
              "if that write fails, the item stays open.")
    return {"plan": plan, "compare": compare, "counterfactual": counterfactual, "verify": verify,
            "demo_date": agent.today.isoformat()}



def render_page(agent: SweaterAgent, csrf_token: str, notice: str = "") -> str:
    state = agent.public_state()
    proposal = agent.proposal
    source_class = "box" if agent.snapshot.mode == "box" else "seed"
    total_amount = sum(task.amount_jpy for task in agent.open_tasks)
    next_due = min((task.due_date for task in agent.open_tasks if task.due_date), default=None)

    if proposal:
        reasons = "".join(f"<li>{esc(reason)}</li>" for reason in proposal.reasons)
        proposal_html = f"""
        <section class="proposal" aria-labelledby="proposal-title">
          <div class="eyebrow">🧶 AGENT PROPOSAL · HUMAN APPROVAL REQUIRED</div>
          <h2 id="proposal-title">Defend this stitch next</h2>
          <div class="proposal-grid">
            <div>
              <div class="score">{proposal.score}<span>/100</span></div>
              <div class="score-label">defense score</div>
            </div>
            <div>
              <h3>{esc(proposal.title)}</h3>
              <p class="next-action"><strong>Next move:</strong> {esc(proposal.next_action)}</p>
              <p class="meta">{esc(proposal.category.title())} · {esc(due_label(proposal, agent.today))} · {money(proposal.amount_jpy)} · waiting {proposal.age_days}d</p>
              <p class="evidence"><strong>Evidence:</strong> {esc(proposal.evidence)}</p>
              <p class="source">Source: {esc(proposal.source_name)}</p>
              <ul class="reasons">{reasons}</ul>
            </div>
          </div>
          <div class="decision-buttons">
            <form method="post" action="/approve">
              <input type="hidden" name="csrf" value="{esc(csrf_token)}">
              <input type="hidden" name="task_id" value="{esc(proposal.task_id)}">
              <button class="approve" type="submit">✓ Approve this one</button>
            </form>
            <form method="post" action="/reject">
              <input type="hidden" name="csrf" value="{esc(csrf_token)}">
              <input type="hidden" name="task_id" value="{esc(proposal.task_id)}">
              <button class="reject" type="submit">✕ Reject — change nothing</button>
            </form>
          </div>
          <p class="safety-note">Approve processes exactly one item. Reject writes nothing and leaves the fingerprint unchanged.</p>
        </section>
        """
    else:
        proposal_html = """
        <section class="proposal complete">
          <div class="eyebrow">🎄 DEFENSE LINE COMPLETE</div>
          <h2>No open stitches remain</h2>
          <p>The sweater is hideous, but the year is defended.</p>
        </section>
        """

    cards: list[str] = []
    for index, task in enumerate(agent.snapshot.tasks, start=1):
        status = "DONE" if not task.is_open else ("NEXT" if proposal and task.task_id == proposal.task_id else "OPEN")
        cards.append(
            f"""
            <article class="task-card {'done' if not task.is_open else ''}">
              <div class="task-top">
                <span class="rank">#{index}</span>
                <span class="status">{status}</span>
                <span class="mini-score">{task.score}</span>
              </div>
              <h3>{esc(task.title)}</h3>
              <p>{esc(task.next_action)}</p>
              <dl>
                <div><dt>Due</dt><dd>{esc(due_label(task, agent.today))}</dd></div>
                <div><dt>Amount</dt><dd>{money(task.amount_jpy)}</dd></div>
                <div><dt>Waiting</dt><dd>{task.age_days} days</dd></div>
                <div><dt>Category</dt><dd>{esc(task.category)}</dd></div>
              </dl>
              <p class="source">{esc(task.source_name)} · {esc(task.task_id)}</p>
            </article>
            """
        )

    decision = agent.last_decision
    if decision:
        decision_html = f"""
        <section class="before-after" aria-label="Before and after">
          <h2>Before / after proof</h2>
          <p>{esc(decision.message)}</p>
          <div class="proof-grid">
            <div><span>Before</span><strong>{decision.before_open} open</strong><code>{esc(decision.before_fingerprint)}</code></div>
            <div class="arrow">→</div>
            <div><span>After</span><strong>{decision.after_open} open</strong><code>{esc(decision.after_fingerprint)}</code></div>
          </div>
          <p class="box-write">Box write: {esc(decision.box_write)}</p>
        </section>
        """
    else:
        decision_html = f"""
        <section class="before-after" aria-label="Before and after">
          <h2>Before / after proof</h2>
          <p>No decision yet. Current defense-line fingerprint:</p>
          <div class="proof-grid single">
            <div><span>Current</span><strong>{len(agent.open_tasks)} open</strong><code>{esc(agent.snapshot.fingerprint)}</code></div>
          </div>
        </section>
        """

    log_items = "".join(
        f"<li><time>{esc(item['time'])}</time> <strong>{esc(item['event'])}</strong> — {esc(item['message'])}</li>"
        for item in reversed(agent.log)
    )
    files = ", ".join(agent.snapshot.files_read) or "none"
    loop = agent_loop(agent)
    loop_html = f"""
  <section class="before-after" aria-label="Agent loop">
    <h2>🧠 Agent loop — plan, compare, verify</h2>
    <p><strong>Plan:</strong> {esc(loop['plan'])}</p>
    <p><strong>Compare:</strong> {esc(loop['compare'])}</p>
    <p><strong>{esc(loop['counterfactual'])}</strong></p>
    <p><strong>Verify:</strong> {esc(loop['verify'])}</p>
    <p class="source">Deterministic rules, no LLM: every number above is recomputed from the Box files on each scan, so the same input always gives the same proposal. Demo date is fixed at {esc(agent.today.isoformat())}; relative deadlines are counted from that date.</p>
  </section>
    """
    notice_html = f'<div class="notice" role="status">{esc(notice)}</div>' if notice else ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Year-End Defense Sweater</title>
  <style>
    :root {{ --red:#c8102e; --green:#006b3f; --cream:#fff4d6; --ink:#211713; --gold:#ffbf3f; --pink:#ff6b9d; --blue:#2563eb; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; color:var(--ink); font-family:ui-rounded, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background:#7a1020; }}
    body::before {{ content:""; position:fixed; inset:0; pointer-events:none; opacity:.28; background:
      repeating-linear-gradient(45deg, transparent 0 28px, rgba(255,255,255,.22) 28px 32px, transparent 32px 64px),
      repeating-linear-gradient(-45deg, transparent 0 28px, rgba(0,107,63,.5) 28px 36px, transparent 36px 64px); }}
    main {{ position:relative; width:min(1120px, calc(100% - 24px)); margin:0 auto; padding:22px 0 44px; }}
    .hero {{ overflow:hidden; border:6px solid var(--cream); border-radius:28px; background:
      radial-gradient(circle at 12% 20%, var(--gold) 0 22px, transparent 23px),
      radial-gradient(circle at 88% 18%, var(--pink) 0 18px, transparent 19px),
      radial-gradient(circle at 78% 82%, #7dd3fc 0 24px, transparent 25px),
      linear-gradient(135deg, #b30d2b 0 48%, #087f45 48% 52%, #b30d2b 52% 100%);
      color:white; padding:28px; box-shadow:0 18px 0 rgba(0,0,0,.22); }}
    .pattern {{ font-size:clamp(1.2rem, 4vw, 2.2rem); letter-spacing:.18em; white-space:nowrap; overflow:hidden; text-shadow:2px 2px 0 #5b0714; }}
    h1 {{ margin:10px 0 8px; font-size:clamp(2.4rem, 8vw, 5.8rem); line-height:.92; text-transform:uppercase; text-shadow:4px 4px 0 #5b0714, 8px 8px 0 var(--green); }}
    .subtitle {{ max-width:780px; font-size:clamp(1rem, 2.6vw, 1.35rem); font-weight:700; }}
    .badges {{ display:flex; flex-wrap:wrap; gap:10px; margin-top:18px; }}
    .badge {{ border:3px solid var(--ink); border-radius:999px; padding:7px 12px; font-weight:900; background:var(--cream); color:var(--ink); box-shadow:3px 3px 0 var(--ink); }}
    .badge.box {{ background:#8ff5b2; }} .badge.seed {{ background:#ffe08a; }} .badge.fake {{ background:#ffb3c7; }}
    .stats {{ display:grid; grid-template-columns:repeat(4, 1fr); gap:12px; margin:18px 0; }}
    .stat, .proposal, .before-after, .log, .task-card {{ border:4px solid var(--ink); border-radius:20px; background:var(--cream); box-shadow:6px 6px 0 rgba(0,0,0,.35); }}
    .stat {{ padding:16px; text-align:center; }} .stat strong {{ display:block; font-size:2rem; }} .stat span {{ font-weight:800; text-transform:uppercase; font-size:.78rem; }}
    .proposal {{ padding:24px; background:repeating-linear-gradient(0deg, #fff4d6 0 34px, #ffe7a8 34px 38px, #d9f7df 38px 72px, #fff4d6 72px 76px); }}
    .eyebrow {{ display:inline-block; background:var(--ink); color:white; padding:6px 10px; border-radius:999px; font-weight:900; letter-spacing:.04em; }}
    h2 {{ font-size:clamp(1.7rem, 5vw, 2.7rem); margin:12px 0; }} h3 {{ margin:.2rem 0 .6rem; font-size:1.35rem; }}
    .proposal-grid {{ display:grid; grid-template-columns:150px 1fr; gap:22px; align-items:start; }}
    .score {{ width:138px; height:138px; display:grid; place-items:center; border:6px dashed var(--red); border-radius:50%; background:white; font-size:3.2rem; font-weight:1000; color:var(--red); transform:rotate(-5deg); }}
    .score span {{ font-size:1rem; margin-left:-28px; }} .score-label {{ text-align:center; font-weight:900; margin-top:6px; }}
    .next-action {{ font-size:1.12rem; }} .meta, .source, .evidence, .safety-note, .box-write {{ color:#55433a; }}
    .reasons {{ columns:2; padding-left:1.2rem; }} .reasons li {{ break-inside:avoid; margin:.35rem 0; }}
    .decision-buttons {{ display:flex; flex-wrap:wrap; gap:14px; margin-top:20px; }}
    button {{ cursor:pointer; border:4px solid var(--ink); border-radius:16px; padding:15px 20px; font:inherit; font-weight:1000; box-shadow:5px 5px 0 var(--ink); }}
    button:active {{ transform:translate(3px,3px); box-shadow:2px 2px 0 var(--ink); }}
    .approve {{ background:#22c55e; color:white; }} .reject {{ background:white; color:var(--red); }}
    .notice {{ margin:16px 0; padding:14px 16px; border:4px solid var(--ink); border-radius:16px; background:#bfdbfe; font-weight:800; }}
    .section-title {{ color:white; text-shadow:3px 3px 0 #5b0714; margin:30px 0 14px; }}
    .defense-line {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); gap:16px; }}
    .task-card {{ padding:18px; background:white; }} .task-card.done {{ opacity:.62; filter:saturate(.45); }}
    .task-top {{ display:flex; justify-content:space-between; align-items:center; font-weight:1000; }}
    .rank {{ font-size:1.4rem; }} .status {{ background:var(--gold); border:2px solid var(--ink); border-radius:999px; padding:3px 9px; }}
    .mini-score {{ width:42px; height:42px; display:grid; place-items:center; border-radius:50%; background:var(--red); color:white; }}
    dl {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; }} dt {{ font-size:.72rem; font-weight:900; text-transform:uppercase; color:#6b5548; }} dd {{ margin:2px 0 0; font-weight:800; }}
    .before-after, .log {{ margin-top:22px; padding:22px; }}
    .proof-grid {{ display:grid; grid-template-columns:1fr auto 1fr; gap:14px; align-items:center; }}
    .proof-grid.single {{ grid-template-columns:minmax(220px, 420px); }}
    .proof-grid > div {{ border:3px dashed var(--green); border-radius:16px; padding:14px; background:white; }}
    .proof-grid span, .proof-grid strong, .proof-grid code {{ display:block; }} .proof-grid strong {{ font-size:1.5rem; }} .arrow {{ border:0 !important; background:transparent !important; font-size:2rem; font-weight:1000; }}
    .toolbar {{ display:flex; flex-wrap:wrap; gap:12px; margin-top:18px; }} .toolbar button {{ background:var(--blue); color:white; padding:11px 15px; }}
    .log ul {{ padding-left:1.2rem; }} .log li {{ margin:.55rem 0; }}
    footer {{ color:white; font-weight:700; text-align:center; margin-top:28px; text-shadow:2px 2px 0 #5b0714; }}
    @media (max-width:720px) {{
      main {{ width:min(100% - 16px, 1120px); padding-top:10px; }} .hero {{ padding:20px; border-width:4px; }}
      .stats {{ grid-template-columns:1fr 1fr; }} .proposal-grid {{ grid-template-columns:1fr; }} .score {{ margin:auto; }}
      .reasons {{ columns:1; }} .decision-buttons form, .decision-buttons button {{ width:100%; }}
      .proof-grid {{ grid-template-columns:1fr; }} .arrow {{ transform:rotate(90deg); text-align:center; }}
    }}
  </style>
</head>
<body>
<main>
  <header class="hero">
    <div class="pattern">🎄 ✦ 🧶 ✦ 🎁 ✦ 🦌 ✦ ⭐ ✦ 🎄 ✦ 🧶 ✦ 🎁</div>
    <h1>Year-End<br>Defense Sweater</h1>
    <p class="subtitle">A personal agent on a Fly Sprite reads fictional year-end loose ends from Box, knits them into one gloriously ugly defense line, and asks before changing exactly one stitch.</p>
    <div class="badges">
      <span class="badge fake">FAKE DATA ONLY</span>
      <span class="badge {source_class}">{esc(agent.snapshot.label)}</span>
      <span class="badge">APPROVAL-FIRST</span>
      <span class="badge">SPRITES CONNECTOR</span>
      <span class="badge">DEMO DATE {esc(agent.today.isoformat())} (FIXED)</span>
    </div>
  </header>
  {notice_html}
  <section class="stats" aria-label="Defense summary">
    <div class="stat"><strong>{len(agent.open_tasks)}</strong><span>open stitches</span></div>
    <div class="stat"><strong>{len(agent.done_tasks)}</strong><span>defended</span></div>
    <div class="stat"><strong>{money(total_amount)}</strong><span>money at stake</span></div>
    <div class="stat"><strong>{esc(next_due.isoformat() if next_due else "—")}</strong><span>next deadline</span></div>
  </section>
  {proposal_html}
  {loop_html}
  <h2 class="section-title">🧦 The defense line</h2>
  <section class="defense-line">{''.join(cards)}</section>
  {decision_html}
  <section class="log">
    <h2>Agent log</h2>
    <p><strong>Source detail:</strong> {esc(agent.snapshot.detail)}</p>
    <p><strong>Files read:</strong> {esc(files)}</p>
    <ul>{log_items}</ul>
    <div class="toolbar">
      <form method="post" action="/refresh">
        <input type="hidden" name="csrf" value="{esc(csrf_token)}">
        <button type="submit">↻ Re-scan Box / seed</button>
      </form>
    </div>
  </section>
  <footer>FAKE DATA · No real receipts, invoices, parcels, cards, or campaigns were harmed.</footer>
</main>
</body>
</html>"""


class SweaterHandler(BaseHTTPRequestHandler):
    agent: SweaterAgent
    csrf_token: str
    action_token: str

    def log_message(self, format: str, *args: Any) -> None:
        if env_bool("DEBUG_HTTP"):
            super().log_message(format, *args)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _html(self, notice: str = "", status: int = 200) -> None:
        body = render_page(self.agent, self.csrf_token, notice).encode()
        self._send(status, body, "text/html; charset=utf-8")

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        self._send(status, json.dumps(payload, indent=2).encode(), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = urllib.parse.urlparse(self.path).path
        if path in {"/", "/index.html"}:
            self._html()
        elif path == "/healthz":
            self._json(
                {
                    "ok": True,
                    "app": "Year-End Defense Sweater",
                    "source_mode": self.agent.snapshot.mode,
                    "open_count": len(self.agent.open_tasks),
                }
            )
        elif path == "/api/state":
            self._json(self.agent.public_state())
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = urllib.parse.urlparse(self.path).path
        length = parse_int(self.headers.get("Content-Length") or 0)
        if length < 0 or length > 64 * 1024:
            self._json({"error": "request body too large"}, 413)
            return
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        form = urllib.parse.parse_qs(raw)
        csrf = form.get("csrf", [""])[0]
        if not secrets.compare_digest(csrf, self.csrf_token):
            self._html("Blocked: missing or invalid form token. Nothing changed.", 403)
            return
        if self.action_token:
            supplied = self.headers.get("X-Demo-Action-Token", "") or form.get("action_token", [""])[0]
            if not secrets.compare_digest(supplied, self.action_token):
                self._html("Blocked: DEMO_ACTION_TOKEN is required for actions. Nothing changed.", 403)
                return

        task_id = form.get("task_id", [""])[0]
        try:
            if path == "/approve":
                result = self.agent.approve(task_id)
                self._html(result.message)
            elif path == "/reject":
                result = self.agent.reject(task_id)
                self._html(result.message)
            elif path == "/refresh":
                self.agent.refresh(load_snapshot(self.agent.today))
                self._html("Re-scan complete. No task was processed during refresh.")
            else:
                self._json({"error": "not found"}, 404)
        except Exception as exc:
            # Approval write failures must be loud and must not mark done.
            self._html(f"Action failed safely; task state was not marked done. {exc.__class__.__name__}: {exc}", 502)


def create_server(host: str, port: int, agent: SweaterAgent) -> ThreadingHTTPServer:
    handler = type(
        "ConfiguredSweaterHandler",
        (SweaterHandler,),
        {
            "agent": agent,
            "csrf_token": secrets.token_urlsafe(24),
            "action_token": os.environ.get("DEMO_ACTION_TOKEN", ""),
        },
    )
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    today = parse_date(os.environ.get("DEMO_TODAY")) or date.today()
    snapshot = load_snapshot(today)
    agent = SweaterAgent(snapshot, today=today)
    host = os.environ.get("HOST", "0.0.0.0")
    port = parse_int(os.environ.get("PORT") or 8080, 8080)
    server = create_server(host, port, agent)
    print(f"Year-End Defense Sweater listening on http://{host}:{port}")
    print(f"Source: {snapshot.label} — {snapshot.detail}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
