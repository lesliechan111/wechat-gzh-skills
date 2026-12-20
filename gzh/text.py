"""Small text helpers shared by dedup and the quality gate."""

from __future__ import annotations

import re
import struct
import unicodedata
from pathlib import Path

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
IMAGE_LINE = re.compile(r"^\s*!\[[^\]]*\]\([^)]*\)\s*$")


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def normalize(text: str) -> str:
    """Lowercase, drop punctuation and spaces, keep decimal points in versions."""
    return re.sub(r"(?<!\d)\.|\.(?!\d)|[^\w.]|_", "", nfkc(text))


def tokens(text: str) -> set[str]:
    parts = re.findall(r"[a-z]+|\d+(?:\.\d+)*|[\u4e00-\u9fff]+", nfkc(text))
    out: set[str] = set()
    for part in parts:
        if part.isascii() or len(part) <= 2:
            out.add(part)
        else:
            out.update(part[i:i + 2] for i in range(len(part) - 1))
    return out


def strip_frontmatter(text: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            return text[end + 4:].lstrip("\n")
    return text


def prose_lines(text: str):
    """Yield (line_no, line, in_code) for a Markdown body."""
    fence = ""
    for no, line in enumerate(text.splitlines(), 1):
        mark = FENCE.match(line)
        if not fence and mark:
            fence = mark.group(1)
            yield no, line, True
            continue
        if fence:
            if mark and mark.group(1).startswith(fence[0]) and len(mark.group(1)) >= len(fence) and line.strip() == mark.group(1):
                fence = ""
            yield no, line, True
            continue
        yield no, line, False


def word_count(body: str) -> int:
    """Same rule as render_baoyu_wechat.ts: non-space chars, image-only lines excluded."""
    total = 0
    for _, line, in_code in prose_lines(strip_frontmatter(body)):
        if not in_code and IMAGE_LINE.match(line):
            continue
        total += len(re.sub(r"\s", "", line))
    return total


def image_size(path: Path) -> tuple[int, int] | None:
    """Read width/height from PNG, JPEG, GIF or WebP headers without extra packages."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", data[6:10])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X":
            w = int.from_bytes(data[24:27], "little") + 1
            h = int.from_bytes(data[27:30], "little") + 1
            return w, h
        if chunk == b"VP8 ":
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L":
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            size = struct.unpack(">H", data[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + size
    return None
