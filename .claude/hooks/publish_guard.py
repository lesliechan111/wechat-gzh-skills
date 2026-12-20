#!/usr/bin/env python3
"""PreToolUse guard for Bash: nothing reaches the WeChat draft box without the author.

- `gzh draft … --submit`            → ask: Claude Code shows the author a confirm dialog
- upload scripts / WeChat API calls  → deny unless it is a --dry-run (use gzh draft instead)
- any publish / mass-send endpoint   → deny, always
"""
import json
import re
import sys

try:
    payload = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
if payload.get("tool_name") != "Bash":
    sys.exit(0)
cmd = str(payload.get("tool_input", {}).get("command", ""))


def decide(decision: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}},
        ensure_ascii=False))
    sys.exit(0)


if re.search(r"freepublish|mass/send|mass/sendall|/publish/submit|message/mass", cmd):
    decide("deny", "本工作流从不发表或群发，只建草稿。发表请作者在公众号后台手动操作。")

submit = re.search(r"\bgzh(?:/cli\.py)?\s+draft\s+(\S+)[^;&|]*--submit", cmd)
if submit:
    decide("ask", f"即将把稿件「{submit.group(1)}」新建到公众号草稿箱（只建草稿，不发表）。"
                  "只有作者本人明确同意才点允许。")

# Only executing an upload script or calling the API counts; reading or grepping the files is fine.
run_script = re.search(r"\b(?:bun|node|npx|tsx|deno|ts-node)\b[^;&|]*\bwechat-(?:api|article|browser)\.ts", cmd)
call_api = re.search(r"\b(?:curl|wget|http|https|xh)\b[^;&|]*api\.weixin\.qq\.com", cmd)
if (run_script and "--dry-run" not in cmd) or call_api:
    decide("deny", "不要直接调用上传脚本或微信接口。请用 bin/gzh draft <slug> 预检，"
                   "作者同意后 bin/gzh draft <slug> --submit（会检查终稿确认、预检和待核实）。")
sys.exit(0)
