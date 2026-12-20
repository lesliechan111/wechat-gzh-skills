"""Per-article state (state.json) and the shared topic_history.json.

The stage is derived from files plus recorded confirmations, so it can't drift
from what is actually on disk. A file existing never counts as the author's
approval: only `gzh confirm` records that, with the author's own words.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

STAGES = {
    "researching": "调研中：写 research.md 与 outline.md",
    "awaiting_outline": "⏸ 等作者确认大纲",
    "writing": "写作与制作中：draft → clean → 图 → 排版 → 质检",
    "awaiting_final": "⏸ 质检已过，等作者拍板终稿、标题、封面",
    "ready_to_draft": "终稿已确认，可预检；存草稿箱需作者再次明确同意",
    "drafted": "已存入公众号草稿箱（未发表）",
    "abandoned": "已放弃",
    "legacy_done": "旧流程已交付（无状态记录，只读）",
    "legacy_partial": "旧流程未完成（可用 gzh adopt 接管）",
}
CONFIRM_STEPS = ("topic", "outline", "final")
FINGERPRINT_FILES = ("clean.md", "titles.md", "digest.md", "cover.jpg", "wechat_ready.html")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def today() -> str:
    return dt.date.today().isoformat()


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".gzh-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def articles_dir(workspace: Path) -> Path:
    return workspace / "articles"


def find_article(workspace: Path, ref: str) -> Path:
    """Resolve a slug, a dated dir name, or a path to an article directory."""
    as_path = Path(ref).expanduser()
    if as_path.is_dir():
        return as_path.resolve()
    root = articles_dir(workspace)
    exact = root / ref
    if exact.is_dir():
        return exact
    matches = sorted(p for p in root.glob(f"*-{ref}") if p.is_dir() and p.name[11:] == ref) if root.is_dir() else []
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        names = "、".join(p.name for p in matches)
        raise SystemExit(f"slug {ref} 对应多篇稿件：{names}。请传完整目录名。")
    raise SystemExit(f"找不到稿件 {ref}（在 {root} 下）。用 gzh status 查看现有稿件。")


def slug_of(article: Path) -> str:
    name = article.name
    return name[11:] if re.match(r"^\d{4}-\d\d-\d\d-", name) else name


def load_state(article: Path) -> dict:
    path = article / "state.json"
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    # Articles made before gzh: adopt them without inventing approvals.
    return {"slug": slug_of(article), "legacy": True, "confirmations": {}, "log": []}


def save_state(article: Path, state: dict) -> None:
    atomic_write(article / "state.json", json.dumps(state, ensure_ascii=False, indent=2) + "\n")


def log(state: dict, event: str, **detail) -> None:
    state.setdefault("log", []).append({"at": now(), "event": event, **detail})


def fingerprint(article: Path) -> str:
    digest = hashlib.sha256()
    files = [article / f for f in FINGERPRINT_FILES]
    images = article / "images"
    if images.is_dir():
        files += sorted(p for p in images.iterdir() if p.is_file() and not p.name.startswith("."))
    for path in files:
        digest.update(str(path.relative_to(article)).encode())
        digest.update(path.read_bytes() if path.is_file() else b"<missing>")
    return digest.hexdigest()[:16]


def stage(article: Path, state: dict) -> str:
    conf = state.get("confirmations", {})
    if state.get("abandoned"):
        return "abandoned"
    if state.get("legacy"):
        return "legacy_done" if (article / "wechat_ready.html").is_file() else "legacy_partial"
    if state.get("draft", {}).get("media_id"):
        return "drafted"
    if not (article / "outline.md").is_file():
        return "researching"
    if "outline" not in conf:
        return "awaiting_outline"
    gate = state.get("gate", {})
    gate_current = gate.get("passed") and gate.get("fingerprint") == fingerprint(article)
    if not gate_current:
        return "writing"
    final = conf.get("final")
    if not final or final.get("fingerprint") != gate.get("fingerprint"):
        return "awaiting_final"
    return "ready_to_draft"


# ---------- topic_history.json ----------

def history_path(workspace: Path) -> Path:
    return workspace / "topic_history.json"


def load_history(workspace: Path) -> dict:
    path = history_path(workspace)
    if not path.is_file():
        return {"topics": []}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("topics"), list):
        raise SystemExit(f"{path} 格式不对：应为包含 topics 数组的对象")
    return data


def upsert_history(workspace: Path, slug: str, **fields) -> dict:
    """Update one topic by slug, keeping existing fields. Never downgrades delivered/drafted."""
    data = load_history(workspace)
    rank = {"candidate": 0, "abandoned": 0, "in_progress": 1, "delivered": 2, "drafted": 3, "published": 4}
    entry = next((t for t in data["topics"] if t.get("slug") == slug), None)
    if entry is None:
        entry = {"slug": slug}
        data["topics"].append(entry)
    new_status = fields.pop("status", None)
    if new_status:
        old = entry.get("status")
        if old is None or rank.get(new_status, 0) >= rank.get(old, 0) or new_status == "abandoned" and old == "in_progress":
            entry["status"] = new_status
    for key, value in fields.items():
        if value not in (None, ""):
            entry[key] = value
    atomic_write(history_path(workspace), json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return entry
