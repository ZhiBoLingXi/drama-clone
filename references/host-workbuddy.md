# WorkBuddy 宿主适配

这份文件是 `drama-clone` 在 WorkBuddy 上执行时的宿主映射表。SKILL.md 里的 `<技能目录>`、`{技能目录}`、`$S`、`scripts/...` 全部按这里的规则解析。详细的流程规则以 SKILL.md 和 references/workflow.md 为准，本文只解决「在这台机器上怎么把命令和工具真正跑起来」。

## 1 · 路径：一律用绝对路径

技能目录就是加载技能时宿主给的 Base directory，WorkBuddy 上一般是：

```
~/.workbuddy/skills/drama-clone
```

| 文中写法 | 执行时替换成 |
|---|---|
| `<技能目录>` / `{技能目录}` | `<技能目录>` |
| `$S` | `<技能目录>/scripts/clone_check.py` |
| `python3 scripts/clone_check.py ...` | `python3 <技能目录>/scripts/clone_check.py ...` |
| `python3 scripts/to_docx.py ...` | `python3 <技能目录>/scripts/to_docx.py ...` |

原因：WorkBuddy 的 Bash 工具工作目录是**当前工作区**（形如 `~/WorkBuddy/2026-12-01-00-30-21`），不是技能目录。相对路径会直接 `No such file or directory`。`clone_check.py next` 自己吐出的命令用 `os.path.abspath(__file__)` 拼绝对路径，那类命令可以直接复制执行；SKILL.md 里手写的示例必须按上表替换。

派子代理时把这张表和技能目录绝对路径写进任务书——子代理的工作目录同样不在这里。`templates/WRITER.md`、`templates/EXTRACT.md`、`templates/REVISE.md` 里的 `{技能目录}` 也按上表替换。

## 2 · Bash：一次一条，不留变量

- 一次只发一条命令；不写 `#` 行内注释，不写 `&&` / `;` 拼接的多条命令。
- **不要用 `S=...` 再 `python3 $S ...`**：Bash 每次调用都是新的 shell，变量不跨调用保留，`$S` 会展开成空，命令变成 `python3 gate 正文.md` 直接失败。
- 命令示例里的 `[...]` 是可选项、`<...>` 是占位符，执行时删掉方括号、换成实际值。
- `next` 输出里的命令已经带好绝对路径，一次复制一条即可。
- 检查脚本跑不起来就停下，把失败的命令和报错原文交给用户，不许改成「手动检查」后在汇报里写「检查通过」。

## 3 · mali-story：deferred MCP 工具，不是直接可调用的函数

拉片模板在 WorkBuddy 里是 deferred MCP 工具，**必须先加载 schema 再调用**：

1. 用 `ToolSearch` 按全名加载：`mcp__mali-story__search_deconstruction_templates`、`mcp__mali-story__get_deconstruction_template`、`mcp__mali-story__get_deconstruction_evidence`。
2. 用 `DeferExecuteTool` 调用，`toolName` 填全名，`params` 按加载到的 schema 填。

要点（与 references/workflow.md「输入从哪来」一致）：

- `search_deconstruction_templates`：`query` 填剧名本身（标题字面子串匹配），`library` 先 `personal`，空了换 `official`，`limit` 默认 25。
- `get_deconstruction_template`：`template_id` 必填；不带 `include` 时只返回目录（`content.episodeOutlines[]`）；取正文用 `include: ["rawMd","outlineMd"]` 配 `episode_from`/`episode_to`，**单窗口 ≤10 集**，超过会被拒。
- 结果超过 1 MiB 会被拒 → 把窗口对半拆。
- 官方模板不支持 `get_deconstruction_evidence`，只能走窗口；`referenceScreenplayMd` 是原剧参考剧本，别和本技能自己的正文混淆。
- 仍只搜「拉片模板」这一类工具；`list_projects` / `get_project` / `get_drama_reference` 等是别人的剧本和项目记录，不是原剧拉片，不要调用。


**窗口由子代理取**（2026-12-01 实测：WorkBuddy 的子代理能用 ToolSearch + DeferExecuteTool 调 mali-story）：主线程只搜模板，把 id、库名、episodesTotal 用 `init --template-id --library --episodes-total` 记下；`next` 再把缺的窗口分成一窗一个子代理的任务书（`parallel` 里的 prompt），子代理取完自己跑 `stash`。一个窗口约十万字节，主线程自己取几次就要压缩上下文，压完的摘要还会把没收齐说成「已全部导入」。子代理的结果存在 `<会话>/subagents/<agent>/tool-results/`，`stash` 会一起扫。

**窗口结果怎么落盘**：优先把宿主给出的「Full output saved to: 路径」直接传给 `stash`：

```bash
python3 <技能目录>/scripts/clone_check.py stash <输出文件路径> --raw <工作区>/source/extract/raw
```

不带文件时，`stash` 会扫 `~/.workbuddy/projects/*/*/tool-results/*` 和 `…/subagents/*/tool-results/*` 里最近 24 小时的结果（`*-render.txt` 会拆一层），按标题匹配筛出这部剧的窗口。工具输出没落盘、也没给路径时，把结果存成 JSON 文件再传给 `stash`，**不要读内容、不要手抄 rawMd**。

## 4 · 子代理与会话

- `next --parallel N` 对应 WorkBuddy 的 `Agent` 工具：`--parallel 3`～`5` 就派 3～5 个 `general-purpose` 子代理，**一集一个**，互不依赖。**一条回复只调一次 Agent**：gemini-4-neon 在一条回复里并排发 3～4 个 Agent，会把工具名粘成 `AgentAgentAgent`，宿主报「工具不存在」，整轮作废（2026-12-01 连着两次）。要并行就用后台：每个 Agent 调用带 `run_in_background: true`，一条回复一个，拿到 task_id 马上派下一个；全部派完就等：WorkBuddy 会把每个子代理的「Background agent … completed」通知自己送回会话，Agent 的返回里也写着 do not poll TaskOutput。别轮询 `TaskOutput`：它对后台子代理常回「does not wait for teammates」，完成后再查又是「No task found」；2026-12-01 14:12 那次主线程为 36 个子代理调了 88 次 TaskOutput，还拿 stat 看文件时间，12:00 那次靠通知只调了 6 次，派了 86 个。一个派完等完再派下一个，81 集要几个小时。任务书从 `templates/EXTRACT.md` / `WRITER.md` / `REVISE.md` 改出来，把技能目录绝对路径和第 1 节的表写进去。
- `next` 的 `model` 字段（主力/轻量）映射到 `Agent` 的 `model` 参数；宿主不方便按子代理选模型时，在会话里切模型或请用户切。
- 子代理返回不超过 5 行：写了哪几集、`progress` 过没过、自己新定的设定。不贴检查输出。
- **AI 不能自己开新会话**。`next` 给 `session` 字段（卷首）时，提示用户新开一个会话，只带一句「用 drama-clone 技能继续项目 X，先跑 next」；进度全在磁盘上。也可以用独立子代理承载下一卷来隔离上下文，但不要假装已经开了新会话。
- 主线程只看 `progress`，不读正文、不读 `voice` 的长 JSON。

## 5 · 固定根目录

WorkBuddy 每次会话的工作区是 `~/WorkBuddy/<时间戳>` 这类临时目录。`workspace.py` 的 `SESSION_DIR` 会拦住它，`init` 也会拒绝把它当 `--root`（这是有效护栏，别绕过）。

第一次开工必须问用户要一个**固定目录**（例如 `~/DramaClone` 或 `~/Documents/drama-clone`），`init --root` 会记住，之后所有会话都用它。不要拿本次会话工作区当根目录。

## 6 · 相邻技能：drama-review

交付前的剧本审查用已安装的 `drama-review` 技能：

```
<drama-review 技能目录>
```

入口是 `scripts/review.py`（`next` / `init` / `check`），同样按第 1 节用绝对路径：

```bash
python3 <drama-review 技能目录>/scripts/review.py next --dir <审查目录>
```

`--profile clone` 已避开高仿会被误伤的两条阈值（≥1200 字、≥10 场）。审查报告按 references/naming.md 的命名规则放进 `delivery/`。

## 7 · 联网、依赖与环境

| 项 | 状态 | 处理 |
|---|---|---|
| `hot_rank.py` 直连抓红果热播榜 | 可用，抓到 20 条 | 直接 `python3 <技能目录>/scripts/hot_rank.py --out <工作区>/market` |
| `--html` 兜底 | 需**原始 HTML** | WorkBuddy 的 WebFetch 返回转写后的 markdown，会丢掉 `h2 id="rank-title-*"` 和 JSON-LD，不能喂 `--html`。若直连被挡，用 Bash 把页面存成原始 HTML 再 `--html <文件>`；两条都不通就在 `market/unavailable.txt` 写原因并告诉用户，**不要凭记忆编榜单** |
| `python-docx` | 交付 docx 要用 | `to_docx.py` 可直接跑；`requirements-docx.txt` 只是备查 |
| Python | 3.13 | `clone_check.py` 只用标准库，23 个子命令实测可运行 |
| 脚本找不到 / 报错 | 停下 | 贴原始报错，不降级成人工检查 |

## 8 · 装好的这份不要直接改

`~/.workbuddy/skills/drama-clone` 是从源仓库打包装进来的，每次发版整份覆盖。在这里改 SKILL.md 或脚本，下一版就没了，还会让人以为「别的会话改了脚本」。发现问题就记下现象和原始报错，交回源仓库改。
