"""Topic dedup across every place a topic can already live.

Sources: topic_history.json, topics/backlog.md, topics/YYYY-MM-DD.md,
candidates/YYYY-MM-DD.md and the articles/ directories themselves (the old
checker missed the last two, so half-written or same-day drafts slipped by).

Actions:
  SKIP    clearly the same topic as one already written or in progress
  REVIEW  shares named products with a recent topic, or matches an unchosen
          candidate; the author decides whether it is a new reader question
  PASS    nothing matched (still compare candidates within the same batch)
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import state as st
from .config import PROJECT_DIR
from .text import normalize, tokens

ACTIVE = {"delivered", "drafted", "published", "in_progress"}
ASCII_STOP = {
    "ai", "the", "and", "for", "with", "how", "new", "app", "apps", "api", "web", "pro", "max", "plus",
    "free", "open", "source", "guide", "release", "update", "review", "use", "tool", "tools", "model",
    "models", "agent", "agents", "skill", "skills", "pc", "vs", "alt", "official", "launch", "test",
    "demo", "tutorial", "video", "image", "chat", "code", "coding", "china", "news", "version", "price",
    "pricing", "lite", "flash", "mini", "ultra", "preview", "beta", "md", "html", "online", "mobile",
    "desktop", "windows", "mac", "ios", "android", "app", "github", "com", "www", "http", "https",
}


def _cjk_entities() -> set[str]:
    path = PROJECT_DIR / "rules" / "radar" / "seed_keywords.json"
    names: set[str] = set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for group in data.get("products", {}).values():
            for name in group:
                names.update(p for p in re.split(r"\s+", name) if re.search(r"[\u4e00-\u9fff]", p))
    except (OSError, ValueError):
        pass
    return names | {"剪映", "飞书", "钉钉", "微信", "千问", "元宝", "文心", "智谱", "扣子", "即梦", "海螺", "通义", "混元", "星火", "夸克"}


CJK_ENTITIES = _cjk_entities()


def entities(text: str) -> set[str]:
    low = text.casefold()
    found = {w for w in re.findall(r"[a-z][a-z0-9]{2,}", low) if w not in ASCII_STOP and not w.isdigit()}
    found |= {name for name in CJK_ENTITIES if name in text}
    return found


def _record(source: str, slug: str, title: str, date: str, status: str) -> dict:
    text = f"{slug} {title}"
    return {
        "source": source, "slug": slug, "title": title, "date": date, "status": status,
        "slug_norm": normalize(slug), "title_norm": normalize(title),
        "tokens": tokens(text), "entities": entities(text.replace("-", " ")),
    }


def _md_topics(path: Path, status: str):
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8-sig"), flags=re.S)
    current_title = ""
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("# ") or re.fullmatch(r"[\s|:-]+", line):
            continue
        slug_match = re.match(r"^[-*]\s*slug\s*[:：]\s*`?([a-z0-9][a-z0-9-]+)`?", line, re.I)
        if slug_match:
            if current_title:
                yield no, slug_match.group(1), current_title
                current_title = ""
            continue
        if re.match(r"^[-*]\s*[^\s:：]{1,12}[:：]", line):
            continue  # card fields such as "- 文章类型：…"
        if status == "proposed" and not line.startswith(("##", "|")):
            continue  # candidate files: only card headings and table rows are topics
        if line.startswith("|"):
            if re.search(r"\|\s*(选题|标题|主题|slug)\s*\|", line, re.I):
                continue
            line = line.strip("| ")
        cleaned = re.sub(r"^(?:#{2,6}|[-*+]|\d+[.、)])\s*(?:\[[ xX]\]\s*)?(?:[①-⑳]\s*)?", "", line).strip()
        if len(normalize(cleaned)) < 2:
            continue
        if current_title:
            yield no, "", current_title
        current_title = cleaned
    if current_title:
        yield 0, "", current_title


def load_records(workspace: Path) -> tuple[list[dict], list[str]]:
    records: list[dict] = []
    missing: list[str] = []
    history = st.history_path(workspace)
    if history.is_file():
        for t in st.load_history(workspace)["topics"]:
            records.append(_record(str(history), t.get("slug", ""), t.get("title", ""), t.get("date", ""), t.get("status", "")))
    else:
        missing.append(str(history))
    topics = workspace / "topics"
    backlog = topics / "backlog.md"
    if not backlog.is_file():
        missing.append(str(backlog))
    for path in sorted(topics.glob("*.md")) if topics.is_dir() else []:
        status = "backlog" if path.name == "backlog.md" else "daily_topic"
        date = path.stem if re.fullmatch(r"\d{4}-\d\d-\d\d", path.stem) else ""
        for no, slug, title in _md_topics(path, status):
            records.append(_record(f"{path}:{no}", slug, title, date, status))
    cands = workspace / "candidates"
    for path in sorted(cands.glob("*.md")) if cands.is_dir() else []:
        for no, slug, title in _md_topics(path, "proposed"):
            records.append(_record(f"{path}:{no}", slug, title, path.stem, "proposed"))
    arts = st.articles_dir(workspace)
    for path in sorted(arts.iterdir()) if arts.is_dir() else []:
        if not path.is_dir() or not re.match(r"^\d{4}-\d\d-\d\d-", path.name):
            continue
        title = ""
        titles = path / "titles.md"
        if titles.is_file():
            lines = [l.strip() for l in titles.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
            title = re.sub(r"^(?:[-*]|\d+[.、)])\s*", "", lines[0]) if lines else ""
        state = st.load_state(path)
        status = "abandoned" if state.get("abandoned") else ("delivered" if (path / "wechat_ready.html").is_file() else "in_progress")
        records.append(_record(str(path), st.slug_of(path), title, path.name[:10], status))
    return records, missing


def _days_apart(a: str, b: str) -> int | None:
    try:
        return abs((dt.date.fromisoformat(a[:10]) - dt.date.fromisoformat(b[:10])).days)
    except ValueError:
        return None


def compare(query: str, rec: dict, today: str, window: int) -> str | None:
    q_norm, q_tokens = normalize(query), tokens(query)
    q_ent = entities(query.replace("-", " "))
    if q_norm and rec["slug_norm"] and q_norm == rec["slug_norm"]:
        return "same_slug"
    if len(q_norm) >= 6 and rec["title_norm"] and (q_norm in rec["title_norm"] or (len(rec["title_norm"]) >= 6 and rec["title_norm"] in q_norm)):
        return "title_contains"
    shared = q_tokens & rec["tokens"]
    if len(shared) >= 3 and len(shared) / max(1, min(len(q_tokens), len(rec["tokens"]))) >= 0.6:
        return "token_overlap(" + ",".join(sorted(shared)[:6]) + ")"
    shared_ent = q_ent & rec["entities"]
    days = _days_apart(today, rec["date"]) if rec["date"] else None
    if len(shared_ent) >= 2 and (days is None or days <= window * 3):
        return "same_entities(" + ",".join(sorted(shared_ent)) + ")"
    if shared_ent and days is not None and days <= min(7, window):
        return "same_entity_recent(" + ",".join(sorted(shared_ent)) + f",{days}天内)"
    return None


def check(workspace: Path, queries: list[str], window: int, today: str | None = None) -> dict:
    today = today or st.today()
    records, missing = load_records(workspace)
    results = []
    for q in queries:
        matches = []
        for rec in records:
            reason = compare(q, rec, today, window)
            if reason:
                strong = not reason.startswith(("same_entities", "same_entity_recent"))
                level = "SKIP" if strong and rec["status"] in ACTIVE else "REVIEW"
                matches.append({"level": level, "reason": reason, "source": rec["source"], "slug": rec["slug"],
                                "title": rec["title"], "date": rec["date"], "status": rec["status"]})
        levels = {m["level"] for m in matches}
        action = "SKIP_AND_CHANGE_TOPIC" if "SKIP" in levels else ("REVIEW" if levels else "PASS")
        matches.sort(key=lambda m: m["date"], reverse=True)
        matches.sort(key=lambda m: (m["level"] != "SKIP", m["status"] not in ACTIVE))
        unique, seen = [], set()
        for m in matches:  # history entry and article dir often describe the same topic
            key = m["slug"] or normalize(m["title"])
            if key not in seen:
                seen.add(key)
                unique.append(m)
        matches = unique
        results.append({"query": q, "action": action, "matches": matches[:8]})
    return {"workspace": str(workspace), "records_indexed": len(records), "window_days": window,
            "missing_sources": missing, "results": results}
