# 信源、配图与排版

`bin/gzh config` 返回各宝玉技能的目录（`engine`）和用图配置（`image`）。只加载当前步骤要用的技能：读它的 `SKILL.md`，按它的要求做首次设置和出图确认，不替作者同意。某个技能缺失时报告缺什么、影响哪一步，继续做不受影响的部分，**不默默换别的抓取、生图或发布渠道**。

在 Linux 沙盒里：技能文档在 `/skills/<名字>/SKILL.md`；技能脚本一律 `hostrun bun …` 在宿主运行（hostrun 会自动换算 `/skills` 和 `/workspace/code` 路径）。

## 处理信源（/gzh-start）

每个来源一个子目录：`$ARTICLE_DIR/sources/<来源名>/`。候选阶段存过的材料（`candidates/sources/YYYY-MM-DD/<slug>/`）直接复用。

| 材料 | 用什么 |
|---|---|
| 官网公告、文档、博客、公开网页 | `baoyu-url-to-markdown` 的 `scripts/baoyu-fetch`（传 URL 和 `--output`），核对正文、日期、原链接是否被截断。需要官方配图加 `--download-media`。遇到登录或验证页按技能处理，不把提示页当正文。 |
| YouTube 发布会、演示、访谈 | `baoyu-youtube-transcript` 取原语字幕、章节和时间戳。 |
| 播客、对谈逐字稿 | `baoyu-podcast-summary` 归纳观点和分歧，引用标原段或时间戳。 |
| 外文资料 | `baoyu-translate` 翻译要引用的原段，保留原文、专有名词、版本、单位、条件和否定。 |

工具产出的译文、提要、字幕都要回对原文。只用授权范围内的材料。

## 封面与正文图（/gzh-write）

先看 `image` 配置；`mode=ask` 时先问作者本篇用什么模式和模型。工作文件放 `visuals/`，最终正文图放 `images/`（`01.png`、`02.jpg`…），封面是本篇根目录的 `cover.jpg`。

1. **封面**（2.35:1）：用 `baoyu-cover-image` 分析主旨和构图，检查中心区域在方形分享缩略图里是否可辨。
2. **正文图**（2–4 张）：用 `baoyu-article-illustrator` 找确实需要图的段落。插图大纲写 `visuals/illustrations/outline.md`，不要覆盖文章的 `outline.md`。
3. **插入**：在对应段落后写 `![](images/01.png)`；每张图的出处记进 `research.md`。

| 策略 | 做法 |
|---|---|
| `official-screenshot-only`（封面或正文） | 只用目标官方页面的原图或截图（`baoyu-url-to-markdown --download-media` 取原图，截图用浏览器）。裁掉导航、广告、弹窗，保留数字和坐标。**没有合适素材就停下说明缺图**，等作者提供或改策略，不用默认图、示意图、生成图顶替。 |
| 封面 `official-first` | 官方图优先；缺图且 `cover_ai_allowed` 才走生图。 |
| 封面 `default-cover-only` | 只用 `~/.baoyu-skills/default-cover/` 里的图。 |
| 正文 `local-card` | 流程、架构、对照图用 `baoyu-diagram`（浅色主题 PNG）。 |
| 允许生成的信息图 | `baoyu-infographic` 依据已核实材料做 16:9；场景插图按 `baoyu-article-illustrator` 方案。 |

生图只在 `cover_ai_allowed` / `body_ai_allowed` 为真时进行；封面、插图、重做共用 `max_ai_images_per_article` 额度。提示词先存文件，再交给 `baoyu-image-gen`（Seedream，模型与画质取配置），不并行重复出图。遵守 `visual_style` 和两个 `ban_*` 开关。

常用命令（`$X` 是对应技能目录）：

```bash
hostrun bun "$GEN/scripts/main.ts" --provider seedream --model "$MODEL" --quality "$QUALITY" --ar 2.35:1 --promptfiles "$PROMPT" --image "$ARTICLE_DIR/visuals/cover_raw.png"
hostrun bun "$DIAGRAM/scripts/main.ts" "$SVG" --theme light -o "$ARTICLE_DIR/images/01-flow.png"
hostrun bun "$COMPRESS/scripts/main.ts" "$SOURCE" --keep --format jpeg --quality 90 --output "$OUT"
hostrun python3 "$PIPELINE/scripts/finalize_images.py" cover --input "$SOURCE" --output "$ARTICLE_DIR/cover.jpg"
```

`$PIPELINE` 是 `wechat-baoyu-pipeline`。封面最后一定经过 `finalize_images.py cover` 裁成精确 2.35:1，然后看一眼实图，主体被截断就换图。

## 排版与质检

```bash
bin/gzh render <slug>                 # 默认 afterwork-ai 主题；会先做排印再渲染，然后自动质检
bin/gzh render <slug> --title "…"     # 作者改选了标题
bin/gzh render <slug> --theme grace   # default / grace / simple / modern
```

`render` 失败时旧的 `wechat_ready.html` 保持不变，按报错修完重跑。质检的“必须修复”全部清零才算交付；“交付时告诉作者”逐条转述；“文风线索”对照 `rules/humanizer_rules.md` 判断，确有问题才改。改任何文件后都要重新 `render`（质检用指纹判断稿件有没有在确认后被改过）。
