---
description: 公众号选题：雷达或热点模式，查重后给出最多 3 张选题卡，然后停下等作者选
argument-hint: "[可选：方向、关键词或 hot/radar]"
---

为「下班后的AI」出今天的选题。作者补充：$ARGUMENTS

1. 运行 `bin/gzh config`，读 `topic.mode`（作者本次指定的优先）和 `workspace`。运行 `bin/gzh status`，有进行中的稿件就先一句话提醒作者。
2. `radar` 模式：按 `rules/radar/radar.md` 的“模式 A”执行（同时读 `positioning.md`、`scoring.md`、`query_patterns.md`，以及工作区 `radar/keyword_bank.json` 和 `traffic_log.csv`）。`hot` 模式：联网找过去 24–48 小时一手 AI 动态。两种模式都只用搜索发现线索，入围题按 `rules/production.md` 的“处理信源”回一手来源核实，必要材料存到 `candidates/sources/YYYY-MM-DD/<slug>/`。
3. 把所有入围候选的标题和 slug **一次性**传给 `bin/gzh dedup "标题1" "slug-1" "标题2" "slug-2" …`：
   - `SKIP_AND_CHANGE_TOPIC` → 换题；
   - `REVIEW` → 打开命中的旧稿或记录，判断是不是同一事件或同一读者问题（换角度仍算同一题），把判断写进选题卡；
   - `missing_sources` 非空要告诉作者；脚本报错就不能说“查重通过”。同批候选之间也要互查。
4. 合格的最多 3 个写入 `{workspace}/candidates/YYYY-MM-DD.md`（雷达模式用 radar.md 的选题卡格式；热点模式每项写：读者问题、发生了什么、一手链接、切入角度、文章类型、slug）。证据不足就少选，说明缺口，不凑数。雷达模式附“今日待验证搜索词”。
5. 在回复里展示选题卡（精简版），**然后结束本轮**。不要建稿件目录，不要开始调研写作。作者回复后用 `/gzh-start` 继续。
