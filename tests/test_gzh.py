"""End-to-end tests for gzh. Run on the Mac: python3 -m unittest discover -s tests

Everything runs in a temporary HOME with fake engine scripts, so no real
config, workspace or WeChat account is touched.
"""

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "gzh" / "cli.py"
HOOK = ROOT / ".claude" / "hooks" / "publish_guard.py"
sys.path.insert(0, str(ROOT))

from gzh import check as gate  # noqa: E402
from gzh import config, dedup  # noqa: E402
from gzh.text import image_size, word_count  # noqa: E402

SECRET = "super-secret-value-123"


def png(w: int, h: int) -> bytes:
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


FAKE_RENDER = r"""
import fs from "node:fs"; import path from "node:path";
const input = process.argv[2]; const dir = path.dirname(input);
const title = fs.readFileSync(path.join(dir, "titles.md"), "utf8").split("\n")[0].trim();
fs.writeFileSync(path.join(dir, "wechat_ready.html"), `<html><head><title>${title}</title></head><body>ok</body></html>`);
console.log(JSON.stringify({ status: "ok", outputPath: path.join(dir, "wechat_ready.html"), renderer: "fake", theme: "afterwork-ai" }, null, 2));
"""
FAKE_API = r"""
import fs from "node:fs"; import path from "node:path";
const log = path.join(process.env.HOME, "submissions.log");
if (process.argv.includes("--dry-run")) {
  console.log(JSON.stringify({ dryRun: true, ok: true, title: "T", digest: "D", contentImages: [1, 2] }, null, 2));
} else {
  fs.appendFileSync(log, "submit\n");
  console.error("[wechat-api] uploading");
  console.log(JSON.stringify({ success: true, media_id: "MEDIA123" }, null, 2));
}
"""

BODY = """开头直接说结论：这个工具能把表格清洗时间从 2 小时压到 15 分钟。

## 先准备什么

官方公告写明免费额度是每天 50 次，付费版 39 元一个月。

![](images/01.png)

## 怎么操作

打开设置页，选择导入，再核对 8.5 万行数据里的姓名列。

![](images/02.png)
"""
RESEARCH = """| 主张 | 出处 |
|---|---|
| 每天 50 次免费 | https://example.com/a |
| 39 元/月 | https://example.com/b |
| 2 小时 → 15 分钟 | 官方博客 |
| 85,150 行样例 | https://example.com/c |
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="gzh-test-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.ws = self.home / "工作区 #1"
        (self.ws / "topics").mkdir(parents=True)
        (self.ws / "topics" / "backlog.md").write_text("# 备选池\n\n- AI 写周报提示词合集\n", encoding="utf-8")
        (self.ws / "topic_history.json").write_text(json.dumps({"topics": [
            {"slug": "gemini-4-helium", "title": "Gemini 4 Helium价格曝光：看齐主力", "date": "2026-12-18", "status": "delivered"},
            {"slug": "kimi-work-office-plugins", "title": "Kimi Work 接入飞书钉钉", "date": "2026-12-12", "status": "candidate"},
        ]}, ensure_ascii=False), encoding="utf-8")
        skills = self.home / "fake-skills"
        for name, rel, src in (("wechat-baoyu-pipeline", "scripts/render_baoyu_wechat.ts", FAKE_RENDER),
                               ("baoyu-post-to-wechat", "scripts/wechat-api.ts", FAKE_API)):
            (skills / name / "scripts").mkdir(parents=True)
            (skills / name / "SKILL.md").write_text("---\nname: x\n---\n")
            (skills / name / rel).write_text(src)
        self.env = {
            "HOME": str(self.home), "PATH": os.environ.get("PATH", "") + os.pathsep + str(Path.home() / ".local/bin"),
            "WECHAT_PIPELINE_WORKSPACE": str(self.ws), "ARTICLE_WORD_COUNT": "60-400",
            "GZH_SKILLS_DIRS": str(skills), "WECHAT_APP_ID": "app-id", "WECHAT_APP_SECRET": SECRET,
        }

    def gzh(self, *args, code=0):
        res = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True, env=self.env)
        self.assertEqual(res.returncode, code, f"gzh {' '.join(args)}\nSTDOUT:{res.stdout}\nSTDERR:{res.stderr}")
        self.assertNotIn(SECRET, res.stdout + res.stderr)
        return res

    def gzh_json(self, *args, code=0):
        return json.loads(self.gzh(*args, code=code).stdout)

    def write_article(self, d: Path):
        (d / "images").mkdir(exist_ok=True)
        (d / "images" / "01.png").write_bytes(png(16, 9))
        (d / "images" / "02.png").write_bytes(png(16, 9))
        (d / "cover.jpg").write_bytes(png(940, 400))
        (d / "clean.md").write_text(BODY, encoding="utf-8")
        (d / "research.md").write_text(RESEARCH, encoding="utf-8")
        (d / "titles.md").write_text("\n".join(f"表格清洗工具怎么用 {i}" for i in range(1, 11)), encoding="utf-8")
        (d / "digest.md").write_text("免费额度、付费价格和三步操作。", encoding="utf-8")


class TextAndConfig(Base):
    def test_image_size_and_word_count(self):
        p = self.home / "a.png"
        p.write_bytes(png(235, 100))
        self.assertEqual(image_size(p), (235, 100))
        self.assertEqual(word_count("## 标题\n\n你好 world\n\n![](images/a.png)\n"), len("##标题你好world"))

    def test_word_range(self):
        self.assertEqual(config.word_range("800-1200"), (800, 1200))
        self.assertEqual(config.word_range("1500"), (1350, 1650))
        self.assertEqual(config.word_range("1200～800"), (800, 1200))

    def test_config_never_prints_secrets(self):
        (self.home / ".baoyu-skills").mkdir()
        (self.home / ".baoyu-skills" / ".env").write_text(f"ARK_API_KEY={SECRET}\nARTICLE_WORD_COUNT=800-1200\n")
        env = dict(self.env)
        env.pop("ARTICLE_WORD_COUNT")
        res = subprocess.run([sys.executable, str(CLI), "config"], capture_output=True, text=True, env=env)
        self.assertNotIn(SECRET, res.stdout)
        data = json.loads(res.stdout)
        self.assertTrue(data["image_api_key_configured"])
        self.assertEqual(data["article"], {"min_words": 800, "max_words": 1200})


class Dedup(Base):
    def test_sources_and_levels(self):
        art = self.ws / "articles" / "2026-12-17-jianying-pc-mcp"
        art.mkdir(parents=True)
        (art / "outline.md").write_text("x")
        cand = self.ws / "candidates"
        cand.mkdir()
        (cand / "2026-12-19.md").write_text("# 候选\n\n说明文字：资料见千问官网。\n\n### ① Gemini Windows 版怎么用快捷键\n- slug：gemini-windows-shortcut\n- 文章类型：使用教程\n", encoding="utf-8")
        report = dedup.check(self.ws, ["Gemini Helium官宣实测", "gemini-helium-launch", "jianying-pc-mcp",
                                       "AI写周报提示词合集", "Kimi Work 接入飞书钉钉", "Excel 数据透视表入门"], 21, "2026-12-19")
        actions = {r["query"]: r["action"] for r in report["results"]}
        self.assertEqual(actions["Gemini Helium官宣实测"], "REVIEW")          # old checker said PASS
        self.assertEqual(actions["gemini-helium-launch"], "REVIEW")
        self.assertEqual(actions["jianying-pc-mcp"], "SKIP_AND_CHANGE_TOPIC")  # unfinished draft dir counts
        self.assertEqual(actions["AI写周报提示词合集"], "REVIEW")              # backlog entry
        self.assertEqual(actions["Kimi Work 接入飞书钉钉"], "REVIEW")          # unchosen candidate: author decides
        self.assertEqual(actions["Excel 数据透视表入门"], "PASS")
        titles = [r["title"] for r in dedup.load_records(self.ws)[0]]
        self.assertNotIn("说明文字：资料见千问官网。", titles)
        self.assertIn("Gemini Windows 版怎么用快捷键", titles)

    def test_strict_exit_code(self):
        self.gzh("dedup", "gemini-4-helium", "--strict", code=2)
        self.gzh("dedup", "全新的题目", "--strict")


class Gate(Base):
    def setUp(self):
        super().setUp()
        self.art = self.ws / "articles" / "2026-12-20-table-clean"
        self.art.mkdir(parents=True)
        self.write_article(self.art)
        (self.art / "wechat_ready.html").write_text("<title>表格清洗工具怎么用 1</title>", encoding="utf-8")
        self.cfg = {"article": {"min_words": 60, "max_words": 400}, "image": {"zero_noise_captions": True}}

    def test_clean_article_passes_with_rounded_numbers(self):
        result = gate.run(self.art, self.cfg)
        self.assertEqual(result["errors"], [])
        self.assertFalse(any("8.5 万" in w for w in result["warnings"]))  # 85,150 rounds to 8.5 万

    def test_catches_drift(self):
        (self.art / "titles.md").write_text("> 模式：radar（说明行）\n" + "\n".join(f"标题{i}" for i in range(10)), encoding="utf-8")
        (self.art / "clean.md").write_text(BODY.replace("![](images/02.png)", "![示意图](images/02.png)\n\n来源：官方博客\n\n新版提速 300% 了"), encoding="utf-8")
        (self.art / "cover.jpg").write_bytes(png(160, 90))
        result = gate.run(self.art, self.cfg)
        text = "\n".join(result["errors"] + result["warnings"])
        for needle in ("10 个不同标题", "图片带了说明文字", "来源/免责小字", "2.35:1", "300%"):
            self.assertIn(needle, text)
        self.assertFalse(result["passed"])

    def test_style_hints_are_hints(self):
        (self.art / "clean.md").write_text(BODY + "\n总而言之，这不是工具变强了，而是用法变了。\n", encoding="utf-8")
        result = gate.run(self.art, self.cfg)
        self.assertTrue(any("#31" in s for s in result["style"]))
        self.assertTrue(any("#1" in s for s in result["style"]))


class Workflow(Base):
    def test_full_lifecycle(self):
        self.gzh("new", "Table-Clean", "--title", "x", "--type", "使用教程", "--quote", "选第一个", code=1)  # bad slug
        self.gzh("new", "table-clean", "--title", "表格清洗", "--type", "使用教程", code=1)  # no author quote
        made = self.gzh_json("new", "table-clean", "--title", "表格清洗工具怎么用", "--type", "使用教程",
                             "--keyword", "表格清洗", "--quote", "就写第一个", "--date", "2026-12-20")
        art = Path(made["article_dir"])
        self.assertEqual(made["stage"], "researching")
        self.gzh("new", "table-clean", "--title", "again", "--type", "使用教程", "--quote", "再来", code=1)
        history = json.loads((self.ws / "topic_history.json").read_text(encoding="utf-8"))
        self.assertEqual(next(t for t in history["topics"] if t["slug"] == "table-clean")["status"], "in_progress")

        (art / "outline.md").write_text("大纲")
        self.assertIn("等作者确认大纲", self.gzh("status").stdout)
        self.gzh("render", "table-clean", code=1)  # outline not confirmed yet
        self.gzh("confirm", "table-clean", "outline", code=1)  # no quote
        self.gzh_json("confirm", "table-clean", "outline", "--quote", "大纲可以，第二节加上我的经历")
        self.gzh("confirm", "table-clean", "final", "--quote", "好", code=1)  # gate not passed

        self.write_article(art)
        self.gzh("render", "table-clean")
        self.assertIn("等作者拍板终稿", self.gzh("status").stdout)
        self.gzh("draft", "table-clean", code=1)  # final not confirmed
        self.gzh_json("confirm", "table-clean", "final", "--quote", "用第一个标题，封面可以")

        # editing after approval invalidates it
        (art / "clean.md").write_text(BODY + "\n补一句。\n", encoding="utf-8")
        self.assertIn("写作与制作中", self.gzh("status").stdout)
        self.gzh("draft", "table-clean", code=1)
        self.gzh("render", "table-clean")
        self.gzh_json("confirm", "table-clean", "final", "--quote", "改好了，确认")

        self.gzh("draft", "table-clean", "--submit", code=1)  # no preflight yet
        pre = self.gzh_json("draft", "table-clean")
        self.assertTrue(pre["ok"])
        self.assertFalse((self.home / "submissions.log").exists())
        done = self.gzh_json("draft", "table-clean", "--submit")
        self.assertEqual(done["media_id"], "MEDIA123")
        self.gzh("draft", "table-clean", "--submit", code=1)  # never twice
        self.assertEqual((self.home / "submissions.log").read_text().count("submit"), 1)
        self.assertIn("已存入公众号草稿箱", self.gzh("status", "--all").stdout)
        history = json.loads((self.ws / "topic_history.json").read_text(encoding="utf-8"))
        self.assertEqual(next(t for t in history["topics"] if t["slug"] == "table-clean")["status"], "drafted")

    def test_overlap_needs_recorded_decision(self):
        args = ("new", "gemini-helium-release", "--title", "Gemini Helium官宣实测", "--type", "热点解读",
                "--quote", "写这个", "--date", "2026-12-19")
        res = self.gzh(*args, code=1)
        self.assertIn("gemini-4-helium", res.stderr)
        self.assertFalse((self.ws / "articles").exists())
        made = self.gzh_json(*args[:-4], "--quote", "我知道昨天写过价格，这篇写官宣实测", "--related-to", "gemini-4-helium", "--date", "2026-12-19")
        state = json.loads((Path(made["article_dir"]) / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["related_to"], "gemini-4-helium")

    def test_pending_blocks_submit(self):
        made = self.gzh_json("new", "pending-post", "--title", "待核实测试", "--type", "热点解读", "--quote", "写这个", "--date", "2026-12-20")
        art = Path(made["article_dir"])
        (art / "outline.md").write_text("大纲")
        self.gzh("confirm", "pending-post", "outline", "--quote", "可以")
        self.write_article(art)
        (art / "clean.md").write_text(BODY + "\n发布时间【待核实：官方日期】。\n", encoding="utf-8")
        out = self.gzh("render", "pending-post").stdout
        self.assertIn("待核实", out)
        self.gzh("confirm", "pending-post", "final", "--quote", "确认")
        res = self.gzh("draft", "pending-post", code=1)
        self.assertIn("待核实", res.stderr)

    def test_legacy_articles_are_read_only(self):
        old = self.ws / "articles" / "2026-12-01-old-post"
        old.mkdir(parents=True)
        self.write_article(old)
        (old / "outline.md").write_text("x")
        (old / "wechat_ready.html").write_text("<title>表格清洗工具怎么用 1</title>")
        self.gzh("check", "old-post")
        self.assertFalse((old / "state.json").exists())
        self.gzh("confirm", "old-post", "outline", "--quote", "可以", code=1)
        self.gzh_json("adopt", "old-post")
        self.assertTrue((old / "state.json").exists())


class Hook(unittest.TestCase):
    def decide(self, command: str) -> str:
        res = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
                             capture_output=True, text=True)
        return json.loads(res.stdout)["hookSpecificOutput"]["permissionDecision"] if res.stdout.strip() else "allow"

    def test_decisions(self):
        self.assertEqual(self.decide("bin/gzh draft table-clean --submit"), "ask")
        self.assertEqual(self.decide("bin/gzh draft table-clean"), "allow")
        self.assertEqual(self.decide("hostrun bun /skills/baoyu-post-to-wechat/scripts/wechat-api.ts a.html"), "deny")
        self.assertEqual(self.decide("bun wechat-article.ts --html a.html --dry-run"), "allow")
        self.assertEqual(self.decide("curl -X POST https://api.weixin.qq.com/cgi-bin/freepublish/submit"), "deny")
        self.assertEqual(self.decide("bin/gzh status"), "allow")
        self.assertEqual(self.decide("sed -n 1,20p skills/baoyu-post-to-wechat/scripts/wechat-api.ts"), "allow")
        self.assertEqual(self.decide("cd x && npx -y bun scripts/wechat-article.ts --html a.html --submit"), "deny")
        self.assertEqual(self.decide("curl -s https://api.weixin.qq.com/cgi-bin/draft/add"), "deny")


if __name__ == "__main__":
    unittest.main()
