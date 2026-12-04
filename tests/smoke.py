"""打包前的冒烟检查：pack.sh 先跑它，不过不出包。只用标准库，不依赖任何项目数据。"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
bad = []

# 1. 顶层不许重名，跨模块也不许：1.11.10 新加的 EP_HEAD 盖掉了老的那个，中文集号「第四集」从此认不出，字数全算成 0
MODULES = sorted(f for f in os.listdir(os.path.join(ROOT, "scripts")) if f.endswith(".py"))
seen = {}
for fn in MODULES:
    for node in ast.parse(open(os.path.join(ROOT, "scripts", fn), encoding="utf-8").read()).body:
        names = ([t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else
                 [node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else [])
        for nm in names:
            if nm in seen and nm not in ("main",):  # hot_rank、to_docx 各有自己的 main
                bad.append(f"{nm} 在 {seen[nm]} 和 {fn}:{node.lineno} 定义了两次")
            seen[nm] = f"{fn}:{node.lineno}"

# 1b. 未定义的名字：1.13.0 换函数时把模块常量 MARKET_TTL_DAYS 一起删了，跑到那一步才 NameError。装了 pyflakes 才查
try:
    import subprocess
    out = subprocess.run([sys.executable, "-m", "pyflakes", *(os.path.join(ROOT, "scripts", f) for f in MODULES)],
                         capture_output=True, text=True).stdout
    bad += [ln for ln in out.splitlines() if "undefined name" in ln or "redefinition of unused" in ln]
except OSError:
    pass

import clone_check as cc  # noqa: E402

# 2. 中文和阿拉伯数字的集标题都认得
for head, n in (("# 第四集", 4), ("# 第12集", 12), ("## 第二十一集", 21)):
    if n not in cc.split_episodes(f"{head}\n\n场{n}-1 院子 日 外\n\n张三：你来了。\n"):
        bad.append(f"split_episodes 认不出「{head}」")

# 3. 一集台词能数出字数
st = cc.episode_stats(4, cc.split_episodes("# 第四集\n\n场4-1 院子 日 外\n\n张三：你今天来得真早啊。\n").get(4, ""))
if not st.get("speechHan"):
    bad.append("episode_stats 数不出口播字数")

# 4. 选角表：内心独白跟着本名走
if cc.cast_for({"黄鹂": "苏婉"}, 1).get("黄鹂（内心独白）") != "苏婉（内心独白）":
    bad.append("cast_for 的括号跟本名没生效")

# 5. 迭代五闸：一份写全的一轮能走到立项；逐闸删掉关键行，停在该停的那一闸
full = open(os.path.join(ROOT, "tests", "iterate_round.md"), encoding="utf-8").read()
for cut, want in (("", "立项"), ("梗概确认：可以\n", "梗概确认"), ("档位复核：", "档位复核"),
                  ("选定：方案1《队医一出手，全队跪了》\n", "方案选定"), ("拆骨确认：可以\n", "拆骨确认"),
                  ("方向：国内同时代，换行业\n", "方向")):
    sec = full.replace(cut, "", 1) if cut != "档位复核：" else full.replace("档位复核：", "复核记录：", 1)
    got, gaps = cc.iterate_gaps(sec)
    if got != want:
        bad.append(f"迭代五闸：去掉「{cut.strip() or '无'}」应停在「{want}」，实际「{got}」{gaps[:2]}")

# 6. 方案里的职业还是原剧身份：人设没换，停在「方案」
got, gaps = cc.iterate_gaps(full.replace("女主职业：队医兼理疗师", "女主职业：应聘保姆", 1))
if got != "方案" or not any("人设没换" in g for g in gaps):
    bad.append(f"方案职业和原剧身份一样没拦住：{got} {gaps[:1]}")

# 7. 方案写进了别的文件（1.13.2 时模型新建 schemes.md，next 连报「方案只有 0 个」）：todo 要点名 shells.md、点名那个文件，
#    同一个 todo 第 3 次要带上 next 实际读到的内容
import tempfile  # noqa: E402

with tempfile.TemporaryDirectory() as W:
    head, rest = full.split("### 方案1", 1)
    open(os.path.join(W, "shells.md"), "w", encoding="utf-8").write(head)
    open(os.path.join(W, "schemes.md"), "w", encoding="utf-8").write("### 方案1" + rest.split("### 迭代梗概")[0])
    said = []

    def say(step, todo, cmd=None, evidence=None, **kw):
        said.append((step, todo, cmd, evidence))
        kws.append(kw)
        return 0
    kws = []
    sh = os.path.join(W, "shells.md")
    nx = cc.Next.__new__(cc.Next)  # 只测五闸这一步：不走 __init__，把输出接到 say 上
    nx.L, nx.P, nx.me, nx.say = {"W": W, "P": W, "shells": sh, "mode": "workspace"}, W, "clone_check.py", say
    nx.workspace()
    step, todo, _, ev = said[-1]
    if step != "2 方案" or sh not in todo or "schemes.md" not in todo:
        bad.append(f"方案写进别的文件：todo 没点名 shells.md 或 schemes.md：{step} {todo[:120]}")
    if "决策树" not in (kws[-1].get("material") or {}).get("手法库", ""):
        bad.append("出方案这一步没把手法库带在 material 里")
    if not ev or "拆骨" not in ev:
        bad.append("方案这一步没带上 next 读到的内容（evidence）")
    if [cc.repeat_count(W, "k") for _ in range(3)] != [1, 2, 3] or cc.repeat_count(W, "k2") != 1:
        bad.append("repeat_count 数不对")

# 7b. 剧名比对：去空白和书名号，不吃字母 s（老正则把 \\s 写成了字符类里的反斜杠和 s）；模板标题带「全」也认同一部
if cc.safe_title("《Boss 来了》全") != "Boss来了全" or cc.safe_title("奈何妖妃有点萌") not in cc.safe_title("《奈何妖妃有点萌》全"):
    bad.append(f"safe_title 不对：{cc.safe_title('《Boss 来了》全')}")

# 8. init 的根目录名就是剧名（模型把剧名当根目录传）：退到上一级，不套「剧名/剧名」；那一层已有工作区就不动
import argparse  # noqa: E402
import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import workspace  # noqa: E402

with tempfile.TemporaryDirectory() as R:
    workspace.CONF = os.path.join(R, "conf.json")  # 不碰用户真的 ~/.config/drama-clone.json

    def init(root, title="庄园保姆，成了全家的白月光"):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            workspace.cmd_init(argparse.Namespace(root=root, source_title=title, template_id=None, library=None, here=True))
        return json.loads(buf.getvalue())["workspace"]
    w = init(os.path.join(R, "庄园保姆成了全家的白月光"))
    if os.path.dirname(w) != R:
        bad.append(f"init 根目录名是剧名时没退到上一级：{w}")
    nest = os.path.join(R, "老剧")
    os.makedirs(os.path.join(nest, "老剧", "source"))
    json.dump({"title": "老剧"}, open(os.path.join(nest, "老剧", "source", "template.json"), "w", encoding="utf-8"))
    if init(nest, "老剧") != os.path.join(nest, "老剧"):
        bad.append("init 把已经套了一层的老工作区丢了")

# 9. stash 认得 WorkBuddy 的 *-render.txt：{"content": "<JSON 字符串>"} 拆一层再收（1.13.5 时 51-52 窗口就这么漏了）
with tempfile.TemporaryDirectory() as R:
    raw = os.path.join(R, "ws", "source", "extract", "raw")
    os.makedirs(raw)
    json.dump({"title": "奈何妖妃有点萌"}, open(os.path.join(R, "ws", "source", "template.json"), "w", encoding="utf-8"))
    win = {"body": {"data": {"template": {"title": "《奈何妖妃有点萌》全", "episodesTotal": 52},
                             "episodeOutlines": [{"episodeIndex": n, "rawMd": "x" * 1200} for n in (51, 52)]}}}
    rp = os.path.join(R, "call_x-render.txt")
    json.dump({"content": json.dumps(win, ensure_ascii=False)}, open(rp, "w", encoding="utf-8"))
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        cc.cmd_stash(argparse.Namespace(raw=raw, files=[rp]))
    if json.loads(buf.getvalue()).get("saved") != ["51-52"]:
        bad.append(f"stash 没拆开 render 格式：{buf.getvalue()[:200]}")

# 10. 拉窗口：没记模板 id 先只搜（cmd 是带 --episodes-total 的 init）；记了就一窗一个子代理，prompt 里带 id 和集数、让子代理自己 stash
with tempfile.TemporaryDirectory() as R:
    W = os.path.join(R, "奈何妖妃有点萌")
    os.makedirs(os.path.join(W, "source", "extract", "raw"))
    os.makedirs(os.path.join(W, "market"))
    tpath = os.path.join(W, "source", "template.json")
    json.dump({"title": "奈何妖妃有点萌"}, open(tpath, "w", encoding="utf-8"))

    def nxt():
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            cc.cmd_next(argparse.Namespace(project=W, range=None, legacy=False, batch=None, min_total=None, sec=None, parallel=1))
        return json.loads(buf.getvalue())
    r = nxt()
    if "--episodes-total" not in (r.get("cmd") or "") or r.get("parallel"):
        bad.append(f"没记模板 id 时应该先只搜：{r.get('cmd')}")
    json.dump({"title": "奈何妖妃有点萌", "templateId": "T1", "library": "official", "episodesTotal": 52}, open(tpath, "w", encoding="utf-8"))
    r = nxt()
    ps = r.get("parallel") or []
    if [p["window"] for p in ps] != ["1-10", "11-20", "21-30", "31-40", "41-50", "51-52"] or '"episode_from": 1' not in ps[0]["prompt"] \
            or "T1" not in ps[0]["prompt"] or "stash" not in ps[0]["prompt"] \
            or "一次 Agent" not in r.get("dispatch", "") or "run_in_background" not in r.get("dispatch", ""):
        bad.append(f"拉窗口没分给子代理：{r.get('todo', '')[:80]} {ps[:1]}")

# 11. 提取任务带现成 prompt：绝对路径、EXTRACT.md、一次一个工具（主线程自己写的任务书丢过路径、几集合成一份）
with tempfile.TemporaryDirectory() as R:
    ex = os.path.join(R, "ws", "source", "extract")
    for d in ("raw", "source", "beats"):
        os.makedirs(os.path.join(ex, d))
    os.makedirs(os.path.join(R, "ws", "market"))
    json.dump({"title": "x", "templateId": "T", "episodesTotal": 12}, open(os.path.join(R, "ws", "source", "template.json"), "w", encoding="utf-8"))
    for n in range(1, 13):
        open(os.path.join(ex, "source", f"ep-{n:03d}.txt"), "w", encoding="utf-8").write(f"## 第{n}集\n")
        json.dump({"ep": n, "beats": [{"id": f"E{n}-B1"}]}, open(os.path.join(ex, "beats", f"ep-{n:03d}.json"), "w", encoding="utf-8"))
    json.dump({"episodes": [{"episodeIndex": n, "rawMd": "x"} for n in range(1, 13)], "episodesTotal": 12},
              open(os.path.join(ex, "raw", "win-001-012.json"), "w", encoding="utf-8"))
    json.dump({"total": 12, "present": list(range(1, 13)), "gaps": [], "episodes": {str(n): {} for n in range(1, 13)}},
              open(os.path.join(ex, "manifest.json"), "w", encoding="utf-8"))
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        cc.cmd_next(argparse.Namespace(project=os.path.join(R, "ws"), range=None, legacy=False, batch=None, min_total=None, sec=None, parallel=1))
    r = json.loads(buf.getvalue())
    p0 = (r.get("parallel") or [{}])[0].get("prompt", "")
    if r.get("step") != "1 提取" or "EXTRACT.md" not in p0 or os.path.join(ex, "source", "ep-001.txt") not in p0 or "一次只调一个工具" not in p0:
        bad.append(f"提取任务没带现成 prompt：{r.get('step')} {r.get('todo', '')[:80]} {p0[:80]}")

# 12. todo 里不留项目内相对路径：宿主的工作目录是临时目录，相对路径找不到文件
import re  # noqa: E402

Lx = {"ex": "/W/source/extract", "out": "/V/out", "delivery": "/V/delivery", "market": "/W/market", "P": "/V", "W": "/W",
      "src": "/W/source", "cast": "/V/cast.json"}
got = cc.absolute_paths("读extract/source/ep-001.txt，填 beats/ep-001.json、out/impl-002.md，看 bible.md 和 /W/shells.md，"
                        "references/x.md 不动，season-map.md", Lx)
want = ("读/W/source/extract/source/ep-001.txt，填 /W/source/extract/beats/ep-001.json、/V/out/impl-002.md，看 /V/bible.md 和 /W/shells.md，"
        "references/x.md 不动，/V/season-map.md")
if got != want:
    bad.append(f"absolute_paths 不对：\n  {got}\n  {want}")
REL = re.compile(r"(?<![A-Za-z0-9_/.\-])(extract/|out/|beats/|bible\.md|season-map\.md|shells\.md|manifest\.json)")
for label, text in (("提取 todo", r.get("todo", "")), ("提取 prompt", p0)):  # r、p0 是第 11 项的 next 输出
    if REL.search(text):
        bad.append(f"{label} 里还有相对路径：{REL.search(text).group(0)}")

# 13. 输出约定的守门函数自己要拦得住：相对路径、任务没任务书、有任务没 dispatch、cmd 拼命令
for case, want in ((({"todo": "读 out/impl-001.md"}), "相对路径"), (({"todo": "x", "parallel": [{"ep": 1}], "dispatch": "d"}), "没带 prompt"),
                   (({"todo": "x", "parallel": [{"prompt": "p"}]}), "没有 dispatch"),
                   (({"todo": "x", "cmd": "python3 a.py build && python3 a.py sheet"}), "拼了几条命令")):
    if not any(want in v for v in cc.output_violations(case)):
        bad.append(f"output_violations 没拦住「{want}」：{case}")
if cc.output_violations({"todo": "读 /W/out/impl-001.md", "cmd": "python3 /a/b.py next --project /W"}):
    bad.append("output_violations 误报了干净的输出")

# 13b. todos.md 和代码对得上：T("键") 的键都在 todos.md 里，每条 todo 要的 $占位 调用处都给了（走一遍走不到的分支也查）
import string  # noqa: E402

cc.T("say.dispatch")  # 先读一遍 todos.md
for node in ast.walk(ast.parse(open(os.path.join(ROOT, "scripts", "flow.py"), encoding="utf-8").read())):
    if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "T" and node.args and isinstance(node.args[0], ast.Constant):
        key = node.args[0].value
        if key not in cc._TODOS:
            bad.append(f"第 {node.lineno} 行用了 todos.md 里没有的键「{key}」")
            continue
        if any(k.arg is None for k in node.keywords):  # **v 传进来的，留给走一遍查
            continue
        need = {m.group("named") or m.group("braced") for m in string.Template.pattern.finditer(cc._TODOS[key])
                if m.group("named") or m.group("braced")}
        miss = need - {k.arg for k in node.keywords}
        if miss:
            bad.append(f"第 {node.lineno} 行的 T(\"{key}\") 没给 {sorted(miss)}")
src = "".join(open(os.path.join(ROOT, "scripts", f), encoding="utf-8").read() for f in MODULES)
dead = {k for k in cc._TODOS if f'"{k}"' not in src}  # 有的键先放进变量再 T(key)：源码里出现过带引号的键就算用了
if dead:
    bad.append(f"todos.md 里没人用的键：{sorted(dead)}")

# 14. 走一遍：假剧从搜模板走到正文，每步过 strict（tests/walk.py）
# 戏里的屏幕、相机、弹幕不算分镜词也不算人：1.14.0 实测「直播画面」「字幕（弹幕）：」各让写手多改一轮
from common import scan_scenes, visual_in
for zone, term, want in (("△直播画面上飘过一条弹幕", "画面", False), ("△记者把镜头对准第一排", "镜头", False),
                         ("△镜头推近，定格在她脸上", "镜头", True), ("△画面一转，回到三年前", "画面", True)):
    if visual_in(term, zone) != want:
        bad.append(f"visual_in 判错了：{zone}")
if scan_scenes("场1-1 会场 夜 内\n人物：甲\n字幕（弹幕）：怀上了\n乙：谁\n")[0] != ["场1-1 乙 开口了，但不在本场「人物：」里：补进人物行，或改成画外音"]:
    bad.append("scan_scenes：字幕该放过，不在人物行的人该报")

with tempfile.TemporaryDirectory() as R:
    open(os.path.join(R, "d.md"), "w", encoding="utf-8").write("# 第一集\n\n场1-1 会场 夜 内\n人物：甲、乙\n字幕（弹幕）：怀上了\n甲：谁\n乙：我\n")
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        cc.cmd_rules(argparse.Namespace(draft=os.path.join(R, "d.md"), max_speakers=2, max_han=20, require_annotation=False))
    if json.loads(buf.getvalue()).get("tooManySpeakers"):
        bad.append("rules 把字幕算成了开口的人")
# lessons.md 由 next 带进输出：「写进：」的数字对上这一步才带，没写数字的第 2、3 步都带，正文那一步不带
from common import lessons_for
with tempfile.TemporaryDirectory() as R:
    open(os.path.join(R, "lessons.md"), "w", encoding="utf-8").write(
        "# lessons\n\n- 甲｜原则一｜写进：3 体量\n- 乙｜原则二｜写进：2 迭代方案（闸5）\n- 丙｜原则三\n")
    got = [[x[0] for x in lessons_for(R, s)] for s in ("2 方案", "3 体量", "4 正文")]
    if got != [["乙", "丙"], ["甲", "丙"], []]:
        bad.append(f"lessons_for 带错了：{got}")
if any(s.get("refs") or not s.get("example") for s in cc.load_shapes()):
    bad.append("口语库里还有名剧原台词（refs）或没有例句的条目")
# 两档任务包：主力模型的集精简、轻量模型的集完整；targets.json 的 pack 全季统一；按轮对齐一律完整
from common import craft_shape, pack_for
for targets, tier, forced, want in (({}, "main", None, "lean"), ({}, "light", None, "full"), ({"pack": "full"}, "main", None, "full"),
                                    ({"pack": "lean"}, "light", None, "lean"), ({"lock": "turn", "pack": "lean"}, "main", "lean", "full"),
                                    ({"pack": "full"}, "main", "lean", "lean")):
    if pack_for(targets, tier, forced) != want:
        bad.append(f"pack_for 判错了：{targets} {tier} {forced} 应该是 {want}")
# 手法列不带原剧原话和轮次号
got = craft_shape("男主低声承诺『明日还会来』（轮52-53）→ 轮54宣告'招惹了微臣'，以『甲、乙、丙』的体面话钉死")
if got != "男主低声承诺……→ 宣告……，以……的体面话钉死":
    bad.append(f"craft_shape 没去干净：{got}")

w = subprocess.run([sys.executable, "-B", os.path.join(ROOT, "tests", "walk.py")], capture_output=True, text=True)
if w.returncode:
    bad.append("walk.py 没过：\n" + (w.stdout + w.stderr)[-2000:])
else:
    print(w.stdout.strip())

print("\n".join(bad) or "smoke ok")
sys.exit(1 if bad else 0)
