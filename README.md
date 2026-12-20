# 微信公众号工作流 · Claude Code 版

用 [Claude Code](https://claude.com/claude-code) 写微信公众号文章的一套工作流：从选题、调研、写作、去 AI 味、事实核查，到排版和存进草稿箱。

它是 [wechat-baoyu-pipeline](https://github.com/lesliechan111/wechat-baoyu-pipeline) v1.2 的重构版。内容规范和排版/上传引擎沿用原来的，重写的是“编排层”。以前，在哪里停下来、作者确认过什么、查重和质检，全靠一份长提示词让模型自觉遵守。现在这些交给状态文件、命令行闸门和 Claude Code 的 hook 来保证。

## 特点

- **四段流程，每段都会停下**：每条斜杠命令跑完就结束这一轮，等作者回复后才进下一段。停点写在流程结构里，不靠模型自觉。
- **作者确认记原话**：选题、大纲、终稿的确认都用 `--quote` 记下作者在对话里说的原话，存进每篇稿件的 `state.json`。确认后再改稿，内容指纹会变，确认自动失效。
- **查重是硬闸门**：五处来源一起查，包括历史库、选题池、候选卡和已有稿件。新题和在写或已发的稿件重合时，`gzh new` 直接拒绝建目录。
- **质检不过不交付**：检查字数、10 个标题各 ≤30 字、摘要 ≤54 字、2–4 张本地配图、封面 2.35:1、零杂讯。正文里的每个数字都要能在 `research.md` 里找到，允许 85,150 写成 8.5 万这类约整。
- **双子代理审稿**：事实核查和中文编辑两个只读子代理，各自在干净的上下文里审稿。
- **只建草稿，从不发表**：`gzh draft --submit` 会弹确认框，要作者本人点允许。直接调上传脚本或微信接口会被 hook 拒绝，发表、群发接口永远拒绝。
- **零第三方 Python 依赖**：`gzh` 只用 Python 标准库。

## 流程

```
/gzh-topics ──⏸ 作者选题──▶ /gzh-start ──⏸ 作者确认大纲──▶ /gzh-write ──⏸ 作者拍板终稿──▶ /gzh-draft
  雷达/热点            gzh new             gzh confirm outline        gzh confirm final
  gzh dedup            research.md          draft → clean               gzh draft（预检）
  选题卡 ≤3            outline.md           事实核查 + 编辑子代理       gzh draft --submit（弹窗确认）
                                            标题摘要、封面配图
                                            gzh render（排版 + 质检）
```

| 命令 | 用途 | 停在哪 |
|---|---|---|
| `/gzh-topics [方向]` | 选题雷达或热点，查重，出最多 3 张选题卡 | 等作者选题 |
| `/gzh-start <编号或slug> [角度]` | 建稿件目录，核实信源，写 `research.md`、`outline.md` | 等作者确认大纲 |
| `/gzh-write <slug> <对大纲的回复>` | 正文 → 去 AI 味 → 双审 → 标题摘要 → 配图 → 排版 → 质检 | 等作者拍板终稿 |
| `/gzh-draft <slug> <作者的决定>` | 记录终稿确认，预检，作者同意后新建草稿 | 完成 |
| `/gzh-status` | 所有稿件的阶段和下一步 | — |
| `/gzh-radar <采集\|周排期\|复盘>` | 采集下拉词、排下周选题、发布后流量复盘 | — |

一个典型的对话：

```
你：/gzh-topics 看看 OpenAI 新出的营销插件
    → 两张选题卡
你：选第1个
你：/gzh-start 1
    → research.md + outline.md，给出两个切入角度
你：/gzh-write <slug> A清单
    → 终稿、10 个标题、摘要、封面配图、排版预览
你：可以，用第1个
    → 记录终稿确认，草稿箱预检
你：存草稿箱
    → 弹窗确认后新建草稿，返回 media_id
```

## 安装

### 1. 依赖

- [Claude Code](https://claude.com/claude-code)
- `python3`（3.10+）、[`bun`](https://bun.sh)、Google Chrome
- 宝玉技能（[JimLiu/baoyu-skills](https://github.com/JimLiu/baoyu-skills)），放在 `~/.agents/skills/` 或 `~/.claude/skills/` 下：
  - 必需：`wechat-baoyu-pipeline`（排版 `render_baoyu_wechat.ts`、封面裁切 `finalize_images.py`、配置读取、雷达报表），`baoyu-post-to-wechat`（上传草稿）
  - 按需：`baoyu-url-to-markdown`、`baoyu-youtube-transcript`、`baoyu-translate`、`baoyu-cover-image`、`baoyu-article-illustrator`、`baoyu-diagram`、`baoyu-compress-image` 等，调用方式见 `rules/production.md`

技能目录也可以用环境变量 `GZH_SKILLS_DIRS` 指定。

### 2. 获取代码

```bash
git clone https://github.com/lesliechan111/wechat-gzh-skills.git
cd wechat-gzh-skills
bin/gzh config
```

### 3. 配置

`gzh` 和旧流程读同一个 `~/.baoyu-skills/.env`（公众号 AppID/AppSecret、生图密钥、工作区路径、字数区间等）。密钥只会显示“已填写”，不会被打印。

只想对本项目覆盖非密钥配置时，复制 `gzh.local.env.example` 为 `gzh.local.env`（已加入 `.gitignore`）：

```bash
WECHAT_PIPELINE_WORKSPACE=~/project/wechat-gzh-workspace   # 稿件、历史库、雷达数据
ARTICLE_WORD_COUNT=800-1200
GZH_DEDUP_DAYS=21
```

### 4. 改成你自己的账号

- `rules/radar/positioning.md`：账号定位和读者画像
- `rules/radar/seed_keywords.json`：种子词
- `rules/writing.md`：文章骨架和标题规则
- `CLAUDE.md`：项目规则。里面的“沙盒路径对照”是作者本人的环境（Claude Code 跑在 Linux 沙盒里，命令经 `hostrun` 转到 Mac），直接在 Mac 上用的话删掉这两行即可

然后在项目目录里打开 Claude Code，输入 `/gzh-topics` 开始。

## 安全设计

| 风险 | 怎么防 |
|---|---|
| 模型跳过停点一路写到底 | 每条命令只做一段，`gzh status` 由文件和作者确认推导阶段，文件存在不代表作者确认过 |
| 伪造作者确认 | `confirm` 和 `new` 必须带 `--quote` 原话；终稿确认绑定内容指纹 |
| 擅自上传或发表 | `.claude/hooks/publish_guard.py`：`--submit` 要弹窗确认；绕过 `gzh` 直接执行上传脚本、curl 微信接口一律拒绝；发表、群发接口永远拒绝 |
| 重复上传 | 上一次结果不明时拒绝再传，除非作者核对草稿箱后加 `--after-manual-check` |
| 编造事实 | 正文数字必须能在 `research.md` 找到；查不到写 `【待核实：…】`，有待核实就不能存草稿 |
| 泄露密钥 | 不读、不打印 `~/.baoyu-skills/.env`；配置只显示白名单里的非密钥项 |

## 目录

```
.
├── CLAUDE.md                 # 项目规则：流程、红线、路径
├── bin/gzh                   # 入口
├── gzh/                      # Python 标准库实现
│   ├── cli.py                #   子命令
│   ├── state.py              #   state.json、阶段推导、指纹、历史库
│   ├── dedup.py              #   五处来源查重
│   ├── check.py              #   质检闸门
│   └── config.py / text.py
├── rules/
│   ├── writing.md            # 四类骨架、调研和大纲要求、标题摘要规则
│   ├── humanizer_rules.md    # 31 条中文编辑规则（去 AI 味）
│   ├── production.md         # 信源抓取、封面配图、排版
│   └── radar/                # 账号定位、评分卡、搜索句式、雷达流程、种子词
├── .claude/
│   ├── commands/gzh-*.md     # 6 条斜杠命令
│   ├── agents/               # gzh-fact-checker、gzh-editor（只读）
│   ├── hooks/publish_guard.py
│   └── settings.json         # 注册 hook，放行只读的 gzh 命令
└── tests/test_gzh.py         # 端到端测试（临时 HOME + 假上传脚本，不连微信）
```

每篇稿件在工作区里的样子：

```
articles/2026-12-20-<slug>/
├── state.json        # 阶段、作者确认原话、指纹、预检和上传记录
├── sources/          # 一手信源存档
├── research.md       # 每个事实的出处和结论
├── outline.md
├── draft.md → clean.md
├── titles.md         # 10 个标题，第一行是首选
├── digest.md
├── cover.jpg         # 2.35:1
├── images/           # 正文配图
└── wechat_ready.html # 排版结果
```

## gzh 命令速查

```bash
bin/gzh status [--all]                         # 进度
bin/gzh dedup "候选标题" "slug" …              # 查重：SKIP / REVIEW / PASS
bin/gzh new <slug> --title … --type 使用教程 --quote "作者原话"
bin/gzh confirm <slug> outline|final --quote "作者原话"
bin/gzh render <slug> [--title …] [--theme grace]   # 排版 + 质检
bin/gzh check <slug> [--json]                  # 只质检
bin/gzh draft <slug>                           # 草稿箱预检（不上传）
bin/gzh draft <slug> --submit                  # 新建草稿（弹窗确认）
bin/gzh adopt <目录名>                         # 接管旧流程的未完成稿件
bin/gzh abandon <slug> --reason …
bin/gzh history …                              # 登记候选等选题记录
bin/gzh radar-report                           # 雷达报表
bin/gzh config                                 # 非密钥配置和技能路径
```

## 测试

```bash
python3 -m unittest discover -s tests -v
```

测试用临时 HOME 和假的排版、上传脚本，不会连接微信。

## 相比 wechat-baoyu-pipeline v1.2

| 旧版的问题 | 新版 |
|---|---|
| 同一天写了两篇同一产品的文章：查重对标题判 PASS、对 slug 只给 REVIEW，模型自己放行了 | 增加“同一产品近期出现过”规则；`gzh new` 遇到重合直接拒绝，需 `--related-to` 和作者原话 |
| `titles.md` 混进说明行（最长一行 127 字），摘要超过 54 字 | 质检闸门强制格式 |
| 写到一半停下的稿件，没有地方记录停在哪一步 | 每篇一个 `state.json`，`gzh status` 列出谁在等作者 |
| 稿件目录结构每次不一样 | `gzh new` 统一建目录 |
| 存草稿箱前的作者同意只写在提示词里 | hook + 弹窗确认 |

## 许可

MIT。内容规范与引擎来自 [wechat-baoyu-pipeline](https://github.com/lesliechan111/wechat-baoyu-pipeline)（改编自 [JimLiu/baoyu-skills](https://github.com/JimLiu/baoyu-skills)，MIT）；去 AI 味规则基于 Humanizer-zh。
