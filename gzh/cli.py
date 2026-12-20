#!/usr/bin/env python3
"""gzh: the orchestration CLI for the WeChat article workflow.

Each command does one step and reports what the author still has to decide.
Rendering and draft upload reuse the tested scripts of the installed
wechat-baoyu-pipeline / baoyu-post-to-wechat skills.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gzh import check as gate  # noqa: E402
from gzh import config, dedup  # noqa: E402
from gzh import state as st  # noqa: E402

TYPES = ("热点解读", "使用教程", "工具测评", "个人观点")
NEXT = {
    "researching": "补齐 research.md（每条事实带一手链接），写 outline.md，然后停下给作者看大纲",
    "awaiting_outline": "等作者回复大纲；作者确认后运行 gzh confirm <slug> outline --quote \"作者原话\"",
    "writing": "draft.md → clean.md → titles/digest → 封面与配图 → gzh render <slug>（自动质检）",
    "awaiting_final": "把标题、摘要、预览、封面、待核实清单交给作者；作者拍板后 gzh confirm <slug> final --quote \"…\"",
    "ready_to_draft": "作者明确要求存草稿箱时：gzh draft <slug>（预检）→ gzh draft <slug> --submit",
    "drafted": "提醒作者手机预览、发表前勾选 AI 生成内容声明；发表后 d3/d7/d30 记流量",
    "abandoned": "无",
    "legacy_done": "无（旧流程产物）",
    "legacy_partial": "如要续写：gzh adopt <目录名>",
}


def out(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def fail(msg: str, code: int = 1) -> None:
    print(f"✗ {msg}", file=sys.stderr)
    sys.exit(code)


def workspace(cfg: dict) -> Path:
    return Path(cfg["workspace"])


def require_quote(quote: str | None) -> str:
    if not quote or len(quote.strip()) < 2:
        fail("必须用 --quote 附上作者本人的确认原话（不能由助手代写）")
    return quote.strip()


def bun() -> list[str]:
    found = shutil.which("bun") or next((str(p) for p in (Path.home() / ".local/bin/bun", Path("/opt/homebrew/bin/bun")) if p.is_file()), None)
    return [found] if found else ["npx", "-y", "bun"]


def engine(name: str, rel: str) -> Path:
    skill = config.find_skill(name)
    if not skill:
        fail(f"没找到技能 {name}（查找过 {', '.join(map(str, config.skill_dirs()))}）。先安装 wechat-baoyu-pipeline 仓库。")
    path = skill / rel
    if not path.is_file():
        fail(f"{name} 里缺少 {rel}")
    return path


def parse_json_tail(text: str):
    decoder = json.JSONDecoder()
    found = None
    for m in re.finditer(r"\{", text):
        try:
            found, _ = decoder.raw_decode(text[m.start():])
            break
        except ValueError:
            continue
    return found


# ---------------- commands ----------------

def cmd_config(args, cfg):
    cfg = dict(cfg)
    cfg["engine"] = {n: str(config.find_skill(n) or "") or None for n in (
        "wechat-baoyu-pipeline", "baoyu-post-to-wechat", "baoyu-format-markdown", "baoyu-url-to-markdown",
        "baoyu-cover-image", "baoyu-article-illustrator", "baoyu-image-gen", "baoyu-diagram",
        "baoyu-compress-image", "baoyu-youtube-transcript", "baoyu-translate", "baoyu-markdown-to-html")}
    # The engine owns the image policy (cover_ai_allowed, model, quality, styles); reuse its answer.
    pipeline = config.find_skill("wechat-baoyu-pipeline")
    reader = pipeline / "scripts" / "read_config.py" if pipeline else None
    if reader and reader.is_file():
        proc = subprocess.run([sys.executable, str(reader)], capture_output=True, text=True)
        try:
            cfg["image"] = {**cfg["image"], **json.loads(proc.stdout)["image"]}
        except (ValueError, KeyError):
            cfg["image_policy_note"] = "引擎 read_config.py 读取失败，image 只含基础字段"
    out(cfg)


def cmd_status(args, cfg):
    root = st.articles_dir(workspace(cfg))
    dirs = sorted((p for p in root.iterdir() if p.is_dir() and re.match(r"^\d{4}-\d\d-\d\d-", p.name)), reverse=True) if root.is_dir() else []
    rows = []
    for d in dirs:
        s = st.load_state(d)
        stage = st.stage(d, s)
        rows.append({"article": d.name, "stage": stage, "label": st.STAGES[stage], "next": NEXT[stage]})
    active = [r for r in rows if not r["stage"].startswith(("legacy", "drafted", "abandoned"))]
    shown = rows if args.all else (active + [r for r in rows if r not in active][: max(0, 5 - len(active))])
    if args.json:
        return out({"workspace": str(workspace(cfg)), "active": active, "articles": shown})
    print(f"工作区：{workspace(cfg)}")
    if not rows:
        print("还没有稿件。")
        return
    print(f"进行中 {len(active)} 篇 · 共 {len(rows)} 篇{'' if args.all else '（--all 看全部）'}\n")
    for r in shown:
        print(f"• {r['article']}\n  {r['label']}\n  下一步：{r['next']}")


def cmd_dedup(args, cfg):
    report = dedup.check(workspace(cfg), args.query, args.days or cfg["dedup_days"], args.today)
    out(report)
    if args.strict and any(r["action"] == "SKIP_AND_CHANGE_TOPIC" for r in report["results"]):
        sys.exit(2)


def cmd_new(args, cfg):
    ws = workspace(cfg)
    if not st.SLUG_RE.match(args.slug):
        fail("slug 只能用小写字母、数字和连字符，例如 doubao-ppt-export")
    date = args.date or st.today()
    article = st.articles_dir(ws) / f"{date}-{args.slug}"
    existing = [p.name for p in st.articles_dir(ws).glob(f"*-{args.slug}")] if st.articles_dir(ws).is_dir() else []
    if existing:
        fail(f"已有同 slug 稿件：{', '.join(existing)}。续写用 gzh status / gzh adopt，不要新建。")
    quote = require_quote(args.quote)
    # A REVIEW used to be waved through silently (12-18: two Gemini Helium posts on one day).
    # Overlap with written or in-progress work now needs an explicit, recorded decision.
    report = dedup.check(ws, [args.title, args.slug], cfg["dedup_days"], date)
    clashes = {m["slug"] or m["title"]: m for r in report["results"] for m in r["matches"] if m["status"] in dedup.ACTIVE}
    if clashes and not args.related_to:
        lines = "\n".join(f"  - [{m['level']}] {m['slug'] or m['title']}（{m['date']}，{m['status']}，{m['reason']}）" for m in clashes.values())
        fail("和已写/在写的稿件重合：\n" + lines + "\n先把这些告诉作者。只有作者确认这是新的读者问题或后续报道，"
             "才加 --related-to <对应slug> 重新运行，并让 --quote 包含作者的这句确认。")
    for sub in ("sources", "visuals", "images"):
        (article / sub).mkdir(parents=True, exist_ok=True)
    state = {
        "slug": args.slug, "title_hint": args.title, "type": args.type, "origin": args.origin,
        "target_keyword": args.keyword or "", "created": date, "related_to": args.related_to or "",
        "confirmations": {"topic": {"at": st.now(), "quote": quote}}, "log": [],
    }
    st.log(state, "created")
    st.save_state(article, state)
    st.upsert_history(ws, args.slug, title=args.title, date=date, type=args.type, origin=args.origin, status="in_progress")
    out({"ok": True, "article_dir": str(article), "stage": st.stage(article, state), "next": NEXT[st.stage(article, state)]})


def cmd_adopt(args, cfg):
    article = st.find_article(workspace(cfg), args.ref)
    s = st.load_state(article)
    if not s.pop("legacy", False):
        fail("这篇已经在状态跟踪里了")
    s.update({"slug": st.slug_of(article), "created": article.name[:10], "adopted": st.now()})
    st.log(s, "adopted", note="旧稿接管：不继承任何确认，需重新确认大纲与终稿")
    st.save_state(article, s)
    stage = st.stage(article, s)
    out({"ok": True, "article_dir": str(article), "stage": stage, "next": NEXT[stage]})


def cmd_history(args, cfg):
    entry = st.upsert_history(workspace(cfg), args.slug, title=args.title, date=args.date or st.today(),
                              type=args.type, origin=args.origin, status=args.status)
    out({"ok": True, "entry": entry})


def cmd_confirm(args, cfg):
    article = st.find_article(workspace(cfg), args.ref)
    s = st.load_state(article)
    if s.get("legacy"):
        fail("旧流程稿件先运行 gzh adopt 接管")
    quote = require_quote(args.quote)
    if args.step == "outline":
        if not (article / "outline.md").is_file():
            fail("还没有 outline.md")
        s["confirmations"]["outline"] = {"at": st.now(), "quote": quote}
    elif args.step == "final":
        if st.stage(article, s) not in ("awaiting_final", "ready_to_draft"):
            fail("质检未通过或稿件在质检后又改过：先 gzh render / gzh check，交付给作者看过再确认")
        gate_fp = s["gate"]["fingerprint"]
        s["confirmations"]["final"] = {"at": st.now(), "quote": quote, "fingerprint": gate_fp,
                                       "title": s["gate"].get("title", "")}
    st.log(s, f"confirm_{args.step}")
    st.save_state(article, s)
    stage = st.stage(article, s)
    out({"ok": True, "stage": stage, "next": NEXT[stage]})


def run_gate(article: Path, cfg: dict, s: dict) -> dict:
    result = gate.run(article, cfg)
    fp = st.fingerprint(article)
    s["gate"] = {"passed": result["passed"], "at": st.now(), "fingerprint": fp, "title": result["info"].get("title", ""),
                 "errors": len(result["errors"]), "warnings": len(result["warnings"])}
    st.log(s, "check", passed=result["passed"], fingerprint=fp)
    st.save_state(article, s)
    if result["passed"]:
        st.upsert_history(Path(cfg["workspace"]), s["slug"], title=result["info"].get("title"), status="delivered",
                          date=s.get("created"), type=s.get("type"), origin=s.get("origin"))
    return result


def print_gate(result: dict, article: Path, as_json: bool, stage: str) -> None:
    if as_json:
        return out({**result, "stage": stage, "next": NEXT[stage]})
    info = result["info"]
    print(f"{'✓ 质检通过' if result['passed'] else '✗ 质检未通过'}：{article.name}")
    print(f"  字数 {info.get('word_count')}（{info.get('word_range')}）· 配图 {info.get('images')} 张 · 封面 {info.get('cover', '无')} · 摘要 {info.get('digest_len')} 字")
    for title, items in (("必须修复", result["errors"]), ("交付时告诉作者", result["warnings"]), ("文风线索（对照 humanizer_rules.md 判断，不是黑名单）", result["style"])):
        if items:
            print(f"\n{title}：")
            for item in items:
                print(f"  - {item}")
    if info.get("pending"):
        print("\n待核实：")
        for p in info["pending"]:
            print(f"  - {p}")
    print(f"\n阶段：{st.STAGES[stage]}\n下一步：{NEXT[stage]}")


def cmd_check(args, cfg):
    article = st.find_article(workspace(cfg), args.ref)
    s = st.load_state(article)
    if s.get("legacy"):
        result = gate.run(article, cfg)  # read-only for legacy articles
        print_gate(result, article, args.json, st.stage(article, s))
        sys.exit(0 if result["passed"] else 1)
    result = run_gate(article, cfg, s)
    print_gate(result, article, args.json, st.stage(article, s))
    sys.exit(0 if result["passed"] else 1)


def cmd_render(args, cfg):
    article = st.find_article(workspace(cfg), args.ref)
    s = st.load_state(article)
    if s.get("legacy"):
        fail("旧流程稿件先运行 gzh adopt 接管")
    if "outline" not in s.get("confirmations", {}):
        fail("大纲还没经作者确认（gzh confirm <slug> outline --quote …），不能进入排版")
    script = engine("wechat-baoyu-pipeline", "scripts/render_baoyu_wechat.ts")
    cmd = bun() + [str(script), str(article / "clean.md"), "--final"]
    for flag, value in (("--title", args.title), ("--theme", args.theme)):
        if value:
            cmd += [flag, value]
    if args.no_format:
        cmd.append("--no-format")
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=article)
    if proc.returncode != 0:
        print(proc.stdout, end="")
        fail("排版失败（旧的 wechat_ready.html 保持不变）：\n" + (proc.stderr.strip() or proc.stdout.strip()))
    rendered = parse_json_tail(proc.stdout) or {}
    if not args.json:
        print(f"✓ 已排版：{rendered.get('outputPath')}（{rendered.get('renderer')} · {rendered.get('theme')}）\n")
    result = run_gate(article, cfg, s)
    print_gate(result, article, args.json, st.stage(article, s))
    sys.exit(0 if result["passed"] else 1)


def cmd_draft(args, cfg):
    article = st.find_article(workspace(cfg), args.ref)
    s = st.load_state(article)
    stage = st.stage(article, s)
    if stage == "drafted":
        fail(f"这篇已存过草稿（media_id {s['draft'].get('media_id')}）。不重复提交。")
    if stage != "ready_to_draft":
        fail(f"当前阶段「{st.STAGES[stage]}」，还不能存草稿。下一步：{NEXT[stage]}")
    pending = gate.PENDING.findall((article / "clean.md").read_text(encoding="utf-8"))
    if pending:
        fail("正文仍有待核实标记，存草稿前必须清零：" + "；".join(sorted(set(pending))))
    method = cfg["wechat"]["publish_method"]
    html, cover = article / "wechat_ready.html", article / "cover.jpg"
    if method == "api":
        if not cfg["wechat"]["api_credentials_configured"]:
            fail("WECHAT_APP_ID / WECHAT_APP_SECRET 未配置（~/.baoyu-skills/.env），或改用 WECHAT_PUBLISH_METHOD=browser")
        base = bun() + [str(engine("baoyu-post-to-wechat", "scripts/wechat-api.ts")), str(html), "--cover", str(cover)]
        cmd = base if args.submit else base + ["--dry-run"]
    elif method == "browser":
        base = bun() + [str(engine("baoyu-post-to-wechat", "scripts/wechat-article.ts")), "--html", str(html), "--cover", str(cover)]
        cmd = base + (["--submit"] if args.submit else ["--dry-run"])
    else:
        fail(f"未知 WECHAT_PUBLISH_METHOD={method}")
    fp = st.fingerprint(article)

    if not args.submit:
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=article)
        report = parse_json_tail(proc.stdout) or {}
        ok = proc.returncode == 0 and report.get("ok") is True
        s["preflight"] = {"ok": ok, "at": st.now(), "fingerprint": fp, "method": method}
        st.log(s, "preflight", ok=ok)
        st.save_state(article, s)
        out({"ok": ok, "method": method, "title": report.get("title"), "summary": report.get("summary") or report.get("digest"),
             "cover": report.get("coverPath"), "content_images": len(report.get("contentImages") or []),
             "issues": report.get("issues") or ([] if ok else [proc.stderr.strip()[-800:]]),
             "next": "把预检结果给作者看；作者明确同意存草稿箱后运行 gzh draft <slug> --submit" if ok else "修复后重新预检"})
        sys.exit(0 if ok else 1)

    pre = s.get("preflight", {})
    if not (pre.get("ok") and pre.get("fingerprint") == fp and pre.get("method") == method):
        fail("当前版本还没有通过预检：先运行 gzh draft <slug>（不带 --submit）")
    attempt = s.get("draft", {})
    if attempt.get("attempted_at") and not attempt.get("media_id") and not args.after_manual_check:
        fail("上次提交结果不明。先请作者到公众号后台草稿箱核对，确认没有这篇后再加 --after-manual-check 重试。")
    s["draft"] = {"attempted_at": st.now(), "method": method, "fingerprint": fp}
    st.log(s, "submit_attempt", method=method)
    st.save_state(article, s)
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=article)
    combined = proc.stdout + "\n" + proc.stderr
    report = parse_json_tail(proc.stdout) or {}
    media_id = report.get("media_id") or (re.search(r"appmsgid:\s*(\S+)", combined) or [None, None])[1]
    if proc.returncode != 0 or not media_id:
        st.log(s, "submit_unknown", returncode=proc.returncode)
        st.save_state(article, s)
        fail("提交没有拿到 media_id/appmsgid，结果不明。不要自动重试：请作者先核对草稿箱。\n" + combined.strip()[-1200:])
    s["draft"]["media_id"] = media_id
    s["draft"]["saved_at"] = st.now()
    st.log(s, "drafted", media_id=media_id)
    st.save_state(article, s)
    st.upsert_history(workspace(cfg), s["slug"], status="drafted")
    out({"ok": True, "method": method, "media_id": media_id,
         "next": "提醒作者：手机预览排版；发表前勾选「AI 生成内容声明」。只建了草稿，没有发表。"})


def cmd_abandon(args, cfg):
    article = st.find_article(workspace(cfg), args.ref)
    s = st.load_state(article)
    s.pop("legacy", None)
    s["abandoned"] = {"at": st.now(), "reason": args.reason}
    st.log(s, "abandoned", reason=args.reason)
    st.save_state(article, s)
    st.upsert_history(workspace(cfg), st.slug_of(article), status="abandoned", notes=args.reason)
    out({"ok": True, "article": article.name, "stage": "abandoned"})


def cmd_radar_report(args, cfg):
    script = engine("wechat-baoyu-pipeline", "scripts/radar_report.py")
    log = workspace(cfg) / "radar" / "traffic_log.csv"
    sys.exit(subprocess.run([sys.executable, str(script), str(log)]).returncode)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="gzh", description="微信公众号工作流编排工具")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("config", help="显示非密钥配置与已安装的引擎技能")

    s = sub.add_parser("status", help="列出稿件和各自的下一步")
    s.add_argument("--all", action="store_true")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("dedup", help="选题查重（历史库/备选池/日期笔记/候选/稿件目录）")
    s.add_argument("query", nargs="+", help="候选标题或 slug，可多个")
    s.add_argument("--strict", action="store_true", help="有 SKIP 时退出码 2")
    s.add_argument("--days", type=int, help="同产品近期窗口天数（默认 GZH_DEDUP_DAYS=21）")
    s.add_argument("--today", help=argparse.SUPPRESS)

    s = sub.add_parser("new", help="作者选定题目后新建稿件目录")
    s.add_argument("slug")
    s.add_argument("--title", required=True, help="选题一句话或标题草案")
    s.add_argument("--type", required=True, choices=TYPES)
    s.add_argument("--origin", default="radar", choices=("radar", "legacy"), help="radar=雷达选题，legacy=热点模式")
    s.add_argument("--keyword", help="目标搜索词（雷达稿）")
    s.add_argument("--quote", help="作者选题时的原话")
    s.add_argument("--related-to", help="和已有稿件重合但作者确认要写时，填对应 slug")
    s.add_argument("--date", help=argparse.SUPPRESS)

    s = sub.add_parser("adopt", help="把旧流程的未完成稿件纳入状态跟踪")
    s.add_argument("ref")

    s = sub.add_parser("history", help="登记候选等选题记录")
    s.add_argument("slug")
    s.add_argument("--title", required=True)
    s.add_argument("--status", default="candidate", choices=("candidate", "abandoned"))
    s.add_argument("--type", choices=TYPES)
    s.add_argument("--origin", choices=("radar", "legacy"))
    s.add_argument("--date")

    s = sub.add_parser("confirm", help="记录作者确认（大纲 / 终稿）")
    s.add_argument("ref")
    s.add_argument("step", choices=("outline", "final"))
    s.add_argument("--quote", help="作者确认时的原话")

    for name, helptext in (("check", "质检闸门"), ("render", "排版成 wechat_ready.html 并质检")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("ref")
        s.add_argument("--json", action="store_true")
        if name == "render":
            s.add_argument("--title", help="改用作者选定的标题")
            s.add_argument("--theme", help="afterwork-ai(默认) / default / grace / simple / modern")
            s.add_argument("--no-format", action="store_true")

    s = sub.add_parser("draft", help="草稿箱预检；--submit 才真正新建草稿（会弹窗请作者确认）")
    s.add_argument("ref")
    s.add_argument("--submit", action="store_true")
    s.add_argument("--after-manual-check", action="store_true", help=argparse.SUPPRESS)

    s = sub.add_parser("abandon", help="放弃这篇")
    s.add_argument("ref")
    s.add_argument("--reason", required=True)

    sub.add_parser("radar-report", help="流量复盘报告（调用引擎 radar_report.py）")

    args = p.parse_args(argv)
    cfg = config.load()
    handler = globals()["cmd_" + args.cmd.replace("-", "_")]
    handler(args, cfg)


if __name__ == "__main__":
    main()
