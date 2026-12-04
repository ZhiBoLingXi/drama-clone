---
name: drama-clone
description: 竖屏短剧「高仿裂变」：拿一部市场爆款的逐集拉片，提取抽象节拍表和台词结构，写出逐集节拍对齐、 人物地点道具桥段和每句台词全部重写的新剧，并用指纹词扫描、节拍对齐率、字面查重和制作规则检查守住
  高仿与抄袭之间的线。一部爆款可以裂变出多个不同外壳的变体。 USE WHEN 高仿、高仿爆款、裂变爆款、爆款裂变、照着爆款节奏写、逐集对标、同款节奏新剧、复刻爆款结构、
  一个爆款裂变出几个剧本、仿某剧的节拍写一部。 NOT FOR 剧情走势也要推倒重建的改编、续写已有剧、只评审不写。
metadata:
  display_name: 短剧爆款高仿裂变
  display_name_en: Short Drama Hit Cloning
  description_zh: 拿一部短剧爆款，逐集学它的节拍和台词结构，写出人物、桥段、台词全新的同款爆款剧本，自带查重与制作规则检查。
  description_en: Clone a hit vertical short drama episode by episode, keeping its
    beats and dialogue structure while rewriting every character, scene and line,
    with built-in plagiarism and production checks.
  examples_zh:
  - 平台上有个爆款《XX》，帮我高仿裂变出一个新剧本
  - 照着这部剧的拉片，逐集对齐节拍，出 3 个不同的外壳给我选
  - 按客户反馈改：每场不超过 4 个人说话，台词不超过 20 字，加人物小传
  examples_en:
  - Clone this hit short drama into a new script with the same pacing
  - Give me three different settings that follow this drama's episode beats
  - 'Revise per client notes: max 4 speakers per scene, short lines, add character
    bios'
  version: 1.15.1
  author: MaLiAI
---

# 短剧高仿裂变

把一部**非自有 IP** 的市场爆款，裂变成一部或多部**节拍逐集对齐、表达层全部原创**的新剧。

**线在哪里**：骨架层仿得近（赛道、每集节拍功能、爽点和钩子位置、人设功能位、整季曲线），表达层全部自己写（人名地名、身份外壳、桥段的动作道具场景、每句台词；名场面至少换三项）。自检：看过原剧的人能说出「同款节奏」，说不出「这是原剧第几集那场戏」。原剧的拉片和对白只是输入数据，不是授权。

## 怎么跑

1. **开工第一条命令是 `init`，不是 `next`。** 用户点了原剧名就跑：

   ```bash
   python3 <技能目录>/scripts/clone_check.py init --root <固定根目录> --source-title <原剧名>
   ```

   根目录固定一个（`init` 会记住，下次不给就用它）；不知道放哪就问用户，不用宿主给这次会话建的临时目录。同一部原剧已有工作区就复用，拉过的不再拉。

2. **之后每一步先跑 `next`**（用 `init` 返回的那条命令），照它的 `todo` 做，跑它给的 `cmd`。`who` 写「你（AI）自己做」的，做完马上再跑 `next`，一路做到下一个要用户拍板的地方，中间不停下来汇报、不问用户要不要继续。

3. **只在这几处停下来找用户**（`who` 会写「停下来」）：迭代方向、拆骨确认、方案三选一、迭代梗概确认、定体量、审全季集纲、认可样集、收交付。方向那一闸只问方向一个问题，不夹带方案和档位。迭代方法见 `references/fission.md`，手法见 `references/techniques.md`。

4. **命令只用脚本给的。** `next`、`init`、`stash`、`source` 的输出里都带着下一条完整命令，照抄；不自己拼参数，不编不存在的子命令（没有 `pull`）。输出里有 `next` 字段的，照它做。

5. **默认并行**：`next` 一轮给 6 个任务（宿主派不了子代理才加 `--parallel 1`），拉窗口、提取、集纲、正文、改稿都按它的 `parallel` 字段派，照 `dispatch` 字段的做法，一个子代理只做一集（集纲是一卷）。**一条回复只调一次 Agent，带 `run_in_background: true`**，拿到 task_id 马上派下一个，全部派完就等宿主送回完成通知，不轮询 `TaskOutput`（宿主不送通知才用它等）：这样几个子代理同时跑；在一条回复里并排发几个，有的模型会把工具名粘成「AgentAgentAgent」，整轮报错作废。任务带着 `prompt` 的，任务书就用 prompt 原文；没带的才从 `templates/` 的 EXTRACT、WRITER、REVISE 改出来，不现写。

## 宿主规则

- **技能目录写绝对路径**：就是加载技能时宿主给的 Base directory。Bash 的工作目录不在技能目录里，`scripts/...` 这种相对路径找不到文件。派子代理时把绝对路径写进任务书。
- **Bash 一次一条**：不写 `#` 注释，不用 `&&`、`;` 拼几条，不用 `S=...` 变量（每次调用都是新 shell）。WorkBuddy 会直接拒绝带注释的命令。
- **原剧只从 mali-story 的拉片模板取**：只用 `search_deconstruction_templates` 和 `get_deconstruction_template`（WorkBuddy 上先 `ToolSearch` 加载，再 `DeferExecuteTool` 调用，全名带 `mcp__mali-story__` 前缀）。`list_projects`、`get_project`、`get_drama_reference` 是剧本项目和参考剧，不要搜。
- **窗口交给子代理取**：主线程只搜模板、记下 id 和总集数；`get_deconstruction_template` 一个窗口一个子代理，任务书用 `next` 的 `parallel` 里的 prompt 原文，子代理取完自己跑 `stash`。一个窗口十万字节，主线程自己取几次就要压缩上下文。窗口结果不读、不抄，不要用 Write 或 echo 手抄 rawMd。
- **给用户看的文件发卡片**：拆骨、方案包、迭代梗概、分集大纲、样集这类要用户看的，用宿主的文件卡片发（WorkBuddy 用 `present_files`），不只报路径。
- **用户的话也走 `next`**：用户说「开一个新裂变」「出集纲」「出剩下的」，先跑 `next`，照它停在的那一步做；不要绕过它自己写文件、自己立项。
- **AI 不能自己开新会话**：`next` 给 `session` 字段时，告诉用户新开会话，只带一句「用 drama-clone 继续项目 X，先跑 next」。
- **检查脚本跑不起来就停下**，贴命令和原始报错；不改成「手动检查」再报通过。

WorkBuddy 的完整映射见 `references/host-workbuddy.md`。

## 写的时候守住

- **一次只写一集。** 一次回复连写几集，后面的一集比一集短。一个子代理也只写一集。
- **骨架只锁到拍。** 每集演什么（节拍、爽点、钩子、出场的人、集纲里每拍的戏）是定死的；每一拍里谁接谁的话、说几句、怎么吵，写手照人物来，不和原剧一轮一轮对。逐轮照着排，写出来就是原剧换了词。
- **集纲只填进每集的实现表**，整季大纲由 `outline` 生成给用户看。用户说「剩下的全部出完」，照样一卷一卷走 `next`，不在回复里一口气写完。
- **不许占位**：「略」「同上」「此处省略」「以此类推」都算没写完，写不下就下一轮接着写这一集。
- **字数两个口径**：用户说的「每集 800 字」是全文字数（场头、△、括注、台词全算）；口播只算台词，约全文的四分之一。用户给的数就是下限。
- **主线程只调度**：不读正文，看进度和汇报只用 `progress`；贴脚本的原始字段（`passed`、`fix`、`problems`），不转述成「全部通过」，没数过的字数不报达标。
- **任务包分两档（1.15 起）。** 主力模型写的集走精简档：只给目标、集纲、材料和几行格式，`check` 只拦抄袭线（指纹词、连续 8 字）、出场、格式、字数；轻量模型写的集走完整档，逐条守则和口语示例都在。档位由 `brief` 按每集的模型档定，不要把完整档的规则抄进精简档的任务书。全季统一一档用 `next --pack lean|full`。
- **`check` 分两档。** `fix` 是硬伤（抄袭线、格式、体量、出场、没写完），必须改，只改报出的那几行，最多改两轮；`polish` 是口味（AI 腔、套路反应、一个人连说太久），写的时候不改，全季过了 `next` 给一次「4 润色」统一改。不改检查的输入（gaps、指纹表、阈值）去凑通过。

## 红线

- **结构锚定**：节拍、爽点位置、情绪曲线、承诺等级、故事核心 1:1 保留；人设不升不降。**承诺不降级**：爽点和结局等级 ≥ 原剧。**推导链**：先换职业，地点、道具、对手跟着推；核心矛盾归主角。只换人名地名道具 = 翻译，不是迭代。
- 不搬原剧有辨识度的台词，不用原剧的人名、地名、标志道具、口头禅；节拍描述里不夹带原剧专名。
- 名场面不能只改名字。
- 原剧缺集或拉片缺失的地方，不脑补成节拍。
- 子代理只写自己负责的文件，不派下一层子代理，不删别人的文件。
- 没跑过的检查不报「通过」。
- **没有后台任务**：除了照 `dispatch` 派出去、宿主会送回完成通知的子代理，回复一结束什么都不会继续跑，不说「后台处理中」「请稍候」「后续我将继续」。一轮做不完就照实停：做到哪、还剩哪些，请用户回复「继续」。`next` 卡在同一步，就照 todo 写的文件和标题改；改不动就把 todo 原文贴给用户，停下。

**用户纠正一次，就沉淀一条**：在工作区 `lessons.md` 追加一行「现象｜抽象出的判断原则｜该写进哪一步」，下一部新剧开工前先读它；`next` 在第 2、3 步会把对得上这一步的几条带在输出的 `lessons` 里，出方案和档位复核时把手法库带在 `material` 里，照着用，不用另外去读。

## 去哪查

`next` 的 todo 提到哪一步，就去 `references/workflow.md` 查那一节：工作区和变体目录、输入从哪来、1 提取、2 迭代方案（五闸）、3 圣经·地图·集纲、4 正文、5 检查与交付、6 按反馈改稿。其余参考：

- `references/`：host-workbuddy（宿主映射）、naming（目录、剧名、交付命名）、beat-sheet（节拍表）、dialogue-map（台词结构图）、fission（迭代五闸、铁律、判档、场景三校验）、techniques（手法库和案例）、production-rules（制作规则）、season-run（整季编排）、script-format（正文格式）、anti-ai（去 AI 味）、writer-card（完整档任务包附的一页写作守则）、writer-card-lean（精简档附的几行格式）
- `templates/`：EXTRACT、WRITER、REVISE 三份子代理任务书
- `library/oral-shapes.json`：口语形状库
- `scripts/clone_check.py`：全部子命令（`--help` 看列表），只用 Python 3 标准库；`hot_rank.py` 抓热播榜；`to_docx.py` 出 Word（要 python-docx）
