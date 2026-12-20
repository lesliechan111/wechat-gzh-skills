"""Non-secret settings for gzh.

Reads the same ~/.baoyu-skills/.env as the old pipeline, plus an optional
project-local gzh.local.env. Only whitelisted keys are kept. Secret values are
never stored: for credentials we record only whether they are filled in.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "WECHAT_PIPELINE_WORKSPACE": "~/wechat-gzh-workspace",
    "ARTICLE_WORD_COUNT": "2000-3500",
    "TOPIC_MODE": "radar",
    "TOPIC_ACCOUNT_STAGE": "new",
    "WECHAT_PUBLISH_METHOD": "api",
    "WECHAT_DEFAULT_AUTHOR": "",
    "COVER_STRATEGY": "official-first",
    "BODY_DIAGRAM_STRATEGY": "local-card",
    "IMAGE_MODE": "budget-editorial",
    "MAX_AI_IMAGES_PER_ARTICLE": "1",
    "ZERO_NOISE_CAPTIONS": "true",
    "GZH_DEDUP_DAYS": "21",
}
SECRET_KEYS = ("ARK_API_KEY", "WECHAT_APP_ID", "WECHAT_APP_SECRET")


def env_files() -> list[Path]:
    files = [Path.home() / ".baoyu-skills" / ".env", PROJECT_DIR / "gzh.local.env"]
    extra = os.environ.get("GZH_ENV_FILE")
    if extra:
        files.append(Path(extra).expanduser())
    return files


def _parse(path: Path) -> tuple[dict[str, str], set[str]]:
    """Return (non-secret values, names of secrets that are filled in)."""
    values: dict[str, str] = {}
    filled: set[str] = set()
    if not path.is_file():
        return values, filled
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = (part.strip() for part in line.split("=", 1))
        if val and val[0] not in "'\"" and " #" in val:
            val = val.split(" #", 1)[0].strip()
        val = val.strip("'\"")
        if key in SECRET_KEYS:
            if val:
                filled.add(key)
        elif key in DEFAULTS and val:
            values[key] = val
    return values, filled


def word_range(raw: str) -> tuple[int, int]:
    cleaned = raw.strip()
    for dash in "～~–—":
        cleaned = cleaned.replace(dash, "-")
    try:
        if "-" in cleaned:
            low, high = sorted(int(p) for p in cleaned.split("-", 1))
        else:
            target = int(cleaned)
            margin = max(100, round(target * 0.1 / 50) * 50)
            low, high = max(200, target - margin), target + margin
        if low > 0:
            return low, high
    except ValueError:
        pass
    return 2000, 3500


def to_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "yes", "on")


def skill_dirs() -> list[Path]:
    roots = [Path(p).expanduser() for p in os.environ.get("GZH_SKILLS_DIRS", "").split(os.pathsep) if p]
    return roots + [Path.home() / ".agents" / "skills", Path.home() / ".claude" / "skills"]


def find_skill(name: str) -> Path | None:
    for root in skill_dirs():
        candidate = root / name
        if (candidate / "SKILL.md").is_file():
            return candidate.resolve()
    return None


def load() -> dict:
    merged = dict(DEFAULTS)
    filled: set[str] = set()
    sources = []
    for path in env_files():
        values, secrets = _parse(path)
        if path.is_file():
            sources.append(str(path))
        merged.update(values)
        filled |= secrets
    for key in DEFAULTS:
        if os.environ.get(key):
            merged[key] = os.environ[key]
    for key in SECRET_KEYS:
        if os.environ.get(key):
            filled.add(key)
    low, high = word_range(merged["ARTICLE_WORD_COUNT"])
    try:
        dedup_days = max(1, int(merged["GZH_DEDUP_DAYS"]))
    except ValueError:
        dedup_days = 21
    return {
        "config_sources": sources,
        "workspace": str(Path(os.path.expandvars(merged["WECHAT_PIPELINE_WORKSPACE"])).expanduser().resolve()),
        "article": {"min_words": low, "max_words": high},
        "topic": {"mode": merged["TOPIC_MODE"], "account_stage": merged["TOPIC_ACCOUNT_STAGE"]},
        "image": {
            "mode": merged["IMAGE_MODE"],
            "cover_strategy": merged["COVER_STRATEGY"],
            "body_diagram_strategy": merged["BODY_DIAGRAM_STRATEGY"],
            "max_ai_images_per_article": merged["MAX_AI_IMAGES_PER_ARTICLE"],
            "zero_noise_captions": to_bool(merged["ZERO_NOISE_CAPTIONS"]),
        },
        "wechat": {
            "publish_method": merged["WECHAT_PUBLISH_METHOD"],
            "default_author": merged["WECHAT_DEFAULT_AUTHOR"],
            "api_credentials_configured": {"WECHAT_APP_ID", "WECHAT_APP_SECRET"} <= filled,
        },
        "dedup_days": dedup_days,
        "image_api_key_configured": "ARK_API_KEY" in filled,
    }
