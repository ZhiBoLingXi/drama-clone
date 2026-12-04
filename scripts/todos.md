# next 给模型的 todo 原文

每个 `## 键` 下面是一条 todo，`$名字` / `${名字}` 是 next 填进去的值（string.Template），要写 `$` 本身就写 `$$`。
一节里有几行就直接拼起来（中间不加空格），所以只在中文或标点处断行。
改措辞只改这里，不用碰 clone_check.py；改完跑 `python3 -B tests/smoke.py`，走一遍会把每一步的输出过一遍约定检查。
写 todo 的规矩：路径由 next 填成绝对路径；要写的文件写明是哪个；派出去的活由 next 给现成任务书。

## say.stray
注意：$stray 是另写的集纲文件，不算数，也不要再写这类文件。集纲只填进 out/impl-NNN.md，由 next 的「3 集纲」一卷一卷带着填，整季大纲由 outline 生成。用户要看集纲，也是先照 next 做到「3 集纲审」。

## say.lessons
输出里的 lessons 是用户在这部原剧上纠正过的事，这一步照着做，不要再犯同样的错。

## say.loop
同一个 todo 第 $n 次了：你改的地方 next 没读到。不要换子命令、加参数绕过去，也不要跟用户说「后台处理中」。

## say.loop_cmd
先原样跑 cmd，再跑 next。

## say.loop_file
对照 todo 里写的文件和标题改。

## say.loop_stop
还是不动就把这段 todo 原文贴给用户，停下来。

## say.dispatch
一条回复只调一次 Agent，参数带 run_in_background: true，拿到 task_id 马上派下一个，不等它跑完；不要在同一条回复里并排发几个 Agent 调用。parallel 里的全部派完后就等：宿主会把每个子代理的完成通知（WorkBuddy 是 Background agent ... completed）自己送回来，不用轮询；Agent 的返回里写了 do not poll TaskOutput 的，就不调 TaskOutput，也不用 stat 看文件。宿主不送完成通知时，才用 TaskOutput（block: true，timeout: 600000）挨个等；它回 running 或 does not wait，就别再对同一个 task_id 调，等通知。派出去的通知全到齐了再跑 next，next 会合成、复查，没改干净的下一轮再派。有 prompt 的任务，任务书就用 prompt 原文，不改写、不几个合成一个。宿主的 Agent 没有 run_in_background 参数，才派一个等一个；宿主根本派不了子代理，就照每个 prompt 自己一个一个做。

## legacy.not_workspace
$P 不是原剧工作区，也不是变体目录。先跑 init，原剧名填用户这次点名的剧（用户没说剧名就问一句），init 会找已有工作区复用、没有就新建，然后照它返回的 next 跑。

## legacy.spaces
这个目录下已有的工作区：$spaces。

## legacy.leftover
这里残留着一个老的单项目提取（原剧角色：$who），它不是这次的剧就别碰；只有用户明确要接着做它，才加 --legacy 再跑 next。

## legacy.session_dir
当前目录是宿主给这次会话建的临时目录，不能当根目录：先问用户所有原剧放在哪个固定目录。

## legacy.no_workspace
还没有原剧工作区。先跑 init：同一部原剧已经有工作区就复用（不重拉模板），没有就新建。<根目录> 放所有原剧工作区，<原剧名> 填模板的剧名。

## pull.search
先只搜模板，不取窗口。ToolSearch 加载 mcp__mali-story__search_deconstruction_templates，用 DeferExecuteTool 搜剧名（先 library: personal，空了换 official）。list_projects、get_project、get_drama_reference 是剧本项目和参考剧，不要搜。从结果里拿 id、episodesTotal 和库名，填进 cmd 跑一次记下来，再跑 next：它会把窗口分给子代理去取。你自己不调 get_deconstruction_template。

## pull.window_prompt
ToolSearch 加载 mcp__mali-story__get_deconstruction_template，再用 DeferExecuteTool 调它，params：$params。结果不要读、不要转述、不要用 Write 抄。接着用 Bash 跑 `$stash`，只回它输出里 saved 和 missingWindows 两行。

## pull.windows
原剧 $total 集，raw/ 里有 $have 集，还缺窗口：$miss。这一轮挨个派 $n 个子代理（Agent 工具，照 dispatch 一次一个），每个只取 parallel 里的一个窗口，任务书就用它的 prompt 原文。全部返回后跑 next，下一轮接着派剩下的窗口。你自己不调 get_deconstruction_template：一个窗口十万字节，进了你的上下文就要压缩。宿主派不了子代理，才自己一个窗口一个窗口取，每取一个马上跑 cmd，已收的窗口不重拉。

## pull.manual_missing
原剧 $total 集，raw/ 里有 $have 集，还缺这几个窗口：$miss。

## pull.manual_none
原剧还没拉。

## pull.manual
用 mali-story 连接器的拉片模板工具，只用 search_deconstruction_templates 和 get_deconstruction_template：list_projects、get_project、create_project、list_story_artifacts、get_drama_reference 是剧本项目和参考剧，不要去搜。search_deconstruction_templates 搜剧名拿模板 id（先 personal 库，空了按 otherLibrary 提示换库），然后按每 10 集一窗调 get_deconstruction_template（episode_from/episode_to，include: ["rawMd", "outlineMd"]），缺的窗口一个个取完，每取一两窗跑一次 cmd：它自己找到刚取到的结果收进 raw/，不用给路径，不读内容，不要用 Write 或 echo 手抄 rawMd。cmd 的 missingWindows 空了就马上跑 next，不停下来问用户。没有 pull 命令；Bash 命令里不写 # 注释、不几条拼成一段。

## pull.source
窗口齐了，跑 cmd 把原剧落成逐集原文和 manifest，跑完马上再跑 next。

## beats.scaffold
第 $r 集还没有节拍骨架。你跑下面的命令一次生成全部骨架，然后你自己逐集读 source/ep-NNN.txt，把 beats/ep-NNN.json 填完。这一步直接跑，不用问用户；也不要自己写脚本批量填，function、craft、hook 要读了这一集原文才写得出。

## beats.halt
这一轮做不完就照实停，跟用户说「提取做到第 N 集，回复『继续』接着做」；不说「后续我将继续」「后台处理中」，回复一结束什么都不会跑。

## beats.prompt
你只做原剧第 $n 集的节拍提取，不写剧本，不派子代理。先读 $tpl 的硬规则和字段说明，再整集读 $read，然后读 $write（骨架，已预切节拍槽），按剧情改 turns 拍界、填 function、craft、emotion、payoff、hook、powerUse、stateAfter、newCharacters、fingerprints，写回 $write。只写这一个文件。一次只调一个工具：不要在一条回复里并排发几个 Read 或 Write。返回不超过 3 行。

## beats.parallel
这些集的节拍骨架还没填完：$unfilled。这一轮填 parallel 里的 $n 集：每集派一个子代理（照 dispatch 一次一个），任务书就用 parallel 里那一集的 prompt 原文，不改写、不合并。全部返回后你再跑 next，下一轮接着派剩下的集，一直到全部填完。这 $n 个子代理挨个派，每个只给一集；不要把几集塞进一个子代理让它再分（子代理派不了下一层），也不要一个包几十集。宿主派不了子代理，就你自己照同样的做法一集一集填。这是你和子代理的活，不要让用户填，也不用问用户要不要做。

## beats.serial
这些集的节拍骨架还没填完：$unfilled。你自己一集一集来：读 extract/source/ep-NNN.txt，在 extract/beats/ep-NNN.json 里填 function、craft、hook，按剧情调整 turns，字段照 $tpl。填完一集接着填下一集，全部填完再跑 next；中途不停下来汇报，也不把没填完的说成完成。宿主其实能派子代理的话，去掉 --parallel 1 再跑 next，它会给每集现成的任务书；不要一个子代理包几十集。这是你的活，不要让用户填。这一步直接跑，不用问用户；也不要自己写脚本批量填，function、craft、hook 要读了这一集原文才写得出。

## beats.build
跑 cmd 合成节拍表（会顺带生成台词结构图），跑完马上再跑 next，它会自己检查节拍表。

## beats.sheet_failed
节拍表没过，按下面逐条改 beats/ep-NNN.json，改完重新 build。不许改 gaps 凑通过。

## beats.sheet_fix
节拍表没过，问题落在 $k 集：$eps。这一轮挨个派 $n 个子代理（照 dispatch），一集一个，任务书就用 parallel 里那一集的 prompt 原文，问题清单已经写在里面。你自己不读、不改 beats 文件，也不写脚本批量改。全部返回后跑 next：它会重新合成节拍表、再查一遍，剩下的集下一轮接着派。

## beats.fix_prompt
你只改原剧第 $n 集的节拍文件 $write，不派子代理，一次只调一个工具。sheet 报的问题：$problems。规则：roles 写原剧人名（照 $read 里的说话人，同一个人全季只用一个写法）；function 和 hook 写抽象功能，用主角、女主、反派、长辈这类功能位称呼，不许出现原剧人名、地名、物品专名；emotion 是 -3 到 3 的整数；payoff 只能是 即时打脸/倒计时引信/信息差反讽/民心审判/因果回旋镖/降维破局/数字对称报应/情感兑现/无 之一；turns 只写 [起, 止] 两个数（[1, 4] 表示第 1 到 4 轮），不要逐个列举成 [1, 2, 3, 4]；全部台词轮次都要被某一拍的 turns 认领、按顺序、不重叠；每集至少 4 拍。拿不准就整集读 $read，字段说明见 $tpl。只改这一个文件，不跑 build，返回不超过 3 行。

## market.hot
出外壳之前，先抓红果热播榜看现在什么题材、设定、标题句式在热。跑下面的命令，读它生成的 market/hot-YYYYMMDD.md。一周内抓过的所有变体共用，不用重抓。脚本联不了网就照它的提示处理，不要凭记忆编榜单。

## ws.has_variants
这部原剧已经有新剧在写，接着写就跑 continue 里那部的 next（最近动过的排第一），不要在工作区出新方案，也不要读别的变体目录的文件。只有用户明确说「再裂变一部」时，才在 shells.md 末尾加一行「$head」，再跑工作区的 next。

## ws.gaps
还缺：$gaps。

## ws.lost
$lost 不算数：next 只读 $sh。把里面的内容挪进 $sh 的「$head」这一节，删掉那个文件，再跑 next。

## ws.where
都写在 $sh 的「$head」这一节里，不新建别的文件。

## ws.seen
next 在 $sh 的「$head」里读到的是：

## ws.seen_none
$sh 里没有「$head」这一节。

## ws.direction
迭代第一步只问方向，问完就停：「这次迭代走哪个方向？国内同时代换行业、古代→现代、现代→古代、年代→现代，还是别的？」不附带方案、档位、待确认清单。用户答了，在 $sh 末尾追加「$head」和一行「方向：用户原话」，再跑 next。

## ws.direction_prior
这部原剧已经裂变过：$prior，提醒用户新方向要和它们拉开。

## ws.bone
${fix}拆骨写的是**原剧本身**：原剧的人名、身份、故事，不套方向、不换人设、不换时代，换是下一步方案包的事。在 $sh 的「$head」下写「### 拆骨」：核心母题、故事梗概（100-300 字）、人物小传（- 姓名｜身份｜经历）、关键故事点（带集号的转折和卡点）。全部从 extract/source 和 beats 里来，不凭印象。情绪曲线、爽点等级、张力点自己心里有数，不写给用户。格式见 references/fission.md「闸2 拆骨」。写完跑 next。

## ws.bone_ok
拆骨写好了。把 $sh 发给用户，第一句说明「这是原剧的骨架，还没换人设；下一步出三个方案包才换职业、地点和事件」，请用户确认原剧有没有拆对，不要说成新方案。用户认可后，在 $sh 的「### 拆骨」末尾写一行「拆骨确认：用户原话」，再跑 next。

## ws.plans
${fix}出 3 个完整方案包，写进 $sh 的「$head」下面，标题「### 方案1」「### 方案2」「### 方案3」，${where}每包一组：男主职业、女主职业、背景、地点、核心事件（成套，不拆散）。三个方案都必须先换主角的职业和身份：只换时代或地点、人设还是原剧那一套，就是翻译，不算迭代；方向是古代就把职业换成那个时代真实存在的行当。每包另加「档位预判：精准迭代/精品迭代 + 理由」和「剧名候选：」3 个《剧名》。顺序是人设→地点→事件：先换职业，地点、道具、交易场、对手跟着职业推出来，事件最后动，原事件在新行业里不存在才换整件事。选手法照这次输出里 material 的手法库：先走决策树，再到对应那一组里挑，不用另外读文件。热播榜只作参考，不照抄榜上的设定。方向照「方向：」那行。细则见 references/fission.md「闸3」。9 个剧名先一起跑 `python3 $me title-check --workspace $W <剧名…>`，过了再跑 next。

## ws.plans_prior
已有变体：$prior，新方案和它们的职业、地点不能撞。

## ws.pick
3 个方案包写好了。把 $sh 发给用户三选一（可以连剧名一起选）；用户选定后，在 $sh 的「$head」这一节末尾写「选定：方案X《剧名》」，再跑 next。

## ws.tier
用户选定了方案。复核档位：把新职业换回原职业，剧情还成立吗？成立是精准迭代，不成立是精品迭代。在 $sh 选定那行下面写「档位复核：判断过程 → 精准迭代/精品迭代」，${where}拿不准就对照输出里 material 的判档案例。跟这个方案的档位预判不一样，就停下来请用户定档；一样就接着跑 next。

## ws.story
${fix}在 $sh 的「$head」下面写「### 迭代梗概」和「### 迭代人物小传」，${where}五段固定模板（references/fission.md「闸5」）：迭代剧名、定位表（时代、地域、方式、核心四行；方式写叙事方式）、详版梗概 400-600 字、精简梗概 300 字以内（详版的压缩）、与原剧对照表（| 承重位 | 原剧 | 迭代版 |，至少 6 行，最后一行卡点）；人物小传每人一行七项。只换人名地名道具不算迭代。写完跑 next。

## ws.story_ok
迭代梗概和人物小传写好了。把 $sh 发给用户确认；用户认可后在 $sh 的「$head」这一节末尾写一行「梗概确认：用户原话」，再跑 next 立项。

## ws.found
用户确认了迭代梗概。跑 cmd 立项《$title》，之后所有命令都用 --project 指向新建的变体目录，在那里跑 next。圣经照这一轮的迭代梗概、人物小传和选定方案写。

## variant.shell
你先读 market/ 里最新的热播榜摘要，再自己出 3 个外壳候选（只写概念，做金手指能力对位，每个候选写一行「榜单依据」），然后停下来给用户选。用户选定后你写 bible.md。

## variant.bible
这是变体目录，方案和剧名已经定了（见 variant.json）。先读工作区 shells.md 里这部的那一轮：迭代梗概、迭代人物小传、选定方案、档位复核，圣经照它写，人物小传原样收进「## 人物小传」。写这部新剧的 bible.md：人物小节（含「说话」和「示例台词」）、一节「## 人物小传」（交付时原样放在剧本开头，不写外形）、关系、金手指规则、地点、钱账、龙套名册。细则见 references/workflow.md「3 · 设定圣经」。

## variant.map
写全季实现地图 season-map.md，照 references/workflow.md「3 · 设定圣经 + 全季实现地图 + 实现表」：原剧元素和新剧元素的对照表（人、地、身份、金手指、标志道具，同一元素全季只用一种换法）、按卷分段的换法、每卷结束时的交接状态（人在哪、谁知道什么、钱和东西在谁手里）。不写逐集梗概，逐集的戏到「3 集纲」再填。

## cast.fill
填选角表（$cast）：这一卷第 $a-$b 集还有 $k 个说话人没对应新剧的人：$names。主要人物照圣经填新名字；同一个人的「（内心独白）」「（少年）」不用单独填，跟着本名走；「路人女」「医生」「众候选者」这种泛称可以不填，原样用。只填这一卷，下一卷到时 next 再列。填完自己数一遍还空几个，别报「已完成」。

## cast.voices
bible.md 里这些主要人物还没有示例台词：$mute。在每人的小节里补「说话：」一行，写这个人的脾气怎么从嘴里出来（急了怎样、理亏了怎样、怎么骂人怎么服软、对谁客气对谁冲），和「示例台词：」2-3 句，各人之间要听得出差别。口头禅最多一个，没有就不写：写了写手会每集用一次。示例台词只给口气，不会进正文。任务包会按本集出场的人带上。

## cast.tones
bible.md 还没有「## 称呼和口吻」表。加一节，一行一对人：| 谁 | 对谁 | 称呼 | 口吻 |，比如「| 沈竞 | 骆承业 | 骆哥 | 客气里压着，不叫全名 |」。主要人物之间两两都写，对长辈、仇人、手下各不一样。任务包只带本集在场的那几行，写手照着叫人、照着口气说。

## volume.ask
还没定每集全文字数下限。原剧这一段每集口播中位数 $mid 字，建议下限 $suggest 字（口播的 2.5 倍左右）。下限定得比建议高，写手会在每集的拍里补戏份（多几轮交锋），口播上限跟着放宽到下限的六成，单集会比原剧长。把这个建议、这句提醒和原剧时长告诉用户，问一句；用户定了数，跑 cmd 记下来（之后 check、progress、deliver 都自动按它查，不用再带）。

## outline.paywall
出集纲之前先定付费卡点：在 season-map.md 加一行「卡点：第几集、第几集」（如「卡点：7、16、31」）。原剧标了高潮的集有：$peaks，卡点优先对齐原剧；每 10 集至少一个钩子很狠的集，第一个卡点落在全季前三分之一。卡点集的钩子要比别的集更狠。写好再跑 next。

## outline.rule
每集写「集名」：两个四字短语用逗号隔开，如「地狱生日，底层屈辱」；「新剧爽点」写观众爽在哪，等级不低于骨架里预填的「原剧爽点」（赚到的、打脸打到的、赢下的不缩水）；「三查」对这一集最难办的事答三问：现实里会这样发生吗、这地方真会办这件事吗、这人为什么这么做，原剧的事在新外壳里不存在就换整件事，不只换道具；season-map 里「卡点」那几集，钩子要更狠；每拍「怎么演」写一两句（$play_min-$play_max 字）：谁对谁做了什么、结果怎样，不写台词原句，几拍连起来读要像一段情节，一集合计 $plot_min-$plot_max 字；一集之内不跳时间，原剧一集里办成的事，新外壳换成当场办得成的办法；「新剧钩子」写最后那一下：谁做了什么、露出了什么，可以带一句台词；写「出口状态」（结束时人在哪、谁知道了什么、钱和东西在谁手里），每集开头接上一集的出口状态；要加人、有人离场的写「加人：」「离场：」。每集的拍、轮次、原剧钩子看 out/brief-NNN.md 的节拍表，换法照 season-map.md 的对照表和本卷分段。用户说「剩下的全部出完」「一次出完」也照这个走：集纲只填进每集的实现表，一份一份填，不在回复里写集纲、不另建一份整季的 md；这一卷 passed 了马上再跑 next 接着下一卷，不用等用户，一直到 next 给出 3 集纲审。整季的样子由 outline 生成 out/分集大纲.md 给用户看。

## outline.prompt
你只填第 $range 集的实现表（集纲），不写台词正文，不派子代理，一次只调一个工具。先读 season-map.md 里这一卷的分段和交接状态，再按集号一集一集读 out/brief-NNN.md 的节拍表，填这几份文件：$impls。卷首接上一卷的交接状态。${rule}填完跑 `$check`，按它报的问题改到 passed。只改这几份文件，返回不超过 3 行。

## outline.parallel
正文之前先出全季集纲，用户审过再写。先跑 cmd 生成骨架，再按 parallel 一卷派一个子代理，任务书就用 parallel 里那一卷的 prompt 原文。全部返回后你再跑 next。

## outline.serial
正文之前先出全季集纲，用户审过再写。先跑 cmd 生成骨架，再一集一集填第 $a-$b 集的实现表。${rule}填完跑 `$check` 改到 passed，再跑 next 填下一卷。

## outline.review
全季集纲齐了。跑 cmd 出 out/分集大纲.md 交给用户审。用户要改哪集，改那几份实现表再跑一次；用户认可后，把用户的原话写进 $ok，再跑 next 写样集。

## write.fresh
第 $n 集开新一卷。当前会话已经写过上一卷的话，先开新会话，只带一句：用 drama-clone 技能继续项目 $P，先跑 next${flags}。进度都在磁盘上，不用带别的。

## write.seams
下面几对是同时写的相邻两集，下一集是照计划的出口状态开头的。逐对看上一集结尾和下一集开头接不接得上：人在哪、谁知道了什么、钱和东西在谁手里、隔了多久。接不上的只改下一集开头几行（或上一集最后几行），改完跑那一集的 check；全部接上了跑 mark 记下来，再跑 next。

## write.sample
第 $first 集样集写完了，交给用户看。用户认可后，把用户的原话写进 $approved，再继续。

## write.plan
第 $rng 集要同时写，先把这几集的集纲定下来，写手照它写台词，相邻两集也照它交接。先跑 cmd 生成任务包和骨架，再填这几份实现表：$plan。照全季地图和节拍表，每拍「怎么演」写一两句（$play_min-$play_max 字）：谁对谁做了什么、结果怎样，不写台词原句；一集之内不跳时间，原剧一集里办成的事（一晚上赚够钱），新外壳换成当场办得成的办法，不写「三个月后」；写上「新剧钩子」；「出口状态」写结束时人在哪、谁知道了什么、钱和东西在谁手里（最后一集可以留给写手）。计划要加人、有人离场的，同时写「加人：」「离场：」。填完跑 `$check` 自查并出分集大纲，passed 了再跑 next。

## write.prompt
你只写第 $n 集，不派子代理。读一次 $brief（任务包：集纲、节拍表、出场、守则、check 命令都在里面），不再读别的文件，照它把整集一次写进 $draft（实现表 $impl 的集纲已定就不用动）。写完跑任务包里的 check：fix 按行号只改那几行，一轮里的几处修改在一条回复里一起发，全改完再单独跑 check，最多改两轮，还有剩就停下写进返回；polish 这一轮不改。不许用「略」「同上」占位。只写这两个文件，返回不超过 3 行，带上你一共调了几次工具。

## write.parallel
先跑 cmd 重新生成第 $rng 集的任务包（带上刚定的出口状态），再写这 $k 集：每集派一个子代理（照 dispatch 一次一个），按 parallel 里的 model 选模型，任务书就用那一集的 prompt 原文。全部返回后你再跑 next。

## write.single
生成第 $n 集的任务包，读一次 out/brief-$nnn.md 就开写，这一轮只写这一集，写完跑包里的 check 命令。

## write.fix_one
第 $n 集还有要改的地方（没写的拍、用「略」顶替的也在里面），改完再跑 next。$fix_how

## write.fix_prompt_head
你只改第 $n 集：$draft。不派子代理。下面每条 fix 按行号用编辑工具只改那几行，不整集重写；几处修改在一条回复里一起发，全改完再单独跑 check：

## write.fix_prompt_tail
${fix_how}改完跑 $brief 里的 check，只看 fix，polish 不改；最多改两轮，还有剩就停下写进返回。只改这一个文件，返回不超过 3 行。

## write.fixes
这 $k 集还有要改的地方。每集派一个子代理改（照 dispatch 一次一个，按 model 选模型），任务书就用那一集的 prompt 原文。全部返回后你再跑 next。

## write.polish
全季的硬伤都过了，这 $k 集还有口味上的提醒（AI 腔、套路反应、一个人连说太久）。每集派一个子代理润色一轮（照 dispatch 一次一个，按 model 选模型），任务书就用那一集的 prompt 原文。每集只润色这一次，全部返回后你再跑 next。

## write.polish_prompt
你只润色第 $n 集：$draft。不派子代理。先跑 `$check`，只看输出里的 polish，按行号用编辑工具改那几行（几处修改在一条回复里一起发）：AI 腔换成这个人平时会说的话，套路反应换成这个人自己的反应，一个人连说太久就让对方插一句。节拍、钩子、剧情不动，不整集重写。改完再跑一次 check，passed 必须还是 true（字数掉到下限以下就补一轮交锋）；polish 没清完也不再改，就这一轮。只改这一个文件，返回不超过 3 行。

## deliver.variant
全部集检查通过。跑 deliver：合并全季稿、按规范命名、出原剧对照表和交付说明、和同一部原剧的其他变体查重，版本号自动加一。然后把 delivery/ 里这一版的文件交给用户。

## deliver.legacy
全部集检查通过。合并成一份全季稿，出对照表给用户审，再出 Word。
