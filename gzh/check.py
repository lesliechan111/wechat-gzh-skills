"""Deterministic quality gate for one article directory.

errors   block delivery: the article is not ready to show as final
warnings must be listed to the author at delivery (fact trace, style hints)

Style hints come from rules/humanizer_rules.md. They are leads, not a word
blacklist: the editor decides whether each hit is really a problem.
"""

from __future__ import annotations

import html as htmllib
import re
from pathlib import Path

from .text import IMAGE_LINE, image_size, prose_lines, strip_frontmatter, word_count

BANNED_TITLE = re.compile(r"震惊|王炸|杀疯了|炸裂")
LOUD_TITLE = re.compile(r"颠覆|封神|吊打|史诗级|天花板|遥遥领先|彻底火了|太强了|必看|速看")
PENDING = re.compile(r"【待核实[^】]*】")
NOISE_LINE = re.compile(r"^\s*[*_>]*\s*(?:来源|图源|图片来源|图片来自|数据来源|资料来源|信息来源|参考资料|参考链接|参考文献|引用)\s*[:：]")
NOISE_PHRASE = re.compile(r"以上数据来自|数据来源于|图片来源于|本文不构成|仅供参考，不构成")
REF_HEADING = re.compile(r"^#{2,6}\s*(?:参考|引用|来源|延伸阅读|相关链接)")

# (rule number in humanizer_rules.md, label, pattern)
STYLE = [
    (1, "不是X而是Y 假对比", r"不是[^，。！？\n]{1,24}[，,]\s*而是|不仅仅?是[^。！？\n]{0,24}更是"),
    (4, "起跑式铺垫", r"^(?:在当今|当下|如今|近年来|众所周知|随着时代)"),
    (12, "AI 高频词", r"赋能|至关重要|深入探讨|无缝|助力|抓手|底层逻辑|一站式|全方位|多维度|值得一提的是|不难发现|毋庸置疑|不可否认|显著提升"),
    (13, "意义拔高", r"标志着|里程碑|新时代|新纪元|重新定义|划时代|开启了?[^，。]{0,6}新篇章"),
    (22, "客服腔/假互动", r"希望(?:这篇|本文|以上)[^。]{0,8}(?:帮助|有用)|如果你有任何问题|欢迎在评论区|你怎么看[？?]|评论区聊聊"),
    (26, "层叠的“的”", r"的[^的，。！？\n]{1,6}的[^的，。！？\n]{1,6}的"),
    (27, "进行＋动词", r"进行(?:了)?(?:一次|一番)?(?:深入|全面)?(?:的)?(?:分析|讨论|研究|优化|测试|调整|处理|操作|学习|探索)"),
    (30, "随着……的发展", r"随着[^，。]{1,20}的(?:不断)?(?:发展|普及|进步|成熟)|在[^，。]{0,10}时代背景下"),
    (31, "套话收尾", r"总而言之|综上所述|让我们拭目以待|未来可期|敬请期待|一起期待|未来已来"),
    (0, "伪口语空壳", r"折腾|盘一盘|捋一捋|说白了|这波|稳了|绝绝子|yyds|拿捏|狠狠"),
]
STYLE = [(n, label, re.compile(p, re.I)) for n, label, p in STYLE]

NUMBER = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)*)\s*(%|％|万|亿|千|倍|元|美元|刀|小时|分钟|秒|天|周|个月|年|行|星|项|款|K|k|B|M|GB|TB|MB|fps|px|tokens?)?")


def _lines(text: str):
    return [(no, line) for no, line, code in prose_lines(text) if not code]


SCALE = {"万": 1e4, "亿": 1e8, "千": 1e3, "k": 1e3, "K": 1e3, "M": 1e6, "B": 1e9}


def _values(text: str) -> list[float]:
    """Every number in the research notes, scaled by 万/亿/k/M/B where present."""
    vals = []
    for m in re.finditer(r"(\d+(?:[.,]\d+)*)\s*(万|亿|千|k|K|M|B)?", text):
        try:
            vals.append(float(m.group(1).replace(",", "")) * SCALE.get(m.group(2) or "", 1))
        except ValueError:
            pass
    return vals


def _numbers_missing(clean: str, research: str) -> list[tuple[int, str]]:
    """Numbers in the article that research.md doesn't contain, allowing for rounding (85,150 → 8.5 万)."""
    haystack = re.sub(r"[\s,，]", "", research)
    values = _values(research)
    out, seen = [], set()
    for no, line in _lines(clean):
        if IMAGE_LINE.match(line) or line.lstrip().startswith("#"):
            continue
        scrubbed = re.sub(r"`[^`]*`|https?://\S+|\]\([^)]*\)", "", line)
        for m in NUMBER.finditer(scrubbed):
            core, unit = m.group(1).replace(",", ""), m.group(2) or ""
            if not unit and (len(core) == 1 or re.fullmatch(r"20[12]\d", core)):
                continue  # small counts and bare years are too noisy to trace
            if (core, unit) in seen:
                continue
            seen.add((core, unit))
            if core + unit in haystack or core in haystack and unit not in SCALE:
                continue
            try:
                value = float(core) * SCALE.get(unit, 1)
            except ValueError:
                continue
            if unit not in ("%", "％") and value >= 1000 and any(abs(v - value) <= value * 0.05 for v in values):
                continue
            out.append((no, m.group(0).strip()))
    return out


def run(article: Path, cfg: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    style: list[str] = []
    info: dict = {}

    clean_path = article / "clean.md"
    if not clean_path.is_file():
        return {"passed": False, "errors": ["缺少 clean.md"], "warnings": [], "style": [], "info": {}}
    raw = clean_path.read_text(encoding="utf-8")
    body = strip_frontmatter(raw)
    lines = _lines(body)

    # length and structure
    count = word_count(body)
    low, high = cfg["article"]["min_words"], cfg["article"]["max_words"]
    info["word_count"] = count
    info["word_range"] = f"{low}-{high}"
    if not low <= count <= high:
        errors.append(f"正文 {count} 字，配置要求 {low}–{high} 字（ARTICLE_WORD_COUNT）")
    if any(re.match(r"^ {0,3}#\s", l) for _, l in lines):
        errors.append("正文含一级标题 #，标题只放在 titles.md")
    if not any(re.match(r"^ {0,3}##\s", l) for _, l in lines):
        warnings.append("正文没有 ## 小标题，手机阅读会很累")
    long_paras = [no for no, l in lines if l.strip() and not l.lstrip().startswith(("#", "|", "-", "*", ">", "!")) and len(l.strip()) > 160]
    if long_paras:
        warnings.append(f"超过 160 字的长段落（手机上超过 4 行）：第 {', '.join(map(str, long_paras[:8]))} 行")

    # titles and digest
    titles_path = article / "titles.md"
    titles = []
    if titles_path.is_file():
        titles = [re.sub(r"^(?:[-*]|\d+[.、)])\s+", "", l.strip()) for l in titles_path.read_text(encoding="utf-8").splitlines()]
        titles = [t for t in titles if t and not t.startswith("#")]
    info["title"] = titles[0] if titles else ""
    if len(titles) != 10 or len(set(titles)) != 10:
        errors.append(f"titles.md 应为 10 个不同标题、每行一个、首选在第一行（现在 {len(titles)} 行）")
    too_long = [t for t in titles if len(t) > 30]
    if too_long:
        errors.append("标题超过 30 字：" + "；".join(too_long[:3]))
    banned = [t for t in titles if BANNED_TITLE.search(t)]
    if banned:
        errors.append("标题含禁用词（震惊/王炸/杀疯了/炸裂）：" + "；".join(banned[:3]))
    loud = [t for t in titles if LOUD_TITLE.search(t)]
    if loud:
        warnings.append("标题偏夸张，确认是否克制：" + "；".join(loud[:3]))
    digest_path = article / "digest.md"
    digest = digest_path.read_text(encoding="utf-8").strip() if digest_path.is_file() else ""
    info["digest_len"] = len(digest)
    if not digest or len(digest) > 54 or "\n" in digest:
        errors.append(f"digest.md 应为 1–54 字的单段文字（现在 {len(digest)} 字）")

    # images
    refs = []
    for no, line in lines:
        for m in re.finditer(r"!\[([^\]]*)\]\(\s*<?([^)>\s]+)>?(?:\s+\"[^\"]*\")?\s*\)", line):
            refs.append((no, m.group(1), m.group(2)))
    info["images"] = len(refs)
    if not 2 <= len(refs) <= 4:
        errors.append(f"正文配图应为 2–4 张（现在 {len(refs)} 张）")
    for no, alt, src in refs:
        if re.match(r"https?://", src):
            errors.append(f"第 {no} 行用了远程图片，先保存到 images/：{src}")
            continue
        path = (article / src).resolve()
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"第 {no} 行图片不存在或为空：{src}")
        elif image_size(path) is None:
            errors.append(f"第 {no} 行图片无法识别格式：{src}")
        elif not src.startswith("images/"):
            warnings.append(f"第 {no} 行图片不在 images/ 下：{src}")
        if alt.strip() and cfg["image"]["zero_noise_captions"]:
            errors.append(f"第 {no} 行图片带了说明文字（零杂讯要求 ![](images/xx.jpg)）：{alt}")

    cover = article / "cover.jpg"
    size = image_size(cover) if cover.is_file() else None
    if not size:
        errors.append("缺少可识别的 cover.jpg")
    else:
        ratio = size[0] / size[1]
        info["cover"] = f"{size[0]}x{size[1]} ({ratio:.2f}:1)"
        if abs(ratio - 2.35) > 0.03:
            errors.append(f"cover.jpg 比例 {ratio:.2f}:1，应为 2.35:1（用 finalize_images.py cover 裁切）")
        if size[0] < 900:
            warnings.append(f"cover.jpg 宽度只有 {size[0]}px，列表页会糊")

    # zero noise
    if cfg["image"]["zero_noise_captions"]:
        for no, line in lines:
            if NOISE_LINE.match(line) or NOISE_PHRASE.search(line):
                errors.append(f"第 {no} 行是来源/免责小字（零杂讯）：{line.strip()[:40]}")
            elif REF_HEADING.match(line):
                errors.append(f"第 {no} 行是参考/来源区块（零杂讯，不放文末链接）")
            elif re.search(r"\[\^[^\]]+\]", re.sub(r"`[^`]*`", "", line)):
                errors.append(f"第 {no} 行有脚注标记")

    # facts
    pending = sorted(set(PENDING.findall(body)))
    info["pending"] = pending
    if pending:
        warnings.append(f"仍有 {len(pending)} 处待核实，交付时逐条列给作者；存草稿箱前必须清零")
    research = article / "research.md"
    if research.is_file():
        missing = _numbers_missing(body, research.read_text(encoding="utf-8"))
        info["untraced_numbers"] = len(missing)
        for no, num in missing[:12]:
            warnings.append(f"第 {no} 行的数字「{num}」在 research.md 里找不到原文，核对出处")
    else:
        errors.append("缺少 research.md，正文数字无从追溯")

    # style hints
    for no, line in lines:
        if line.lstrip().startswith(("#", "!", "|")):
            continue
        for rule, label, pattern in STYLE:
            m = pattern.search(line.strip() if rule == 4 else line)
            if m:
                style.append(f"第 {no} 行 [{label}{f' #{rule}' if rule else ''}]「{m.group(0)}」")
    bold = len(re.findall(r"\*\*[^*]+\*\*", body))
    if bold > 6:
        style.append(f"加粗 {bold} 处，粗体当装饰 #19")
    dashes = body.count("——")
    if dashes > 3:
        style.append(f"破折号 {dashes} 处，破折号当万能连接 #8")
    bangs = body.count("！")
    if bangs > 3:
        style.append(f"感叹号 {bangs} 处")

    # rendered output must be newer than its inputs
    html = article / "wechat_ready.html"
    inputs = [p for p in (clean_path, titles_path, digest_path, cover) if p.is_file()]
    if not html.is_file():
        errors.append("缺少 wechat_ready.html（先运行 gzh render）")
    elif inputs and html.stat().st_mtime + 1 < max(p.stat().st_mtime for p in inputs):
        errors.append("wechat_ready.html 比 clean.md/titles/digest/cover 旧，重新运行 gzh render")
    elif info.get("title") and not any(f"<title>{t}</title>" in html.read_text(encoding="utf-8", errors="ignore")
                                       for t in (info["title"], htmllib.escape(info["title"], quote=False))):
        warnings.append("wechat_ready.html 的标题和 titles.md 第一行不一致；如作者改选了标题，重排后再确认")

    return {"passed": not errors, "errors": errors, "warnings": warnings, "style": style, "info": info}
