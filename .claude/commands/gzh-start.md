---
description: 作者选定题目后：建稿件目录、核实信源、写 research.md 与 outline.md，然后停下等作者确认大纲
argument-hint: "<候选编号或slug> [作者想要的角度/补充]"
---

作者的选择：$ARGUMENTS

1. 找到对应候选：读今天（或作者指明那天）的 `candidates/YYYY-MM-DD.md`，确定 slug、标题、文章类型、目标搜索词。对不上或有歧义就问作者，不要猜。作者已选的候选不用再查重。
2. 新建稿件（`--quote` 填作者选题时的原话）：
   ```bash
   bin/gzh new <slug> --title "<选题一句话>" --type <热点解读|使用教程|工具测评|个人观点> --origin <radar|legacy> --keyword "<目标搜索词>" --quote "<作者原话>"
   ```
   如果 `gzh new` 报“和已写/在写的稿件重合”：把重合的稿件告诉作者，**本轮结束**。只有作者明确说这是新的读者问题或后续报道，才加 `--related-to <slug>` 重跑，`--quote` 要包含作者这句话。
   同批另外的候选登记为备选：`bin/gzh history <slug> --title "<标题>"`。
   如果作者要续写已有稿件而不是新题：用 `bin/gzh status` 找到它；旧流程的稿件先 `bin/gzh adopt <目录名>`。
3. 按 `rules/production.md` 的“处理信源”抓取并核对一手材料，存进 `sources/<来源名>/`。复用候选阶段已存的材料。
4. 按 `rules/writing.md` 写 `research.md`（每条主张带原始链接、日期、适用条件、证据类型）和 `outline.md`（目标读者、核心判断、切入点、小标题、雷达 SEO 要点）。
5. 运行 `bin/gzh status` 确认阶段是“⏸ 等作者确认大纲”。
6. 回复作者：一句话核心判断、小标题骨架、关键事实及其状态、`【待核实】` 项，并**集中问一次**需要作者补充的亲身经历或观点。**然后结束本轮**，不写正文。作者回复后用 `/gzh-write`。
