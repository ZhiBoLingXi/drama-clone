"""走一遍：造一部 12 集的假原剧，从搜模板开始一步一步跑真的 next，照它的 todo 补最少的文件，能走多远走多远。
每一步都开 DRAMA_CLONE_STRICT：next 的输出只要有相对路径、任务没带任务书、有任务没 dispatch，当场报错。
走到的最远一步低于 FLOOR 也算失败：防止哪天改坏了，流程半路就卡住而没人发现。pack.sh 经 smoke.py 跑它。"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CC = os.path.join(ROOT, "scripts", "clone_check.py")
EPS = 12
TITLE = "测试原剧"
# 走到这些步骤都算没退步；以后流程能自动走得更远，就把 FLOOR 往后挪
ORDER = ["1 提取", "2 选题灵感", "2 方向", "2 立项", "3 圣经", "3 地图", "3 体量", "3 集纲", "3 集纲审", "4 正文", "4 润色", "5 交付"]
FLOOR = "5 交付"


def run(args, cwd=None, env_extra=None):
    env = dict(os.environ, DRAMA_CLONE_STRICT="1", **(env_extra or {}))
    p = subprocess.run([sys.executable, "-B", CC, *args], capture_output=True, text=True, cwd=cwd, env=env)
    if p.returncode and "[strict]" in (p.stderr + p.stdout):
        raise SystemExit((p.stderr + p.stdout).strip())
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {"raw": p.stdout, "err": p.stderr, "code": p.returncode}


def shell(cmd):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True, env=dict(os.environ, DRAMA_CLONE_STRICT="1"))
    if p.returncode:
        raise SystemExit(f"命令失败：{cmd}\n{p.stdout[-800:]}{p.stderr[-800:]}")
    return p.stdout


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, indent=1))


LINES = ["你今天来得真早啊。", "账本拿来我看看。", "这个月的钱又少了三千块。", "我不信你一个人能扛下来。",
         "那就走着瞧，看谁先低头。", "门口那辆车是谁叫来的？", "别装了，我都听见了。", "明天一早把钥匙交出来。"]
WHO = ["林晚", "周叔", "林晚", "赵总"]


def window(a, b):
    eps = []
    for n in range(a, b + 1):
        turns = "\n".join(f"{(i * 9) // 60:02d}:{(i * 9) % 60:02d}.000 – 00:00.000\nSpeaker: {WHO[i % 4]}\nState: 平静\n"
                          f"Content: “{LINES[(i + n) % len(LINES)]}”" for i in range(14))
        eps.append({"episodeIndex": n, "hasRawMd": True,
                    "rawMd": f"## Storyline\n\n{turns}\n\n林晚在早市摆摊，周叔来催账，赵总的人在门口盯着。",
                    "outlineMd": f"**剧情框架：** 第{n}集，林晚守着摊子和账本。\n**核心爽点：** 林晚当场拆穿假账。\n"
                                 f"**结尾钩子：** 赵总在门口拿出第{n}张欠条。"})
    return {"body": {"data": {"template": {"id": "TPL", "title": f"《{TITLE}》", "episodesTotal": EPS, "visibility": "personal"},
                              "content": {"episodeOutlines": eps}}}}


def fill_beats(ex):
    for p in sorted(glob.glob(os.path.join(ex, "beats", "ep-*.json"))):
        j = json.load(open(p, encoding="utf-8"))
        for i, b in enumerate(j["beats"]):
            b.update({"function": ["主角受压", "反派加码", "主角亮底牌", "当场反转"][i % 4], "roles": ["林晚", "周叔"],
                      "emotion": [-2, -1, 1, 2][i % 4], "payoff": ["无", "信息差反讽", "即时打脸", "情感兑现"][i % 4],
                      "craft": "催账 → 顶回去（短句对冲）"})
        j.update({"hook": "反派亮出新筹码，主角被逼到墙角", "stateAfter": "主角保住摊子，欠条还在反派手里",
                  "powerUse": None, "moneyAndAssets": "摊子保住", "newCharacters": [], "fingerprints": ["欠条"],
                  "onScreen": ["林晚", "周叔", "赵总"]})
        write(p, j)


def bible(P):
    write(os.path.join(P, "bible.md"), "\n".join([
        "# 圣经", "", "## 人物", "", "### 苏禾", "说话：短句，爱反问，不说脏话", "示例台词：你说完了？轮到我了。／账在这，自己看。", "",
        "### 老韩", "说话：慢，绕弯子，句尾爱带「嘛」", "示例台词：这个事情嘛，不好说。／你还年轻嘛。", "",
        "### 钱总", "说话：命令句，从不解释", "示例台词：明天交钥匙。／我不听过程。", "",
        "## 人物小传", "- 苏禾｜女主｜26｜倔｜短发围裙｜守着修车铺｜1-12", "",
        "## 称呼和口吻", "| 谁 | 对谁 | 称呼 | 口吻 |", "|---|---|---|---|",
        "| 苏禾 | 老韩 | 韩叔 | 客气里带刺 |", "| 老韩 | 苏禾 | 小苏 | 长辈腔 |", "| 钱总 | 苏禾 | 苏老板 | 压人 |",
        "| 苏禾 | 钱总 | 钱总 | 不卑不亢 |", ""]))


def outline_impls(P, out):
    """集纲：照 next 的规则填每集实现表。字数、字段由 outline 校验，不过就把报错抛出来。"""
    for p in sorted(glob.glob(os.path.join(out, "impl-*.md"))):
        n = int(re.findall(r"\d+", os.path.basename(p))[-1])
        t = open(p, encoding="utf-8").read()
        plays = {b: f"苏禾把第{n}本账摊开对出假账，钱总的人只能先退。" for b in re.findall(rf"E{n}-B\d+", t)}
        for b, w in plays.items():
            t = re.sub(rf"(-\s*{b}[^\n]*怎么演[ \t]*[:：])[ \t]*$", lambda m, w=w: m.group(1) + w, t, flags=re.M)
        t = re.sub(r"(集名[ \t]*[:：])[ \t]*$", r"\g<1>修车铺里，账本对质", t, flags=re.M)
        t = re.sub(r"(新剧钩子[ \t]*[:：])[ \t]*$", rf"\g<1>钱总把第{n + 1}张欠条拍在柜台上，说明天来收铺子", t, flags=re.M)
        t = re.sub(r"(新剧爽点[ \t]*[:：])[ \t]*$", r"\g<1>苏禾当众拆穿假账，钱总的人灰头土脸地走了", t, flags=re.M)
        t = re.sub(r"(三查[ \t]*[:：])[ \t]*$", r"\g<1>修车铺真会记账；欠条真能逼人；苏禾不肯卖铺子是因为那是她爸留下的", t, flags=re.M)
        t = re.sub(r"(出口状态[ \t]*[:：])[ \t]*$", r"\g<1>苏禾在铺子里，钱总知道账被看穿了，欠条还在钱总手里", t, flags=re.M)
        write(p, t)


# 第 1 集的正文：硬伤都过，故意留两条口味上的毛病（「冷笑」两次、一句「空气中弥漫」）
DRAFT = {
    "E1-B1": ["场1-1 修车铺 日 内", "人物：苏禾 老韩 钱总", "△钱总的两个手下把卷帘门拉下一半，一左一右堵在门口，街上的人声一下子远了。",
              "△老韩把一沓单据放在柜台上，手指压着不松开。", "老韩（搓着手）：小苏啊，这个月的数嘛，对不上。",
              "苏禾：对不上？韩叔，账是你记的，还是我记的？", "钱总：少废话，钱呢。"],
    "E1-B2": ["△苏禾从柜台底下抽出一本油乎乎的账本，摔在千斤顶上。", "苏禾（冷笑）：钱在这儿，一笔一笔，自己翻。",
              "苏禾：不准？那你上个月签的字，也不准？", "老韩（冷笑）：签字归签字，做生意哪有不走样的。"],
    "E1-B3": ["钱总：我不听过程。三千块，少了就是少了。", "苏禾：少的三千，在韩叔那张收条上，要不要我念？",
              "老韩（往后缩）：小苏，话不能乱讲嘛。", "△苏禾把收条拍在账本上，空气中弥漫着机油味。"],
    "E1-B4": ["钱总（盯着收条）：老韩，这是你的字。", "老韩：钱总，我那是，我那是替铺子垫的！",
              "△老韩被两个手下一边一个架起来往外拖，鞋在水泥地上蹭出两道印子。", "△钱总没动，从怀里掏出一张折了三折的纸，慢慢展开，压在那本账本上面。",
              "钱总：账是清了。铺子的欠条，可不止这一张。", "△他把第二张欠条拍在柜台上，欠条上的红手印盖着苏禾父亲的名字，日期是三年前的冬天。",
              "△苏禾伸手去拿，钱总的手先一步按住了纸角。", "钱总：明天，我来收铺子。"],
}


def write_leg(P, cmd, env, seen):
    """4 正文往后：任务包只锁到拍、只附一页守则；任务包里的 check 命令原样能跑；口味项不拦（polish），
    全季过了 next 给一次「4 润色」，再跑就是交付，不在口味上打转。
    第 1 集是主力模型的集，默认走精简档；--pack full 出完整档（轻量模型的集默认就是它）。"""
    out = os.path.join(P, "out")
    shell(cmd + " --pack full")
    brief = open(os.path.join(out, "brief-001.md"), encoding="utf-8").read()
    for want in ("本集集纲", "## 写作守则", "谁说话（先开口的在前）", "交付时脚本按标点拆", "## 台词怎么活"):
        if want not in brief:
            raise SystemExit(f"完整档任务包里没有「{want}」")
    for gone in ("## 规则：去 AI 味", "## 规则：制作规则"):
        if gone in brief:
            raise SystemExit(f"任务包里还有「{gone}」：三份规则全文又附回来了")
    shell(cmd)
    brief = open(os.path.join(out, "brief-001.md"), encoding="utf-8").read()
    for want in ("本集集纲", "## 写作守则", "只看手法，话自己写", "口播不超过"):
        if want not in brief:
            raise SystemExit(f"精简档任务包里没有「{want}」")
    for gone in ("谁说话（先开口的在前）", "不超过 20 字", "不超过 4 个", "## 台词怎么活", "人是这么说话的", "口头禅"):
        if gone in brief:
            raise SystemExit(f"精简档任务包里还有「{gone}」：这一档只给目标、材料和几行格式")
    if any(re.search(r"\d+字[·）]", l) for l in brief.splitlines() if l.startswith("| E1-B")):
        raise SystemExit("节拍表里又逐轮排了说话顺序和字数：默认只锁到拍")
    if len(brief) > 6000:
        raise SystemExit(f"假剧第 1 集的任务包 {len(brief)} 字，超过 6000（1.13.18 是 10930）：看看又附了什么")
    dpath = os.path.join(out, "draft-001.md")
    lines = []
    for l in open(dpath, encoding="utf-8").read().splitlines():
        lines.append(l)
        lines += next((v for k, v in DRAFT.items() if l.startswith(f"<!-- {k}｜")), [])
    write(dpath, "\n".join(lines) + "\n")
    check = next(l for l in brief.splitlines() if l.startswith("- **写完跑**")).split("`")[1]
    o = subprocess.run(check, shell=True, capture_output=True, text=True)
    try:
        res = json.loads(o.stdout)
    except ValueError:
        raise SystemExit(f"任务包里的 check 命令跑不起来：{check}\n{o.stdout[-300:]}{o.stderr[-300:]}")
    if not res.get("passed") or res.get("polishCount") != 2 or res.get("pack") != "lean":
        raise SystemExit(f"口味项应该只进 polish、不拦 passed，第 1 集走精简档：{json.dumps(res, ensure_ascii=False)[:800]}")
    # --force 只重出空骨架：写过台词的正文、填过集纲的实现表原样留着
    before = [open(os.path.join(out, f), encoding="utf-8").read() for f in ("draft-001.md", "impl-001.md")]
    forced = json.loads(subprocess.run(cmd + " --force", shell=True, capture_output=True, text=True).stdout)
    if before != [open(os.path.join(out, f), encoding="utf-8").read() for f in ("draft-001.md", "impl-001.md")] or len(forced.get("kept", [])) != 2:
        raise SystemExit(f"brief --force 把写好的正文或集纲覆盖了：{json.dumps(forced, ensure_ascii=False)[:400]}")
    if not open(os.path.join(out, "runs.jsonl"), encoding="utf-8").read().strip():
        raise SystemExit("命令行跑的 check 没记进 runs.jsonl")
    steps = [run(["next", "--project", P, "--range", "1-1", "--min-total", "400"], env_extra=env) for _ in range(2)]
    seen += [x.get("step") for x in steps]
    if [x.get("step") for x in steps] != ["4 润色", "5 交付"] or "polish" not in steps[0]["parallel"][0]["prompt"]:
        raise SystemExit(f"过了硬伤以后应该先给一次润色、再给交付：{json.dumps(steps, ensure_ascii=False)[:1200]}")


def main():
    seen, stuck, trace = [], {}, []
    try:
        walk(seen, stuck, trace)
    finally:
        # WALK_TRACE=文件：把每次 next 的输出（临时目录换成 <R>）存下来，重构前后逐字对比
        if os.environ.get("WALK_TRACE"):
            write(os.environ["WALK_TRACE"], trace)


def walk(seen, stuck, trace):
    with tempfile.TemporaryDirectory() as R:
        env = {"HOME": R}  # remembered_root 写在 ~/.config 下：不碰用户真的配置
        root = os.path.join(R, "clones")
        r = run(["init", "--root", root, "--source-title", TITLE], env_extra=env)
        P = r["workspace"]
        args = []
        for _ in range(80):
            r = run(["next", "--project", P, *args], env_extra=env)
            trace.append(json.loads(json.dumps(r, ensure_ascii=False).replace(R, "<R>")))
            step, todo, cmd = r.get("step"), r.get("todo", ""), r.get("cmd")
            if not step:
                raise SystemExit(f"next 没给 step：{r}")
            seen.append(step)
            key = step + todo[:60]
            stuck[key] = stuck.get(key, 0) + 1
            if stuck[key] > 2:
                break
            ex = os.path.join(os.path.dirname(P) if os.path.exists(os.path.join(P, "variant.json")) else P, "source", "extract")
            if step == "1 提取" and isinstance(cmd, str) and "--episodes-total" in cmd:
                run(["init", "--root", root, "--source-title", TITLE, "--template-id", "TPL", "--library", "personal",
                     "--episodes-total", str(EPS)], env_extra=env)
            elif step == "1 提取" and r.get("parallel") and "window" in r["parallel"][0]:
                for t in r["parallel"]:
                    a, b = (int(x) for x in t["window"].split("-"))
                    write(os.path.join(ex, "raw", f"win-{a:03d}-{b:03d}.json"), window(a, b))
            elif step == "1 提取" and r.get("parallel") and "节拍表没过" in todo:
                if [t["ep"] for t in r["parallel"]] != [3] or "怀疑种子" not in r["parallel"][0]["prompt"]:
                    raise SystemExit(f"sheet 没过时应该只派第 3 集、问题写进任务书：{json.dumps(r, ensure_ascii=False)[:800]}")
                fill_beats(ex)  # 「子代理」照任务书改好
            elif step == "1 提取" and r.get("parallel"):
                fill_beats(ex)
                # 故意弄坏第 3 集的一个 payoff：走一遍也要经过「sheet 没过 → 按集派改」这一步
                p3 = os.path.join(ex, "beats", "ep-003.json")
                j3 = json.load(open(p3, encoding="utf-8"))
                j3["beats"][0]["payoff"] = "怀疑种子"
                write(p3, j3)
                # 第 4 集的 turns 写成逐个列举（WorkBuddy 子代理真这么写过，sheet 当场崩）：build 要收成区间，不算问题
                p4 = os.path.join(ex, "beats", "ep-004.json")
                j4 = json.load(open(p4, encoding="utf-8"))
                a, z = j4["beats"][0]["turns"]
                j4["beats"][0]["turns"] = list(range(a, z + 1))
                write(p4, j4)
            elif step == "1 提取" and isinstance(cmd, str):
                shell(cmd)
            elif step == "1 提取" and "节拍表没过" in todo:
                raise SystemExit("假剧的节拍表没过 sheet（是 walk.py 的 fill_beats 要补，不是 next 的问题）：\n"
                                 + json.dumps(cmd, ensure_ascii=False)[:1500])
            elif step == "1 提取":
                fill_beats(ex)
            elif step == "2 选题灵感":
                write(os.path.join(P, "market", "hot-20990101.md"), "# 热播榜\n- 逆袭\n")
            elif step.startswith("2 ") and step != "2 立项":
                # 一闸一闸往下写，每一闸的 next 输出都过一遍 strict、进快照
                full = open(os.path.join(ROOT, "tests", "iterate_round.md"), encoding="utf-8").read()
                # 写到下一闸的内容之前为止：这一闸刚好补齐
                cut = {"2 方向": "\n### 拆骨", "2 拆骨": "拆骨确认：", "2 拆骨确认": "\n### 方案1", "2 方案": "选定：",
                       "2 方案选定": "档位复核：", "2 档位复核": "\n### 迭代梗概", "2 梗概": "梗概确认："}.get(step)
                write(os.path.join(P, "shells.md"), full[:full.index(cut)] if cut else full)
            elif step == "2 立项":
                out = shell(cmd)
                P = json.loads(out)["variant"]
            elif step == "3 圣经":
                bible(P)
            elif step == "3 地图" and "season-map.md" in todo and not os.path.exists(os.path.join(P, "season-map.md")):
                write(os.path.join(P, "season-map.md"), "# 全季地图\n\n| 原剧 | 新剧 |\n|---|---|\n| 林晚 | 苏禾 |\n| 周叔 | 老韩 |\n| 赵总 | 钱总 |\n"
                      "\n## 第一卷 1-10\n交接状态：苏禾守住铺子。\n")
            elif step == "3 地图" and isinstance(cmd, str) and " cast " in cmd:
                shell(cmd)
                cpath = os.path.join(P, "cast.json")
                c = json.load(open(cpath, encoding="utf-8")) if os.path.exists(cpath) else {}
                c.update({"林晚": "苏禾", "周叔": "老韩", "赵总": "钱总"})
                write(cpath, c)
            elif step == "3 体量":
                args = ["--min-total", "400"]
            elif step == "3 集纲" and "卡点" in todo and isinstance(cmd, str) is False:
                with open(os.path.join(P, "season-map.md"), "a", encoding="utf-8") as f:
                    f.write("\n卡点：4、9\n")
            elif step == "3 集纲":
                if isinstance(cmd, str):
                    shell(cmd)
                outline_impls(P, os.path.join(P, "out"))
                for t in r.get("parallel") or []:
                    o = subprocess.run(t["check"], shell=True, capture_output=True, text=True)
                    if o.returncode:
                        raise SystemExit("假剧的集纲没过 outline（walk.py 的 outline_impls 要补）：\n" + o.stdout[-1500:]
                                         + "\n--- impl-001 现在是：\n" + open(t["impls"][0], encoding="utf-8").read()[:1500])
            elif step == "3 集纲审":
                write(os.path.join(P, "approved-outline.txt"), "可以")
            else:  # 4 正文：写第 1 集，走一遍 check 两档和润色，再停
                write_leg(P, cmd, env, seen)
                break
        far = max((ORDER.index(s) for s in seen if s in ORDER), default=-1)
        trail = " → ".join(dict.fromkeys(seen))
        if far < ORDER.index(FLOOR):
            raise SystemExit(f"走一遍只走到「{ORDER[far] if far >= 0 else '无'}」，没到「{FLOOR}」。\n走过：{trail}\n最后一步：{json.dumps(r, ensure_ascii=False)[:1500]}")
        print(f"walk ok：走到「{ORDER[far]}」，{len(seen)} 次 next，全部过 strict。走过：{trail}")


if __name__ == "__main__":
    main()
