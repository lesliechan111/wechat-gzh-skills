---
description: 大纲确认后：正文、去 AI 味、独立审稿、标题摘要、封面配图、排版、质检，交付后停下等作者拍板
argument-hint: "<slug> <作者对大纲的回复原话>"
---

参数：$ARGUMENTS

1. `bin/gzh status` 找到这篇。作者的回复如果是确认（可以附带修改意见），记录下来：
   `bin/gzh confirm <slug> outline --quote "<作者原话>"`
   作者的回复如果是否定或要大改大纲，先改 `outline.md` 再给作者看，**本轮结束**，不进入正文。作者的个人经历和观点只按原话使用，不扩写成没发生的事。
2. 读 `rules/writing.md` 和 `bin/gzh config` 的字数区间，按大纲写 `draft.md`。
3. 读 `rules/humanizer_rules.md` 全文，对照 `draft.md` 和 `research.md` 编辑成 `clean.md`。
4. **独立审稿（两个子代理并行，各自在干净上下文里读文件）**：
   - `gzh-fact-checker`：逐条核对 `clean.md` 的事实与数字是否在 `research.md` 有出处，有没有被强化或改错。
   - `gzh-editor`：按 31 条规则找仍然存在的模板化表达。
   采纳确有问题的意见改 `clean.md`；不采纳的写一句理由。事实问题优先于文风。
5. 按 `rules/writing.md` 写 `titles.md`（只有 10 行标题）和 `digest.md`。
6. 按 `rules/production.md` 做封面和 2–4 张正文图。`official-screenshot-only` 拿不到合适官方图时，停下告诉作者缺什么，不用别的图顶替。
7. `bin/gzh render <slug>`。“必须修复”逐条改完重跑，直到通过。
8. 交付给作者：首选标题 + 另外 9 个、摘要、字数、`wechat_ready.html` 路径（作者可在浏览器打开预览）、封面与配图说明、**全部 `【待核实】` 和质检“交付时告诉作者”的条目**、审稿时没采纳的意见。问作者：选哪个标题、封面是否可以、还要改什么。**然后结束本轮**。确认终稿和存草稿箱是作者后续的决定，用 `/gzh-draft`。
