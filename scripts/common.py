"""共用的常量、正则和小函数：读写 JSON、拆集、数字、人名、选角、集纲检查、路径。不含子命令。"""
import argparse
import hashlib
import json
import os
import re


CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9}


EP_HEAD = re.compile(r"^#{1,4}\s*第\s*([0-9一二两三四五六七八九十百零]+)\s*集", re.M)


BEAT_LINE = re.compile(r"对标节拍\s*[:：]\s*(.+)")


BEAT_ID = re.compile(r"E\d+-B\d+")


PAYOFFS = {"即时打脸", "倒计时引信", "信息差反讽", "民心审判", "因果回旋镖",
           "降维破局", "数字对称报应", "情感兑现", "无"}


KINDS = {"人名", "地名", "组织", "道具", "口头禅", "名场面", "其他"}


def cn_to_int(s):
    if s.isdigit():
        return int(s)
    total, cur = 0, 0
    for ch in s:
        if ch == "百":
            total += (cur or 1) * 100
            cur = 0
        elif ch == "十":
            total += (cur or 1) * 10
            cur = 0
        else:
            cur = CN_NUM[ch]
    return total + cur


def load_sheet(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


COMMENT = re.compile(r"^\s*<!--.*-->\s*$", re.M)


def split_episodes(text):
    """返回 {集号: 该集文本}。骨架里的 <!-- 对位注释 --> 不算正文，各项检查都看不到它。"""
    text = COMMENT.sub("", text)
    heads = list(EP_HEAD.finditer(text))
    out = {}
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        out[cn_to_int(m.group(1))] = text[m.start():end]
    return out


# 职业、身份、称呼：原剧说话人表里常混着它们（「司机」「班主任」「陆同学」），当指纹词会把新剧里每一个「同学」「司机」都报成抄袭
COMMON_WORDS = set("""同学 同事 司机 顾客 客人 班主任 主任 会长 经理 教官 主持人 乘务员 列车员 售票员 服务员 中介 老师 校长 医生 护士
警察 保安 店长 厂长 院长 局长 科长 部长 处长 书记 主管 总监 董事 老板 掌柜 东家 伙计 学生 邻居 房东 租客 记者 律师 法官 队长
班长 组长 师傅 徒弟 秘书 助理 管家 保姆 护工 工人 老乡 大爷 大妈 阿姨 叔叔 小伙 姑娘 媳妇 女婿 亲家 网友 主播 粉丝 观众 路人""".split())


def name_variants(name):
    """三字真名补上去姓的两字名：「林旭白」也要拦「旭白」。只拆「常见姓 + 两字」，拆出来是普通称呼的不要
    （「主持人」不拆出「持人」，「陆同学」不拆出「同学」）。"""
    out = [name]
    if not name or name[0] not in SURNAMES or name in COMMON_WORDS or name[1:] in COMMON_WORDS:
        return out
    if len(name) == 3 and re.fullmatch(r"[\u4e00-\u9fff]+", name):
        out.append(name[1:])
    return out


ROLE_SUFFIX = ("同学", "会长", "主任", "经理", "老师", "校长", "老板", "师傅", "队长", "局长", "厂长", "院长", "书记", "总")


# 「这三个月」「三天后」这种时间长短谁家剧里都说，不算原剧的：1.14.0 实测拦了 3 处，写手只好改成「往后九十天」
SPAN_WORD = re.compile(r"^[这那近前后头]?[一二三四五六七八九十百两几半\d]+个?(?:年|月|天|日|周|星期|小时|时辰|晚|夜)[后前内里]?$")


def fingerprint_terms(sheet, manifest=None):
    terms = {}
    for fp in sheet.get("fingerprints", []):
        for t in fp.get("terms", []):
            t = t.strip()
            # 提取时模型常把「司机」「顾客」「小李」「老周」也记成指纹：普通称呼和「小/老/阿 + 姓」谁家剧里都有，不算原剧的
            generic = (t in COMMON_WORDS or t in GENERIC_ROLES or (len(t) == 2 and t[0] in "小老阿" and t[1] in SURNAMES)
                       or SPAN_WORD.match(t) is not None)
            if len(t) >= 2 and not generic:
                for v in (name_variants(t) if fp.get("kind") == "人名" else [t]):
                    terms.setdefault(v, fp.get("id", "?"))
    names = [(r.get("sourceName") or "").strip() for r in sheet.get("roles", [])]
    names += (manifest or {}).get("names", [])
    for name in names:
        # 说话人表里的「司机」「顾客」「赵会长」不是专名：只收真名（司、顾、班也是姓，所以单看姓不够）
        if len(name) >= 2 and name not in GENERIC_ROLES and name not in COMMON_WORDS and not name.endswith(ROLE_SUFFIX):
            for v in name_variants(name):
                terms.setdefault(v, "F-NAMES")
    return terms


def turn_span(t):
    """turns 应写 [起, 止]；子代理常写成逐个列举 [1, 2, 3, 4] 或单个数，连续的就收成区间。认不出返回 None。"""
    if isinstance(t, bool):
        return None
    if isinstance(t, int):
        return [t, t]
    if isinstance(t, list) and t and all(isinstance(x, int) and not isinstance(x, bool) for x in t):
        if len(t) == 2 and t[0] <= t[1]:
            return list(t)
        if len(t) == 1 or t == list(range(t[0], t[0] + len(t))):
            return [t[0], t[-1]]
    return None


def turn_coverage(n, beats, total_turns):
    """每拍用 turns:[起,止] 认领原剧台词轮次。全部轮次都要被认领、按顺序、不重叠，丢拍就出不来。"""
    if not total_turns:
        return []
    out, nxt = [], 1
    for b in beats:
        t = b.get("turns")
        if t is None:
            continue  # 纯画面拍（没台词）可以不认领
        span = turn_span(t)
        if span is None:
            out.append(f"{b.get('id')}：turns 写成了 {t}，应为 [起, 止] 两个数的区间")
            continue
        a, z = span
        if a != nxt:
            out.append(f"{b.get('id')}：从第 {a} 轮开始，但上一拍停在第 {nxt - 1} 轮（{'漏了' if a > nxt else '重叠了'}）")
        nxt = z + 1
    if nxt <= total_turns:
        out.append(f"第{n}集：原剧台词第 {nxt}-{total_turns} 轮没有节拍认领")
    return out


def load_manifest(path):
    return load_sheet(path) if path else None


SPEECH = re.compile(r"^([^△场人#\s][^：（]{0,20})(（[^）]*）)?：(.*)$")


AI_TICS = ["像", "如同", "仿佛", "宛如", "等于", "意味着", "象征", "一字一顿"]


# 括注和 △ 里都算：文学腔、心理旁白、“一丝/格外/显得”这类虚写
AI_TICS_ANY = ["仿佛", "如同", "宛如", "像是", "似乎", "心理侧写", "难以察觉", "闪过一丝", "掠过一丝", "一丝弧度", "格外", "显得",
               "眼底", "嘴角勾起", "唇角", "意味深长", "空气凝固", "空气中弥漫"]


# 单字的「像」只在比喻里算 AI 腔：录像厅、画像、雕像、偶像、像素这些词里的「像」不是比喻（实测「录像厅」被误判过）
TIC_RE = {"像": re.compile(r"(?<![录图画雕影肖镜偶想头佛神遗人塑实映])像(?![素章])")}


def tic_in(t, line):
    rx = TIC_RE.get(t)
    return bool(rx.search(line)) if rx else t in line


HAN = re.compile("[一-鿿]")


# 偷懒的占位写法：长批次写到后面，模型常用“（以下略）”“同上”“此处省略三轮争吵”代替正文。命中一处这集就不算写完。
# 单个“略”只在前面是指代词或标点、后面收尾时才算，括注里的“略一迟疑”“略带哭腔”、台词里的“策略”“领略”都不拦。
PLACEHOLDER = re.compile(
    r"(?:以下|此处|其余|余下|中间|后续|下文|后文|具体|台词|对白|内容|细节|过程|[下后]|^|[（(【\[…。，\s])略(?=[）)】\]。，、…\s]|$)"
    r"|省略(?!号)|从略|(?:同上|同前)(?![一面任来去天年次级])|以此类推|依此类推|若干(?:轮|句|回合|行|场)"
    r"|(?:以下|后续|下同|其余|余下)同理|篇幅(?:所限|原因|有限)|限于篇幅|不再赘述|不一一(?:列出|写出|展开|赘述)"
    r"|未完待续|待补|待写|TODO|TBD|(?:同|参照|参考|照搬|照)第\s*[0-9一二两三四五六七八九十百]+\s*集"
    r"|^\s*(?:…+|\.{3,}|。{3,}|\[\.\.\.\])\s*$", re.M)


# 套路反应：同一种反应全季反复用，是 AI 稿最显眼的味道。实测一部 AI 写的 94 集，「攥着/攥紧」出现在 60 集，「冷笑」25 集。
# 规则：同一组 10 集内只用一次，同一集里只用一次。
STOCK_REACTIONS = {
    # 「攥着字据」「攥住车把」是拿东西，不是反应（实测 93 处攥着多半是这种），只算攥拳、攥衣角这类
    "攥紧": "攥紧(?:了)?(?:拳|手|衣|被|袖)|攥成拳|攥着(?:拳|衣角|被角|袖)|握紧(?:了)?拳|捏紧(?:了)?拳", "冷笑": "冷笑|(?<!噗)嗤笑|冷哼", "愣住": "愣住|一愣|愣在|怔住|怔了",
    "叹气": "叹了口气|叹口气|长叹", "脸一沉": "脸一沉|脸色一沉|沉下脸", "脸白": "脸色一白|脸色煞白|脸色发白|脸白了",
    "喉结": "喉结", "咬牙": "咬牙|咬紧牙", "手抖": "手一抖|手抖", "倒吸凉气": "倒吸",
    "后退": "后退一步|连连后退|退了一步|往后退", "苦笑": "苦笑", "瞪眼": "瞪大|瞪圆", "瘫坐": "瘫坐|瘫软|瘫在",
    "红眼眶": "眼眶一红|眼眶泛红|红了眼眶|眼圈一红", "深吸气": "深吸一口气|深吸了口气", "沉默": "沉默片刻|沉默了几秒|沉默半晌",
    "身子一僵": "身子一僵|浑身一僵|僵在原地|浑身一震", "顿了顿": "顿了顿",
    # 填空的道具小动作：两句台词之间没事发生，轻模型就挪杯子。实测一部 flash 写的 63 集，「把X往Y推/挪」482 处
    "挪道具": "(?:推|挪|移|蹭|收|退)(?:了|开)?(?:半|一)(?:寸|尺)|(?:推|挪|蹭|收)了(?:推|挪|蹭|收)|又(?:搁|放|盖)(?:下|回)|掀开又盖|拿起来又放下",
}


STOCK_RE = {k: re.compile(v) for k, v in STOCK_REACTIONS.items()}


STOCK_GAP = 10


# 原剧这句话的口气：问、叹、语气词、没说完、改口。实测 flash 稿问句只有原剧的一半不到（10% 对 23%），
# 语气词只有五分之一（7% 对 35%）：不告诉它原剧这句是怎么说的，它就句句写成句号收尾的陈述句
PARTICLE = re.compile(r"[呃啊嗯哎呀吧呢嘛哈喂哟切哼呗啦咯噢哦]")


TRAIL = re.compile(r"(……|…|——|—|-)\s*[。！？]?$")


SELF_FIX = re.compile(r"哦不|啊不|不对(?![劲头付称等吗呀啊])|，呃，|，啊，")  # 「不对劲」不是改口


ONE_TURN = "<!-- 一轮一行 -->"  # 1.10 起的骨架带它：一轮话写一行，交付时脚本按标点拆；没有它的老稿子照老规矩查


def one_turn_mode(path, raw):
    """按一轮一行查：骨架标记还在，或者旁边的任务包是 1.10 以后出的（写手整篇重写会把标记注释删掉）。"""
    if ONE_TURN in raw:
        return True
    d = os.path.dirname(os.path.abspath(path))
    m = re.search(r"draft-(\d{3})\.md$", path)
    return bool(m) and "交付时脚本按标点拆" in _read(os.path.join(d, f"brief-{m.group(1)}.md"))


def tone_marks(line, cut=False):
    marks = []
    if re.search(r"[？?]", line):
        marks.append("问")
    if "！" in line or "!" in line:
        marks.append("叹")
    if PARTICLE.search(line):
        marks.append("语气词")
    if SELF_FIX.search(line):
        marks.append("改口")
    if TRAIL.search(line.strip()):
        marks.append("被打断" if cut else "没说完")
    return marks


def tone_profile(turns):
    """原剧这集的口气：几成是问句、几成带语气词、几句没说完或被打断。写进任务包当本集的口气目标。"""
    n = len(turns) or 1
    return {"turns": len(turns), "question": sum(1 for t in turns if re.search(r"[？?]", t["line"])) / n,
            "particle": sum(1 for t in turns if PARTICLE.search(t["line"])) / n,
            "trail": sum(1 for t in turns if TRAIL.search(t["line"].strip()))}


def split_clauses(text):
    """按标点切小句，标点留在前一句末尾。"""
    return [c for c in re.findall(r"[^，。！？；、,.!?;…—]+[，。！？；、,.!?;…—]*", text) if c.strip()]


def split_speech_lines(text, max_han=20):
    """交付时把一轮长台词按标点拆成同一人连着的几行，每行不超过 max_han 个汉字。写手只管把话说顺，不用自己拆。
    一小句本身就超长（中间没标点）的不拆，rules 会报。"""
    out = []
    for l in text.splitlines():
        m = SPEECH.match(l)
        if not m or len(HAN.findall(m.group(3))) <= max_han:
            out.append(l)
            continue
        chunks, cur = [], ""
        for c in split_clauses(m.group(3)):
            if cur and len(HAN.findall(cur + c)) > max_han:
                chunks.append(cur)
                cur = c
            else:
                cur += c
        chunks.append(cur)
        if any(len(HAN.findall(c)) > max_han for c in chunks):
            out.append(l)
            continue
        out.append(f"{m.group(1)}{m.group(2) or ''}：{chunks[0].strip()}")
        out += [f"{m.group(1)}：{c.strip()}" for c in chunks[1:]]
    return "\n".join(out)


def load_shapes(*dirs):
    """口语形状库：技能自带的 library/oral-shapes.json，加上原剧工作区里专用的（有的话）。"""
    shapes = []
    for d in (os.path.join(SKILL_DIR, "library"), *dirs):
        p = os.path.join(d, "oral-shapes.json")
        if os.path.exists(p):
            shapes += load_sheet(p).get("shapes", [])
    return shapes


QUOTED = re.compile(r"『[^』]*』|「[^」]*」|“[^”]*”|‘[^’]*’|'[^']{2,40}'|\"[^\"]{2,40}\"")
TURN_REF = re.compile(r"（轮[\d\-、,，~—]+）|轮\d+(?:[-~—、]\d+)*")


def craft_shape(craft):
    """节拍表「手法」列给写手看之前，去掉引的原剧原话和轮次号：手法是怎么推进，原话留着写手就贴着写
    （1.14.0 实测新剧写出「你招惹的是我」，原剧是「招惹了微臣」）。"""
    return re.sub(r"……(?:[、，]……)+", "……", QUOTED.sub("……", TURN_REF.sub("", craft or ""))).strip()


def pick_shapes(shapes, text, k=2):
    """和这一集节拍、原剧语气对得上的形状，命中的 tag 越多越先选，同一场景类型只选一条。"""
    scored = sorted((-sum(text.count(t) for t in s.get("tags", [])), i) for i, s in enumerate(shapes))
    got, scenes = [], set()
    for neg, i in scored:
        c = -neg
        s = shapes[i]
        if c and s.get("scene") not in scenes:
            got.append(s)
            scenes.add(s.get("scene"))
        if len(got) >= k:
            break
    return got


SUBTEXT = re.compile(r"^-\s*(E\d+-B\d+)\s*潜台词[ \t]*[:：][ \t]*(.*)$", re.M)


# 每拍「怎么演」就是这一集的集纲：谁对谁做了什么、结果怎样。一句短话写不出这些，所以卡一个下限
PLAY = re.compile(r"^-\s*(E\d+-B\d+)\s*怎么演[ \t]*[:：][ \t]*(.*)$", re.M)


PLAY_MIN, PLAY_MAX = 15, 60


PLOT_MAX = 150  # 一集的情节（各拍「怎么演」连起来）合计不超过这么多字


PLOT_MIN = 50  # 也不少于这么多字：一两句话的集纲定不住每拍的戏


ORIG_PAYOFF = re.compile(r"^原剧爽点[ \t]*[:：].*\n?", re.M)


NEW_PAYOFF = re.compile(r"新剧爽点[ \t]*[:：][ \t]*(\S.*)")


THREE_CHECK = re.compile(r"^-?\s*三查[ \t]*[:：][ \t]*(.*)$", re.M)


# 付费卡点写在 season-map.md 一行里：「卡点：7、16、31」
PAYWALL = re.compile(r"^-?\s*卡点[ \t]*[:：][ \t]*(.+)$", re.M)


def paywall_eps(P):
    m = PAYWALL.search(_read(os.path.join(P, "season-map.md")))
    return {int(x) for x in re.findall(r"\d+", m.group(1))} if m else set()


# 集名：分集大纲每集的标题，两个四字短语，如「地狱生日，底层屈辱」
EP_TITLE = re.compile(r"^-?\s*集名[ \t]*[:：][ \t]*(\S.*)$", re.M)


EP_TITLE_OK = re.compile(r"[一-鿿]{4}[，,、][一-鿿]{4}")


# 集纲里写进了台词原句：「」里四个字以上的就算
PLAY_QUOTE = re.compile(r"「[^」]{4,}」|“[^”]{4,}”")


# 一集之内跳时间：几天后、三个月后、半年以后、一年过去。原剧一集里办成的事，新外壳也要一集里办成
TIME_JUMP = re.compile(r"(?:^|(?<=[，。；：、\s]))([一二两三四五六七八九十几半数\d]+)\s*(个)?\s*(天|日|周|星期|礼拜|个月|月|年)\s*(后|以后|之后|过去|过后)")


def outline_gaps(text, need_exit=True):
    """实现表当集纲还缺什么：每拍「怎么演」不到 PLAY_MIN 字、新剧钩子空、出口状态空。老骨架没有「怎么演」行的不算缺。"""
    gaps = []
    total = sum(len(HAN.findall(w)) for _, w in PLAY.findall(text))
    if total > PLOT_MAX:
        gaps.append(f"这一集的情节（各拍「怎么演」合计）{total} 字，超过 {PLOT_MAX}：每拍只留谁做了什么、结果怎样，删心理活动和过程描写")
    elif PLAY.search(text) and total < PLOT_MIN:
        gaps.append(f"这一集的情节（各拍「怎么演」合计）只有 {total} 字，不到 {PLOT_MIN}：每拍写清谁对谁做了什么、对方怎么反应、结果怎样")
    for b, w in PLAY.findall(text):
        k = len(HAN.findall(w))
        if k < PLAY_MIN:
            gaps.append(f"{b} 的「怎么演」{'还空着' if not w.strip() else f'只有 {k} 字'}：写一两句（{PLAY_MIN}-{PLAY_MAX} 字），谁对谁做了什么、结果怎样")
        elif k > PLAY_MAX:
            gaps.append(f"{b} 的「怎么演」有 {k} 字，超过 {PLAY_MAX}：只写事件和结果，台词留给正文")
        if PLAY_QUOTE.search(w):
            gaps.append(f"{b} 的「怎么演」写进了台词{PLAY_QUOTE.search(w).group(0)}：集纲只写谁做了什么、结果怎样，台词留给正文")
        t = TIME_JUMP.search(w)
        if t:
            gaps.append(f"{b} 的「怎么演」一集里跳了时间（{t.group(0)}）：原剧这一集里办成的事，新外壳也要在这一集里办成，换个当场就能成的办法")
    if PLAY.search(text) and not EP_TITLE.search(text):
        gaps.append("「集名」还空着：在「新剧钩子」上面加一行「集名：」，两个四字短语用逗号隔开，如「地狱生日，底层屈辱」")
    elif PLAY.search(text) and not EP_TITLE_OK.fullmatch(EP_TITLE.search(text).group(1).strip()):
        gaps.append(f"「集名」写成了「{EP_TITLE.search(text).group(1).strip()}」：两个四字短语用逗号隔开，如「地狱生日，底层屈辱」")
    if PLAY.search(text) and not NEW_PAYOFF.search(text):
        gaps.append("「新剧爽点」还空着：在「新剧钩子」下面加一行「新剧爽点：」，写这一集观众爽在哪，等级不低于「原剧爽点」"
                    "（原剧赚到的、打脸打到的、赢下的，新剧不缩水）")
    three = THREE_CHECK.search(text)
    if PLAY.search(text) and (not three or len(HAN.findall(three.group(1))) < PLAY_MIN):
        gaps.append("「三查」没写或太短：加一行「- 三查：」，对这一集最难办的那件事答三问：现实里会这样发生吗、"
                    "这个地方真会办这件事吗、这个人为什么这么做。原剧的事在新外壳里不存在，就换整件事，不只换道具")
    if PLAY.search(text) and not IMPL_HOOK_NEW.search(text):
        gaps.append("「新剧钩子」还空着")
    if need_exit and not EXIT_STATE.search(text):
        gaps.append("「出口状态」还空着")
    return gaps


CHECK_RUNS = "runs.jsonl"  # 命令行每跑一次 check 记一行：一集跑了几次就是改了几轮，progress 汇总
REJECTED = "rejected.jsonl"  # 本项目被 check 拦下过的写法，任务包里当反例给下一集


def record_rejected(out_dir, items):
    """把这一次被拦下的句子记下来（同一句只记一次）。"""
    path = os.path.join(out_dir, REJECTED)
    seen = {json.loads(l)["text"] for l in _read(path).splitlines() if l.strip()}
    new = [x for x in items if x["text"] not in seen]
    if new:
        with open(path, "a", encoding="utf-8") as f:
            for x in new:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")


def counter_examples(P, out_dir, cap=12, auto=True):
    """反例：用户圈出来的（变体目录 反例.md）在前，check 拦下过的按类型各取最近几条（auto=False 只要用户圈的）。"""
    user = [l.strip()[1:].strip() for l in _read(os.path.join(P, "反例.md")).splitlines() if l.strip().startswith(("-", "*"))]
    rows = [json.loads(l) for l in _read(os.path.join(out_dir, REJECTED)).splitlines() if l.strip()]
    by = {}
    for r in reversed(rows):
        by.setdefault(r["kind"], [])
        if len(by[r["kind"]]) < 3:
            by[r["kind"]].append(r)
    return (user + ([f"{r['text']}（{r['kind']}）" for v in by.values() for r in v] if auto else []))[:cap]


def stock_uses(text):
    """{组名: 命中次数}，只看 △ 行和括注：动作和神态才是套路反应出没的地方。"""
    out = {}
    for l in text.splitlines():
        s = l.strip()
        spots = [s] if s.startswith("△") else re.findall(r"（[^）]*）", s)
        for spot in spots:
            for k, rx in STOCK_RE.items():
                n = len(rx.findall(spot))
                if n:
                    out[k] = out.get(k, 0) + n
    return out


def season_stock(out_dir, skip=()):
    """同目录所有正文里每组套路反应用在哪几集：{组名: [集号…]}。"""
    import glob
    used = {}
    for p in sorted(glob.glob(os.path.join(out_dir, "draft-*.md"))):
        if os.path.abspath(p) in skip:
            continue
        with open(p, encoding="utf-8") as f:
            for n, body in split_episodes(f.read()).items():
                for k in stock_uses(body):
                    used.setdefault(k, set()).add(n)
    return {k: sorted(v) for k, v in used.items()}


def placeholders(lines):
    return [(m.group(0).strip() or "……", l.strip()[:30]) for l in lines for m in [PLACEHOLDER.search(l)] if m]


def episode_stats(n, text, one_turn=False):
    lines = text.splitlines()
    speech = [m for m in (SPEECH.match(l) for l in lines) if m]
    speech_han = sum(len(HAN.findall(re.sub(r"（[^）]*）", "", m.group(3)))) for m in speech)
    # 全文字数：本集正文里的全部汉字（场头、人物行、△、括注、台词都算），即用户和客户口中的“剧本字数”
    body = "\n".join(l for l in lines if not EP_HEAD.match(l))
    parens = [m.group(2) for m in speech if m.group(2)]
    run, max_run, prev = 0, 0, None
    for l in lines:
        m = SPEECH.match(l)
        if m:
            run = run + 1 if m.group(1) == prev else 1
            prev = m.group(1)
            max_run = max(max_run, run)
        elif l.strip() and not (one_turn and l.strip().startswith("△")):
            # 一轮一行的稿子里，插一行 △ 不算对方接了话：不然模型为了躲这条，句句之间塞一个挪杯子的动作
            prev, run = None, 0
    tics = [(t, l.strip()[:30]) for l in lines if l.startswith("△") for t in AI_TICS if tic_in(t, l)]
    tics += [(t, l.strip()[:30]) for l in lines for t in AI_TICS_ANY
             if tic_in(t, l) and not (l.startswith("△") and t in AI_TICS)]
    return {"ep": n, "scenes": sum(1 for l in lines if l.startswith("场")),
            "totalHan": len(HAN.findall(body)), "speechLines": len(speech), "speechHan": speech_han,
            "avgHanPerLine": round(speech_han / len(speech), 1) if speech else 0,
            "osLines": sum(1 for m in speech if re.search(r"OS|内心|独白|心声", m.group(2) or "")),  # 「（内心，低沉）」「（内心独白）」「（OS）」都算
            "annotatedRatio": round(len(parens) / len(speech), 2) if speech else 0,
            # 括注全是“（甲，乙）”两段式的比例；接近 1 说明括注在套公式，读起来机械
            "twoPartParenRatio": round(sum(1 for p in parens if p.count("，") == 1) / len(parens), 2) if parens else 0,
            # 同一人中间不插动作连说的最多行数；长句硬拆成 4 行、行行一个括注，读起来是机器在填表
            "maxSameSpeakerRun": max_run,
            "aiTics": tics,
            "placeholders": placeholders(l for l in lines if not EP_HEAD.match(l))}


VISUAL_TERMS = ["画左", "画右", "画面", "镜头", "特写", "近景", "中景", "远景", "全景", "俯拍", "仰拍", "航拍",
                "推近", "拉远", "拉高", "摇镜", "机位", "景别", "分镜", "定格", "淡出", "淡入", "白化", "花字"]


# 戏里的东西不算分镜词：「直播画面上飘过弹幕」是屏幕，「对着镜头笑」是记者的相机
VISUAL_SKIP = {"画面": re.compile(r"(?:直播|监控|屏幕|大屏|电视|手机|电脑|视频|录像|新闻|投影)[^，。；！？]{0,4}画面"),
               "镜头": re.compile(r"(?:对着|对准|冲着|看向|盯着|躲开|避开|挡住|摄像机|摄影机|相机|手机|记者|媒体|直播)[^，。；！？]{0,4}镜头")}


def visual_in(t, zone):
    return t in zone and not (t in VISUAL_SKIP and zone.count(t) == len(VISUAL_SKIP[t].findall(zone)))


# 「字幕：一九八四年」这种时间卡是交代用的，不拦（production-rules 教重生戏这么写）
LOOK_TERMS = ["身穿", "外形", "外貌", "长相", "相貌", "发型", "发髻", "高挽", "盘发", "妆容", "白发", "银发", "黑发", "卷发",
              "长发", "短发", "浓眉", "瓜子脸", "面容", "清丽"]


# 「一卷发黄的图纸」里的「卷发」是量词加动词，不是发型
LOOK_SKIP = {"卷发": re.compile(r"[一这那几整半两]卷发|卷发[黄霉潮白]")}


def look_in(t, zone):
    return t in zone and not (t in LOOK_SKIP and LOOK_SKIP[t].search(zone) and zone.count(t) == len(LOOK_SKIP[t].findall(zone)))


# 衣服首饰只在「穿着/戴着/一身」后面才算外貌：「祖传的手镯」「推了推眼镜」「一身汗」是道具和动作，不是外貌
WEAR_RE = re.compile(r"(?:穿着|穿了|穿上|戴着|戴了|戴上|系着|披着|挎着|一身)[^，。；]{0,8}?"
                     r"(旗袍|西装|西服|衬衫|领带|马甲|连衣裙|长裙|高跟鞋|皮鞋|布鞋|眼镜|耳坠|项链|手镯|戒指|发簪|工作服|衣服|褂子|袄|裙|大衣|夹克|外套|制服)")


GENERIC_SPEAKER = re.compile(r"^(.{0,6}[甲乙丙丁戊己]|.{0,6}[A-Za-z0-9]|路人|男子|女子|男人|女人|众人|某人)$")


STD_LINE = re.compile(r"^(#{1,2} |场\d|人物[:：]|△|<!--|---$)")


SCENE_HEAD = re.compile(r"^场\s*[0-9一二三四五六七八九十]+\s*[-－—]\s*\d+\s+(.+?)\s+(日|夜|晨|黄昏|傍晚|清晨|深夜)\s*(内|外)?\s*$")


def scene_place(head):
    """场头里的「地点 日夜 内外」；认不出就 None（不猜）。"""
    m = SCENE_HEAD.match(head.strip())
    return (m.group(1).strip(), m.group(2), m.group(3) or "") if m else None


def same_place(a, b):
    """同一地点同一时间：日夜内外一样，地点一样或一个包含另一个（「酒楼包厢」和「包厢」）。"""
    return a[1:] == b[1:] and (a[0] == b[0] or a[0] in b[0] or b[0] in a[0])


CAST_LINE = re.compile(r"^人物\s*[:：](.*)")


EXIT_ACT = re.compile(r"(离开|走出(?:门|屋|院|去)|出了(?:门|屋|院)|摔门而去|扬长而去|转身离开|转身出(?:门|去)|走远了|"
                      r"下山去了|挂(?:断|了)电话|跑出(?:门|去)|走了出去|退了出去|出门去了)")


ENTER_ACT = re.compile(r"(进来|进了|走进|回来|回到|推门|跑回|折回|又进|闯进|冲进|追进|跟进)")


OFFSCREEN = re.compile(r"画外|电话|话筒|喊声|远处|门外|窗外|录音|广播|信里")


IMPL_DECL = re.compile(r"^\s*[-*]?\s*(加人|离场|回归)\s*[:：]\s*([^\s—–\-:：（(]+)\s*(?:[—–\-:：（(]+\s*(.*?))?\s*[）)]?\s*$", re.M)


def _cast_names(spec):
    return {x for x in re.split(r"[\s、，,]+", spec) if x}


def _decls(impl_text):
    """实现表里的出场声明：加人/离场/回归，每条要写理由。"""
    out = []
    for m in IMPL_DECL.finditer(impl_text):
        out.append({"kind": m.group(1), "who": m.group(2), "why": (m.group(3) or "").strip()})
    return out


def cast_file(args):
    """选角表属于变体（同一部原剧裂变出的每部新剧各有一份）。没给 --cast 时先找项目目录里的 cast.json
    （正文和任务包都在 <变体>/out/ 下），找不到才用老位置 extract/cast.json。漏带 --cast 时用错表，出场检查会满屏误报。"""
    if getattr(args, "cast", None):
        return args.cast
    for p in (getattr(args, "draft", None), getattr(args, "out", None) and os.path.join(args.out, "x")):
        if p:
            c = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(p))), "cast.json")
            if os.path.exists(c):
                return c
    return os.path.join(args.extract, "cast.json")


class CastMap(dict):
    """「黄鹂（内心独白）」没单独填时跟着「黄鹂」走，括号原样带上。"""

    def get(self, k, d=None):
        v = dict.get(self, k)
        if v:
            return v
        base = PAREN_NAME.sub("", k).strip() if isinstance(k, str) else k
        if base != k and dict.get(self, base):
            return dict.get(self, base) + k[len(base):] if k.startswith(base) else dict.get(self, base)
        return d if v is None else v


def generic_speaker(sp):
    """泛称：路人、医生、众候选者、旁白……这类不用对应到新剧的具体人。"""
    b = PAREN_NAME.sub("", sp).strip()
    b = re.sub(r"[甲乙丙丁戊\dA-Za-z]+$", "", b)  # 保镖甲、护士2
    return (not b or re.search(f"(?:{GENERIC_LABEL.pattern}|保镖|仆人|佣人|女仆|歌手|群演)$", b) is not None or b in GENERIC_ROLES or "旁白" in sp
            or b.startswith(("众", "某", "路人", "群")) or re.fullmatch(r"[男女]?(声|画外音|字幕)", b) is not None)


def cast_for(cast, n):
    """第 n 集用的选角表：「原名@集号」或「原名@起-止」只在那几集生效，盖过不带 @ 的同名项。"""
    out = CastMap((k, v) for k, v in cast.items() if "@" not in k)
    for k, v in cast.items():
        name, at, r = k.rpartition("@")
        if at and re.fullmatch(r"\d+(-\d+)?", r) and n in parse_range(r):
            out[name] = v
    return out


def shared_labels(manifest, cast):
    """原剧泛称在隔得很远的几段集里开口（第 6 集和第 59 集的「老板」），多半不是同一个人，提醒按集分开填。"""
    seen = {}
    for k, e in manifest.get("episodes", {}).items():
        for sp in e.get("speakers", []):
            seen.setdefault(sp, set()).add(int(k))
    out = []
    for sp, eps in seen.items():
        if not GENERIC_LABEL.fullmatch(PAREN_NAME.sub("", sp).strip()):
            continue
        eps = sorted(eps)
        runs = [[eps[0]]]
        for x in eps[1:]:
            (runs[-1].append(x) if x - runs[-1][-1] <= 3 else runs.append([x]))
        if len(runs) > 1 and not any(k.startswith(sp + "@") for k in cast):
            out.append(f"「{sp}」在第 {'、'.join(f'{r[0]}-{r[-1]}' if len(r) > 1 else str(r[0]) for r in runs)} 集都开口，"
                       f"不是同一个人就按集分开填：\"{sp}@{runs[0][0]}{'-' + str(runs[0][-1]) if len(runs[0]) > 1 else ''}\": \"新剧名\"")
    return out


GENERIC_LABEL = re.compile(r"(老板|老板娘|服务员|司机|保安|店员|销售|销售顾问|经理|助理|医生|护士|警察|路人|顾客|客人|员工|"
                           r"前台|伙计|中介|主持人|记者|秘书|管家|大爷|大妈|阿姨|大叔|小哥|男子|女子|中年男子|中年女子|年轻人)")


def presence_model(extract, sheet, impl_eps, cpath=None):
    """每集的新剧名册（原剧在场的人照选角表换名）和离场时间线（原剧离场 + 实现表声明）。"""
    mpath = os.path.join(extract, "manifest.json")
    manifest = load_sheet(mpath) if os.path.exists(mpath) else {"episodes": {}}
    cpath = cpath or os.path.join(extract, "cast.json")
    cast = load_sheet(cpath) if os.path.exists(cpath) else {}
    sheet_eps = {e["ep"]: e for e in sheet.get("episodes", [])}

    def new(name):
        return cn.get(name) or cn.get(PAREN_NAME.sub("", name).strip()) or ""

    roster, events = {}, {}
    for n in sorted(set(sheet_eps) | {int(k) for k in manifest["episodes"]}):
        cn = cast_for(cast, n)
        src = manifest["episodes"].get(str(n), {})
        e = sheet_eps.get(n, {})
        names = set(src.get("speakers", [])) | set(src.get("mentioned", [])) | set(e.get("onScreen", []))
        for b in e.get("beats", []):
            names |= set(b.get("roles", []))
        roster[n] = {new(x) for x in names} - {""}
        for kind, key in (("离场", "exits"), ("回归", "returns")):
            for x in e.get(key, []):
                who = new(x.get("who", ""))
                if who:
                    events.setdefault(n, []).append({"kind": kind, "who": who, "why": x.get("why") or x.get("how") or "原剧",
                                                     "from": "原剧"})
    for n, body in impl_eps.items():
        for d in _decls(body):
            if d["kind"] != "加人":
                events.setdefault(n, []).append({**d, "from": "实现表"})
    return roster, events


def gone_before(events, upto):
    """第 upto 集开拍时谁处在离场状态：{人: (离场集, 原因)}。离场从下一集起生效，回归当集生效。"""
    gone = {}
    for n in sorted(k for k in events if k <= upto):
        for ev in events[n]:
            if ev["kind"] == "回归":
                gone.pop(ev["who"], None)
            elif n < upto:
                gone[ev["who"]] = (n, ev["why"])
    return gone


# 屏幕上的字和没有人形的声音：不是在场的人，不查人物行，也不算加人
CHANNEL = re.compile(r"^(?:字幕|弹幕|旁白|画外音|广播|[男女]?声)$")


def scan_scenes(text):
    """场内：说话人不在本场人物表；离场后没写回来又开口。画外音、电话里的声音不算在场。"""
    problems, spoken = [], set()
    scene, cast, gone = None, set(), {}
    for l in text.splitlines():
        st = l.strip()
        if st.startswith("场") and re.match(r"场\d", st):
            scene, cast, gone = st.split()[0], set(), {}
            continue
        m = CAST_LINE.match(st)
        if m:
            cast = _cast_names(m.group(1))
            spoken |= cast
            continue
        if st.startswith("△"):
            for c in cast:
                for k in EXIT_ACT.finditer(st):
                    pre = st[:k.start()]
                    if c in pre[-10:] and not re.search(r"[，。；！？]", pre[pre.rfind(c):]):
                        gone[c] = st[:30]
                for k in ENTER_ACT.finditer(st):
                    if c in st[:k.start()][-10:]:
                        gone.pop(c, None)
            continue
        m = SPEECH.match(l)
        if not (m and scene):
            continue
        who = m.group(1).strip()
        if CHANNEL.match(who):
            continue
        spoken.add(who)
        if OFFSCREEN.search(m.group(2) or ""):
            continue
        if cast and who not in cast:
            problems.append(f"{scene} {who} 开口了，但不在本场「人物：」里：补进人物行，或改成画外音")
        if who in gone:
            problems.append(f"{scene} {who} 已经离场（{gone[who]}），后面又开口：先写他回来，或删掉这句")
    return problems, spoken


GENERIC_ROLES = set("""中年妇女 二叔 二舅妈 兄长 劝架妇女 受伤青年 同伙 同伴青年 后妈 继母 商人 壮汉 外婆 外公 大叔 大夫
大婶 大舅妈 女店员 女村民 女职员 妹妹 弟弟 哥哥 姐姐 师傅 干部 年轻女子 年长女子 店主 店员 少年 少女 支书 村民 村长
母亲 父亲 老人 老者 青年 经理 门卫 舅舅 舅妈 姥姥 大舅 二舅 表哥 表弟 儿媳 线人 领袖 奶奶 爷爷
女主 男主 主角 主人公 女配 男配 女二 男二 配角 反派 旁白 系统""".split())  # 功能位：规则让 function 就这么写，不能当原剧专名拦


TIMECODE = re.compile(r"(\d{1,2}):(\d{2})(?:\.(\d+))?")


TURN = re.compile(r"Speaker:\s*(.+?)\s*\n\s*State:\s*(.*?)\s*\n\s*Content:\s*(.+)")


HOOK_SRC = re.compile(r"\*\*结尾钩子[:：]\*\*\s*(.+)")


PAREN_NAME = re.compile(r"[（(][^）)]*[）)]")


SURNAMES = set("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏水窦章云苏潘葛奚范彭郎"
               "鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄"
               "和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董梁杜阮蓝闵席季麻强贾路娄危江童颜郭"
               "梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯管卢莫房裘缪解应宗丁宣邓郁单杭洪包诸左石崔吉龚程邢裴陆荣"
               "翁荀羊惠甄曲封储靳段富巫乌焦巴弓牧山谷车侯全班仰秋仲伊宫宁仇栾暴甘厉戎祖武符刘景詹龙叶幸司黎薄印"
               "宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴胥苍双闻党翟谭贡劳姬申扶冉宰雍桑桂濮牛寿通边燕冀温庄晏柴瞿阎"
               "慕连茹习艾鱼容向古易慎戈廖庾终居衡步都耿满弘匡国文寇广禄阙东欧沃利蔚越隆师巩聂晁勾敖融冷辛阚那简"
               "饶曾沙养鞠须丰巢关蒯相查后荆红游竺权盖益桓公")


TITLE_SUFFIX = ("律师", "医生", "大夫", "老师", "经理", "秘书", "管家", "助理", "总", "董", "局", "警官", "队长", "老板",
                "老爷", "夫人", "太太", "小姐", "先生", "师傅", "妈", "嫂", "叔", "伯", "姐", "哥", "婶", "姨", "爷", "奶",
                "父", "母", "少", "某", "女", "男", "人")


def is_proper_name(nm):
    """只收真名：常见姓开头、2-3 个汉字、不以称谓结尾。泛称和语气词收进来会让指纹扫描满屏误报。"""
    return (bool(re.fullmatch(r"[\u4e00-\u9fff]{2,3}", nm)) and nm[0] in SURNAMES
            and not nm.endswith(TITLE_SUFFIX) and not nm.endswith(ROLE_SUFFIX)
            and nm not in GENERIC_ROLES and nm not in COMMON_WORDS)


def _find_episode_list(obj):
    """在任意嵌套的 JSON 里找逐集列表：元素是带 rawMd 的 dict。"""
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj) and any("rawMd" in x for x in obj):
        return obj
    if isinstance(obj, dict):
        for v in obj.values():
            r = _find_episode_list(v)
            if r is not None:
                return r
    return None


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def parse_episode(raw, outline):
    turns = []
    for m in TURN.finditer(raw):
        content = m.group(3).strip().strip("“”\"「」")
        speaker = m.group(1).strip()
        turns.append({"speaker": speaker, "state": m.group(2).strip(), "line": content})
    secs = [int(a) * 60 + int(b) for a, b, _ in TIMECODE.findall(raw)]
    hook = HOOK_SRC.search(outline or "")
    return {"turns": turns, "durationSec": max(secs) if secs else None,
            "speechHan": sum(len(HAN.findall(t["line"])) for t in turns),
            "hookSrc": hook.group(1).strip() if hook else ""}


def outline_block(text):
    """任务包里的本集集纲：用户认可过的每拍怎么演、钩子、爽点、出口。写手照它写台词，不用另开实现表。"""
    plays = [(b, w.strip()) for b, w in PLAY.findall(text) if w.strip()]
    if not plays:
        return []
    hook, pay, ex = IMPL_HOOK_NEW.search(text), NEW_PAYOFF.search(text), EXIT_STATE.search(text)
    return ["- **本集集纲（用户已认可，照它写，不改）**：每拍的戏照下面这几行演，台词自己写：",
            *[f"  - {b}：{w}" for b, w in plays],
            *([f"  - 钩子停在：{hook.group(1).strip()}"] if hook else []),
            *([f"  - 观众爽在：{pay.group(1).strip()}"] if pay else []),
            *([f"  - 结尾收在：{ex.group(1).strip()}"] if ex else [])]


def PLAY_DONE(path):
    t = _read(path)
    return bool(PLAY.search(t)) and not any(len(HAN.findall(w)) < PLAY_MIN for _, w in PLAY.findall(t))


def source_field(extract, n, key, cap=0):
    """原剧这一集拉片里的一个字段，如「核心爽点」「剧情框架」。cap 给了就截到这么多字。"""
    t = _read(os.path.join(extract, "source", f"ep-{n:03d}.txt"))
    m = re.search(r"\*\*" + key + r"[:：]\*\*\s*(.+)", t)
    v = m.group(1).strip() if m else ""
    return v[:cap] + "…" if cap and len(v) > cap else v


def source_turns(extract, n):
    path = os.path.join(extract, "source", f"ep-{n:03d}.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        part = f.read().split("## 台词（按顺序）")[-1].split("## Storyline")[0]
    out = []
    for l in part.splitlines():
        parts = l.strip().split("｜", 2)
        if len(parts) == 3:
            out.append({"speaker": parts[0], "state": parts[1], "line": parts[2]})
    return out


def render_dialogue_map(extract, n, j, cast=None):
    """台词结构图由脚本从节拍的 turns 认领自动生成：说话顺序是确定的，模型只填每拍的作用和手法。"""
    turns = source_turns(extract, n)
    cast = cast_for(cast or {}, n)
    rows = [f"## 第{n}集（{j.get('durationSec') or '?'} 秒，原剧 {len(turns)} 轮台词）", "",
            "| 节拍 | 轮次 | 说话顺序 | 作用 / 手法 |", "|---|---|---|---|"]
    for b in j.get("beats", []):
        t = turn_span(b.get("turns"))
        seq = "（纯画面）"
        k = 0
        if t:
            seg = turns[t[0] - 1:t[1]]
            k = len(seg)
            seq = " → ".join(f"{cast.get(x['speaker'], x['speaker'])}（{x['state'].split('，')[0]}）" for x in seg)
        rows.append(f"| {b['id'].split('-')[-1]} | {k} | {seq} | {b.get('craft', '')} |")
    os.makedirs(os.path.join(extract, "dialogue"), exist_ok=True)
    with open(os.path.join(extract, "dialogue", f"ep-{n:03d}.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")


WIN = 10  # 模板窗口每次最多 10 集


# 子代理取的窗口存在 <会话>/subagents/<agent>/tool-results/ 下，主线程的在 <会话>/tool-results/ 下
TOOL_RESULTS = ("~/.workbuddy/projects/*/*/tool-results/*", "~/.workbuddy/projects/*/*/subagents/*/tool-results/*",
                "~/.claude/projects/*/*/tool-results/*", "~/.claude/projects/*/*/subagents/*/tool-results/*")


def _window_eps(j):
    """一个窗口结果里列出的集号（带不带 rawMd 都算：没拉片的集是真缺集，不是没拉）。"""
    lst = _find_key(j, "episodeOutlines") or _find_episode_list(j) or []
    return sorted({int(x["episodeIndex"]) for x in lst if isinstance(x, dict) and "episodeIndex" in x
                   and ("rawMd" in x or not x.get("hasRawMd"))})


def pull_state(src):
    """原剧拉到哪了：template.json 里记的总集数，raw/ 里已经有的集号，还缺哪几个窗口。"""
    import glob
    t = load_sheet(os.path.join(src, "template.json")) if os.path.exists(os.path.join(src, "template.json")) else {}
    have = set()
    for q in glob.glob(os.path.join(src, "extract", "raw", "*.json")):
        try:
            have.update(_window_eps(load_sheet(q)))
        except (OSError, ValueError):
            pass
    total = t.get("episodesTotal") or 0
    miss = [f"{a}-{min(a + WIN - 1, total)}" for a in range(1, total + 1, WIN)
            if not any(n in have for n in range(a, min(a + WIN - 1, total) + 1))]
    return total, have, miss


def safe_title(x):
    return re.sub(r"[\s《》，,。！!？?：:]", "", x)


IMPL_HOOK_SRC = re.compile(r"原剧钩子[ \t]*[:：][ \t]*(\S.*)")  # 不跨行：空着的「新剧钩子：」不能吃到下一行


IMPL_HOOK_NEW = re.compile(r"新剧钩子[ \t]*[:：][ \t]*(\S.*)")


def _norm(t):
    return "".join(HAN.findall(t))


def parse_range(r):
    a, _, b = r.partition("-")
    return list(range(int(a), int(b or a) + 1))


def speech_cap(src_speech, min_total=None, ratio=1.3):
    """口播上限：平时照原剧的 1.3 倍（时长照原剧）。用户定的全文下限靠这点口播撑不起来时放宽到下限的六成，
    让写手在本集的拍里补戏份，不拿动作行凑字（1.14.0 实测下限 1500、口播上限 549，差的字全补在 △ 上）。"""
    cap = round(src_speech * ratio)
    return max(cap, round(min_total * 0.6)) if min_total else cap


CHARS_PER_SEC = 3.0  # 口播字数 / 成片秒数；含动作和停顿，90 秒约 270 字


SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


CLI = os.path.join(SKILL_DIR, "scripts", "clone_check.py")  # 给模型的命令都指向命令行入口，不管代码在哪个模块


RANGE_IN_TEXT = re.compile(r"(\d+)\s*[-–~～至到]\s*(\d+)\s*集")


def _blocks(text):
    return [b for b in re.split(r"\n\s*\n", text) if b.strip()]


def _sections(text):
    """按 ##/###/#### 标题切小节；没有小节标题就按空行切段。"""
    secs = [s for s in re.split(r"(?m)^(?=#{2,4} )", text) if s.strip()]
    return secs if len(secs) > 1 else _blocks(text)


VOICE_SAMPLE = re.compile(r"示例台词|台词示例|口头禅")


def voiceless_leads(P, m, window, cast):
    """主要人物（在这一段一半以上的集里开口的）圣经里有没有写示例台词。没有示例，轻模型写出来人人一个腔。"""
    from collections import Counter
    # 「佟守业（内心独白）」和「佟守业」是同一个人：去掉括注再数
    c = Counter(PAREN_NAME.sub("", cast_for(cast, n).get(sp)).strip() for n in window
                for sp in m["episodes"][str(n)]["speakers"] if cast_for(cast, n).get(sp))
    leads = [x for x, k in c.items() if k >= max(2, len(window) / 2)]
    secs = _sections(_read(os.path.join(P, "bible.md")))
    return [x for x in leads if not any(x in s and VOICE_SAMPLE.search(s) for s in secs)]


TONE_HEAD = re.compile(r"^#{1,3}\s*称呼和口吻")


def tone_rows(bible, names=None):
    """圣经「## 称呼和口吻」表的行（| 谁 | 对谁 | 称呼 | 口吻 |）；给了 names 只要两头都在场的。"""
    m = re.search(r"(?ms)^#{1,3}\s*称呼和口吻.*?(?=^#{1,3}\s|\Z)", bible)
    rows = []
    for l in (m.group(0).splitlines() if m else []):
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if len(cells) < 4 or not l.strip().startswith("|") or set("".join(cells[:2])) <= set("-: ") or cells[0] == "谁":
            continue
        if names is None or (any(x in cells[0] for x in names) and any(x in cells[1] for x in names)):
            rows.append(l.strip())
    return rows


def _read(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return f.read()


def lessons_for(W, step, cap=12):
    """工作区 lessons.md 里和这一步有关的几条（用户纠正过一次的事），next 直接带在输出里：只写在说明书里「开工前先读」，
    模型读不读全看自觉。每条末尾「写进：3 体量」的数字对上这一步才带；没写数字的每一步都带。只在选题和备料（第 2、3 步）带。"""
    if not W or step[:1] not in "23":
        return []
    rows = []
    for l in _read(os.path.join(W, "lessons.md")).splitlines():
        if not l.strip().startswith(("-", "*")):
            continue
        tag = re.search(r"写进[:：]\s*(.*)$", l)
        num = re.search(r"\d", tag.group(1)) if tag else None
        if not num or num.group(0) == step[:1]:
            rows.append(l.strip()[1:].strip()[:300])
    return rows[-cap:]


def technique_library(part=None):
    """手法库原文，next 出方案那一步直接带上；part 给了只要那一节（如「案例」）。"""
    text = _read(os.path.join(SKILL_DIR, "references", "techniques.md"))
    if not part:
        return text.strip()
    m = re.search(rf"(?ms)^## {re.escape(part)}.*?(?=^## |\Z)", text)
    return m.group(0).strip() if m else ""


CATCHPHRASE = re.compile(r"(?m)^[-*\s]*口头禅[ \t]*[:：].*\n?")


def packet_extras(out, n, names, cap=4000, lean=False):
    """任务包附录：写一集要用的东西全附在一份文件里，写手读一次就开写。每多读一个文件就多一轮，每轮都要重读整个上下文。
    lean（精简档）：圣经不带「口头禅」行、不带「照口头禅写」的要求，守则只附几行格式。"""
    P = os.path.dirname(os.path.abspath(out))
    parts = ["", "---", "", "# 附录（写这一集要用的全在这里）", ""]
    bible = _read(os.path.join(P, "bible.md"))
    if lean:
        # 口头禅列成清单，写手就每集每条用一次（1.14.0 实测 6 条口头禅每集各出现一次）：人的口气看「说话」和示例台词就够
        bible = CATCHPHRASE.sub("", bible)
    if bible:
        # 按小节摘：一个人的说话特点和示例台词常常不和名字在同一段，按空行切会把示例台词切丢
        secs = [s for s in _sections(bible) if not TONE_HEAD.match(s.strip())]
        keep = bible if len(bible) <= cap else "\n\n".join(s for s in secs if any(x in s for x in names))[:cap]
        parts += ["## 圣经：本集出场的人" + ("" if len(bible) <= cap else "（只摘了本集出场的人，别的要用再读 bible.md）"),
                  "", "示例台词只给口气，原句不进正文。" if lean else
                  "每个人照自己的「说话」「口头禅」「方言词」「不说的词」和「示例台词」写，盖住名字也要听得出是谁在说。", "",
                  keep or bible[:cap], ""]
        rows = tone_rows(bible, names)
        if rows and len(bible) > cap:  # 整份圣经都附上了，称呼表已经在里面，不再摘一遍
            parts += ["## 谁对谁怎么说（本集出场的人之间）", "", "| 谁 | 对谁 | 称呼 | 口吻 |", "|---|---|---|---|", *rows, ""]
    smap = _read(os.path.join(P, "season-map.md"))
    if smap:
        if len(smap) <= cap:
            keep = smap
        else:
            secs = re.split(r"(?m)^(?=## )", smap)
            head = secs[0] + (secs[1] if len(secs) > 1 else "")  # 标题 + 第一节全季对照表：同一元素全季一种换法，每集都要守
            seg = [b for b in _blocks(smap) if any(int(a) <= n <= int(z) for a, z in RANGE_IN_TEXT.findall(b))]
            keep = (head[:cap] + "\n\n" + "\n\n".join(seg)[:cap]).strip()
        parts += ["## 全季地图：对照表和本集所在分段", "", keep, ""]
    if os.path.exists(os.path.join(P, "approved-sample.txt")):
        import glob
        drafts = sorted(p for p in glob.glob(os.path.join(out, "draft-*.md")) if not p.endswith(f"draft-{n:03d}.md"))
        if drafts:
            sample = COMMENT.sub("", _read(drafts[0])).strip()
            parts += ["## 定稿样集（口味基准：台词长短、口音、括注写法、△ 密度照它）", "", sample[:2500], ""]
    # 只附一页守则。1.13 及以前把正文格式、去 AI 味、制作规则三份全文都附上（约 6500 字，同一条规则说三四遍）：
    # 写手每调一次工具都要重读一遍，注意力也全花在躲规则上。脚本查得出的交给 check，这里只留写的时候用得上的
    card = _read(os.path.join(SKILL_DIR, "references", "writer-card-lean.md" if lean else "writer-card.md"))
    if card:
        parts += [re.sub(r"(?m)^#", "##", card).strip(), ""]
    return parts


EXIT_STATE = re.compile(r"出口状态[ \t]*[:：][ \t]*(\S.*)")  # 不跨行：空着的「出口状态：」不能吃到下一行的「加人：」


FIX_HOW = ("照 fix 逐条用编辑工具只改报出的那几行（「第 N 行」是 draft 文件里的行号），不要整集重写：整集重写又要从头生成一遍，"
           "改一处只要几秒。只有「还没写」的拍才整段补。")


TARGETS = "targets.json"  # 和用户定下的体量：每集全文字数下限、单集时长上限。定一次存在项目里，命令没带也照查


def apply_targets(P, args, save=False):
    """命令带了 --min-total/--sec 就记下来（save 时）；没带就用项目里记着的。实测模型漏带一次，798 字就过了 check。"""
    path = os.path.join(P, TARGETS)
    t = load_sheet(path) if os.path.exists(path) else {}
    changed = False
    for key, attr in (("minTotal", "min_total"), ("sec", "sec"), ("pack", "pack")):
        v = getattr(args, attr, None)
        if v is not None and save and t.get(key) != v:
            t[key] = v
            changed = True
        elif v is None and t.get(key) is not None:
            setattr(args, attr, t[key])
    if changed:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(t, f, ensure_ascii=False, indent=1)
    return t


def has_speech(path):
    """写过台词没有：brief 先建好的空骨架只有注释槽，不算写过（注释槽里的「轮：苏和…」也长得像台词，先去掉）。"""
    return any(SPEECH.match(l) for l in COMMENT.sub("", _read(path)).splitlines())


def open_seams(out, passed):
    """同时写的批次里，相邻两集都过了 check、还没看过接缝的：[(上一集, 下一集)]。"""
    bpath, spath = os.path.join(out, "batches.json"), os.path.join(out, "seams.json")
    if not os.path.exists(bpath):
        return []
    done = set(load_sheet(spath)) if os.path.exists(spath) else set()
    pairs = []
    for b in load_sheet(bpath):
        pairs += [(a, z) for a, z in zip(b, b[1:]) if a in passed and z in passed and f"{a}|{z}" not in done]
    return sorted(set(pairs))


def _content_lines(path, n):
    body = split_episodes(COMMENT.sub("", _read(path))).get(n, "")
    return [l.strip() for l in body.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def seam_digest(out, pairs, k=6):
    """每对接缝只给计划的出口状态、上一集最后几行、下一集开头几行：看接缝不用读整集。"""
    rows = []
    for a, z in pairs:
        ex = EXIT_STATE.search(_read(episode_files(out, a)[1]))
        rows.append({"pair": f"{a}|{z}", "plannedExit": ex.group(1).strip() if ex else None,
                     "prevEnd": _content_lines(episode_files(out, a)[0], a)[-k:],
                     "nextStart": _content_lines(episode_files(out, z)[0], z)[:k]})
    return rows


TIER_TEXT = {"main": "主力模型（会话顶档）", "light": "轻量模型即可（照骨架填空）"}


def model_tier(n, sheet, eps, last_ep, attempts=0):
    """哪些集值得用主力模型：定口味的前 10 集、★小高潮、总弹簧、大结局，以及轻模型改了两版还没过的集。其余照骨架填空，轻模型够用。"""
    why = []
    if n <= 10:
        why.append("前 10 集，客户最先看")
    if eps.get(n, {}).get("climax"):
        why.append("★小高潮集")
    if (sheet.get("mainSpring") or {}).get("episode") == n:
        why.append("总弹簧集")
    if n == last_ep:
        why.append("大结局")
    if attempts >= 2:
        why.append(f"改了 {attempts} 版还没过，换主力模型重写")
    return ("main" if why else "light"), why


PACKS = ("lean", "full")


def pack_for(targets, tier, forced=None):
    """这一集的任务包和 check 走哪一档。lean（精简档）：只给目标、材料、几行格式，check 只拦抄袭线、出场、格式、字数；
    full（完整档）：逐条守则、口语示例、口播下限、单句和人数上限都在。默认主力模型的集走 lean、轻量模型的集走 full：
    那些细则是给轻模型补的（实测 flash 写 63 集的毛病），放到顶档模型上只让台词变碎变齐。
    targets.json 写 "pack": "lean" / "full" 全季统一；按轮对齐（"lock": "turn"）的项目一律 full。"""
    if (targets or {}).get("lock") == "turn":
        return "full"
    p = forced or (targets or {}).get("pack")
    return p if p in PACKS else ("lean" if tier == "main" else "full")


def cn_num(n):
    d = "零一二三四五六七八九"
    if n < 10:
        return d[n]
    if n < 100:
        t, o = divmod(n, 10)
        return (d[t] if t > 1 else "") + "十" + (d[o] if o else "")
    h, r = divmod(n, 100)
    return d[h] + "百" + ("" if not r else ("零" + d[r] if r < 10 else cn_num(r) if r >= 20 else "一" + cn_num(r)))


def _run(fn, **kw):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn(argparse.Namespace(**kw))
    try:
        return code, json.loads(buf.getvalue())
    except ValueError:
        return code, {"raw": buf.getvalue()}


# todo 里的项目内相对路径一律换成绝对路径：宿主的工作目录是每次会话的临时目录，模型拿相对路径找不到文件就开始猜。
# 前面不能是英文字母、数字、/、.、-（已经是绝对路径的一部分）；中文可以紧挨着
_REL = r"(?<![A-Za-z0-9_/.\-])"


_REL_FILES = {"bible.md": "P", "season-map.md": "P", "variant.json": "P", "lessons.md": "W", "shells.md": "W",
              "variants.json": "W", "beats-all.json": "src", "beat-sheet.json": "src", "fingerprints-all.json": "src",
              "template.json": "src", "manifest.json": "ex", "cast.json": "cast"}


def absolute_paths(text, L):
    """把 todo 里的 source/extract/、extract/、beats/ep-…、out/、delivery/、market/ 和工作区里的固定文件名换成绝对路径。"""
    ex = L["ex"].replace("\\", "/")
    subs = [(r"source/extract/", ex + "/"), (r"extract/", ex + "/"),
            (r"(beats|dialogue|raw)/", ex + r"/\1/"), (r"source/ep-", ex + "/source/ep-"),
            (r"out/", L["out"].replace("\\", "/") + "/"), (r"delivery/", L["delivery"].replace("\\", "/") + "/"),
            (r"market/", L["market"].replace("\\", "/") + "/")]
    for pat, rep in subs:
        text = re.sub(_REL + pat, rep, text)
    for name, key in _REL_FILES.items():
        base = L["cast"] if key == "cast" else os.path.join(L[key], name)
        text = re.sub(_REL + re.escape(name) + r"(?![A-Za-z0-9_])", lambda _m, b=base.replace("\\", "/"): b, text)
    return text


REL_LEFT = re.compile(_REL + r"(source/extract/|extract/|beats/|dialogue/|out/|delivery/|market/|source/ep-|"
                      + "|".join(re.escape(k) for k in _REL_FILES) + r")")


def output_violations(r):
    """next 输出的约定：todo、cmd、任务书里没有项目内相对路径；派出去的任务都带现成任务书；带任务就带 dispatch。
    测试和 DRAMA_CLONE_STRICT=1 时 say() 发现违规直接报错，脚本里改出新的漏洞当场就露出来。"""
    bad = []
    texts = [("todo", r.get("todo") or "")] + ([("cmd", r["cmd"])] if isinstance(r.get("cmd"), str) else [])
    for t in r.get("parallel") or []:
        if not t.get("prompt"):
            bad.append(f"parallel 任务没带 prompt：{json.dumps(t, ensure_ascii=False)[:80]}")
        texts.append(("prompt", t.get("prompt") or ""))
    if r.get("parallel") and not r.get("dispatch"):
        bad.append("有 parallel 却没有 dispatch")
    if isinstance(r.get("cmd"), str) and re.search(r"&&|\|\||;\s|(^|\s)#", r["cmd"]):
        bad.append(f"cmd 拼了几条命令或带注释（WorkBuddy 会拒绝）：{r['cmd'][:120]}")
    for label, text in texts:
        m = REL_LEFT.search(text)
        if m:
            bad.append(f"{label} 里有相对路径「{m.group(0)}」：…{text[max(0, m.start() - 30):m.end() + 20]}…")
        # 没填上的占位：1.13.12 之前拆骨确认的 todo 漏了 f 前缀，给模型的是字面的「{sh}」
        m = re.search(r"\{[a-z_]+\}|\$\{?[A-Za-z_]", text)
        if m:
            bad.append(f"{label} 里有没填的占位「{m.group(0)}」：…{text[max(0, m.start() - 30):m.end() + 20]}…")
    return bad


def repeat_count(P, key):
    """next 连续给出同一条 todo 的次数，记在项目目录的 .next-last.json。写不进去就当第一次。"""
    p = os.path.join(P, ".next-last.json")
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()
    try:
        with open(p, encoding="utf-8") as f:
            last = json.load(f)
    except (OSError, ValueError):
        last = {}
    n = last.get("n", 0) + 1 if last.get("h") == h else 1
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"h": h, "n": n}, f)
    except OSError:
        pass
    return n


def _field(sec, key):
    m = re.search(rf"^{key}[ \t]*[:：][ \t]*(.*)$", sec, re.M)
    return m.group(1).strip() if m else ""


def _block(sec, title):
    """「### 标题」到下一个「### 」之间。"""
    m = re.search(rf"^###\s*{title}[^\n]*\n(.*?)(?=^###\s|\Z)", sec, re.M | re.S)
    return m.group(1) if m else ""


def _items(block, key):
    """「key：」下面以 - 开头的条目。"""
    m = re.search(rf"^{key}[ \t]*[:：][^\n]*\n((?:[ \t]*[-*].*\n?)+)", block, re.M)
    return [ln for ln in (m.group(1).splitlines() if m else []) if ln.strip()]


def iterate_gaps(sec):
    """一轮迭代写到哪了、还缺什么：方向 → 拆骨 → 方案三选一 → 档位复核 → 迭代梗概和人物小传。返回 (阶段, 缺的)。"""
    if not _field(sec, "方向"):
        return "方向", []
    bone = _block(sec, "拆骨")
    gaps = []
    if not _field(bone, "核心母题"):
        gaps.append("拆骨缺「核心母题：」一行")
    k = len(HAN.findall(_field(bone, "故事梗概")))
    if not 100 <= k <= 300:
        gaps.append(f"拆骨的「故事梗概：」{k} 字，要 100-300 字，一段写完原剧主线")
    if len(_items(bone, "人物小传")) < 3:
        gaps.append("拆骨的「人物小传：」下面至少 3 行，每行「- 姓名｜身份｜经历」")
    if len(_items(bone, "关键故事点")) < 5:
        gaps.append("拆骨的「关键故事点：」下面至少 5 行，每行一个原剧的转折或卡点（带集号）")
    if gaps:
        return "拆骨", gaps
    if not _field(sec, "拆骨确认"):
        return "拆骨确认", []
    plans = re.findall(r"^###\s*方案\s*(\S+)", sec, re.M)
    for p in plans[:3] or ["1"]:
        b = _block(sec, f"方案\\s*{re.escape(p)}")
        for key in ("男主职业", "女主职业", "背景", "地点", "核心事件", "档位预判"):
            if not _field(b, key):
                gaps.append(f"方案{p} 缺「{key}：」")
        orig = [ln.split("｜")[1].strip() for ln in _items(bone, "人物小传") if ln.count("｜") >= 2]
        for key in ("男主职业", "女主职业"):
            v = _field(b, key)
            if v and any(o and (o in v or v in o) for o in orig):
                gaps.append(f"方案{p} 的「{key}：{v}」和原剧人物的身份一样，人设没换：先换职业，地点和事件跟着推")
        if len(re.findall(r"《[^》]+》", _field(b, "剧名候选"))) < 3:
            gaps.append(f"方案{p} 的「剧名候选：」要 3 个《剧名》")
    if len(plans) < 3:
        gaps.append(f"方案只有 {len(plans)} 个，要 3 个完整方案包（「### 方案1」到「### 方案3」）")
    if gaps:
        return "方案", gaps
    if not re.search(r"^选定[:：]\s*方案", sec, re.M):
        return "方案选定", []
    if not _field(sec, "档位复核"):
        return "档位复核", []
    story, people = _block(sec, "迭代梗概"), _block(sec, "迭代人物小传")
    if not re.search(r"《[^》]+》", _field(story, "迭代剧名")):
        gaps.append("迭代梗概缺「迭代剧名：《…》」")
    for key in ("时代", "地域", "方式", "核心"):
        if not re.search(rf"{key}[ \t]*[:：｜|]\s*\S", story):
            gaps.append(f"定位表缺「{key}」（时代、地域、方式、核心四行；方式写叙事方式，如倒叙、双时空、物件索引）")
    k = len(HAN.findall(_field(story, "详版梗概")))
    if not 400 <= k <= 600:
        gaps.append(f"「详版梗概：」{k} 字，要 400-600 字：开场钩子、压榨升级、核心道具、托举者、夺魁拐点、公开决裂、结局落点")
    k2 = len(HAN.findall(_field(story, "精简梗概")))
    if not 80 <= k2 <= 300:
        gaps.append(f"「精简梗概：」{k2} 字，要 300 字以内的一段，是详版的压缩，不是另写一版")
    rows = [ln for ln in story.splitlines() if ln.strip().startswith("|") and "---" not in ln][1:]
    if len(rows) < 6:
        gaps.append(f"对照表只有 {len(rows)} 行，至少 6 行：| 承重位 | 原剧 | 迭代版 |，覆盖底气、道具、背景、讲述方式、卡点、结局")
    elif not any("卡点" in r for r in rows):
        gaps.append("对照表最后要有一行「卡点」：和原剧一致，或标明改了哪几集")
    ps = [ln for ln in people.splitlines() if ln.strip().startswith(("-", "*"))]
    if len(ps) < 3 or any(ln.count("｜") + ln.count("|") < 6 for ln in ps):
        gaps.append("「### 迭代人物小传」至少 3 人，每人一行七项：姓名｜定位｜年龄｜性格｜外貌装扮｜人物描述｜出现集数")
    if gaps:
        return "梗概", gaps
    if not _field(sec, "梗概确认"):
        return "梗概确认", []
    return "立项", []


ROUND_MARK = re.compile(r"^#{2,3}\s*(方案\s*\d|拆骨|迭代梗概|迭代人物小传|第\d+轮)", re.M)


def stray_rounds(W, sh):
    """工作区里除 shells.md 以外、写着方案包或梗概标题的 md：模型自己另起的文件，next 读不到。"""
    import glob
    return sorted(os.path.basename(q) for q in glob.glob(os.path.join(W, "*.md"))
                  if os.path.abspath(q) != os.path.abspath(sh) and ROUND_MARK.search(_read(q)))


MARKET_TTL_DAYS = 7  # 榜单一周内的算新；抓不到写过 unavailable.txt 的，当天不再催


def market_ready(d):
    """出外壳前 market 目录里要有一份一周内的热播榜摘要，或者一份当天的「抓不到」说明。"""
    import glob
    import time
    now = time.time()
    if any(now - os.path.getmtime(p) < MARKET_TTL_DAYS * 86400 for p in glob.glob(os.path.join(d, "hot-*.md"))):
        return True
    u = os.path.join(d, "unavailable.txt")
    return os.path.exists(u) and now - os.path.getmtime(u) < 86400


WHO_AGENT ="你（AI）自己做，不要交给用户：照 todo 做完，马上再跑 next，一直做到下一个需要用户拍板的步骤"


WHO_USER = "停下来找用户：把要看的文件用宿主的文件卡片发给用户（WorkBuddy 用 present_files），不要只报路径；等用户拍板再继续"


VOLUME = 10  # 正文每 10 集一卷，卷首提示开新会话：上下文越攒越长，每一轮都要重读，越写越贵越慢


OUTLINE_HEAD = re.compile(r"^\s*(?:#+\s*)?第\s*(\d+)\s*集\s*[:：]?(.*)$", re.M)


def outline_file_gaps(text, lo, hi, rng=None):
    """任意一份「第N集：…」格式的集纲文档，逐集数情节字数：【钩子】【爽点】和 > 对照行不算。不到 lo 或超过 hi、没钩子、缺集的列出来。"""
    heads = list(OUTLINE_HEAD.finditer(text))
    seen, rows, thin = set(), [], []
    for i, h in enumerate(heads):
        n = int(h.group(1))
        if rng and n not in rng:
            continue
        body = text[h.end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        plot = [ln for ln in body.splitlines() if ln.strip() and not re.match(r"\s*(【钩子】|【爽点】|>)", ln)]
        # 集名行里【四字，四字】后面直接接情节的写法：标题之后的部分算情节
        head_plot = re.sub(r"^\s*【[^】]*】", "", h.group(2))
        k = len(HAN.findall(head_plot + "".join(plot)))
        gaps = []
        if n in seen:
            gaps.append("这一集出现了两次")
        seen.add(n)
        if k < lo:
            gaps.append(f"情节只有 {k} 字，不到 {lo}")
        elif k > hi:
            gaps.append(f"情节 {k} 字，超过 {hi}")
        if "【钩子】" not in body:
            gaps.append("没有【钩子】行")
        rows.append({"ep": n, "han": k})
        if gaps:
            thin.append({"ep": n, "gaps": gaps})
    for n in sorted(set(rng or []) - seen):
        thin.append({"ep": n, "gaps": ["文档里没有这一集"]})
    return rows, thin


def episode_files(out, n):
    """第 n 集的正文和实现表。新项目一集一个文件；1.3 及以前按批生成的 draft-AAA-BBB.md 也认。"""
    import glob
    one = os.path.join(out, f"draft-{n:03d}.md")
    if not os.path.exists(one):
        for p in glob.glob(os.path.join(out, "draft-*-*.md")):
            a, b = re.findall(r"(\d{3})-(\d{3})\.md$", p)[0]
            if int(a) <= n <= int(b):
                return p, p.replace("draft-", "impl-")
    return one, os.path.join(out, f"impl-{n:03d}.md")


BIO_HEAD = re.compile(r"^(#{1,3})\s*人物小传\s*$", re.M)


def bible_bios(bible):
    """bible.md 里「## 人物小传」这一节（到下一个同级或更高级标题为止），交付时原样放在剧本开头。"""
    m = BIO_HEAD.search(bible)
    if not m:
        return None
    level = len(m.group(1))
    nxt = re.search(rf"^#{{1,{level}}}\s", bible[m.end():], re.M)
    return bible[m.end(): m.end() + nxt.start() if nxt else len(bible)].strip()
