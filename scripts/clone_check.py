#!/usr/bin/env python3
"""DramaClone 检查工具：节拍表校验、节拍对齐、指纹扫描。只用标准库，不联网。

  clone_check.py source <模板.json|逐集evidence目录> --out extract/
  clone_check.py sheet <beat-sheet.json> [--manifest extract/manifest.json]
  clone_check.py align <beat-sheet.json> <集纲.md> [--min 0.85]
  clone_check.py fingerprint <beat-sheet.json> <稿件.md> [--ignore 词1,词2]
  clone_check.py voice <正文.md> [--min-total N] [--min-speech N] [--max-speech N] [--max-tics N]
  clone_check.py rules <正文.md> [--max-speakers 4] [--max-han 20] [--require-annotation]
  clone_check.py dup <新稿.md> <原剧语料.txt> [--k 8]
  clone_check.py build <extract目录> <beat-sheet.json> --out-beats beats-all.json --out-fp fingerprints-all.json
  clone_check.py gate <正文.md> --extract extract/ --sheet beats-all.json --impl 实现表.md [--pair-out 对照.md]
  clone_check.py presence <正文.md> --extract extract/ --sheet beats-all.json [--impl 实现表.md]

退出码：0 通过；1 输入错误；2 有违反项。输出为 JSON。
"""
import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import workspace  # noqa: E402
from workspace import layout, variants  # noqa: E402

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


def fingerprint_terms(sheet, manifest=None):
    terms = {}
    for fp in sheet.get("fingerprints", []):
        for t in fp.get("terms", []):
            t = t.strip()
            # 提取时模型常把「司机」「顾客」「小李」「老周」也记成指纹：普通称呼和「小/老/阿 + 姓」谁家剧里都有，不算原剧的
            generic = t in COMMON_WORDS or t in GENERIC_ROLES or (len(t) == 2 and t[0] in "小老阿" and t[1] in SURNAMES)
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


def turn_coverage(n, beats, total_turns):
    """每拍用 turns:[起,止] 认领原剧台词轮次。全部轮次都要被认领、按顺序、不重叠，丢拍就出不来。"""
    if not total_turns:
        return []
    out, nxt = [], 1
    for b in beats:
        t = b.get("turns")
        if t is None:
            continue  # 纯画面拍（没台词）可以不认领
        a, z = t
        if a != nxt:
            out.append(f"{b.get('id')}：从第 {a} 轮开始，但上一拍停在第 {nxt - 1} 轮（{'漏了' if a > nxt else '重叠了'}）")
        nxt = z + 1
    if nxt <= total_turns:
        out.append(f"第{n}集：原剧台词第 {nxt}-{total_turns} 轮没有节拍认领")
    return out


def load_manifest(path):
    return load_sheet(path) if path else None


def cmd_sheet(args):
    sheet = load_sheet(args.sheet)
    manifest = load_manifest(args.manifest)
    problems = []
    terms = fingerprint_terms(sheet, manifest)
    # EXTRACT.md 让 beats 的 roles 写原剧人名：id 和 sourceName 都认
    role_ids = {r.get("id") for r in sheet.get("roles", [])} | {r.get("sourceName") for r in sheet.get("roles", [])}
    seen = set()
    for ep in sheet.get("episodes", []):
        n = ep.get("ep")
        if n in seen:
            problems.append(f"第{n}集重复")
        seen.add(n)
        if not ep.get("beats"):
            problems.append(f"第{n}集没有节拍")
        elif len(ep["beats"]) < args.min_beats:
            problems.append(f"第{n}集只有 {len(ep['beats'])} 个节拍，至少 {args.min_beats} 个；太粗的节拍表让对齐率失去意义")
        if not (ep.get("hook") or "").strip():
            problems.append(f"第{n}集没写 hook")
        if manifest and str(n) in manifest.get("episodes", {}):
            problems += turn_coverage(n, ep.get("beats", []), manifest["episodes"][str(n)]["turns"])
        for b in ep.get("beats", []):
            bid = b.get("id", "")
            if not re.fullmatch(rf"E{n}-B\d+", bid):
                problems.append(f"{bid or '无id'}：id 应为 E{n}-B<序号>")
            fn = b.get("function", "")
            if not fn:
                problems.append(f"{bid}：缺 function")
            leaked = [t for t in terms if t in fn]
            if leaked:
                problems.append(f"{bid}：节拍功能里混进原剧专名 {leaked}")
            if b.get("payoff") not in PAYOFFS:
                problems.append(f"{bid}：payoff「{b.get('payoff')}」不在取值表")
            e = b.get("emotion")
            if not isinstance(e, int) or not -3 <= e <= 3:
                problems.append(f"{bid}：emotion 应为 -3..3 的整数")
            for r in b.get("roles", []):
                if r not in role_ids:
                    problems.append(f"{bid}：roles 里的 {r} 不在 roles 表")
        leaked_hook = [t for t in terms if t in ep.get("hook", "")]
        if leaked_hook:
            problems.append(f"第{n}集 hook 混进原剧专名 {leaked_hook}")
    for fp in sheet.get("fingerprints", []):
        if fp.get("kind") not in KINDS:
            problems.append(f"{fp.get('id')}：kind「{fp.get('kind')}」不在取值表")
    total = sheet.get("totalEpisodes")
    gaps = set(sheet.get("gaps", []))
    lo, hi = (1, total) if not args.range else map(int, args.range.split("-"))
    if isinstance(total, int):
        missing = [i for i in range(lo, min(hi, total) + 1) if i not in seen and i not in gaps]
        if missing:
            problems.append(f"既不在 episodes 也不在 gaps 的集：{missing}")
    if manifest:
        real_gaps = set(manifest.get("gaps", []))
        fake = sorted(gaps - real_gaps)
        if fake:
            problems.append(f"这些集原剧有数据，却被标成缺集：{fake}。没提取的集不能塞进 gaps")
        unmarked = sorted(g for g in real_gaps - gaps - seen if lo <= g <= hi)
        if unmarked:
            problems.append(f"原剧确实缺的集没标进 gaps：{unmarked}")
        bogus = sorted(seen & real_gaps)
        if bogus:
            problems.append(f"原剧没有数据的集却写了节拍（脑补）：{bogus}")
    elif not sheet.get("builtFrom"):
        problems.append("没给 --manifest，也不是 build 合成的节拍表，gaps 和节拍来源都核不了")
    report = {"episodes": len(seen), "beats": sum(len(e.get("beats", [])) for e in sheet.get("episodes", [])),
              "gaps": sorted(gaps), "fingerprintTerms": len(terms), "problems": problems,
              "passed": not problems}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not problems else 2


def cmd_align(args):
    sheet = load_sheet(args.sheet)
    with open(args.draft, encoding="utf-8") as f:
        eps = split_episodes(f.read())
    src = {e["ep"]: [b["id"] for b in e.get("beats", [])] for e in sheet.get("episodes", [])}
    per_ep, all_used, used_by_ep, problems = [], {}, {}, []
    for n in sorted(eps):
        m = BEAT_LINE.search(eps[n])
        used = used_by_ep[n] = BEAT_ID.findall(m.group(1)) if m else []
        added = bool(m and "新增" in m.group(1))
        if not m:
            problems.append(f"第{n}集缺「对标节拍」行")
        for b in used:
            all_used.setdefault(b, []).append(n)
        expected = src.get(n, [])
        covered = [b for b in expected if b in used]
        foreign = [b for b in used if b not in expected]
        per_ep.append({"ep": n, "expected": len(expected), "covered": len(covered),
                       "missing": [b for b in expected if b not in used],
                       "fromOtherEpisodes": foreign, "added": added})
    in_range = [n for n in src if n in eps]
    exp_total = sum(len(src[n]) for n in in_range)
    cov_total = sum(p["covered"] for p in per_ep)
    rate = cov_total / exp_total if exp_total else None
    order = [int(b.split("-")[0][1:]) for n in sorted(eps) for b in used_by_ep[n]]
    out_of_order = sum(1 for a, b in zip(order, order[1:]) if b < a)
    dup = {b: ns for b, ns in all_used.items() if len(ns) > 1}
    unknown = sorted(b for b in all_used if not any(b in v for v in src.values()))
    if unknown:
        problems.append(f"节拍表里不存在的 id：{unknown}")
    if rate is not None and rate < args.min:
        problems.append(f"对齐率 {rate:.0%} 低于 {args.min:.0%}")
    report = {"episodesChecked": sorted(eps), "alignmentRate": round(rate, 3) if rate is not None else None,
              "outOfOrderSteps": out_of_order, "reusedBeats": dup, "perEpisode": per_ep,
              "problems": problems, "passed": not problems}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not problems else 2


def cmd_fingerprint(args):
    sheet = load_sheet(args.sheet)
    with open(args.draft, encoding="utf-8") as f:
        text = COMMENT.sub("", f.read())
    ignore = {t for t in (args.ignore or "").split(",") if t}
    eps = split_episodes(text) or {0: text}
    first = EP_HEAD.search(text)
    if first and first.start() > 0:
        eps[0] = text[:first.start()]  # 人物小传等集前内容也要扫
    terms = fingerprint_terms(sheet, load_manifest(args.manifest))
    hits = []
    for term, fid in terms.items():
        if term in ignore:
            continue
        for n, body in eps.items():
            for m in re.finditer(re.escape(term), body):
                s = max(0, m.start() - 12)
                hits.append({"term": term, "fingerprint": fid, "ep": n,
                             "context": body[s:m.end() + 12].replace("\n", " ")})
    report = {"terms": len(set(terms) - ignore), "hits": hits,
              "ignored": sorted(ignore), "passed": not hits}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not hits else 2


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


def pick_shapes(shapes, text, k=4):
    """和这一集节拍、原剧语气对得上的形状，命中的 tag 越多越先选，同一场景类型只选一条。"""
    # 命中一样多时，带名剧原话的先选：真人说过的比自编的更有说服力
    scored = sorted((-sum(text.count(t) for t in s.get("tags", [])), not s.get("refs"), i) for i, s in enumerate(shapes))
    got, scenes = [], set()
    for neg, _, i in scored:
        c = -neg
        s = shapes[i]
        if c and s.get("scene") not in scenes:
            got.append(s)
            scenes.add(s.get("scene"))
        if len(got) >= k:
            break
    return got


def cmd_library(args):
    """校验口语形状库的格式。"""
    shapes = load_shapes(*([args.workspace] if args.workspace else []))
    problems, ids = [], set()
    for s in shapes:
        sid = s.get("id")
        if not sid or sid in ids:
            problems.append(f"id 空或重复：{sid}")
        ids.add(sid)
        for k in ("scene", "technique", "note"):
            if not s.get(k):
                problems.append(f"{sid}：缺 {k}")
        if not s.get("tags"):
            problems.append(f"{sid}：缺 tags")
        ex = s.get("example") or []
        refs = s.get("refs") or []
        if not ex and not refs:
            problems.append(f"{sid}：example 和 refs 至少要有一个")
        if ex and (not 2 <= len(ex) <= 5 or any(len(x) != 2 for x in ex)):
            problems.append(f"{sid}：example 要 2-5 轮，每轮 [说话人, 台词]")
        for r in refs:
            if not (r.get("work") and r.get("url") and r.get("lines")) or any(len(x) != 2 for x in r["lines"]):
                problems.append(f"{sid}：refs 每条要有 work、url、lines（[说话人, 原台词]）")
            elif len(r["lines"]) > 4:
                problems.append(f"{sid}：refs 只收短的，最多 4 轮：{r['work']}")
        for who, line in (x for x in ex if len(x) == 2):
            if len(HAN.findall(line)) > 20:
                problems.append(f"{sid}：例句超过 20 字：{line}")
            if any(t in line for t in AI_TICS_ANY):
                problems.append(f"{sid}：例句有 AI 腔：{line}")
    from collections import Counter
    print(json.dumps({"shapes": len(shapes), "scenes": dict(Counter(s.get("scene") for s in shapes)),
                      "problems": problems, "passed": not problems}, ensure_ascii=False, indent=1))
    return 0 if not problems else 2


REF_K = 6


def ref_hits(lines, k=REF_K):
    """台词里和口语库名剧原话连续 k 字相同的地方：[(行号, 出处, 片段)]。"""
    grams = {}
    for s in load_shapes():
        for r in s.get("refs") or []:
            for _, x in r.get("lines", []):
                h = "".join(HAN.findall(x))
                for i in range(len(h) - k + 1):
                    grams.setdefault(h[i:i + k], r["work"])
    hits = []
    for ln, l in enumerate(lines, 1):
        m = SPEECH.match(l)
        if not m:
            continue
        h = "".join(HAN.findall(m.group(3)))
        for i in range(len(h) - k + 1):
            if h[i:i + k] in grams:
                hits.append((ln, grams[h[i:i + k]], h[i:i + k]))
                break
    return hits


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


def counter_examples(P, out_dir, cap=12):
    """反例：用户圈出来的（变体目录 反例.md）在前，check 拦下过的按类型各取最近几条。"""
    user = [l.strip()[1:].strip() for l in _read(os.path.join(P, "反例.md")).splitlines() if l.strip().startswith(("-", "*"))]
    rows = [json.loads(l) for l in _read(os.path.join(out_dir, REJECTED)).splitlines() if l.strip()]
    by = {}
    for r in reversed(rows):
        by.setdefault(r["kind"], [])
        if len(by[r["kind"]]) < 3:
            by[r["kind"]].append(r)
    auto = [f"{r['text']}（{r['kind']}）" for v in by.values() for r in v]
    return (user + auto)[:cap]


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


def cmd_voice(args):
    with open(args.draft, encoding="utf-8") as f:
        raw = f.read()
    eps = split_episodes(raw)
    if not eps:
        print(json.dumps({"error": "没找到 `# 第N集` 标题，按集统计不了"}, ensure_ascii=False))
        return 1
    rows = [episode_stats(n, eps[n], one_turn_mode(args.draft, raw)) for n in sorted(eps)]
    gated = any(v is not None for v in (args.min_total, args.min_speech, args.max_speech, args.max_tics, args.max_run))
    fails = []
    for r in rows:
        why = []
        if args.min_total is not None and r["totalHan"] < args.min_total:
            why.append(f"全文 {r['totalHan']} < {args.min_total}")
        if args.min_speech is not None and r["speechHan"] < args.min_speech:
            why.append(f"口播 {r['speechHan']} < {args.min_speech}")
        if args.max_speech is not None and r["speechHan"] > args.max_speech:
            why.append(f"口播 {r['speechHan']} > {args.max_speech}")
        if args.max_tics is not None and len(r["aiTics"]) > args.max_tics:
            why.append(f"AI 腔 {len(r['aiTics'])} 处")
        if args.max_run is not None and r["maxSameSpeakerRun"] > args.max_run:
            why.append(f"同一人连说 {r['maxSameSpeakerRun']} 行，中间没人接话（上限 {args.max_run}）：让对方插一句、打断他，或者删掉几行")
        # 占位写法不看阈值，任何时候都算没写完
        why += [f"用「{t}」代替正文，把这段戏写出来：{l}" for t, l in r["placeholders"]]
        if why:
            fails.append({"ep": r["ep"], "why": why})
    totals = [r["totalHan"] for r in rows]
    report = {"episodes": rows,
              "summary": {"count": len(rows), "totalHanMin": min(totals), "totalHanMax": max(totals),
                          "totalHanMedian": sorted(totals)[len(totals) // 2],
                          "placeholderEps": [r["ep"] for r in rows if r["placeholders"]]},
              "failed": fails}
    if gated or fails:
        report["passed"] = not fails
    else:
        report["note"] = "没给阈值，只统计；交付前用 --min-total 等参数把体量目标变成闸门"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if fails else 0


def cmd_dup(args):
    """字面查重：新稿里与原剧语料连续 k 个汉字相同的片段，逐条列出。只统计，不判过不过。"""
    with open(args.source, encoding="utf-8") as f:
        src = "".join(re.findall(r"[\u4e00-\u9fff]", f.read()))
    grams = {src[i:i + args.k] for i in range(len(src) - args.k + 1)}
    hits, covered, total = [], 0, 0
    with open(args.draft, encoding="utf-8") as f:
        for ln, line in enumerate(f, 1):
            if COMMENT.match(line):
                continue
            han = "".join(re.findall(r"[\u4e00-\u9fff]", line))
            total += len(han)
            mark = [False] * len(han)
            for i in range(len(han) - args.k + 1):
                g = han[i:i + args.k]
                if g in grams:
                    hits.append({"line": ln, "ngram": g})
                    for j in range(i, i + args.k):
                        mark[j] = True
            covered += sum(mark)
    print(json.dumps({"k": args.k, "hitCount": len(hits), "newHanChars": total,
                      "coveredRatio": round(covered / total, 4) if total else 0,
                      "hits": hits[:200], "note": "日常口语撞上可以留；原剧有辨识度的句子或成段逐句对上要改"},
                     ensure_ascii=False, indent=2))
    return 0


VISUAL_TERMS = ["画左", "画右", "画面", "镜头", "特写", "近景", "中景", "远景", "全景", "俯拍", "仰拍", "航拍",
                "推近", "拉远", "拉高", "摇镜", "机位", "景别", "分镜", "定格", "淡出", "淡入", "白化", "花字"]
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


def cmd_rules(args):
    """客户制作规则：每场说话人数、单句汉字数；括注只在 --require-annotation 时判。"""
    with open(args.draft, encoding="utf-8") as f:
        raw = f.read()
    lines = [l if not COMMENT.match(l) else "" for l in raw.splitlines()]
    # 一轮一行的稿子交付时按标点拆行，这里只看每个小句：两个标点之间超过上限的才拆不开
    by_clause = getattr(args, "splittable", False) or one_turn_mode(args.draft, raw)
    scene, speakers, over, long_, nop = None, {}, [], [], []
    same, prev_place = [], None
    visual, look, fmt, generic = [], [], [], {}
    in_eps = False
    for i, l in enumerate(lines, 1):
        st = l.strip()
        if EP_HEAD.match(l):
            in_eps = True
        desc = st.startswith("△") or st.startswith("人物") or not in_eps  # 动作行、人物行、集前的人物小传
        paren = "".join(re.findall(r"（[^）]*）", st))
        zone = st if desc else paren
        visual += [{"line": i, "term": t, "text": st[:40]} for t in VISUAL_TERMS if t in zone][:1]
        look += ([{"line": i, "term": t, "text": st[:40]} for t in LOOK_TERMS if look_in(t, zone)]
                 + [{"line": i, "term": w.group(1), "text": st[:40]} for w in [WEAR_RE.search(zone)] if w])[:1]
        if in_eps and st and not STD_LINE.match(st) and not SPEECH.match(st):
            fmt.append({"line": i, "text": st[:40]})
        elif in_eps and re.search(r"\[原E|【钩子】", st):
            fmt.append({"line": i, "text": st[:40]})
        if EP_HEAD.match(l):
            prev_place = None
        if l.startswith("场"):
            scene = l.split()[0]
            speakers[scene] = set()
            # 地点和日夜内外都没变的相邻两场，是一场被切碎了（实测一拍一场：同一个包厢切成四场）
            place = scene_place(st)
            if place and prev_place and same_place(place, prev_place[1]):
                same.append({"line": i, "scene": scene, "prev": prev_place[0]})
            prev_place = (scene, place) if place else None
            continue
        m = SPEECH.match(l)
        if not (m and scene):
            continue
        speakers[scene].add(m.group(1))
        if GENERIC_SPEAKER.match(m.group(1).strip()):
            generic.setdefault(m.group(1).strip(), i)
        han = max((len(HAN.findall(c)) for c in split_clauses(m.group(3))), default=0) if by_clause \
            else len(re.findall(r"[\u4e00-\u9fff]", m.group(3)))
        if han > args.max_han:
            long_.append({"line": i, "speaker": m.group(1), "han": han, "clause": by_clause})
        if not m.group(2):
            nop.append({"line": i, "text": l[:30]})
    over = [{"scene": k, "speakers": sorted(v)} for k, v in speakers.items() if len(v) > args.max_speakers]
    report = {"tooManySpeakers": over, "tooLong": long_, "noAnnotation": nop,
              "visual": visual, "appearance": look, "format": fmt,
              "genericNames": [{"name": k, "line": v} for k, v in generic.items()], "sameScene": same,
              "passed": not (over or long_ or (nop and args.require_annotation) or visual or look or fmt or generic or same)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 2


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
        spoken.add(who)
        if OFFSCREEN.search(m.group(2) or ""):
            continue
        if cast and who not in cast:
            problems.append(f"{scene} {who} 开口了，但不在本场「人物：」里：补进人物行，或改成画外音")
        if who in gone:
            problems.append(f"{scene} {who} 已经离场（{gone[who]}），后面又开口：先写他回来，或删掉这句")
    return problems, spoken


def cmd_presence(args):
    """出场逻辑闸门：场内在场一致；每集出场对得上原剧名册，名册外的人要在实现表写「加人：名字 — 理由」；
    离场的人回来要写「回归：名字 — 怎么回来的」。"""
    sheet = load_sheet(args.sheet)
    with open(args.draft, encoding="utf-8") as f:
        draft = split_episodes(f.read())
    impl = {}
    if args.impl:
        import glob
        # 前面批次的实现表里写过的离场/回归也要算，同目录的 impl-*.md 一起读
        for p in sorted(set(glob.glob(os.path.join(os.path.dirname(args.impl) or ".", "impl-*.md"))) | {args.impl}):
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    for n, body in split_episodes(f.read()).items():
                        impl[n] = impl.get(n, "") + "\n" + body
    roster, events = presence_model(args.extract, sheet, impl, cast_file(args))
    problems = []
    for n in sorted(draft):
        scene_problems, here = scan_scenes(draft[n])
        problems += [f"第{n}集 {p}" for p in scene_problems]
        decls = _decls(impl.get(n, ""))
        added = {d["who"]: d["why"] for d in decls if d["kind"] == "加人"}
        problems += [f"第{n}集实现表「{d['kind']}：{d['who']}」没写理由" for d in decls if not d["why"]]
        if roster.get(n):
            for who in sorted(here - roster[n] - set(added)):
                problems.append(f"第{n}集 {who} 出场了，原剧这集没有对应的人：要留就在实现表写「加人：{who} — 理由」，否则删掉")
        for who, (since, why) in sorted(gone_before(events, n).items()):
            if who in here:
                problems.append(f"第{n}集 {who} 第{since}集已离场（{why}），这集又出场：实现表写「回归：{who} — 怎么回来的」，或删掉")
    report = {"problems": problems, "passed": not problems,
              "rosterMissing": not any(roster.values()),
              "note": "名册来自 manifest 的说话人和剧情提到的人、节拍的 roles/onScreen，经 cast.json 换成新剧名"}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if not problems else 2


GENERIC_ROLES = set("""中年妇女 二叔 二舅妈 兄长 劝架妇女 受伤青年 同伙 同伴青年 后妈 继母 商人 壮汉 外婆 外公 大叔 大夫
大婶 大舅妈 女店员 女村民 女职员 妹妹 弟弟 哥哥 姐姐 师傅 干部 年轻女子 年长女子 店主 店员 少年 少女 支书 村民 村长
母亲 父亲 老人 老者 青年 经理 门卫 舅舅 舅妈 姥姥 大舅 二舅 表哥 表弟 儿媳 线人 领袖 奶奶 爷爷""".split())


def cmd_build(args):
    """把逐集提取的 beats/ep-NNN.json 合成全季节拍表和指纹表，过滤泛称和过短的词。"""
    import glob
    import os
    # beat-sheet.json 只是可选的补充（手标的角色、指纹）：没有就当空的，不让模型手写一份 JSON 才能往下走
    base = load_sheet(args.base) if os.path.exists(args.base) else {"source": os.path.basename(os.path.dirname(os.path.dirname(args.extract)))}
    eps = {e["ep"]: e for e in base.get("episodes", [])}
    fps = list(base.get("fingerprints", []))
    names = {r["sourceName"] for r in base.get("roles", []) if r.get("sourceName")}
    handwritten = sorted(eps)
    eps = {}  # 节拍只认逐集提取文件；beat-sheet.json 里手写的 episodes 不进全季表
    sources = []
    for p in sorted(glob.glob(os.path.join(args.extract, "beats", "ep-*.json"))):
        j = load_sheet(p)
        n = j["ep"]
        with open(p, "rb") as f:
            sources.append({"file": os.path.basename(p), "sha1": hashlib.sha1(f.read()).hexdigest()[:12]})
        eps[n] = {"ep": n, "beats": j["beats"], "hook": j.get("hook", ""), "climax": bool(j.get("climax")),
                  "onScreen": j.get("onScreen", []), "exits": j.get("exits", []), "returns": j.get("returns", [])}
        render_dialogue_map(args.extract, n, j)
        terms = [t for t in j.get("fingerprints", []) if isinstance(t, str) and 4 <= len(t) <= 30]
        fps.append({"id": f"F-E{n}", "kind": "其他", "episodes": [n], "terms": terms})
        for c in j.get("newCharacters", []):
            s = (c if isinstance(c, str) else c.get("sourceName") or "").strip()
            if 2 <= len(s) <= 4 and s not in GENERIC_ROLES and re.fullmatch(r"[\u4e00-\u9fff]+", s):
                names.add(s)
    if not eps:
        print(json.dumps({"error": f"{args.extract}/beats/ 下没有 ep-*.json，先逐集提取"}, ensure_ascii=False))
        return 1
    mpath = os.path.join(args.extract, "manifest.json")
    manifest = load_sheet(mpath) if os.path.exists(mpath) else {}
    names |= set(manifest.get("names", []))
    fps.append({"id": "F-NAMES", "kind": "人名", "terms": sorted(names)})
    total = manifest.get("total") or base.get("totalEpisodes") or max(eps)
    gaps = manifest.get("gaps", base.get("gaps", []))
    # 角色表：手标的 roles 优先，beats 里出现、没标过的原剧人名自动补进来（以前要模型手写 beat-sheet.json 才有）
    roles = list(base.get("roles", []))
    known = {r.get("id") for r in roles} | {r.get("sourceName") for r in roles}
    for e in (eps[k] for k in sorted(eps)):
        for b in e["beats"]:
            for nm in b.get("roles", []):
                if isinstance(nm, str) and nm and nm not in known:
                    roles.append({"id": nm, "sourceName": nm})
                    known.add(nm)
    out = {"source": base.get("source"), "totalEpisodes": total, "roles": roles,
           "episodes": [eps[k] for k in sorted(eps)], "gaps": gaps, "fingerprints": fps,
           "builtFrom": sources}
    with open(args.out_beats, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open(args.out_fp, "w", encoding="utf-8") as f:
        json.dump({"fingerprints": fps, "roles": [], "episodes": []}, f, ensure_ascii=False, indent=1)
    present = set(manifest.get("present", []))
    print(json.dumps({"episodes": len(eps), "beats": sum(len(e["beats"]) for e in eps.values()),
                      "names": len(names), "ignoredHandwritten": handwritten,
                      "notExtractedYet": sorted(present - set(eps)) if present else None},
                     ensure_ascii=False))
    return 0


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
        t = b.get("turns")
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


def cmd_stash(args):
    """把 get_deconstruction_template 的窗口结果原样收进 raw/。不给文件就自己去宿主存工具输出的目录里找最近取到的这部剧的窗口：
    模型不用记路径、不读内容、不重写。"""
    import glob
    import time
    src = os.path.dirname(os.path.dirname(os.path.abspath(args.raw)))  # raw 在 source/extract/raw
    tp = os.path.join(src, "template.json")
    t = load_sheet(tp) if os.path.exists(tp) else {}
    title = (t.get("title") or "").strip("《》")
    files = args.files or [q for pat in TOOL_RESULTS for q in glob.glob(os.path.expanduser(pat))
                           if time.time() - os.path.getmtime(q) < 86400 and os.path.getsize(q) > 2000]
    os.makedirs(args.raw, exist_ok=True)
    got, bad, other = [], [], set()
    for q in sorted(files, key=os.path.getmtime):
        try:
            with open(q, encoding="utf-8") as f:
                j = json.load(f)
        except (OSError, ValueError) as e:
            if args.files:
                bad.append({"file": q, "error": f"读不成 JSON（{type(e).__name__}）"})
            continue
        # WorkBuddy 有时把结果存成 *-render.txt：{"content": "<整段 JSON 字符串>"}，要拆一层（51-52 窗口就这样漏过）
        if isinstance(j, dict) and isinstance(j.get("content"), str) and len(j) == 1:
            try:
                j = json.loads(j["content"])
            except ValueError:
                continue
        lst = _find_episode_list(j)
        name = (_find_key(j, "title") or "").strip("《》")
        # 模板标题常带后缀（「《奈何妖妃有点萌》全」），精确比对会把这部剧自己的窗口悄悄跳过：互相包含就算同一部
        a, b = safe_title(name), safe_title(title)
        if not lst or (a and b and a not in b and b not in a):
            if args.files:
                bad.append({"file": q, "error": "不是这部剧的窗口，或者里面没有 rawMd（取窗口时 include 要带 rawMd）"})
            elif lst and name:
                other.add(name)
            continue
        eps = _window_eps(j)
        dst = os.path.join(args.raw, f"win-{eps[0]:03d}-{eps[-1]:03d}.json")
        with open(dst, "w", encoding="utf-8") as f:
            json.dump(j, f, ensure_ascii=False)
        got.append(f"{eps[0]}-{eps[-1]}")
        total = _find_key(j, "episodesTotal")
        if total and not t.get("episodesTotal"):
            t["episodesTotal"] = int(total)
        tpl = _find_key(j, "template")
        if isinstance(tpl, dict) and tpl.get("id") and not t.get("templateId"):
            t["templateId"] = tpl["id"]
            if tpl.get("visibility") in ("official", "personal") and not t.get("library"):
                t["library"] = tpl["visibility"]
    if t:
        with open(tp, "w", encoding="utf-8") as f:
            json.dump(t, f, ensure_ascii=False, indent=1)
    total, have, miss = pull_state(src)
    me = os.path.abspath(__file__)
    nxt = (f"接着取这几个窗口：{'、'.join(miss[:9])}（get_deconstruction_template，episode_from/episode_to 照这个，include 带 rawMd 和 outlineMd），"
           f"取完再跑一次 `python3 {me} stash --raw {args.raw}`，不用给路径。不要用 Write 手抄 rawMd。" if miss else
           "窗口齐了，马上跑 next。" if total else "还不知道总集数：先取一个窗口再跑 stash。")
    res = {"saved": sorted(set(got)), "failed": bad, "episodesTotal": total, "rawEpisodes": len(have),
           "missingWindows": miss, "next": nxt}
    if other and not got:
        # 什么都没收到时说清楚跳过了谁：之前只回 saved: []，模型就反复重跑 stash、重跑 init
        res["skipped"] = (f"找到别的剧的窗口：{'、'.join(sorted(other)[:5])}，和工作区的《{title}》对不上，没收。"
                          "是同一部就把用户确认的剧名告诉用户，停下来；不要反复重跑 stash 或 init。")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if (got or have) and not bad else 2


def safe_title(x):
    return re.sub(r"[\s《》，,。！!？?：:]", "", x)


def cmd_source(args):
    """把拉片模板（整份 JSON 或逐集 evidence 目录）落成逐集原文和清单。确定性的活由脚本做，模型不必通读几十万字。"""
    import glob
    items, total = [], None
    if os.path.isdir(args.input):
        for p in sorted(glob.glob(os.path.join(args.input, "*.json"))):
            j = load_sheet(p)
            total = total or _find_key(j, "episodesTotal") or _find_key(j, "totalEpisodes")
            window = _find_episode_list(j)
            if window:  # 分集窗口：一个文件装多集
                items.extend(window)
                continue
            ep = _find_key(j, "episodeIndex") or int(re.findall(r"\d+", os.path.basename(p))[-1])
            items.append({"episodeIndex": ep, "rawMd": _find_key(j, "rawMd") or "",
                          "outlineMd": _find_key(j, "episodeOutlineMd") or _find_key(j, "outlineMd") or ""})
    else:
        j = load_sheet(args.input)
        items = _find_episode_list(j) or []
        total = _find_key(j, "episodesTotal") or _find_key(j, "totalEpisodes")
    if not items:
        print(json.dumps({"error": "没找到逐集数据（带 rawMd 的列表）"}, ensure_ascii=False))
        return 1
    os.makedirs(os.path.join(args.out, "source"), exist_ok=True)
    eps, names, corpus, texts = {}, set(), [], {}
    for it in items:
        n = int(it["episodeIndex"])
        raw, outline = it.get("rawMd") or "", it.get("outlineMd") or ""
        if not raw.strip() and not outline.strip():
            continue
        info = parse_episode(raw, outline)
        for t in info["turns"]:
            sp = t["speaker"]
            for nm in [PAREN_NAME.sub("", sp).strip()] + re.findall(r"[（(]([\u4e00-\u9fff]{2,4})[）)]", sp):
                if is_proper_name(nm):
                    names.add(nm)
        body = [outline.strip(), "", "## 台词（按顺序）"]
        body += [f"{t['speaker']}｜{t['state']}｜{t['line']}" for t in info["turns"]]  # 说话人本身可能带括号，用｜分隔
        story = raw.split("## Visible Text")[0]
        body += ["", "## Storyline", story.strip()]
        with open(os.path.join(args.out, "source", f"ep-{n:03d}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(body))
        corpus.append("\n".join(t["line"] for t in info["turns"]) + "\n" + story)
        texts[n] = outline + "\n" + story
        eps[n] = {"durationSec": info["durationSec"], "turns": len(info["turns"]),
                  "speechHan": info["speechHan"], "hookSrc": info["hookSrc"],
                  "speakers": sorted({t["speaker"] for t in info["turns"]})}
    for n, text in texts.items():  # 剧情里提到、但这集不说话的人，也算在场
        eps[n]["mentioned"] = sorted(nm for nm in names if nm in text)
    total = total or max(eps)
    manifest = {"total": total, "present": sorted(eps), "gaps": [i for i in range(1, total + 1) if i not in eps],
                "names": sorted(names), "episodes": {str(k): eps[k] for k in sorted(eps)}}
    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    with open(os.path.join(args.out, "corpus.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(corpus))
    noturns = [k for k in eps if not eps[k]["turns"]]
    nohook = [k for k in eps if not eps[k]["hookSrc"]]
    print(json.dumps({"warning": f"原剧 {total} 集，超过 70 集上限：裂变时要合并压缩，或换一部" if total > 70 else None,
                      "total": total, "present": len(eps), "gaps": manifest["gaps"], "names": manifest["names"],
                      "noTranscript": noturns, "noHook": nohook,
                      "files": ["manifest.json", "corpus.txt", "source/ep-NNN.txt"],
                      "next": "马上跑 next，不停下来问用户"}, ensure_ascii=False, indent=2))
    return 0


IMPL_HOOK_SRC = re.compile(r"原剧钩子[ \t]*[:：][ \t]*(\S.*)")  # 不跨行：空着的「新剧钩子：」不能吃到下一行
IMPL_HOOK_NEW = re.compile(r"新剧钩子[ \t]*[:：][ \t]*(\S.*)")


def _norm(t):
    return "".join(HAN.findall(t))


def cmd_gate(args):
    """写正文前后的闸门：前置产物齐不齐、体量够不够原剧、钩子有没有照原剧对位。过不了就不交付。"""
    manifest = load_sheet(os.path.join(args.extract, "manifest.json"))
    sheet = load_sheet(args.sheet)
    with open(args.draft, encoding="utf-8") as f:
        draft = split_episodes(f.read())
    impl = {}
    if args.impl:
        with open(args.impl, encoding="utf-8") as f:
            impl = split_episodes(f.read())
    problems, rows, pair = [], [], []
    if not sheet.get("builtFrom"):
        problems.append("节拍表不是 build 合成的（缺 builtFrom）。手写的节拍表不算数，先逐集提取再 build")
    sheet_eps = {e["ep"]: e for e in sheet.get("episodes", [])}
    for n in sorted(draft):
        src = manifest["episodes"].get(str(n))
        if not src:
            problems.append(f"第{n}集：原剧这一集没有数据（缺集），不能按对位写")
            continue
        need = [f"source/ep-{n:03d}.txt", f"beats/ep-{n:03d}.json", f"dialogue/ep-{n:03d}.md"]
        lacking = [x for x in need if not os.path.exists(os.path.join(args.extract, x))
                   or os.path.getsize(os.path.join(args.extract, x)) < 50]
        if lacking:
            problems.append(f"第{n}集缺前置产物：{lacking}")
        nb = len(sheet_eps.get(n, {}).get("beats", []))
        dpath = os.path.join(args.extract, f"dialogue/ep-{n:03d}.md")
        if os.path.exists(dpath):
            with open(dpath, encoding="utf-8") as f:
                drows = [l for l in f if re.match(r"\|\s*B\d+", l)]
            if len(drows) < nb:
                problems.append(f"第{n}集：台词结构图只有 {len(drows)} 拍，节拍表有 {nb} 拍")
        st = episode_stats(n, draft[n])
        line_ratio = st["speechLines"] / src["turns"] if src["turns"] else None
        han_ratio = st["speechHan"] / src["speechHan"] if src["speechHan"] else None
        if line_ratio is not None and line_ratio < args.min_line_ratio:
            problems.append(f"第{n}集：台词 {st['speechLines']} 行，原剧 {src['turns']} 轮，"
                            f"不到 {args.min_line_ratio:.0%}，多半丢了拍")
        if han_ratio is not None and han_ratio < args.min_speech_ratio:
            problems.append(f"第{n}集：口播 {st['speechHan']} 字，原剧 {src['speechHan']} 字，"
                            f"不到 {args.min_speech_ratio:.0%}")
        if han_ratio is not None and han_ratio > args.max_speech_ratio:
            problems.append(f"第{n}集：口播 {st['speechHan']} 字，原剧 {src['speechHan']} 字，"
                            f"超过 {args.max_speech_ratio:.0%}，时长会比原剧长出一截，删短")
        hook_ok = None
        if impl:
            body = impl.get(n, "")
            hs, hn = IMPL_HOOK_SRC.search(body), IMPL_HOOK_NEW.search(body)
            if not hs or not hn:
                problems.append(f"第{n}集实现表缺「原剧钩子：」或「新剧钩子：」行")
            elif src["hookSrc"] and _norm(hs.group(1))[:12] not in _norm(src["hookSrc"]):
                problems.append(f"第{n}集实现表里的原剧钩子和原剧不符，照 manifest 抄：{src['hookSrc'][:40]}")
            else:
                hook_ok = True
        rows.append({"ep": n, "srcTurns": src["turns"], "newLines": st["speechLines"],
                     "srcSpeechHan": src["speechHan"], "newSpeechHan": st["speechHan"],
                     "lineRatio": round(line_ratio, 2) if line_ratio else None,
                     "speechRatio": round(han_ratio, 2) if han_ratio else None, "hookRecorded": hook_ok})
        if args.pair_out:
            with open(os.path.join(args.extract, f"source/ep-{n:03d}.txt"), encoding="utf-8") as f:
                src_lines = [l.rstrip() for l in f.read().split("## 台词（按顺序）")[-1].split("## Storyline")[0].splitlines() if l.strip()]
            new_lines = [l.rstrip() for l in draft[n].splitlines() if SPEECH.match(l)]
            hn = IMPL_HOOK_NEW.search(impl.get(n, "")) if impl else None
            pair.append(f"## 第{n}集\n\n原剧钩子：{src['hookSrc']}\n新剧钩子：{hn.group(1) if hn else '（实现表没写）'}\n")
            pair.append("| # | 原剧（说话人 · 语气 · 台词） | 新剧 |\n|---|---|---|")
            for i in range(max(len(src_lines), len(new_lines))):
                a = src_lines[i] if i < len(src_lines) else ""
                b = new_lines[i] if i < len(new_lines) else ""
                pair.append(f"| {i + 1} | {a.replace('|', '/')} | {b.replace('|', '/')} |")
            pair.append("")
    if args.pair_out:
        with open(args.pair_out, "w", encoding="utf-8") as f:
            f.write("# 原剧 / 新剧 逐句对照（人审用：看每一轮的作用和人味对不对得上，不看字面）\n\n" + "\n".join(pair))
    report = {"episodes": rows, "problems": problems, "passed": not problems,
              "pairOut": args.pair_out,
              "note": "gate 只管结构和数量；钩子的意思像不像、台词有没有人味，要人看 pairOut 对照表"}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not problems else 2



def parse_range(r):
    a, _, b = r.partition("-")
    return list(range(int(a), int(b or a) + 1))


def cmd_scaffold(args):
    """给一段集数生成预填好的提取骨架：原剧钩子、时长、台词轮数、按轮次切好的节拍槽。模型只填空，不从零写。"""
    manifest = load_sheet(os.path.join(args.extract, "manifest.json"))
    os.makedirs(os.path.join(args.extract, "beats"), exist_ok=True)
    made, skipped = [], []
    for n in parse_range(args.range):
        src = manifest["episodes"].get(str(n))
        if not src:
            skipped.append(n)
            continue
        path = os.path.join(args.extract, "beats", f"ep-{n:03d}.json")
        if os.path.exists(path) and not args.force:
            skipped.append(n)
            continue
        k = max(4, min(8, round(src["turns"] / 3.5) or 4))
        cuts = [round(i * src["turns"] / k) for i in range(k + 1)]
        beats = []
        for i in range(k):
            a, z = cuts[i] + 1, cuts[i + 1]
            beats.append({"id": f"E{n}-B{i + 1}", "turns": [a, z] if z >= a else None,
                          "function": "", "roles": [], "emotion": 0, "payoff": "无",
                          "craft": "本拍每一轮起什么作用 + 手法，例：长辈哭求 → 铺主开价（对仗规矩句）"})
        skel = {"ep": n, "durationSec": src["durationSec"], "hookSrc": src["hookSrc"],
                "_说明": f"读 source/ep-{n:03d}.txt 整集。turns 是预切的轮次范围，按剧情改成真实的拍界（全部轮次都要认领、按顺序）；"
                         "function 写抽象功能，不带原剧专名；hook 对着 hookSrc 抽象。",
                "beats": beats, "hook": "", "climax": False, "powerUse": None,
                "moneyAndAssets": "", "stateAfter": "", "newCharacters": [], "fingerprints": []}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(skel, f, ensure_ascii=False, indent=1)
        made.append(n)
    print(json.dumps({"made": made, "skipped": skipped,
                      "next": f"逐集填 {args.extract}/beats/ep-NNN.json，全部填完再跑 next，build 和 sheet 的完整命令由 next 给，不要自己拼"},
                     ensure_ascii=False))
    return 0


def cmd_cast(args):
    """列出原剧这一段所有说话人，生成 原名→新剧名 的选角表骨架；brief 用它把台词结构图换成新剧人名。"""
    manifest = load_sheet(os.path.join(args.extract, "manifest.json"))
    path = cast_file(args)
    cast = load_sheet(path) if os.path.exists(path) else {}
    for n in parse_range(args.range):
        for sp in manifest["episodes"].get(str(n), {}).get("speakers", []):
            cast.setdefault(sp, "")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cast, f, ensure_ascii=False, indent=1)
    empty = [k for k, v in cast.items() if not v]
    generic = sorted({v for v in cast.values() if v and GENERIC_SPEAKER.match(v)})
    print(json.dumps({"file": path, "unfilled": empty, "genericNames": generic, "splitByEpisode": shared_labels(manifest, cast),
                      "note": "按 season-map 填新剧名；同一人不同写法（年轻时/年老时、错别字）填同一个名字；"
                              "原剧同一个称呼在不同集是不同的人，写「称呼@集号」或「称呼@起-止」，只在那几集生效"}, ensure_ascii=False))
    return 0


CHARS_PER_SEC = 3.0  # 口播字数 / 成片秒数；含动作和停顿，90 秒约 270 字


def cmd_brief(args):
    """为一批生成写手任务单 + 正文骨架：每拍的原剧轮次换成新剧人名排好，钩子和体量写死。写手照着填，不用自己找。"""
    manifest = load_sheet(os.path.join(args.extract, "manifest.json"))
    sheet = load_sheet(args.sheet)
    cast = load_sheet(cast_file(args))
    eps = {e["ep"]: e for e in sheet.get("episodes", [])}
    rng = parse_range(args.range)
    fp = sorted(fingerprint_terms(sheet, manifest))
    head = ["每一拍都按下表写：轮次数和说话顺序对上，每句话自己写，不翻译原句。写完立刻跑 `check`，过了再要下一集。"
            "没过就按 `fix` 里的行号用编辑工具只改那几行，不整集重写。"
            "实现表里已经写好「出口状态」的（几集同时写时主线程先定的），结尾照它收，别改：下一集正照它开头。", "",
            f"**先填实现表再写台词**：每拍「怎么演」写一两句（{PLAY_MIN}-{PLAY_MAX} 字），写清谁对谁做了什么、结果怎样，不写台词原句，一集里不跳时间，"
            "这几行合起来就是这一集的集纲；「潜台词」写这个人这一拍想要什么、什么话不能直说。已经填好的照着写，不改。", "",
            "**一次只写这一集，只读这一份任务包。** 圣经里本集要用的人物、地图里本集的分段、样集、写作规则都附在后面，"
            "不用再去读 bible.md、season-map.md、references/，也不回头读前面几集的正文，上一集的结尾状态已经写在本单里。"
            "整集写完，不许用「略」「同上」「此处省略」「以此类推」代替任何一段戏，`check` 会拦。", "",
            f"**不许出现的词**：{'、'.join(fp[:60])}", "",
            "**出场规则**：每集只用「本集出场」里的人。要多加一个人，在实现表这一集写「加人：名字 — 理由」；"
            "有人离开（进城、入狱、搬走、去世），写「离场：名字 — 原因」；离场的人再出现，先写「回归：名字 — 怎么回来的」。"
            "开口的人必须在本场「人物：」行里；离场后没写回来不能再开口；电话、画外音在括注里标明。", ""]
    import glob
    prior = {}
    for p in sorted(glob.glob(os.path.join(args.out, "impl-*.md"))):
        with open(p, encoding="utf-8") as f:
            for k, body in split_episodes(f.read()).items():
                prior[k] = prior.get(k, "") + "\n" + body
    roster, events = presence_model(args.extract, sheet, prior, cast_file(args))
    last_ep = max(int(k) for k in manifest["episodes"])
    os.makedirs(args.out, exist_ok=True)
    shapes = load_shapes(os.path.dirname(os.path.dirname(os.path.abspath(args.extract))))
    files, skipped = [], []
    for n in rng:
        src = manifest["episodes"].get(str(n))
        if not src or n not in eps:
            skipped.append(n)
            continue
        j = load_sheet(os.path.join(args.extract, "beats", f"ep-{n:03d}.json"))
        turns = source_turns(args.extract, n)
        lo, hi = round(src["turns"] * 0.8), round(src["turns"] * 1.4)
        # 时长默认照原剧这一集；只有用户/制作方给了时长上限（--sec）才往下压
        cap = round(args.sec * CHARS_PER_SEC) if args.sec else None
        s_lo, s_hi = round(src["speechHan"] * 0.8), round(src["speechHan"] * 1.3)
        if cap:
            s_lo, s_hi = min(s_lo, round(cap * 0.8)), min(s_hi, cap)
        tier, why = model_tier(n, sheet, eps, last_ep)
        prof = tone_profile(turns)
        prev = EXIT_STATE.search(prior.get(n - 1, ""))
        brief = [f"# 写作任务单 第{n}集", "", *head,
                  f"- **模型**：{TIER_TEXT[tier]}" + (f"（{'、'.join(why)}）" if why else ""),
                  f"- 原剧时长 {src['durationSec']} 秒，{src['turns']} 轮台词、口播 {src['speechHan']} 字。",
                  f"- **体量**：台词 {lo}-{hi} 行，口播 {s_lo}-{s_hi} 字，时长照原剧（约 {src['durationSec']} 秒）。"
                  + (f"用户定了单集 {args.sec} 秒上限，原剧这集更长：在本集节拍内压缩，少一轮、句子更短，不删拍。"
                     if cap and src["speechHan"] > cap else ""),
                  "- **一轮话写成一行。** 每一轮括号里是原剧这句的语气、字数和口气：长短照原剧，用逗号句号断开，"
                  "每个小句（两个标点之间）不超过 20 字。超过 20 字的整句，交付时脚本按标点拆成同一人连着的几行，你不用自己拆，"
                  "中间也不要插 △ 隔开。标了「问」「叹」「语气词」「没说完」「被打断」「改口」的，新句子也这么说。",
                  f"- **口气**：原剧这集 {prof['turns']} 句里，问句 {prof['question']:.0%}，带语气词（啊、吧、呢、呃……）{prof['particle']:.0%}，"
                  f"没说完或被打断 {prof['trail']} 句。照这个比例写，不要句句都是句号收尾的陈述句。",
                  "- **地点或时间变了才另起一场。** 下表一拍一行，不是一拍一场：同一个地方连着演的几拍写在一场里，"
                  "中途有人进出用 △ 写，「人物：」行列全场在场的人（不说话的也列），内心独白也在原场里写。",
                  "- **△ 只写有用的动作**：拿出证据、动手、进门、离开、东西换了手。两句台词之间没事发生就不写 △；"
                  "「把杯子往前推了半寸」「壶盖掀开又盖回去」这种填空的小动作不写。不写外貌、不写画面，龙套用唯一称呼。",
                  "- **先写潜台词，再写台词**：实现表每拍有一行「潜台词：」，先填这个人这一拍想要什么、什么话不能直说。"
                  "台词只说一半，另一半让观众自己听出来；不让人物把剧情和前史直接说给对方听。",
                  f"- **原剧钩子**：{src['hookSrc']}",
                  f"- **上一集结尾状态**：{prev.group(1).strip() if prev else '（第一集）' if n == min(int(k) for k in manifest['episodes']) else f'（第{n - 1}集实现表还没写「出口状态」：先补上它，再写这一集）'}",
                  f"- **本集出场**（照原剧映射）：{'、'.join(sorted(roster.get(n, set()))) or '（选角表没填，先跑 cast 填好）'}",
                  *([f"- **已离场，不能出场**：" + "；".join(f"{w}（第{s}集起，{y}）" for w, (s, y) in sorted(gone_before(events, n).items()))]
                    if gone_before(events, n) else []),
                  f"- **只写本集的拍**，下一集的戏不提前。",
                  *outline_block(_read(os.path.join(args.out, f"impl-{n:03d}.md"))),
                  f"- **写进**：正文 `{os.path.join(args.out, f'draft-{n:03d}.md')}`（骨架已在，照下表每拍一个注释槽填），"
                  f"实现表 `{os.path.join(args.out, f'impl-{n:03d}.md')}`"
                  + ("（集纲已定，只补空着的潜台词，别的不改）。" if PLAY_DONE(os.path.join(args.out, f"impl-{n:03d}.md")) else "（补新剧钩子和出口状态）。"),
                  f"- **写完跑**：`python3 {os.path.abspath(__file__)} check {os.path.join(args.out, f'draft-{n:03d}.md')} "
                  f"--extract {args.extract} --sheet {args.sheet} --impl {os.path.join(args.out, f'impl-{n:03d}.md')}"
                  + (f" --cast {args.cast}" if getattr(args, "cast", None) else "")
                  + (f" --min-total {args.min_total}" if args.min_total else "") + (f" --sec {args.sec}" if args.sec else "") + "`", "",
                  "| 拍 | 功能 | 轮次 | 说话顺序（新剧人名） | 作用 / 手法 |", "|---|---|---|---|---|"]
        skel = [f"# 第{cn_num(n)}集\n", ONE_TURN + "\n"]
        impl = [f"## 第{n}集", "对标节拍：" + ", ".join(b["id"] for b in j["beats"]),
                f"原剧钩子：{src['hookSrc']}", f"原剧爽点：{source_field(args.extract, n, '核心爽点', 120)}",
                "集名：", "新剧钩子：", "新剧爽点：", "- 三查：", "- 出口状态：",
                *[x for b in j["beats"] for x in (f"- {b['id']} 怎么演：", f"- {b['id']} 潜台词：")], ""]
        for b in j["beats"]:
            t = b.get("turns")
            seg = turns[t[0] - 1:t[1]] if t else []
            lo_t = (t[0] - 1) if t else 0

            def turn(x, i):
                k = len(HAN.findall(x["line"]))
                nxt = turns[lo_t + i + 1] if lo_t + i + 1 < len(turns) else None
                marks = tone_marks(x["line"], cut=bool(nxt and nxt["speaker"] != x["speaker"]))
                return (f"{cast_for(cast, n).get(x['speaker']) or x['speaker']}（{x['state'].split('，')[0].split('、')[0]}，{k}字"
                        + "".join("·" + mk for mk in marks) + "）")
            seq = " → ".join(turn(x, i) for i, x in enumerate(seg)) or "（无台词）"
            brief.append(f"| {b['id']} | {b['function']} | {len(seg)} | {seq} | {b.get('craft', '')} |")
            skel.append(f"<!-- {b['id']}｜{b['function']}｜{len(seg)} 轮：{seq} -->\n")
        skel.append(f"<!-- 钩子｜{j.get('hook', '')} -->\n")  # 用抽象钩子，原剧钩子带人名，留在任务单里
        # 一集一套文件：一次回复只写一集，长批次写到后面才不会缩水、写“略”
        paths = {k: os.path.join(args.out, f"{k}-{n:03d}.md") for k in ("brief", "draft", "impl")}
        # 口语示例从库里挑，不现场去原剧抽：和这一集节拍、原剧语气对得上的几条
        cue = " ".join(f"{b.get('function', '')} {b.get('craft', '')}" for b in j["beats"]) + " " + " ".join(x["state"] for x in turns)
        picked = pick_shapes(shapes, cue)
        if picked:
            brief += ["", "## 口语示例（照形状学，词句全换成本剧的人和事，不照抄）", ""]
            for s in picked:
                brief.append(f"**{s['scene']}·{s['technique']}**")
                for r in (s.get("refs") or [])[:1]:  # 名剧里真人怎么说：只看形状，原句一个字都不进剧本，check 会查
                    brief += [f"名剧原话（{r['work']}{'，' + r['context'] if r.get('context') else ''}）："]
                    brief += [f"> {w}：{x}" for w, x in r["lines"]]
                if s.get("example"):
                    brief += ["换个场子的写法：", *[f"> {w}：{x}" for w, x in s["example"]]]
                brief += [f"（{s['note']}）", ""]
        bad = counter_examples(os.path.dirname(os.path.abspath(args.out)), args.out)
        if bad:
            brief += ["", "## 别写成这样（本项目被拦下、被用户圈出来的写法）", "", *[f"- {x}" for x in bad], ""]
        brief += packet_extras(args.out, n, roster.get(n, set()))
        with open(paths["brief"], "w", encoding="utf-8") as f:
            f.write("\n".join(brief) + "\n")
        for k, body in (("draft", skel), ("impl", impl)):
            if os.path.exists(paths[k]) and not args.force:
                continue
            with open(paths[k], "w", encoding="utf-8") as f:
                f.write("\n".join(body))
        files.append({"ep": n, "model": tier, **paths})
    print(json.dumps({"files": files, "skipped": skipped,
                      **({"note": "原剧缺集或未提取，跳过了，告诉用户"} if skipped else {}),
                      "missingCast": sorted(k for k, v in cast.items() if not v)}, ensure_ascii=False))
    return 0


SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def packet_extras(out, n, names, cap=4000):
    """任务包附录：写一集要用的东西全附在一份文件里，写手读一次就开写。每多读一个文件就多一轮，每轮都要重读整个上下文。"""
    P = os.path.dirname(os.path.abspath(out))
    parts = ["", "---", "", "# 附录（写这一集要用的全在这里）", ""]
    bible = _read(os.path.join(P, "bible.md"))
    if bible:
        # 按小节摘：一个人的说话特点和示例台词常常不和名字在同一段，按空行切会把示例台词切丢
        secs = [s for s in _sections(bible) if not TONE_HEAD.match(s.strip())]
        keep = bible if len(bible) <= cap else "\n\n".join(s for s in secs if any(x in s for x in names))[:cap]
        parts += ["## 圣经：本集出场的人" + ("" if len(bible) <= cap else "（只摘了本集出场的人，别的要用再读 bible.md）"),
                  "", "每个人照自己的「说话」「口头禅」「方言词」「不说的词」和「示例台词」写，盖住名字也要听得出是谁在说。", "",
                  keep or bible[:cap], ""]
        rows = tone_rows(bible, names)
        if rows:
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
    for ref, title in (("script-format.md", "正文格式"), ("anti-ai.md", "去 AI 味"), ("production-rules.md", "制作规则")):
        body = _read(os.path.join(SKILL_DIR, "references", ref))
        if body:
            parts += [f"## 规则：{title}", "", re.sub(r"(?m)^#", "###", body).strip(), ""]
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
    for key, attr in (("minTotal", "min_total"), ("sec", "sec")):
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


def cmd_seam(args):
    """并行写完的相邻两集看接缝；--mark 记下已经看过、改好了。"""
    out = layout(args.project)["out"]
    want = set(parse_range(args.range))
    pairs = [(a, z) for a, z in open_seams(out, want | {n - 1 for n in want}) if z in want]
    if args.mark:
        spath = os.path.join(out, "seams.json")
        done = load_sheet(spath) if os.path.exists(spath) else []
        done = sorted(set(done) | {f"{a}|{z}" for a, z in pairs})
        with open(spath, "w", encoding="utf-8") as f:
            json.dump(done, f)
        print(json.dumps({"marked": [f"{a}|{z}" for a, z in pairs]}, ensure_ascii=False))
        return 0
    print(json.dumps({"seams": seam_digest(out, pairs)}, ensure_ascii=False, indent=1))
    return 0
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


def cmd_check(args):
    """写完一集马上跑的快检：一次跑完 gate/voice/rules/fingerprint/dup，只打印要改的地方，省读输出的 token。"""
    ex, sh = args.extract, args.sheet
    out = []
    apply_targets(os.path.dirname(os.path.dirname(os.path.abspath(args.draft))), args)
    # 实现表和选角表就在正文旁边：漏带参数时自己找，不然钩子、潜台词、出场几项悄悄不查或者查错
    if not args.impl:
        guess = os.path.join(os.path.dirname(os.path.abspath(args.draft)), os.path.basename(args.draft).replace("draft-", "impl-"))
        args.impl = guess if os.path.exists(guess) and guess != os.path.abspath(args.draft) else None
    args.cast = cast_file(args)
    with open(args.draft, encoding="utf-8") as f:
        text = f.read()
    lines = text.splitlines()

    def at(pred):
        # 报行号，写手就能用编辑工具只改那一行，不用整集重写
        hit = [str(i) for i, l in enumerate(lines, 1) if pred(l)]
        return f"第 {'、'.join(hit[:5])} 行" if hit else "行号没找到"
    _, g = _run(cmd_gate, draft=args.draft, extract=ex, sheet=sh, impl=args.impl, pair_out=None,
                min_line_ratio=0.7, min_speech_ratio=0.6, max_speech_ratio=1.3)
    out += g.get("problems", [])
    one_turn = one_turn_mode(args.draft, text)
    # 连说几轮的上限照原剧：原剧这集同一人最多连说几轮，新剧也可以（至少 3）
    run_cap = 3
    if one_turn:
        for n in split_episodes(text):
            run, prev = 0, None
            for t in source_turns(ex, n):
                run = run + 1 if t["speaker"] == prev else 1
                prev = t["speaker"]
                run_cap = max(run_cap, run)
    _, v = _run(cmd_voice, draft=args.draft, min_total=args.min_total, min_speech=None,
                max_speech=round(args.sec * CHARS_PER_SEC * 1.1) if args.sec else None, max_tics=0, max_run=run_cap)
    out += [f"第{x['ep']}集：{'；'.join(x['why'])}" for x in v.get("failed", [])]
    tics = [(t, l) for r in v.get("episodes", []) for t, l in r.get("aiTics", [])]
    out += [f"{at(lambda x, l=l: l.strip() and l.strip() in x)} AI 腔「{t}」：{l}" for t, l in tics]
    rejected = [{"kind": f"AI 腔「{t}」", "text": l} for t, l in tics]
    _, r = _run(cmd_rules, draft=args.draft, max_speakers=4, max_han=20, require_annotation=False)
    out += [f"{x['scene']} 说话人 {len(x['speakers'])} 个：{'、'.join(x['speakers'])}" for x in r.get("tooManySpeakers", [])]
    out += [f"第 {x['line']} 行 {x['speaker']} 有一小句 {x['han']} 字，中间没有标点断不开：加个逗号，或者删短"
            if x.get("clause") else f"第 {x['line']} 行 {x['speaker']} 台词 {x['han']} 字，拆成两行或删短"
            for x in r.get("tooLong", [])]
    out += [f"第 {x['line']} 行 {x['scene']} 和上一场 {x['prev']} 是同一地点同一时间，合成一场：删掉这个场头，"
            "中途进来、离开的人用 △ 写，「人物：」行列全场在场的人" for x in r.get("sameScene", [])]
    out += [f"第 {x['line']} 行写了画面「{x['term']}」，删掉：{x['text']}" for x in r.get("visual", [])]
    out += [f"第 {x['line']} 行写了外貌「{x['term']}」，删掉（形象以资产为准）：{x['text']}" for x in r.get("appearance", [])]
    out += [f"第 {x['line']} 行不是标准剧本行：{x['text']}" for x in r.get("format", [])]
    out += [f"龙套「{x['name']}」（第 {x['line']} 行）换成全季唯一的固定称呼" for x in r.get("genericNames", [])]
    _, pr = _run(cmd_presence, draft=args.draft, extract=ex, sheet=sh, impl=args.impl, cast=getattr(args, "cast", None))
    out += pr.get("problems", [])
    _, fpr = _run(cmd_fingerprint, sheet=sh, draft=args.draft, ignore=None,
                  manifest=os.path.join(ex, "manifest.json"))
    out += [f"{at(lambda l, t=h['term']: t in l)} 指纹「{h['term']}」：{h['context']}" for h in fpr.get("hits", [])]
    _, d = _run(cmd_dup, draft=args.draft, source=os.path.join(ex, "corpus.txt"), k=8)
    out += [f"和原剧连续 8 字相同（第 {h['line']} 行）：{h['ngram']}" for h in d.get("hits", [])]
    empty = re.findall(r"<!-- (E\d+-B\d+)[^\n]*-->\s*\n\s*(?=<!--)", text)
    out += [f"{b} 还没写" for b in empty]
    # 套路反应：本集用了两次以上，或者前 10 集里已经用过（看同目录的其他集）
    others = season_stock(os.path.dirname(os.path.abspath(args.draft)), skip={os.path.abspath(args.draft)})
    for n, body in split_episodes(text).items():
        for k, c in stock_uses(body).items():
            near = [m for m in others.get(k, []) if 0 < n - m < STOCK_GAP]
            spot = lambda l, rx=STOCK_RE[k]: bool(rx.search(l)) and (l.strip().startswith("△") or "（" in l)
            where = at(spot)
            if c > 1 or near:
                rejected += [{"kind": f"套路反应「{k}」", "text": l.strip()[:30]} for l in lines if spot(l)][:2]
            if c > 1:
                out.append(f"{where} 第{n}集「{k}」这类反应用了 {c} 次，一集只留一次，其余换成这个人自己的动作或一句话")
            elif near:
                out.append(f"{where} 第{n}集又用了「{k}」这类反应，第{near[-1]}集刚用过（{STOCK_GAP} 集内不重复），换成这个人自己的反应")
    # 口语库里的名剧原话只给看形状：连续 6 个字撞上就算照抄
    for ln, w, g in ref_hits(lines):
        out.append(f"第 {ln} 行和{w}的原台词撞了「{g}」：口语库的名台词只学说话的形状，换成这个人自己的话")
    # 潜台词：骨架里每拍一行，写台词之前先填。没填的台词多半是把信息直说出来
    if args.impl and os.path.exists(args.impl):
        out += [f"实现表 {b} 的「潜台词」还空着：先写这个人这一拍想要什么、什么话不能直说，再照它改台词"
                for b, w in SUBTEXT.findall(_read(args.impl)) if not w.strip()]
        # 集纲的字数上下限只管出集纲那一步：正文写好了，集纲长短不再拦（1.13.0 上限从 200 收到 150，老项目不该因此全红）
        out += [f"实现表 {g}"
                for g in outline_gaps(_read(args.impl), need_exit=False) if not g.startswith("这一集的情节")]
    if rejected:
        record_rejected(os.path.dirname(os.path.abspath(args.draft)), rejected)
    # 只给前 20 条：改完再跑一次就会报剩下的，一次贴几十条只是让每一轮的上下文更长
    rep = {"passed": not out, "count": len(out), "fix": out[:20]}
    if len(out) > 20:
        rep["more"] = f"还有 {len(out) - 20} 条，先改这 20 条再跑"
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0 if not out else 2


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
    return bad


def repeat_count(P, key):
    """next 连续给出同一条 todo 的次数，记在项目目录的 .next-last.json。写不进去就当第一次。"""
    import hashlib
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


def cmd_next(args):
    """看项目目录里已经有什么，只告诉下一步做哪一件事、跑哪条命令。每一步先跑它，不用记整份流程。
    --project 可以是原剧工作区（提取、热播榜、出外壳、选剧名、立项），也可以是变体目录（写这一部新剧）。"""
    L = layout(args.project)
    P, ex = L["P"], L["ex"]
    me = os.path.abspath(__file__)
    if L["mode"] != "workspace" and (L["mode"] == "variant" or args.legacy):
        apply_targets(P, args, save=True)

    import glob as _g
    stray = sorted(os.path.basename(q) for q in _g.glob(os.path.join(P, "*.md"))
                   if re.search(r"episode|集纲|分集|大纲|梗概|outline", os.path.basename(q), re.I)) if L["mode"] == "variant" else []

    def say(step, todo, cmd=None, model=None, why=None, session=None, parallel=None, evidence=None):
        # 写明谁来做：轻模型见到不带主语的「填空」「生成骨架」，会当成用户的活交回去
        if stray:
            todo = (f"注意：{'、'.join(stray)} 是另写的集纲文件，不算数，也不要再写这类文件。集纲只填进 out/impl-NNN.md，"
                    "由 next 的「3 集纲」一卷一卷带着填，整季大纲由 outline 生成。用户要看集纲，也是先照 next 做到「3 集纲审」。") + todo
        # 宿主的工作目录不在技能目录里：提示里的 references/、templates/ 一律写成绝对路径，AI 照着读才找得到
        todo = re.sub(r"(?<![/\w])(references|templates|library)/", SKILL_DIR.replace("\\", "/") + r"/\1/", todo)
        todo = absolute_paths(todo, L)
        ask = step.startswith(("2 外壳", "2 剧名", "2 方向", "2 拆骨确认", "2 方案选定", "2 梗概确认",
                               "3 体量", "3 集纲审", "4 样集", "5 交付"))
        r = {"step": step, "who": WHO_USER if ask else WHO_AGENT, "todo": todo, "cmd": cmd}
        n = repeat_count(P, step + todo)
        if n >= 3 and not ask:
            # 同一个 todo 反复出现：模型改的不是 next 读的地方，接着就开始猜参数、编「后台处理中」
            r["loop"] = (f"同一个 todo 第 {n} 次了：你改的地方 next 没读到。不要换子命令、加参数绕过去，也不要跟用户说「后台处理中」。"
                         + ("先原样跑 cmd，再跑 next。" if isinstance(cmd, str) else "对照 todo 里写的文件和标题改。")
                         + "还是不动就把这段 todo 原文贴给用户，停下来。"
                         + ("\n" + evidence if evidence else ""))
        if model:
            r["model"] = TIER_TEXT[model] + (f"（{'、'.join(why)}）" if why else "")
        if session:
            r["session"] = session
        if parallel:
            r["parallel"] = parallel
            # gemini-4-neon 在一条回复里并排发几个 Agent，会把工具名粘成「AgentAgentAgent」报错、整轮作废（12-01 连着两次）
            # 并排发会粘名；一个个等又太慢（12-01 一集一个子代理，81 集要几个小时）。后台派：一条回复一个调用，不等它跑完
            r["dispatch"] = ("一条回复只调一次 Agent，参数带 run_in_background: true，拿到 task_id 马上派下一个，不等它跑完；"
                             "不要在同一条回复里并排发几个 Agent 调用。parallel 里的全部派完后，挨个用 TaskOutput（block: true，timeout: 600000）"
                             "等每个 task_id 返回，都回来了再跑 next。有 prompt 的任务，任务书就用 prompt 原文，不改写、不几个合成一个。"
                             "宿主的 Agent 没有 run_in_background 参数，才派一个等一个；宿主根本派不了子代理，就照每个 prompt 自己一个一个做。")
        if os.environ.get("DRAMA_CLONE_STRICT"):
            bad = output_violations(r)
            if bad:
                raise SystemExit(f"[strict] {step} 的输出违反约定：\n" + "\n".join(bad))
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    if L["mode"] == "legacy" and not args.legacy:
        import glob
        # 这里既不是原剧工作区也不是变体目录：多半是在根目录或随手的 cwd 上跑的。里面残留的 extract/ 可能是别的剧
        bp = next((q for q in (L["base"], os.path.join(ex, "beat-sheet.json")) if os.path.exists(q)), None)
        old = load_sheet(bp) if bp else {}
        who = "、".join(r.get("sourceName", "") for r in old.get("roles", [])[:4] if r.get("sourceName"))
        spaces = sorted(os.path.basename(os.path.dirname(os.path.dirname(p)))
                        for p in glob.glob(os.path.join(P, "*", "source", "template.json")))
        return say("1 准备", f"{P} 不是原剧工作区，也不是变体目录。先跑 init，原剧名填用户这次点名的剧"
                   f"（用户没说剧名就问一句），init 会找已有工作区复用、没有就新建，然后照它返回的 next 跑。"
                   + (f"这个目录下已有的工作区：{'、'.join(spaces[:12])}。" if spaces else "")
                   + (f"这里残留着一个老的单项目提取（原剧角色：{who or '没写'}），它不是这次的剧就别碰；"
                      "只有用户明确要接着做它，才加 --legacy 再跑 next。" if os.path.exists(os.path.join(ex, "manifest.json")) else "")
                   + ("" if workspace.remembered_root() or not workspace.SESSION_DIR.search(P) else
                      "当前目录是宿主给这次会话建的临时目录，不能当根目录：先问用户所有原剧放在哪个固定目录。"),
                   f"python3 {me} init --root {workspace.remembered_root() or (P if not workspace.SESSION_DIR.search(P) else '<用户给的固定目录>')} "
                   "--source-title <用户点名的原剧名> [--template-id <模板id> --library personal]")
    mpath = os.path.join(ex, "manifest.json")
    if L["mode"] == "legacy" and not os.path.exists(mpath):
        return say("1 准备", "还没有原剧工作区。先跑 init：同一部原剧已经有工作区就复用（不重拉模板），没有就新建。"
                   "<根目录> 放所有原剧工作区，<原剧名> 填模板的剧名。",
                   f"python3 {me} init --root <根目录> --source-title <原剧名> [--template-id <模板id> --library personal]")
    raw = os.path.join(ex, "raw")
    total, have, miss = pull_state(L["src"])
    tp = os.path.join(L["src"], "template.json")
    tj = load_sheet(tp) if os.path.exists(tp) else {}
    tid, lib = tj.get("templateId"), tj.get("library") or "personal"
    stash = f"python3 {me} stash --raw {raw}"
    if not os.path.exists(mpath) and not (tid and total):
        # 一个窗口十万字节，主线程取六个就要压缩上下文，压完的摘要还会说「已全部导入」：主线程只搜，窗口交给子代理
        return say("1 提取", "先只搜模板，不取窗口。ToolSearch 加载 mcp__mali-story__search_deconstruction_templates，"
                   "用 DeferExecuteTool 搜剧名（先 library: personal，空了换 official）。list_projects、get_project、get_drama_reference 是剧本项目和参考剧，不要搜。"
                   "从结果里拿 id、episodesTotal 和库名，填进 cmd 跑一次记下来，再跑 next：它会把窗口分给子代理去取。"
                   "你自己不调 get_deconstruction_template。",
                   f"python3 {me} init --root {os.path.dirname(os.path.dirname(L['src']))} --source-title {__import__('shlex').quote(tj.get('title') or '<原剧名>')} "
                   "--template-id <模板id> --library <personal或official> --episodes-total <episodesTotal>")
    if miss and tid:
        # 子代理能调 MCP（2026-12-01 在 WorkBuddy 实测）：一个窗口一个子代理，取完自己 stash，主线程只收一行
        tasks = []
        for w in miss[:6]:
            a, b = (int(x) for x in w.split("-"))
            tasks.append({"window": w, "prompt": (
                "ToolSearch 加载 mcp__mali-story__get_deconstruction_template，再用 DeferExecuteTool 调它，params："
                + json.dumps({"template_id": tid, "library": lib, "episode_from": a, "episode_to": b,
                              "include": ["rawMd", "outlineMd"]}, ensure_ascii=False)
                + f"。结果不要读、不要转述、不要用 Write 抄。接着用 Bash 跑 `{stash}`，只回它输出里 saved 和 missingWindows 两行。")})
        return say("1 提取", f"原剧 {total} 集，raw/ 里有 {len(have)} 集，还缺窗口：{'、'.join(miss)}。"
                   f"这一轮挨个派 {len(tasks)} 个子代理（Agent 工具，照 dispatch 一次一个），每个只取 parallel 里的一个窗口，任务书就用它的 prompt 原文。"
                   "全部返回后跑 next，下一轮接着派剩下的窗口。你自己不调 get_deconstruction_template：一个窗口十万字节，进了你的上下文就要压缩。"
                   f"宿主派不了子代理，才自己一个窗口一个窗口取，每取一个马上跑 cmd，已收的窗口不重拉。",
                   stash, parallel=tasks)
    if miss or (not total and not os.path.exists(mpath)):  # 老项目没记总集数、已经落盘的，照旧往下走
        # 没拉齐就不往下走：拉了 10 集就 source，会把后面没拉的集当成原剧缺集
        return say("1 提取", (f"原剧 {total} 集，raw/ 里有 {len(have)} 集，还缺这几个窗口：{'、'.join(miss)}。" if total else "原剧还没拉。")
                   + "用 mali-story 连接器的拉片模板工具，只用 search_deconstruction_templates 和 get_deconstruction_template："
                   "list_projects、get_project、create_project、list_story_artifacts、get_drama_reference 是剧本项目和参考剧，不要去搜。"
                   "search_deconstruction_templates 搜剧名拿模板 id（先 personal 库，空了按 otherLibrary 提示换库），"
                   "然后按每 10 集一窗调 get_deconstruction_template（episode_from/episode_to，include: [\"rawMd\", \"outlineMd\"]），"
                   "缺的窗口一个个取完，每取一两窗跑一次 cmd：它自己找到刚取到的结果收进 raw/，不用给路径，不读内容，"
                   "不要用 Write 或 echo 手抄 rawMd。cmd 的 missingWindows 空了就马上跑 next，不停下来问用户。"
                   "没有 pull 命令；Bash 命令里不写 # 注释、不几条拼成一段。",
                   f"python3 {me} stash --raw {raw}")
    if not os.path.exists(mpath) or any(os.path.getmtime(q) > os.path.getmtime(mpath)
                                         for q in __import__("glob").glob(os.path.join(raw, "*.json"))):
        return say("1 提取", "窗口齐了，跑 cmd 把原剧落成逐集原文和 manifest，跑完马上再跑 next。",
                   f"python3 {me} source {raw} --out {ex}")
    m = load_sheet(mpath)
    window = [n for n in parse_range(args.range) if n in m["present"]] if args.range else m["present"]
    nobeat = [n for n in window if not os.path.exists(os.path.join(ex, "beats", f"ep-{n:03d}.json"))]
    if nobeat:
        # 骨架只是空文件，一次全建（已有的不覆盖）；分批建会让人以为只做了一部分
        r = f"{nobeat[0]}-{nobeat[-1]}"
        return say("1 提取", f"第 {r} 集还没有节拍骨架。你跑下面的命令一次生成全部骨架，然后你自己逐集读 source/ep-NNN.txt，把 beats/ep-NNN.json 填完。"
                   "这一步直接跑，不用问用户；也不要自己写脚本批量填，function、craft、hook 要读了这一集原文才写得出。",
                   f"python3 {me} scaffold {r} --extract {ex}")
    unfilled = []
    for n in window:
        j = load_sheet(os.path.join(ex, "beats", f"ep-{n:03d}.json"))
        if not j.get("hook") or any(not b.get("function") for b in j["beats"]):
            unfilled.append(n)
    # 一轮做不完很正常，停要停得老实：模型说完「后续我将继续」就收工了，用户等不来下文
    halt = ("这一轮做不完就照实停，跟用户说「提取做到第 N 集，回复『继续』接着做」；不说「后续我将继续」「后台处理中」，回复一结束什么都不会跑。")
    # 剩十几集以上，主线程一集一集读，上下文涨到十万 token 就自己收工了：没给 --parallel 也先给并行任务书
    par = args.parallel if args.parallel > 1 else (6 if len(unfilled) > 10 else 1)
    if unfilled and par > 1:
        # 每集的提取互不依赖：一集一个子代理，同时读、同时填
        # 任务书现成给全：主线程自己写的任务书常丢路径（子代理回「工作目录下没找到 ep-XXX.txt」）或几集合成一份
        tpl = os.path.join(SKILL_DIR, "templates", "EXTRACT.md")
        tasks = []
        for n in unfilled[:par]:
            rd, wr = os.path.join(ex, "source", f"ep-{n:03d}.txt"), os.path.join(ex, "beats", f"ep-{n:03d}.json")
            tasks.append({"ep": n, "read": rd, "write": wr, "prompt": (
                f"你只做原剧第 {n} 集的节拍提取，不写剧本，不派子代理。先读 {tpl} 的硬规则和字段说明，"
                f"再整集读 {rd}，然后读 {wr}（骨架，已预切节拍槽），按剧情改 turns 拍界、填 function、craft、emotion、payoff、hook、"
                f"powerUse、stateAfter、newCharacters、fingerprints，写回 {wr}。只写这一个文件。"
                "一次只调一个工具：不要在一条回复里并排发几个 Read 或 Write。返回不超过 3 行。")})
        return say("1 提取", f"这些集的节拍骨架还没填完：{unfilled}。这一轮填 parallel 里的 {len(tasks)} 集：每集派一个子代理（照 dispatch 一次一个），"
                   "任务书就用 parallel 里那一集的 prompt 原文，不改写、不合并。"
                   f"全部返回后你再跑 next，下一轮接着派剩下的集，一直到全部填完。这 {len(tasks)} 个子代理挨个派，每个只给一集；"
                   "不要把几集塞进一个子代理让它再分（子代理派不了下一层），也不要一个包几十集。"
                   "宿主派不了子代理，就你自己照同样的做法一集一集填。"
                   "这是你和子代理的活，不要让用户填，也不用问用户要不要做。" + halt, parallel=tasks)
    if unfilled:
        return say("1 提取", f"这些集的节拍骨架还没填完：{unfilled}。你自己一集一集来：读 extract/source/ep-NNN.txt，"
                   "在 extract/beats/ep-NNN.json 里填 function、craft、hook，按剧情调整 turns，字段照 "
                   f"{os.path.join(SKILL_DIR, 'templates', 'EXTRACT.md')}。填完一集接着填下一集，全部填完再跑 next；"
                   "中途不停下来汇报，也不把没填完的说成完成。要派子代理就一集一个、照 EXTRACT.md 写任务书（下次跑 next 加 --parallel 4 会直接给任务），"
                   "不要一个子代理包几十集。"
                   "这是你的活，不要让用户填。这一步直接跑，不用问用户；也不要自己写脚本批量填，function、craft、hook 要读了这一集原文才写得出。"
                   + halt)
    ba = L["ba"]
    stale = not os.path.exists(ba) or any(
        os.path.getmtime(os.path.join(ex, "beats", f"ep-{n:03d}.json")) > os.path.getmtime(ba) for n in window)
    if stale:
        # 只给一条命令：WorkBuddy 拒绝 && 拼起来的 Bash；sheet 由下一次 next 自己跑
        return say("1 提取", "跑 cmd 合成节拍表（会顺带生成台词结构图），跑完马上再跑 next，它会自己检查节拍表。",
                   f"python3 {me} build {ex} {L['base']} --out-beats {ba} --out-fp {L['fp']}")
    _, sh = _run(cmd_sheet, sheet=ba, manifest=mpath, min_beats=4, range=args.range)
    if not sh.get("passed"):
        return say("1 提取", "节拍表没过，按下面逐条改 beats/ep-NNN.json，改完重新 build。不许改 gaps 凑通过。",
                   {"problems": sh.get("problems")})
    if L["mode"] != "variant" and not os.path.exists(os.path.join(P, "bible.md")) and not market_ready(L["market"]):
        hr = os.path.join(os.path.dirname(me), "hot_rank.py")
        return say("2 选题灵感", "出外壳之前，先抓红果热播榜看现在什么题材、设定、标题句式在热。跑下面的命令，读它生成的 market/hot-YYYYMMDD.md。"
                   "一周内抓过的所有变体共用，不用重抓。脚本联不了网就照它的提示处理，不要凭记忆编榜单。",
                   f"python3 {hr} --out {L['market']}")
    if L["mode"] == "workspace":
        return workspace_step(L, say, me)
    for f, step, todo in (("bible.md", "2 外壳", "你先读 market/ 里最新的热播榜摘要，再自己出 3 个外壳候选（只写概念，做金手指能力对位，"
                           "每个候选写一行「榜单依据」），然后停下来给用户选。用户选定后你写 bible.md。"),
                          ("season-map.md", "3 地图", "写全季实现地图 season-map.md，照 references/workflow.md「3 · 设定圣经 + 全季实现地图 + 实现表」："
                           "原剧元素和新剧元素的对照表（人、地、身份、金手指、标志道具，同一元素全季只用一种换法）、按卷分段的换法、"
                           "每卷结束时的交接状态（人在哪、谁知道什么、钱和东西在谁手里）。不写逐集梗概，逐集的戏到「3 集纲」再填。")):
        if not os.path.exists(os.path.join(P, f)):
            if L["mode"] == "variant" and f == "bible.md":
                step, todo = "3 圣经", (f"这是变体目录，方案和剧名已经定了（见 variant.json）。先读工作区 shells.md 里这部的那一轮：迭代梗概、迭代人物小传、选定方案、档位复核，"
                                       "圣经照它写，人物小传原样收进「## 人物小传」。写这部新剧的 bible.md：人物小节（含「说话」和「示例台词」）、"
                                       "一节「## 人物小传」（交付时原样放在剧本开头，不写外形）、关系、金手指规则、地点、钱账、龙套名册。"
                                       "细则见 references/workflow.md「3 · 设定圣经」。")
            return say(step, todo)
    cpath = L["cast"]
    cast = load_sheet(cpath) if os.path.exists(cpath) else {}
    # 一次只要下一卷：88 集几百个说话人一口气填不完，填不完就卡死。下一卷 = 第一个集纲没填完（或正文没写）的集所在的那一卷
    todo_eps = [n for n in window if not has_speech(episode_files(L["out"], n)[0])]
    thin_eps = [n for n in todo_eps if not PLAY.search(_read(episode_files(L["out"], n)[1]))
                or outline_gaps(_read(episode_files(L["out"], n)[1]))]
    first = (thin_eps or todo_eps or window)[0]
    vol = [n for n in window if (n - window[0]) // VOLUME == (first - window[0]) // VOLUME]
    empty = sorted({sp for n in vol for sp in m["episodes"][str(n)]["speakers"]
                    if not cast_for(cast, n).get(sp) and not generic_speaker(sp)})
    if not cast or empty:
        return say("3 地图", f"填选角表（{cpath}）：这一卷第 {vol[0]}-{vol[-1]} 集还有 {len(empty)} 个说话人没对应新剧的人："
                   f"{'、'.join(empty[:20])}{'……' if len(empty) > 20 else ''}。"
                   "主要人物照圣经填新名字；同一个人的「（内心独白）」「（少年）」不用单独填，跟着本名走；"
                   "「路人女」「医生」「众候选者」这种泛称可以不填，原样用。只填这一卷，下一卷到时 next 再列。"
                   "填完自己数一遍还空几个，别报「已完成」。",
                   f"python3 {me} cast {vol[0]}-{vol[-1]} --extract {ex}" + (f" --cast {cpath}" if L["mode"] == "variant" else ""))
    mute = voiceless_leads(P, m, window, cast)
    if mute:
        return say("3 地图", f"bible.md 里这些主要人物还没有示例台词：{'、'.join(mute)}。在每人的小节里补「说话：」一行"
                   "（句子长短、口头禅、方言词、怎么骂人怎么服软、这个人绝不会说的词）和「示例台词：」2-3 句，各人之间要听得出差别。任务包会按本集出场的人带上。")
    if len(set(cast.values())) >= 2 and not tone_rows(_read(os.path.join(P, "bible.md"))):
        return say("3 地图", "bible.md 还没有「## 称呼和口吻」表。加一节，一行一对人：| 谁 | 对谁 | 称呼 | 口吻 |，"
                   "比如「| 沈竞 | 骆承业 | 骆哥 | 客气里压着，不叫全名 |」。主要人物之间两两都写，对长辈、仇人、手下各不一样。"
                   "任务包只带本集在场的那几行，写手照着叫人、照着口气说。")
    if not args.min_total:
        # 字数下限是用户的决定：没定就不开写，定了记进 targets.json，之后每条命令自动带上
        sp = sorted(m["episodes"][str(n)]["speechHan"] for n in window)
        mid = sp[len(sp) // 2] if sp else 0
        return say("3 体量", f"还没定每集全文字数下限。原剧这一段每集口播中位数 {mid} 字，全文一般是口播的 4 倍左右，"
                   f"建议下限 {max(100, round(mid * 4 / 100) * 100)} 字。把这个建议和原剧时长告诉用户，问一句；"
                   "用户定了数，跑 cmd 记下来（之后 check、progress、deliver 都自动按它查，不用再带）。",
                   f"python3 {me} next --project {P} --min-total <用户定的字数>")
    approved = os.path.join(P, "approved-sample.txt")
    out = os.path.join(P, "out")
    sheet_eps = {e["ep"]: e for e in load_sheet(ba).get("episodes", [])}
    last_ep = max(int(k) for k in m["episodes"])
    apath = os.path.join(out, "attempts.json")
    attempts = load_sheet(apath) if os.path.exists(apath) else {}
    sheet_all = load_sheet(ba)

    def brief_cmd(r):
        return (f"python3 {me} brief {r} --extract {ex} --sheet {ba} --out {out}"
                + (f" --cast {cpath}" if L["mode"] == "variant" else "")
                + (f" --min-total {args.min_total}" if args.min_total else "")
                + (f" --sec {args.sec}" if args.sec else ""))

    def fresh_for(i, n):
        return (f"第 {n} 集开新一卷。当前会话已经写过上一卷的话，先开新会话，只带一句：用 drama-clone 技能继续项目 {P}，先跑 next"
                f"{f' --min-total {args.min_total}' if args.min_total else ''}"
                f"{f' --parallel {args.parallel}' if args.parallel > 1 else ''}。进度都在磁盘上，不用带别的。"
                if i > 1 and (n - window[0]) % VOLUME == 0 else None)

    def tier_text(n, tries=0):
        tier, why = model_tier(n, sheet_all, sheet_eps, last_ep, tries)
        return TIER_TEXT[tier] + (f"（{'、'.join(why)}）" if why else "")

    # 先出全季集纲、用户审过再写正文：写手照集纲写台词，相邻两集照它交接。已经写了台词的集不回头补
    ol_ok = os.path.join(P, "approved-outline.txt")
    if os.path.exists(ol_ok):
        for n in window:
            ip = episode_files(out, n)[1]
            t = _read(ip)
            if ORIG_PAYOFF.search(t):
                with open(ip, "w", encoding="utf-8") as f:
                    f.write(ORIG_PAYOFF.sub("", t))
    if not os.path.exists(ol_ok) and not all(has_speech(episode_files(out, n)[0]) for n in window):
        def thin(n):
            t = _read(episode_files(out, n)[1])
            return not PLAY.search(t) or outline_gaps(t, need_exit=n != window[-1])
        todo = [n for n in window if not has_speech(episode_files(out, n)[0]) and thin(n)]
        if todo and not paywall_eps(P):
            peaks = [e["ep"] for e in sheet_all.get("episodes", []) if e.get("climax")]
            return say("3 集纲", "出集纲之前先定付费卡点：在 season-map.md 加一行「卡点：第几集、第几集」（如「卡点：7、16、31」）。"
                       f"原剧标了高潮的集有：{'、'.join(map(str, peaks[:20])) or '（没标）'}，卡点优先对齐原剧；"
                       "每 10 集至少一个钩子很狠的集，第一个卡点落在全季前三分之一。卡点集的钩子要比别的集更狠。写好再跑 next。")
        if todo:
            vols = {}
            for n in todo:
                vols.setdefault((n - window[0]) // VOLUME, []).append(n)
            vols = [v for _, v in sorted(vols.items())]
            rule = ("每集写「集名」：两个四字短语用逗号隔开，如「地狱生日，底层屈辱」；"
                    "「新剧爽点」写观众爽在哪，等级不低于骨架里预填的「原剧爽点」（赚到的、打脸打到的、赢下的不缩水）；"
                    "「三查」对这一集最难办的事答三问：现实里会这样发生吗、这地方真会办这件事吗、这人为什么这么做，"
                    "原剧的事在新外壳里不存在就换整件事，不只换道具；season-map 里「卡点」那几集，钩子要更狠；"
                    f"每拍「怎么演」写一两句（{PLAY_MIN}-{PLAY_MAX} 字）：谁对谁做了什么、结果怎样，不写台词原句，几拍连起来读要像一段情节，"
                    f"一集合计 {PLOT_MIN}-{PLOT_MAX} 字；"
                    "一集之内不跳时间，原剧一集里办成的事，新外壳换成当场办得成的办法；「新剧钩子」写最后那一下：谁做了什么、露出了什么，可以带一句台词；写「出口状态」"
                    "（结束时人在哪、谁知道了什么、钱和东西在谁手里），每集开头接上一集的出口状态；要加人、有人离场的写「加人：」「离场：」。"
                    "每集的拍、轮次、原剧钩子看 out/brief-NNN.md 的节拍表，换法照 season-map.md 的对照表和本卷分段。"
                    # 用户看了前几集就说「剩下的全部出完」：那是要结果，不是要换做法。一次写几十集，后半截一定越写越短
                    "用户说「剩下的全部出完」「一次出完」也照这个走：集纲只填进每集的实现表，一份一份填，"
                    "不在回复里写集纲、不另建一份整季的 md；这一卷 passed 了马上再跑 next 接着下一卷，不用等用户，"
                    "一直到 next 给出 3 集纲审。整季的样子由 outline 生成 out/分集大纲.md 给用户看。")
            first = f"{vols[0][0]}-{vols[-1][-1]}"
            if args.parallel > 1:
                tasks = [{"range": f"{v[0]}-{v[-1]}", "impls": [episode_files(out, k)[1] for k in v],
                          "check": f"python3 {me} outline --project {P} --range {v[0]}-{v[-1]}", "model": TIER_TEXT["main"]}
                         for v in vols[:args.parallel]]
                for t in tasks:
                    t["prompt"] = absolute_paths(
                        f"你只填第 {t['range']} 集的实现表（集纲），不写台词正文，不派子代理，一次只调一个工具。"
                        f"先读 season-map.md 里这一卷的分段和交接状态，再按集号一集一集读 out/brief-NNN.md 的节拍表，"
                        f"填这几份文件：{'、'.join(t['impls'])}。卷首接上一卷的交接状态。{rule}"
                        f"填完跑 `{t['check']}`，按它报的问题改到 passed。只改这几份文件，返回不超过 3 行。", L)
                return say("3 集纲", "正文之前先出全季集纲，用户审过再写。先跑 cmd 生成骨架，再按 parallel 一卷派一个子代理，"
                           "任务书就用 parallel 里那一卷的 prompt 原文。全部返回后你再跑 next。", brief_cmd(first), parallel=tasks)
            v = vols[0]
            return say("3 集纲", f"正文之前先出全季集纲，用户审过再写。先跑 cmd 生成骨架，再一集一集填第 {v[0]}-{v[-1]} 集的实现表。{rule}"
                       f"填完跑 `python3 {me} outline --project {P} --range {v[0]}-{v[-1]}` 改到 passed，再跑 next 填下一卷。",
                       brief_cmd(f"{v[0]}-{v[-1]}"))
        return say("3 集纲审", f"全季集纲齐了。跑 cmd 出 out/分集大纲.md 交给用户审。用户要改哪集，改那几份实现表再跑一次；"
                   f"用户认可后，把用户的原话写进 {ol_ok}，再跑 next 写样集。",
                   f"python3 {me} outline --project {P} --range {window[0]}-{window[-1]}")

    # 样集认可以后才并行：样集是全季的口味基准，没定之前同时写几集只会一起返工
    par = args.parallel if os.path.exists(approved) else 1
    fixes, passed = [], set()

    def seam_step():
        todo = open_seams(out, passed)
        if not todo:
            return None
        return say("4 衔接", "下面几对是同时写的相邻两集，下一集是照计划的出口状态开头的。逐对看上一集结尾和下一集开头接不接得上："
                   "人在哪、谁知道了什么、钱和东西在谁手里、隔了多久。接不上的只改下一集开头几行（或上一集最后几行），"
                   "改完跑那一集的 check；全部接上了跑 mark 记下来，再跑 next。",
                   {"seams": seam_digest(out, todo),
                    "mark": f"python3 {me} seam --project {P} --range {todo[0][1]}-{todo[-1][1]} --mark"})

    # 不并行时一次只发一集：上一集 check 没过，不给下一集。并行时一次发一卷里连着的几集，各派一个子代理
    for i, n in enumerate(window):
        if i == 1 and not os.path.exists(approved):
            return say("4 样集", f"第 {window[0]} 集样集写完了，交给用户看。用户认可后，把用户的原话写进 {approved}，再继续。")
        draft, impl = episode_files(out, n)
        if par > 1 and i >= 1 and not has_speech(draft):
            if fixes:
                break
            s = seam_step()
            if s is not None:
                return s
            batch = [n]
            for k in window[i + 1:]:
                if len(batch) >= par or (k - window[0]) % VOLUME == 0 or has_speech(episode_files(out, k)[0]):
                    break
                batch.append(k)
            rng = f"{batch[0]}-{batch[-1]}"
            # 同时写，下一集就拿不到上一集写出来的结尾：先把每集的出口状态定下来，任务包照计划交接
            # 卷纲就是这几集的集纲：每拍怎么演、新剧钩子、出口状态都由主线程先定，写手照着写台词
            prev_ok = i == 0 or EXIT_STATE.search(_read(episode_files(out, window[i - 1])[1]))
            plan = ([] if prev_ok else [window[i - 1]]) + [
                k for k in batch if not os.path.exists(episode_files(out, k)[1])
                or outline_gaps(_read(episode_files(out, k)[1]), need_exit=k != batch[-1])]
            if plan:
                return say("4 卷纲", f"第 {rng} 集要同时写，先把这几集的集纲定下来，写手照它写台词，相邻两集也照它交接。先跑 cmd 生成任务包和骨架，"
                           f"再填这几份实现表：{'、'.join(os.path.basename(episode_files(out, k)[1]) for k in plan)}。"
                           f"照全季地图和节拍表，每拍「怎么演」写一两句（{PLAY_MIN}-{PLAY_MAX} 字）：谁对谁做了什么、结果怎样，不写台词原句；"
                           "一集之内不跳时间，原剧一集里办成的事（一晚上赚够钱），新外壳换成当场办得成的办法，不写「三个月后」；"
                           "写上「新剧钩子」；「出口状态」写结束时人在哪、谁知道了什么、钱和东西在谁手里（最后一集可以留给写手）。"
                           "计划要加人、有人离场的，同时写「加人：」「离场：」。填完跑 "
                           f"`python3 {me} outline --project {P} --range {rng}` 自查并出分集大纲，passed 了再跑 next。",
                           brief_cmd(rng), session=fresh_for(i, n))
            bpath = os.path.join(out, "batches.json")
            batches = load_sheet(bpath) if os.path.exists(bpath) else []
            if batch not in batches:
                batches.append(batch)
                with open(bpath, "w", encoding="utf-8") as f:
                    json.dump(batches, f)
            tasks = [{"ep": k, "brief": os.path.join(out, f"brief-{k:03d}.md"), "draft": episode_files(out, k)[0],
                      "impl": episode_files(out, k)[1], "model": tier_text(k)} for k in batch]
            for t in tasks:
                t["prompt"] = (f"你只写第 {t['ep']} 集，不派子代理，一次只调一个工具。读一次 {t['brief']}（任务包：规则、节拍表、出场、check 命令都在里面），"
                               f"照它写 {t['draft']} 和 {t['impl']}；写完跑任务包里的 check，按 fix 的行号只改那几行，改到 passed。"
                               "不许用「略」「同上」占位。只写这两个文件，返回不超过 3 行。")
            return say("4 正文", f"先跑 cmd 重新生成第 {rng} 集的任务包（带上刚定的出口状态），再写这 {len(batch)} 集：每集派一个子代理（照 dispatch 一次一个），"
                       "按 parallel 里的 model 选模型，任务书就用那一集的 prompt 原文。全部返回后你再跑 next。", brief_cmd(rng), parallel=tasks, session=fresh_for(i, n))
        if not has_speech(draft):  # 集纲阶段已经生成了空骨架：没台词就是还没写
            tier, why = model_tier(n, sheet_all, sheet_eps, last_ep)
            return say("4 正文", f"生成第 {n} 集的任务包，读一次 out/brief-{n:03d}.md 就开写，这一轮只写这一集，写完跑包里的 check 命令。",
                       brief_cmd(n), model=tier, why=why, session=fresh_for(i, n))
        code, res = _run(cmd_check, draft=draft, extract=ex, sheet=ba, impl=impl, min_total=args.min_total, sec=args.sec, cast=cpath)
        if code:
            # 每个写过台词、没过的版本记一次（空骨架不算）；同一集改了两版还没过，升主力模型
            with open(draft, "rb") as f:
                raw = f.read()
            h = hashlib.sha1(raw).hexdigest()[:12]
            seen = attempts.setdefault(str(n), [])
            if h not in seen and has_speech(draft):
                seen.append(h)
                os.makedirs(out, exist_ok=True)
                with open(apath, "w", encoding="utf-8") as f:
                    json.dump(attempts, f, ensure_ascii=False, indent=1)
            tier, why = model_tier(n, sheet_all, sheet_eps, last_ep, len(seen))
            if par <= 1 or i == 0:
                return say("4 正文", f"第 {n} 集还有要改的地方（没写的拍、用「略」顶替的也在里面），改完再跑 next。{FIX_HOW}",
                           {"draft": draft, "fix": res.get("fix")}, model=tier, why=why)
            fixes.append({"ep": n, "draft": draft, "fix": res.get("fix"), "model": tier_text(n, len(seen)), "prompt": (
                f"你只改第 {n} 集：{draft}。不派子代理，一次只调一个工具。下面每条 fix 按行号用编辑工具只改那几行，不整集重写：\n"
                + json.dumps(res.get("fix"), ensure_ascii=False) + f"\n{FIX_HOW}"
                f"改完跑 {os.path.join(out, f'brief-{n:03d}.md')} 里的 check，改到 passed。只改这一个文件，返回不超过 3 行。")})
            if len(fixes) >= par:
                break
            continue
        passed.add(n)
    if fixes:
        return say("4 正文", f"这 {len(fixes)} 集还有要改的地方。每集派一个子代理改（照 dispatch 一次一个，按 model 选模型），任务书就用那一集的 prompt 原文。"
                   "全部返回后你再跑 next。", parallel=fixes)
    s = seam_step()
    if s is not None:
        return s
    if L["mode"] == "variant":
        return say("5 交付", "全部集检查通过。跑 deliver：合并全季稿、按规范命名、出原剧对照表和交付说明、和同一部原剧的其他变体查重，"
                   "版本号自动加一。然后把 delivery/ 里这一版的文件交给用户。",
                   f"python3 {me} deliver --project {P}" + (f" --min-total {args.min_total}" if args.min_total else ""))
    return say("5 交付", "全部集检查通过。合并成一份全季稿，出对照表给用户审，再出 Word。",
               f"python3 {me} gate <合并稿> --extract {ex} --sheet {ba} --pair-out 对照.md")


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


def workspace_step(L, say, me):
    """原剧工作区里，提取和热播榜之后的迭代五闸：问方向 → 拆骨 → 方案三选一 → 档位复核 → 迭代梗概和人物小传 → 立项。"""
    W = L["W"]
    vs = variants(W)
    prior = "；".join(f"{v['id']}《{v['title']}》{v.get('axes') or v.get('shell', '')}" for v in vs)
    sh = L["shells"]
    head = f"## 第{len(vs) + 1}轮"
    going = workspace.continue_cmds(W, me)
    if going and head not in _read(sh):
        # 已经有新剧在写：回工作区多半是走错了。用户明确要再裂变一部，才在 shells.md 加新一轮的标题
        return say("2 已有变体", "这部原剧已经有新剧在写，接着写就跑 continue 里那部的 next（最近动过的排第一），不要在工作区出新方案，"
                   "也不要读别的变体目录的文件。只有用户明确说「再裂变一部」时，才在 shells.md 末尾加一行「" + head + "」，再跑工作区的 next。",
                   {"continue": going})
    sec = _read(sh).split(head)[-1] if head in _read(sh) else ""
    fis = "references/fission.md"
    stage, gaps = iterate_gaps(sec)
    fix = ("还缺：" + "；".join(gaps) + "。") if gaps else ""
    # 1.13.2 的方案 todo 没写文件名，模型新建了 schemes.md，next 读不到，连报四次「方案只有 0 个」
    lost = stray_rounds(W, sh)
    if lost:
        fix = f"{'、'.join(lost)} 不算数：next 只读 {sh}。把里面的内容挪进 {sh} 的「{head}」这一节，删掉那个文件，再跑 next。" + fix
    where = f"都写在 {sh} 的「{head}」这一节里，不新建别的文件。"
    seen = (f"next 在 {sh} 的「{head}」里读到的是：\n" + sec.strip()[:400]) if sec.strip() else f"{sh} 里没有「{head}」这一节。"
    if stage == "方向":
        return say("2 方向", "迭代第一步只问方向，问完就停：「这次迭代走哪个方向？国内同时代换行业、古代→现代、现代→古代、年代→现代，还是别的？」"
                   "不附带方案、档位、待确认清单。用户答了，在 " + sh + f" 末尾追加「{head}」和一行「方向：用户原话」，再跑 next。"
                   + (f"这部原剧已经裂变过：{prior}，提醒用户新方向要和它们拉开。" if vs else ""))
    if stage == "拆骨":
        return say("2 拆骨", f"{fix}拆骨写的是**原剧本身**：原剧的人名、身份、故事，不套方向、不换人设、不换时代，换是下一步方案包的事。"
                   f"在 {sh} 的「{head}」下写「### 拆骨」：核心母题、故事梗概（100-300 字）、人物小传（- 姓名｜身份｜经历）、"
                   "关键故事点（带集号的转折和卡点）。全部从 extract/source 和 beats 里来，不凭印象。"
                   f"情绪曲线、爽点等级、张力点自己心里有数，不写给用户。格式见 {fis}「闸2 拆骨」。写完跑 next。")
    if stage == "拆骨确认":
        return say("2 拆骨确认", f"拆骨写好了。把 {sh} 发给用户，第一句说明「这是原剧的骨架，还没换人设；下一步出三个方案包才换职业、地点和事件」，"
                   "请用户确认原剧有没有拆对，不要说成新方案。用户认可后，在 {sh} 的「### 拆骨」末尾写一行「拆骨确认：用户原话」，再跑 next。")
    if stage == "方案":
        return say("2 方案", f"{fix}出 3 个完整方案包，写进 {sh} 的「{head}」下面，标题「### 方案1」「### 方案2」「### 方案3」，{where}每包一组："
                   "男主职业、女主职业、背景、地点、核心事件（成套，不拆散）。三个方案都必须先换主角的职业和身份："
                   "只换时代或地点、人设还是原剧那一套，就是翻译，不算迭代；方向是古代就把职业换成那个时代真实存在的行当。每包另加「档位预判：精准迭代/精品迭代 + 理由」和「剧名候选：」3 个《剧名》。"
                   "顺序是人设→地点→事件：先换职业，地点、道具、交易场、对手跟着职业推出来，事件最后动，原事件在新行业里不存在才换整件事。"
                   f"选手法查 references/techniques.md 的决策树。热播榜只作参考，不照抄榜上的设定。方向照「方向：」那行。细则见 {fis}「闸3」。"
                   f"9 个剧名先一起跑 `python3 {me} title-check --workspace {W} <剧名…>`，过了再跑 next。"
                   + (f"已有变体：{prior}，新方案和它们的职业、地点不能撞。" if vs else ""), evidence=seen)
    if stage == "方案选定":
        return say("2 方案选定", f"3 个方案包写好了。把 {sh} 发给用户三选一（可以连剧名一起选）；用户选定后，在 {sh} 的「{head}」这一节末尾写「选定：方案X《剧名》」，再跑 next。")
    if stage == "档位复核":
        return say("2 档位复核", "用户选定了方案。复核档位：把新职业换回原职业，剧情还成立吗？成立是精准迭代，不成立是精品迭代。"
                   f"在 {sh} 选定那行下面写「档位复核：判断过程 → 精准迭代/精品迭代」，{where}"
                   "跟这个方案的档位预判不一样，就停下来请用户定档；一样就接着跑 next。", evidence=seen)
    if stage == "梗概":
        return say("2 梗概", f"{fix}在 {sh} 的「{head}」下面写「### 迭代梗概」和「### 迭代人物小传」，{where}五段固定模板（{fis}「闸5」）："
                   "迭代剧名、定位表（时代、地域、方式、核心四行；方式写叙事方式）、详版梗概 400-600 字、精简梗概 300 字以内（详版的压缩）、"
                   "与原剧对照表（| 承重位 | 原剧 | 迭代版 |，至少 6 行，最后一行卡点）；人物小传每人一行七项。"
                   "只换人名地名道具不算迭代。写完跑 next。", evidence=seen)
    if stage == "梗概确认":
        return say("2 梗概确认", f"迭代梗概和人物小传写好了。把 {sh} 发给用户确认；用户认可后在 {sh} 的「{head}」这一节末尾写一行「梗概确认：用户原话」，再跑 next 立项。")
    story = _block(sec, "迭代梗概")
    title = re.search(r"《([^》]+)》", _field(story, "迭代剧名")).group(1)
    plan = re.search(r"^选定[:：]\s*(方案\s*\S+?)(?:\s|《|$)", sec, re.M).group(1).replace(" ", "")
    axes = "·".join(re.sub(r"^.*?[:：｜|]\s*", "", ln).strip(" |")
                    for ln in story.splitlines() if re.match(r"\s*(时代|地域|方式|核心)\s*[:：｜|]", ln))[:80]
    return say("2 立项", f"用户确认了迭代梗概。跑 cmd 立项《{title}》，之后所有命令都用 --project 指向新建的变体目录，在那里跑 next。"
               "圣经照这一轮的迭代梗概、人物小传和选定方案写。",
               f"python3 {me} variant --workspace {W} --title {title} --shell {plan} --axes '{axes}'")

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


def cmd_progress(args):
    """给主线程看的一页进度：每集一行，写没写、过没过、字数多少、该用哪档模型。主线程汇报只用它，不读正文和长 JSON。"""
    L = layout(args.project)
    apply_targets(L["P"], args)
    ex, out, ba = L["ex"], L["out"], L["ba"]
    m = load_sheet(os.path.join(ex, "manifest.json"))
    sheet = load_sheet(ba)
    sheet_eps = {e["ep"]: e for e in sheet.get("episodes", [])}
    last_ep = max(int(k) for k in m["episodes"])
    apath = os.path.join(out, "attempts.json")
    attempts = load_sheet(apath) if os.path.exists(apath) else {}
    window = [n for n in parse_range(args.range) if n in m["present"]] if args.range else m["present"]
    rows, todo = [], []
    for n in window:
        draft, impl = episode_files(out, n)
        tier, _ = model_tier(n, sheet, sheet_eps, last_ep, len(attempts.get(str(n), [])))
        if not has_speech(draft):
            todo.append(n)
            continue
        code, res = _run(cmd_check, draft=draft, extract=ex, sheet=ba, impl=impl, min_total=args.min_total, sec=args.sec, cast=L["cast"])
        with open(draft, encoding="utf-8") as f:
            st = episode_stats(n, split_episodes(f.read()).get(n, ""))
        verdict = "过" if not code else f"没过 {res.get('count', 0)} 条"
        rows.append(f"| {n} | {verdict} | {st['totalHan']} | {st['speechHan']} | "
                    f"{'主力' if tier == 'main' else '轻量'} |")
    done = [r for r in rows if "| 过 |" in r]
    stock = season_stock(out)
    heavy = sorted(((k, v) for k, v in stock.items() if len(v) > max(1, len(window) // STOCK_GAP)), key=lambda x: -len(x[1]))
    print("\n".join([f"已过 {len(done)} 集，没过 {len(rows) - len(done)} 集，没写 {len(todo)} 集"
                     + (f"（{todo[0]}-{todo[-1]}）" if todo else ""),
                     "套路反应超量（每 10 集最多一次）：" + ("；".join(f"「{k}」{len(v)} 集" for k, v in heavy) if heavy else "无"), "",
                     "| 集 | check | 全文字数 | 口播字数 | 模型 |", "|---|---|---|---|---|", *rows]))
    return 0 if len(done) == len(window) else 2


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


def cmd_outline(args):
    """把实现表拼成分集大纲给用户看：每集新剧钩子、每拍怎么演、出口状态。哪集写得太薄就列出来，不拿一句话梗概充数。"""
    if args.file:  # 用户给的现成集纲文档（不是实现表拼出来的）：改完拿它数字数，passed 才算改完
        rows, thin = outline_file_gaps(_read(args.file), args.min or PLOT_MIN, args.max or 10 ** 6,
                                       parse_range(args.range) if args.range else None)
        print(json.dumps({"passed": bool(rows) and not thin, "episodes": len(rows),
                          "shortest": sorted(rows, key=lambda r: r["han"])[:5], "thin": thin[:40]},
                         ensure_ascii=False, indent=1))
        return 0 if rows and not thin else 2
    L = layout(args.project)
    out = L["out"]
    m = load_sheet(os.path.join(L["ex"], "manifest.json"))
    window = [n for n in parse_range(args.range) if n in m["present"]] if args.range else m["present"]
    doc, thin = ["分集大纲", ""], []
    walls = paywall_eps(L["P"])
    if not walls:
        thin.append({"ep": 0, "gaps": ["season-map.md 还没有「卡点：」一行：写上付费卡点在第几集，如「卡点：7、16、31」"]})
    for n in window:
        text = _read(episode_files(out, n)[1])
        if not text:
            thin.append({"ep": n, "gaps": ["实现表还没生成：先跑 brief"]})
            continue
        gaps = outline_gaps(text, need_exit=n != window[-1])  # 最后一集怎么收可以留给写手
        if not PLAY.search(text) and has_speech(episode_files(out, n)[0]):
            gaps = []  # 正文已经写了的老格式实现表：不回头补集纲
        elif not PLAY.search(text):
            gaps.append("实现表没有「怎么演」行（老骨架）：跑 brief --force 重出骨架，或照 EN-Bk 怎么演：的格式补上")
        if gaps:
            thin.append({"ep": n, "gaps": gaps})
        hook, ex = IMPL_HOOK_NEW.search(text), EXIT_STATE.search(text)
        # 给用户看的格式：第N集：集名 / 一段情节 / 【钩子】。出口状态、潜台词留在实现表里给写手
        title = EP_TITLE.search(text)
        plot = "".join(w.strip().rstrip("。；，") + "。" for _, w in PLAY.findall(text) if w.strip())
        pay = NEW_PAYOFF.search(text)
        doc += [f"第{n}集：{title.group(1).strip() if title else '（没写集名）'}{'　【付费卡点】' if n in walls else ''}",
                plot or "（实现表是老格式，正文已写）",
                f"【钩子】{hook.group(1).strip() if hook else '（没写）'}"]
        if pay:
            doc.append(f"【爽点】{pay.group(1).strip()}")
        frame = source_field(L["ex"], n, "剧情框架", 100)
        if frame:  # 原剧对照：审集纲时一眼看出结构跑没跑、爽点缩没缩
            doc.append(f"> 原剧本集：{frame}" + (f"｜原剧爽点：{source_field(L['ex'], n, '核心爽点', 60)}" if pay else ""))
        doc.append("")
    path = os.path.join(out, "分集大纲.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(doc))
    print(json.dumps({"passed": not thin, "outline": path, "thin": thin[:20]}, ensure_ascii=False, indent=1))
    return 0 if not thin else 2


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


def cmd_deliver(args):
    """变体交付：全部集过 check 才合并；按 references/naming.md 命名，版本号自动加一；出原剧对照表、交付说明，
    和同一部原剧的其他变体查重、查撞名。"""
    import datetime
    import glob
    import subprocess
    L = layout(args.project)
    if L["mode"] != "variant":
        print(json.dumps({"error": "deliver 只在变体目录里用（有 variant.json）。老的单项目目录照 references/workflow.md 第 5 步手动出"}, ensure_ascii=False))
        return 1
    P, ex, ba, out, dv = L["P"], L["ex"], L["ba"], L["out"], L["delivery"]
    apply_targets(P, args)
    meta = load_sheet(os.path.join(P, "variant.json"))
    t = meta["title"]
    m = load_sheet(os.path.join(ex, "manifest.json"))
    window = [n for n in parse_range(args.range) if n in m["present"]] if args.range else m["present"]
    bad = []
    for n in window:
        draft, impl = episode_files(out, n)
        if not has_speech(draft):
            bad.append(f"第{n}集还没写")
            continue
        code, res = _run(cmd_check, draft=draft, extract=ex, sheet=ba, impl=impl, min_total=args.min_total, sec=None, cast=L["cast"])
        if code:
            bad.append(f"第{n}集 check 没过（{res.get('count', 0)} 条）")
    if bad:
        print(json.dumps({"error": "还有集没过，不能交付", "problems": bad[:30]}, ensure_ascii=False, indent=1))
        return 2
    bible = open(os.path.join(P, "bible.md"), encoding="utf-8").read() if os.path.exists(os.path.join(P, "bible.md")) else ""
    bios = bible_bios(bible)
    if not bios:
        print(json.dumps({"error": "bible.md 里没有「## 人物小传」一节。补上（每人一段：身份、性格、说话特点、和主角的关系，不写外形），"
                                   "交付时它原样放在剧本开头"}, ensure_ascii=False))
        return 2
    os.makedirs(dv, exist_ok=True)
    vers = [int(x) for p in glob.glob(os.path.join(dv, f"《{t}》剧本_v*_*.md")) for x in re.findall(r"_v(\d+)_", p)]
    v = max(vers, default=0) + 1
    day = datetime.date.today().strftime("%Y%m%d")
    name = lambda kind, ext="md": os.path.join(dv, f"《{t}》{kind}_v{v}" + (f"_{day}" if kind == "剧本" else "") + f".{ext}")
    body, impls, done = [], [], set()
    for n in window:
        draft, impl = episode_files(out, n)
        if draft in done:  # 老的批次文件一份里有好几集，只合一次
            continue
        done.add(draft)
        # 一轮一行的稿子在这里按标点拆成 ≤20 字的行：写手只管把话说顺，拆行是脚本的活
        body.append(split_speech_lines(COMMENT.sub("", open(draft, encoding="utf-8").read())).strip())
        if os.path.exists(impl):
            impls.append(open(impl, encoding="utf-8").read().strip())
    merged = f"# 《{t}》\n\n## 人物小传\n\n{bios}\n\n## 正文\n\n" + "\n\n".join(body) + "\n"
    last = sorted(glob.glob(os.path.join(dv, f"《{t}》剧本_v{v - 1}_*.md")))
    if last and open(last[-1], encoding="utf-8").read() == merged:  # 稿子没改就不出新版本，免得一堆内容一样的 v2、v3
        print(json.dumps({"unchanged": f"v{v - 1}", "file": os.path.basename(last[-1]),
                          "todo": "稿子和上一版一模一样，没出新版本。改过稿再交付"}, ensure_ascii=False))
        return 0
    script = name("剧本")
    with open(script, "w", encoding="utf-8") as f:
        f.write(merged)
    impl_all = os.path.join(out, "impl-merged.md")
    with open(impl_all, "w", encoding="utf-8") as f:
        f.write("\n\n".join(impls) + "\n")
    pair = name("原剧对照表")
    _, g = _run(cmd_gate, draft=script, extract=ex, sheet=ba, impl=impl_all, pair_out=pair,
                min_line_ratio=0.7, min_speech_ratio=0.6, max_speech_ratio=1.3)
    _, vo = _run(cmd_voice, draft=script, min_total=args.min_total, min_speech=None, max_speech=None, max_tics=None, max_run=None)
    # 同一部原剧的其他变体：剧本最像的地方和撞名
    others, corpus_parts, my_cast = [], [], set(load_sheet(L["cast"]).values()) if os.path.exists(L["cast"]) else set()
    clash = {}
    for ov in variants(L["W"]):
        od = os.path.join(L["W"], ov["dir"])
        if os.path.abspath(od) == P:
            continue
        latest = sorted(glob.glob(os.path.join(od, "delivery", "*剧本_v*.md")))
        src = latest[-1:] or sorted(glob.glob(os.path.join(od, "out", "draft-*.md")))
        if src:
            others.append(ov["id"])
            corpus_parts += [open(p, encoding="utf-8").read() for p in src]
        oc = os.path.join(od, "cast.json")
        if os.path.exists(oc):
            for nm in (set(load_sheet(oc).values()) & my_cast) - {""}:
                if len(nm) >= 2 and nm not in GENERIC_ROLES:
                    clash.setdefault(nm, []).append(ov["id"])
    dup_hits = []
    if corpus_parts:
        corpus = os.path.join(out, "other-variants.txt")
        with open(corpus, "w", encoding="utf-8") as f:
            f.write("\n".join(corpus_parts))
        _, d = _run(cmd_dup, draft=script, source=corpus, k=8)
        dup_hits = d.get("hits", [])
    docx = name("剧本", "docx")
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "to_docx.py"), script, docx],
                       capture_output=True, text=True)
    docx_note = "已生成" if r.returncode == 0 and os.path.exists(docx) else f"没生成（{(r.stderr or r.stdout).strip()[-80:] or '缺 python-docx'}），装 requirements-docx.txt 后重跑 deliver"
    sm = vo.get("summary", {})
    short = [f"第{x['ep']}集" for x in vo.get("failed", [])]
    review = sorted(glob.glob(os.path.join(dv, f"《{t}》审查报告_v{v}.md")))
    prev = sorted(set(vers))
    notes = [f"# 《{t}》交付说明 v{v}", "",
             f"- 变体：{meta['id']}　外壳：{meta.get('axes') or meta.get('shell', '')}",
             f"- 原剧：《{(workspace._load(os.path.join(L['src'], 'template.json'), {}) or {}).get('title', '?')}》　集数：{len(window)}　日期：{day}",
             f"- 剧本：`{os.path.basename(script)}`；Word：{docx_note}",
             f"- 全文字数：最少 {sm.get('totalHanMin')}、中位 {sm.get('totalHanMedian')}、最多 {sm.get('totalHanMax')}"
             + (f"；低于 {args.min_total} 的：{'、'.join(short)}" if args.min_total and short else ""),
             f"- 逐集 check：全部通过（{len(window)} 集）",
             f"- 原剧对照：`{os.path.basename(pair)}`，gate {'通过' if g.get('passed') else '有问题：' + '；'.join(g.get('problems', [])[:5])}",
             "- 和其他变体查重（连续 8 字）：" + ("没有其他变体" if not others else "对照 %s，重合 %d 处" % ("、".join(others), len(dup_hits))),
             "- 和其他变体撞名：" + ("；".join("%s（%s）" % (k, "、".join(v)) for k, v in clash.items()) or "无"),
             f"- 剧本审查：{'`' + os.path.basename(review[0]) + '`' if review else '还没跑 drama-review，审查报告存成《' + t + '》审查报告_v' + str(v) + '.md 放进 delivery/'}",
             f"- 以前的版本：{'、'.join(f'v{x}' for x in prev) or '无（这是第一版）'}", ""]
    if dup_hits:
        notes += ["## 和其他变体重合最多的地方", ""] + [f"- 第 {h['line']} 行：{h['ngram']}" for h in dup_hits[:10]] + [""]
    with open(name("交付说明"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes))
    workspace.set_status(P, f"已交付 v{v}")
    print(json.dumps({"version": v, "files": [os.path.basename(p) for p in (script, docx, pair, name("交付说明")) if os.path.exists(p)],
                      "dir": dv, "crossVariantDup": len(dup_hits), "nameClash": clash,
                      "todo": "把 delivery/ 里这一版的文件交给用户，汇报时贴交付说明里的数，不要转述成“全部达标”"}, ensure_ascii=False, indent=1))
    return 0


class Parser(argparse.ArgumentParser):
    """参数错了不只报 usage：模型卡住时会猜子命令和参数（--force-step、outline --target…），把它领回 next。"""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n参数不对。不要猜子命令和参数：跑 python3 {os.path.abspath(__file__)} next "
                     "--project <项目目录>，照它给的 cmd 原样跑；它卡在同一步，就照它的 todo 改文件。\n")


def main():
    ap = Parser(description="DramaClone 检查工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("next", help="看项目进度，只给下一步做什么、跑什么命令")
    p.add_argument("--project", default=".")
    p.add_argument("--range", help="这一轮要做的集数，如 1-14；不给就是全季")
    p.add_argument("--legacy", action="store_true", help="用户明确要接着做老的单项目目录（extract/ 直接在里面）时才给")
    p.add_argument("--batch", type=int, help="已停用：正文一次只发一集。留着只为旧命令不报错")
    p.add_argument("--min-total", type=int, help="每集全文字数下限（和用户定的）")
    p.add_argument("--sec", type=int, help="单集时长上限（秒），用户明确要求压缩时才给")
    # 默认并行：后台派子代理（一条回复一个调用）在 WorkBuddy 上验证过（12-01），只有宿主派不了子代理才给 --parallel 1
    p.add_argument("--parallel", type=int, default=6,
                   help="一轮派几个子代理（拉窗口、提取、集纲、正文、改稿），默认 6，后台同时跑；宿主派不了子代理才给 1，一集一集来")
    p = sub.add_parser("outline", help="实现表拼成分集大纲给用户审：每拍怎么演、钩子、出口状态，太薄的集列出来")
    p.add_argument("--project", default=".")
    p.add_argument("--range")
    p.add_argument("--file", help="检查一份现成的集纲文档（第N集：…），逐集数情节字数，不读实现表")
    p.add_argument("--min", type=int, help=f"--file 时每集情节字数下限，默认 {PLOT_MIN}，用户定了就用用户的")
    p.add_argument("--max", type=int, help="--file 时每集情节字数上限，不给就不限")
    p = sub.add_parser("seam", help="并行写完的相邻两集：上一集结尾和下一集开头接不接得上")
    p.add_argument("--project", default=".")
    p.add_argument("--range", required=True, help="下一集的集号范围，如 12-15 就看 11|12 … 14|15")
    p.add_argument("--mark", action="store_true", help="看过、改好了，记下来，next 不再要")
    p = sub.add_parser("init", help="建原剧工作区，或找到已有的（同一部原剧只拉一次模板）")
    p.add_argument("--root", help="放所有原剧工作区的根目录；不给就用上次记住的")
    p.add_argument("--here", action="store_true", help="用户坚持把工作区放在这次会话的临时目录时才给")
    p.add_argument("--source-title", required=True, help="原剧名（模板的剧名）")
    p.add_argument("--template-id")
    p.add_argument("--library", help="personal / official")
    p.add_argument("--episodes-total", type=int, help="搜模板时结果里的 episodesTotal；有了它 next 才能一次把所有窗口分给子代理")
    p = sub.add_parser("title-check", help="核对新剧名合不合规范（references/naming.md）")
    p.add_argument("--workspace", required=True)
    p.add_argument("titles", nargs="+")
    p = sub.add_parser("variant", help="用户选定外壳和剧名后立项：建 V<编号>-<剧名>/ 变体目录")
    p.add_argument("--workspace", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--shell", required=True, help="选定的候选，如 候选B")
    p.add_argument("--axes", help="外壳四轴一句话：地域行业·主角身份·底牌形式·关系载体")
    p = sub.add_parser("deliver", help="变体交付：合并全季、规范命名、版本号加一、对照表、交付说明、跨变体查重")
    p.add_argument("--project", required=True, help="变体目录")
    p.add_argument("--range")
    p.add_argument("--min-total", type=int)
    p = sub.add_parser("progress", help="一页进度表：每集过没过、全文/口播字数、模型档，主线程汇报用")
    p.add_argument("--project", default=".")
    p.add_argument("--range")
    p.add_argument("--min-total", type=int)
    p.add_argument("--sec", type=int)
    p = sub.add_parser("scaffold", help="生成预填的节拍骨架（原剧钩子、轮次切片已填好）")
    p.add_argument("range")
    p.add_argument("--extract", required=True)
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("cast", help="生成/补全 原剧说话人→新剧人名 的选角表")
    p.add_argument("range")
    p.add_argument("--extract", required=True)
    p.add_argument("--cast", help="选角表路径；变体目录里是 <变体>/cast.json，不给就用 extract/cast.json")
    p = sub.add_parser("brief", help="逐集生成写手任务单 + 正文骨架 + 实现表骨架（一集一套文件）")
    p.add_argument("range")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--force", action="store_true", help="覆盖已有的正文/实现表骨架（任务单总是重写）")
    p.add_argument("--min-total", type=int, help="每集全文字数下限，写进任务包里的 check 命令")
    p.add_argument("--cast", help="选角表路径（变体目录的 cast.json）")
    p.add_argument("--sec", type=int, help="单集时长上限（秒）。不给就照原剧每集时长；用户或制作方明确要压时才给")
    p = sub.add_parser("check", help="写完一集马上跑：五项检查合一，只列要改的地方")
    p.add_argument("draft")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True)
    p.add_argument("--impl")
    p.add_argument("--min-total", type=int)
    p.add_argument("--sec", type=int, help="单集时长上限（秒）；不给就只和原剧比（不超过原剧口播的 1.3 倍）")
    p.add_argument("--cast", help="选角表路径（变体目录的 cast.json）")
    p = sub.add_parser("presence", help="出场逻辑：场内在场一致、每集出场对原剧名册、离场后回来要交代")
    p.add_argument("draft")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True)
    p.add_argument("--cast", help="选角表路径（变体目录的 cast.json）")
    p.add_argument("--impl", help="实现表；同目录的 impl-*.md 会一起读，用来认「加人/离场/回归」声明")
    p = sub.add_parser("stash", help="把取到的模板窗口（宿主存的工具输出文件）原样收进 raw/")
    p.add_argument("files", nargs="*", help="不给就自己找最近 24 小时宿主存下的这部剧的窗口结果；也可以直接给「Full output saved to:」后面的路径")
    p.add_argument("--raw", required=True, help="工作区的 source/extract/raw")
    p = sub.add_parser("source", help="把拉片模板落成逐集原文 + manifest + 查重语料")
    p.add_argument("input", help="整份模板 JSON，或逐集 evidence JSON 所在目录")
    p.add_argument("--out", required=True, help="extract 目录")
    p = sub.add_parser("sheet", help="校验节拍表格式，并检查节拍里有没有混进原剧专名")
    p.add_argument("sheet")
    p.add_argument("--manifest", help="source 生成的 manifest.json，用来核对 gaps")
    p.add_argument("--min-beats", type=int, default=4, help="每集节拍下限，默认 4")
    p.add_argument("--range", help="分批提取时只核这一段，如 1-14；交付全季前不带它再跑一次")
    p = sub.add_parser("align", help="集纲与节拍表的逐集对齐率")
    p.add_argument("sheet")
    p.add_argument("draft")
    p.add_argument("--min", type=float, default=0.85, help="对齐率下限，默认 0.85")
    p = sub.add_parser("fingerprint", help="扫描稿件里的原剧指纹词")
    p.add_argument("sheet")
    p.add_argument("draft")
    p.add_argument("--ignore", help="逗号分隔，确认是公共词的指纹")
    p.add_argument("--manifest", help="把原剧说话人名（含去姓变体）也加进指纹")
    p = sub.add_parser("voice", help="每集全文字数、口播字数、场数、括注套路、AI 腔；给阈值就成闸门")
    p.add_argument("draft")
    p.add_argument("--min-total", type=int, help="每集全文汉字下限（含 △ 和括注）")
    p.add_argument("--min-speech", type=int, help="每集口播汉字下限")
    p.add_argument("--max-speech", type=int, help="每集口播汉字上限")
    p.add_argument("--max-tics", type=int, help="每集 AI 腔命中上限，交付时用 0")
    p.add_argument("--max-run", type=int, help="同一人连说行数上限（中间没动作没接话），建议 3")
    p = sub.add_parser("rules", help="客户制作规则：每场说话人数、单句长度")
    p.add_argument("draft")
    p.add_argument("--max-speakers", type=int, default=4)
    p.add_argument("--max-han", type=int, default=20)
    p.add_argument("--require-annotation", action="store_true", help="项目要求句句带括注时才开")
    p.add_argument("--splittable", action="store_true", help="只看每个小句（交付时按标点拆行）；一轮一行的稿子自动开")
    p = sub.add_parser("library", help="校验口语形状库 library/oral-shapes.json")
    p.add_argument("--workspace", help="原剧工作区，有专用的 oral-shapes.json 就一起校验")
    p = sub.add_parser("dup", help="字面查重：列出与原剧语料重合的 k 字片段")
    p.add_argument("draft")
    p.add_argument("source")
    p.add_argument("--k", type=int, default=8)
    p = sub.add_parser("build", help="合成全季节拍表和指纹表")
    p.add_argument("extract")
    p.add_argument("base")
    p.add_argument("--out-beats", required=True)
    p.add_argument("--out-fp", required=True)
    p = sub.add_parser("gate", help="闸门：前置产物、体量对原剧、钩子对位；可出逐句对照表")
    p.add_argument("draft")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True, help="build 合成的 beats-all.json")
    p.add_argument("--impl", help="实现表；给了就检查原剧钩子/新剧钩子两行")
    p.add_argument("--pair-out", help="输出原剧/新剧逐句对照 md，给人审")
    p.add_argument("--min-line-ratio", type=float, default=0.7, help="新剧台词行数 / 原剧台词轮数 下限")
    p.add_argument("--min-speech-ratio", type=float, default=0.6, help="新剧口播字数 / 原剧口播字数 下限")
    p.add_argument("--max-speech-ratio", type=float, default=1.3, help="新剧口播字数 / 原剧口播字数 上限（时长照原剧）")
    args = ap.parse_args()
    try:
        return {"sheet": cmd_sheet, "align": cmd_align, "fingerprint": cmd_fingerprint, "voice": cmd_voice,
                "rules": cmd_rules, "dup": cmd_dup, "build": cmd_build,
                "source": cmd_source, "gate": cmd_gate, "next": cmd_next, "scaffold": cmd_scaffold,
                "cast": cmd_cast, "brief": cmd_brief, "check": cmd_check, "presence": cmd_presence,
                "progress": cmd_progress, "init": workspace.cmd_init, "stash": cmd_stash, "title-check": workspace.cmd_title_check,
                "variant": workspace.cmd_variant, "deliver": cmd_deliver, "seam": cmd_seam, "library": cmd_library,
                "outline": cmd_outline}[args.cmd](args)
    except (OSError, ValueError, KeyError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
