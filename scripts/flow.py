"""next：看项目目录里有什么，给下一步的 todo（措辞在 todos.md）。"""
import functools
import hashlib
import json
import os
import re
import shlex
import string


import workspace  # noqa: E402
from workspace import layout, variants  # noqa: E402
from common import (  # noqa: E402
    CLI,
    EXIT_STATE,
    FIX_HOW,
    ORIG_PAYOFF,
    PLAY,
    PLAY_MAX,
    PLAY_MIN,
    PLOT_MAX,
    PLOT_MIN,
    SKILL_DIR,
    TIER_TEXT,
    VOLUME,
    WHO_AGENT,
    WHO_USER,
    _block,
    _field,
    _read,
    _run,
    absolute_paths,
    apply_targets,
    lessons_for,
    technique_library,
    cast_for,
    episode_files,
    generic_speaker,
    has_speech,
    iterate_gaps,
    load_sheet,
    market_ready,
    model_tier,
    open_seams,
    outline_gaps,
    output_violations,
    parse_range,
    paywall_eps,
    pull_state,
    repeat_count,
    seam_digest,
    stray_rounds,
    tone_rows,
    voiceless_leads,
)
from checks import (  # noqa: E402
    cmd_check,
    cmd_sheet,
)


TODOS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "todos.md")


_TODOS = {}


def T(key, **kw):
    """todos.md 里一条 todo 填好值。措辞都在 todos.md，这里只管什么时候说哪条。"""
    if not _TODOS:
        cur = None
        with open(TODOS_PATH, encoding="utf-8") as f:
            for ln in f.read().splitlines():
                if ln.startswith("## "):
                    cur = ln[3:].strip()
                    _TODOS[cur] = []
                elif cur and ln.strip():
                    _TODOS[cur].append(ln.strip())
        _TODOS.update({k: "".join(v) for k, v in _TODOS.items()})
    return string.Template(_TODOS[key]).substitute(kw)


class Next:
    """next 的步骤表：STEPS 里的方法按顺序问一遍，第一个说话的（返回输出）就是这一步；不归它管的返回 None。
    每个方法只判断一件事、只出一种 todo。要加一步：写一个方法，放进 STEPS 合适的位置，todo 写进 todos.md。"""

    STEPS = ("not_workspace", "no_workspace", "search_template", "pull_windows", "pull_manual", "source",
             "scaffold", "fill_beats", "build", "sheet", "market", "workspace", "variant_docs", "cast",
             "voices", "tones", "volume", "outline", "writing", "polish", "deliver")

    def __init__(self, args):
        self.args = args
        self.L = layout(args.project)
        self.P, self.ex = self.L["P"], self.L["ex"]
        self.me = CLI
        if self.L["mode"] != "workspace" and (self.L["mode"] == "variant" or args.legacy):
            apply_targets(self.P, args, save=True)
        import glob
        self.stray = sorted(os.path.basename(q) for q in glob.glob(os.path.join(self.P, "*.md"))
                            if re.search(r"episode|集纲|分集|大纲|梗概|outline", os.path.basename(q), re.I)) \
            if self.L["mode"] == "variant" else []
        self.mpath = os.path.join(self.ex, "manifest.json")
        self.raw = os.path.join(self.ex, "raw")
        self.ba = self.L["ba"]

    def run(self):
        for name in self.STEPS:
            r = getattr(self, name)()
            if r is not None:
                return r
        raise AssertionError("next 的步骤表没有一步说话")

    # ---------- 输出 ----------
    def say(self, step, todo, cmd=None, model=None, why=None, session=None, parallel=None, evidence=None, material=None):
        # 写明谁来做：轻模型见到不带主语的「填空」「生成骨架」，会当成用户的活交回去
        if self.stray:
            todo = T("say.stray", stray="、".join(self.stray)) + todo
        # 宿主的工作目录不在技能目录里：提示里的 references/、templates/ 一律写成绝对路径，AI 照着读才找得到
        todo = re.sub(r"(?<![/\w])(references|templates|library)/", SKILL_DIR.replace("\\", "/") + r"/\1/", todo)
        todo = absolute_paths(todo, self.L)
        lessons = lessons_for(self.L.get("W"), step)
        if lessons:
            todo += T("say.lessons")
        ask = step.startswith(("2 外壳", "2 剧名", "2 方向", "2 拆骨确认", "2 方案选定", "2 梗概确认",
                               "3 体量", "3 集纲审", "4 样集", "5 交付"))
        r = {"step": step, "who": WHO_USER if ask else WHO_AGENT, "todo": todo, "cmd": cmd}
        n = repeat_count(self.P, step + todo)
        if n >= 3 and not ask:
            # 同一个 todo 反复出现：模型改的不是 next 读的地方，接着就开始猜参数、编「后台处理中」
            r["loop"] = (T("say.loop", n=n) + T("say.loop_cmd" if isinstance(cmd, str) else "say.loop_file")
                         + T("say.loop_stop") + ("\n" + evidence if evidence else ""))
        if lessons:
            r["lessons"] = lessons
        if material:
            r["material"] = material
        if model:
            r["model"] = TIER_TEXT[model] + (f"（{'、'.join(why)}）" if why else "")
        if session:
            r["session"] = session
        if parallel:
            r["parallel"] = parallel
            # 并排发几个 Agent，gemini-4-neon 会把工具名粘成「AgentAgentAgent」；一个个等又太慢。后台派：一条回复一个调用
            r["dispatch"] = T("say.dispatch")
        if os.environ.get("DRAMA_CLONE_STRICT"):
            bad = output_violations(r)
            if bad:
                raise SystemExit(f"[strict] {step} 的输出违反约定：\n" + "\n".join(bad))
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0

    # ---------- 原剧工作区之外 ----------
    def not_workspace(self):
        if self.L["mode"] != "legacy" or self.args.legacy:
            return None
        import glob
        # 这里既不是原剧工作区也不是变体目录：多半是在根目录或随手的 cwd 上跑的。里面残留的 extract/ 可能是别的剧
        bp = next((q for q in (self.L["base"], os.path.join(self.ex, "beat-sheet.json")) if os.path.exists(q)), None)
        old = load_sheet(bp) if bp else {}
        who = "、".join(r.get("sourceName", "") for r in old.get("roles", [])[:4] if r.get("sourceName"))
        spaces = sorted(os.path.basename(os.path.dirname(os.path.dirname(p)))
                        for p in glob.glob(os.path.join(self.P, "*", "source", "template.json")))
        in_session = workspace.SESSION_DIR.search(self.P)
        root = workspace.remembered_root() or (self.P if not in_session else "<用户给的固定目录>")
        return self.say("1 准备", T("legacy.not_workspace", P=self.P)
                        + (T("legacy.spaces", spaces="、".join(spaces[:12])) if spaces else "")
                        + (T("legacy.leftover", who=who or "没写") if os.path.exists(self.mpath) else "")
                        + ("" if workspace.remembered_root() or not in_session else T("legacy.session_dir")),
                        f"python3 {self.me} init --root {root} --source-title <用户点名的原剧名> [--template-id <模板id> --library personal]")

    def no_workspace(self):
        if self.L["mode"] == "legacy" and not os.path.exists(self.mpath):
            return self.say("1 准备", T("legacy.no_workspace"),
                            f"python3 {self.me} init --root <根目录> --source-title <原剧名> [--template-id <模板id> --library personal]")
        return None

    # ---------- 1 提取：拉模板 ----------
    @functools.cached_property
    def pull(self):
        total, have, miss = pull_state(self.L["src"])
        tp = os.path.join(self.L["src"], "template.json")
        tj = load_sheet(tp) if os.path.exists(tp) else {}
        return {"total": total, "have": have, "miss": miss, "tj": tj, "tid": tj.get("templateId"),
                "lib": tj.get("library") or "personal", "stash": f"python3 {self.me} stash --raw {self.raw}"}

    def search_template(self):
        p = self.pull
        if os.path.exists(self.mpath) or (p["tid"] and p["total"]):
            return None
        # 一个窗口十万字节，主线程取六个就要压缩上下文，压完的摘要还会说「已全部导入」：主线程只搜，窗口交给子代理
        return self.say("1 提取", T("pull.search"),
                        f"python3 {self.me} init --root {os.path.dirname(os.path.dirname(self.L['src']))} "
                        f"--source-title {shlex.quote(p['tj'].get('title') or '<原剧名>')} "
                        "--template-id <模板id> --library <personal或official> --episodes-total <episodesTotal>")

    def pull_windows(self):
        p = self.pull
        if not (p["miss"] and p["tid"]):
            return None
        # 子代理能调 MCP（2026-12-01 在 WorkBuddy 实测）：一个窗口一个子代理，取完自己 stash，主线程只收一行
        tasks = []
        for w in p["miss"][:6]:
            a, b = (int(x) for x in w.split("-"))
            params = json.dumps({"template_id": p["tid"], "library": p["lib"], "episode_from": a, "episode_to": b,
                                 "include": ["rawMd", "outlineMd"]}, ensure_ascii=False)
            tasks.append({"window": w, "prompt": T("pull.window_prompt", params=params, stash=p["stash"])})
        return self.say("1 提取", T("pull.windows", total=p["total"], have=len(p["have"]), miss="、".join(p["miss"]), n=len(tasks)),
                        p["stash"], parallel=tasks)

    def pull_manual(self):
        p = self.pull
        # 老项目没记总集数、已经落盘的，照旧往下走；没拉齐就不往下走：拉了 10 集就 source，会把后面没拉的集当成原剧缺集
        if not (p["miss"] or (not p["total"] and not os.path.exists(self.mpath))):
            return None
        head = (T("pull.manual_missing", total=p["total"], have=len(p["have"]), miss="、".join(p["miss"]))
                if p["total"] else T("pull.manual_none"))
        return self.say("1 提取", head + T("pull.manual"), f"python3 {self.me} stash --raw {self.raw}")

    def source(self):
        import glob
        if os.path.exists(self.mpath) and not any(os.path.getmtime(q) > os.path.getmtime(self.mpath)
                                                  for q in glob.glob(os.path.join(self.raw, "*.json"))):
            return None
        return self.say("1 提取", T("pull.source"), f"python3 {self.me} source {self.raw} --out {self.ex}")

    # ---------- 1 提取：节拍 ----------
    @functools.cached_property
    def m(self):
        return load_sheet(self.mpath)

    @functools.cached_property
    def window(self):
        args = self.args
        return [n for n in parse_range(args.range) if n in self.m["present"]] if args.range else self.m["present"]

    def beat_path(self, n):
        return os.path.join(self.ex, "beats", f"ep-{n:03d}.json")

    def scaffold(self):
        nobeat = [n for n in self.window if not os.path.exists(self.beat_path(n))]
        if not nobeat:
            return None
        # 骨架只是空文件，一次全建（已有的不覆盖）；分批建会让人以为只做了一部分
        r = f"{nobeat[0]}-{nobeat[-1]}"
        return self.say("1 提取", T("beats.scaffold", r=r), f"python3 {self.me} scaffold {r} --extract {self.ex}")

    def fill_beats(self):
        unfilled = []
        for n in self.window:
            j = load_sheet(self.beat_path(n))
            if not j.get("hook") or any(not b.get("function") for b in j["beats"]):
                unfilled.append(n)
        if not unfilled:
            return None
        args = self.args
        tpl = os.path.join(SKILL_DIR, "templates", "EXTRACT.md")
        # 一轮做不完很正常，停要停得老实：模型说完「后续我将继续」就收工了，用户等不来下文
        halt = T("beats.halt")
        # 剩十几集以上，主线程一集一集读，上下文涨到十万 token 就自己收工了：没给 --parallel 也先给并行任务书
        par = args.parallel if args.parallel > 1 else (6 if len(unfilled) > 10 else 1)
        if par <= 1:
            return self.say("1 提取", T("beats.serial", unfilled=unfilled, tpl=tpl) + halt)
        # 每集的提取互不依赖，一集一个子代理；任务书现成给全：主线程自己写的常丢路径或几集合成一份
        tasks = []
        for n in unfilled[:par]:
            rd, wr = os.path.join(self.ex, "source", f"ep-{n:03d}.txt"), self.beat_path(n)
            tasks.append({"ep": n, "read": rd, "write": wr, "prompt": T("beats.prompt", n=n, tpl=tpl, read=rd, write=wr)})
        return self.say("1 提取", T("beats.parallel", unfilled=unfilled, n=len(tasks)) + halt, parallel=tasks)

    def build(self):
        ba = self.ba
        # beat-sheet.json（手标的角色、指纹）改过也要重合：12-01 模型手写了它却没重 build，sheet 一直拿旧表报 300 多条
        inputs = [self.beat_path(n) for n in self.window] + ([self.L["base"]] if os.path.exists(self.L["base"]) else [])
        stale = not os.path.exists(ba) or any(os.path.getmtime(q) > os.path.getmtime(ba) for q in inputs)
        if not stale:
            return None
        # 只给一条命令：WorkBuddy 拒绝 && 拼起来的 Bash；sheet 由下一次 next 自己跑
        return self.say("1 提取", T("beats.build"),
                        f"python3 {self.me} build {self.ex} {self.L['base']} --out-beats {ba} --out-fp {self.L['fp']}")

    def sheet(self):
        _, sh = _run(cmd_sheet, sheet=self.ba, manifest=self.mpath, min_beats=4, range=self.args.range)
        if sh.get("passed"):
            return None
        # 按集分给子代理改：几百条问题一股脑给主线程，它会陷进「这个返工规模…」反复摸底（12-01 重生凛冬）
        per, rest = {}, []
        for p in sh.get("problems", []):
            m = re.match(r"E(\d+)-B\d+|第(\d+)集", p)
            (per.setdefault(int(m.group(1) or m.group(2)), []) if m else rest).append(p)
        if not per:
            return self.say("1 提取", T("beats.sheet_failed"), {"problems": rest})
        tpl = os.path.join(SKILL_DIR, "templates", "EXTRACT.md")
        tasks = [{"ep": n, "write": self.beat_path(n), "prompt": T(
            "beats.fix_prompt", n=n, write=self.beat_path(n), read=os.path.join(self.ex, "source", f"ep-{n:03d}.txt"), tpl=tpl,
            problems="；".join(ps[:30]) + (f"（还有 {len(ps) - 30} 条同类）" if len(ps) > 30 else ""))}
            for n, ps in sorted(per.items())[:max(self.args.parallel, 1)]]
        return self.say("1 提取", T("beats.sheet_fix", k=len(per), eps="、".join(map(str, sorted(per))), n=len(tasks)),
                        {"problems": rest} if rest else None, parallel=tasks)

    def market(self):
        L = self.L
        if L["mode"] == "variant" or os.path.exists(os.path.join(self.P, "bible.md")) or market_ready(L["market"]):
            return None
        hr = os.path.join(os.path.dirname(self.me), "hot_rank.py")
        return self.say("2 选题灵感", T("market.hot"), f"python3 {hr} --out {L['market']}")

    # ---------- 2 迭代五闸（原剧工作区） ----------
    def workspace(self):
        """原剧工作区里，提取和热播榜之后的迭代五闸：问方向 → 拆骨 → 方案三选一 → 档位复核 → 迭代梗概和人物小传 → 立项。"""
        if self.L["mode"] != "workspace":
            return None
        L, me = self.L, self.me
        W = L["W"]
        vs = variants(W)
        prior = "；".join(f"{v['id']}《{v['title']}》{v.get('axes') or v.get('shell', '')}" for v in vs)
        sh = L["shells"]
        head = f"## 第{len(vs) + 1}轮"
        going = workspace.continue_cmds(W, me)
        if going and head not in _read(sh):
            # 已经有新剧在写：回工作区多半是走错了。用户明确要再裂变一部，才在 shells.md 加新一轮的标题
            return self.say("2 已有变体", T("ws.has_variants", head=head), {"continue": going})
        sec = _read(sh).split(head)[-1] if head in _read(sh) else ""
        stage, gaps = iterate_gaps(sec)
        fix = T("ws.gaps", gaps="；".join(gaps)) if gaps else ""
        # 1.13.2 的方案 todo 没写文件名，模型新建了 schemes.md，next 读不到，连报四次「方案只有 0 个」
        lost = stray_rounds(W, sh)
        if lost:
            fix = T("ws.lost", lost="、".join(lost), sh=sh, head=head) + fix
        v = {"sh": sh, "head": head, "fix": fix, "where": T("ws.where", sh=sh, head=head), "me": me, "W": W}
        seen = (T("ws.seen", **v) + "\n" + sec.strip()[:400]) if sec.strip() else T("ws.seen_none", **v)
        if stage == "方向":
            return self.say("2 方向", T("ws.direction", **v) + (T("ws.direction_prior", prior=prior) if vs else ""))
        if stage == "拆骨":
            return self.say("2 拆骨", T("ws.bone", **v))
        if stage == "拆骨确认":
            return self.say("2 拆骨确认", T("ws.bone_ok", **v))
        if stage == "方案":
            return self.say("2 方案", T("ws.plans", **v) + (T("ws.plans_prior", prior=prior) if vs else ""), evidence=seen,
                            material={"手法库": technique_library()})
        if stage == "方案选定":
            return self.say("2 方案选定", T("ws.pick", **v))
        if stage == "档位复核":
            return self.say("2 档位复核", T("ws.tier", **v), evidence=seen, material={"判档案例": technique_library("案例")})
        if stage == "梗概":
            return self.say("2 梗概", T("ws.story", **v), evidence=seen)
        if stage == "梗概确认":
            return self.say("2 梗概确认", T("ws.story_ok", **v))
        story = _block(sec, "迭代梗概")
        title = re.search(r"《([^》]+)》", _field(story, "迭代剧名")).group(1)
        plan = re.search(r"^选定[:：]\s*(方案\s*\S+?)(?:\s|《|$)", sec, re.M).group(1).replace(" ", "")
        axes = "·".join(re.sub(r"^.*?[:：｜|]\s*", "", ln).strip(" |")
                        for ln in story.splitlines() if re.match(r"\s*(时代|地域|方式|核心)\s*[:：｜|]", ln))[:80]
        return self.say("2 立项", T("ws.found", title=title),
                        f"python3 {me} variant --workspace {W} --title {title} --shell {plan} --axes '{axes}'")

    # ---------- 3 圣经·地图·选角（变体目录） ----------
    def variant_docs(self):
        for f, step, key in (("bible.md", "2 外壳", "variant.shell"), ("season-map.md", "3 地图", "variant.map")):
            if not os.path.exists(os.path.join(self.P, f)):
                if self.L["mode"] == "variant" and f == "bible.md":
                    step, key = "3 圣经", "variant.bible"
                return self.say(step, T(key))
        return None

    @functools.cached_property
    def cast_map(self):
        cpath = self.L["cast"]
        return load_sheet(cpath) if os.path.exists(cpath) else {}

    def cast(self):
        L, window, cast = self.L, self.window, self.cast_map
        cpath = L["cast"]
        # 一次只要下一卷：88 集几百个说话人一口气填不完，填不完就卡死。下一卷 = 第一个集纲没填完（或正文没写）的集所在的那一卷
        todo_eps = [n for n in window if not has_speech(episode_files(L["out"], n)[0])]
        thin_eps = [n for n in todo_eps if not PLAY.search(_read(episode_files(L["out"], n)[1]))
                    or outline_gaps(_read(episode_files(L["out"], n)[1]))]
        first = (thin_eps or todo_eps or window)[0]
        vol = [n for n in window if (n - window[0]) // VOLUME == (first - window[0]) // VOLUME]
        empty = sorted({sp for n in vol for sp in self.m["episodes"][str(n)]["speakers"]
                        if not cast_for(cast, n).get(sp) and not generic_speaker(sp)})
        if cast and not empty:
            return None
        names = "、".join(empty[:20]) + ("……" if len(empty) > 20 else "")
        return self.say("3 地图", T("cast.fill", cast=cpath, a=vol[0], b=vol[-1], k=len(empty), names=names),
                        f"python3 {self.me} cast {vol[0]}-{vol[-1]} --extract {self.ex}"
                        + (f" --cast {cpath}" if L["mode"] == "variant" else ""))

    def voices(self):
        mute = voiceless_leads(self.P, self.m, self.window, self.cast_map)
        return self.say("3 地图", T("cast.voices", mute="、".join(mute))) if mute else None

    def tones(self):
        if len(set(self.cast_map.values())) >= 2 and not tone_rows(_read(os.path.join(self.P, "bible.md"))):
            return self.say("3 地图", T("cast.tones"))
        return None

    def volume(self):
        if self.args.min_total:
            return None
        # 字数下限是用户的决定：没定就不开写，定了记进 targets.json，之后每条命令自动带上
        # 建议值按口播的 2.5 倍：1.14.0 实测下限定到 3.5 倍、口播卡在原剧 1.3 倍，差的字全补在 △ 上（现在上限跟着下限放宽，见 speech_cap）
        sp = sorted(self.m["episodes"][str(n)]["speechHan"] for n in self.window)
        mid = sp[len(sp) // 2] if sp else 0
        return self.say("3 体量", T("volume.ask", mid=mid, suggest=max(100, round(mid * 2.5 / 100) * 100)),
                        f"python3 {self.me} next --project {self.P} --min-total <用户定的字数>")

    # ---------- 3 集纲 / 4 正文共用 ----------
    @functools.cached_property
    def out(self):
        return os.path.join(self.P, "out")

    @functools.cached_property
    def sheet_all(self):
        return load_sheet(self.ba)

    @functools.cached_property
    def sheet_eps(self):
        return {e["ep"]: e for e in self.sheet_all.get("episodes", [])}

    @functools.cached_property
    def last_ep(self):
        return max(int(k) for k in self.m["episodes"])

    def brief_cmd(self, r):
        args = self.args
        return (f"python3 {self.me} brief {r} --extract {self.ex} --sheet {self.ba} --out {self.out}"
                + (f" --cast {self.L['cast']}" if self.L["mode"] == "variant" else "")
                + (f" --min-total {args.min_total}" if args.min_total else "")
                + (f" --sec {args.sec}" if args.sec else ""))

    def fresh_for(self, i, n):
        args = self.args
        if not (i > 1 and (n - self.window[0]) % VOLUME == 0):
            return None
        flags = (f" --min-total {args.min_total}" if args.min_total else "") + (f" --parallel {args.parallel}" if args.parallel > 1 else "")
        return T("write.fresh", n=n, P=self.P, flags=flags)

    def tier_text(self, n, tries=0):
        tier, why = model_tier(n, self.sheet_all, self.sheet_eps, self.last_ep, tries)
        return TIER_TEXT[tier] + (f"（{'、'.join(why)}）" if why else "")

    # ---------- 3 集纲 ----------
    def outline(self):
        """先出全季集纲、用户审过再写正文：写手照集纲写台词，相邻两集照它交接。已经写了台词的集不回头补。"""
        P, out, window, me, args = self.P, self.out, self.window, self.me, self.args
        ol_ok = os.path.join(P, "approved-outline.txt")
        if os.path.exists(ol_ok):
            for n in window:
                ip = episode_files(out, n)[1]
                t = _read(ip)
                if ORIG_PAYOFF.search(t):
                    with open(ip, "w", encoding="utf-8") as f:
                        f.write(ORIG_PAYOFF.sub("", t))
            return None
        if all(has_speech(episode_files(out, n)[0]) for n in window):
            return None

        def thin(n):
            t = _read(episode_files(out, n)[1])
            return not PLAY.search(t) or outline_gaps(t, need_exit=n != window[-1])
        todo = [n for n in window if not has_speech(episode_files(out, n)[0]) and thin(n)]
        if not todo:
            return self.say("3 集纲审", T("outline.review", ok=ol_ok),
                            f"python3 {me} outline --project {P} --range {window[0]}-{window[-1]}")
        if not paywall_eps(P):
            peaks = [e["ep"] for e in self.sheet_all.get("episodes", []) if e.get("climax")]
            return self.say("3 集纲", T("outline.paywall", peaks="、".join(map(str, peaks[:20])) or "（没标）"))
        vols = {}
        for n in todo:
            vols.setdefault((n - window[0]) // VOLUME, []).append(n)
        vols = [v for _, v in sorted(vols.items())]
        rule = T("outline.rule", play_min=PLAY_MIN, play_max=PLAY_MAX, plot_min=PLOT_MIN, plot_max=PLOT_MAX)
        if args.parallel > 1:
            tasks = [{"range": f"{v[0]}-{v[-1]}", "impls": [episode_files(out, k)[1] for k in v],
                      "check": f"python3 {me} outline --project {P} --range {v[0]}-{v[-1]}", "model": TIER_TEXT["main"]}
                     for v in vols[:args.parallel]]
            for t in tasks:
                t["prompt"] = absolute_paths(T("outline.prompt", range=t["range"], impls="、".join(t["impls"]),
                                               rule=rule, check=t["check"]), self.L)
            return self.say("3 集纲", T("outline.parallel"), self.brief_cmd(f"{vols[0][0]}-{vols[-1][-1]}"), parallel=tasks)
        v = vols[0]
        return self.say("3 集纲", T("outline.serial", a=v[0], b=v[-1], rule=rule,
                                    check=f"python3 {me} outline --project {P} --range {v[0]}-{v[-1]}"),
                        self.brief_cmd(f"{v[0]}-{v[-1]}"))

    # ---------- 4 正文 ----------
    def seam_step(self, passed):
        todo = open_seams(self.out, passed)
        if not todo:
            return None
        return self.say("4 衔接", T("write.seams"),
                        {"seams": seam_digest(self.out, todo),
                         "mark": f"python3 {self.me} seam --project {self.P} --range {todo[0][1]}-{todo[-1][1]} --mark"})

    def writing(self):
        """不并行时一次只发一集：上一集 check 没过，不给下一集。并行时一次发一卷里连着的几集，各派一个子代理。
        样集认可以后才并行：样集是全季的口味基准，没定之前同时写几集只会一起返工。"""
        P, out, window, args = self.P, self.out, self.window, self.args
        approved = os.path.join(P, "approved-sample.txt")
        apath = os.path.join(out, "attempts.json")
        attempts = load_sheet(apath) if os.path.exists(apath) else {}
        par = args.parallel if os.path.exists(approved) else 1
        fixes, passed = [], set()
        for i, n in enumerate(window):
            if i == 1 and not os.path.exists(approved):
                return self.say("4 样集", T("write.sample", first=window[0], approved=approved))
            draft, impl = episode_files(out, n)
            if par > 1 and i >= 1 and not has_speech(draft):
                if fixes:
                    break
                s = self.seam_step(passed)
                if s is not None:
                    return s
                return self.write_batch(i, n, par)
            if not has_speech(draft):  # 集纲阶段已经生成了空骨架：没台词就是还没写
                tier, why = model_tier(n, self.sheet_all, self.sheet_eps, self.last_ep)
                return self.say("4 正文", T("write.single", n=n, nnn=f"{n:03d}"),
                                self.brief_cmd(n), model=tier, why=why, session=self.fresh_for(i, n))
            code, res = _run(cmd_check, draft=draft, extract=self.ex, sheet=self.ba, impl=impl, min_total=args.min_total,
                             sec=args.sec, cast=self.L["cast"])
            if not code:
                passed.add(n)
                continue
            # 每个写过台词、没过的版本记一次（空骨架不算）；同一集改了两版还没过，升主力模型
            with open(draft, "rb") as f:
                h = hashlib.sha1(f.read()).hexdigest()[:12]
            seen = attempts.setdefault(str(n), [])
            if h not in seen and has_speech(draft):
                seen.append(h)
                os.makedirs(out, exist_ok=True)
                with open(apath, "w", encoding="utf-8") as f:
                    json.dump(attempts, f, ensure_ascii=False, indent=1)
            tier, why = model_tier(n, self.sheet_all, self.sheet_eps, self.last_ep, len(seen))
            if par <= 1 or i == 0:
                return self.say("4 正文", T("write.fix_one", n=n, fix_how=FIX_HOW),
                                {"draft": draft, "fix": res.get("fix")}, model=tier, why=why)
            brief = os.path.join(out, f"brief-{n:03d}.md")
            fixes.append({"ep": n, "draft": draft, "fix": res.get("fix"), "model": self.tier_text(n, len(seen)),
                          "prompt": T("write.fix_prompt_head", n=n, draft=draft) + "\n"
                          + json.dumps(res.get("fix"), ensure_ascii=False) + "\n"
                          + T("write.fix_prompt_tail", fix_how=FIX_HOW, brief=brief)})
            if len(fixes) >= par:
                break
        if fixes:
            return self.say("4 正文", T("write.fixes", k=len(fixes)), parallel=fixes)
        return self.seam_step(passed)

    def write_batch(self, i, n, par):
        """并行写一卷里连着的几集：先把这几集的集纲（出口状态）定下来，再一集一个子代理写。"""
        P, out, window, me = self.P, self.out, self.window, self.me
        batch = [n]
        for k in window[i + 1:]:
            if len(batch) >= par or (k - window[0]) % VOLUME == 0 or has_speech(episode_files(out, k)[0]):
                break
            batch.append(k)
        rng = f"{batch[0]}-{batch[-1]}"
        # 同时写，下一集就拿不到上一集写出来的结尾：先把每集的出口状态定下来，任务包照计划交接
        prev_ok = i == 0 or EXIT_STATE.search(_read(episode_files(out, window[i - 1])[1]))
        plan = ([] if prev_ok else [window[i - 1]]) + [
            k for k in batch if not os.path.exists(episode_files(out, k)[1])
            or outline_gaps(_read(episode_files(out, k)[1]), need_exit=k != batch[-1])]
        if plan:
            return self.say("4 卷纲", T("write.plan", rng=rng, plan="、".join(os.path.basename(episode_files(out, k)[1]) for k in plan),
                                        play_min=PLAY_MIN, play_max=PLAY_MAX,
                                        check=f"python3 {me} outline --project {P} --range {rng}"),
                            self.brief_cmd(rng), session=self.fresh_for(i, n))
        bpath = os.path.join(out, "batches.json")
        batches = load_sheet(bpath) if os.path.exists(bpath) else []
        if batch not in batches:
            batches.append(batch)
            with open(bpath, "w", encoding="utf-8") as f:
                json.dump(batches, f)
        tasks = [{"ep": k, "brief": os.path.join(out, f"brief-{k:03d}.md"), "draft": episode_files(out, k)[0],
                  "impl": episode_files(out, k)[1], "model": self.tier_text(k)} for k in batch]
        for t in tasks:
            t["prompt"] = T("write.prompt", n=t["ep"], brief=t["brief"], draft=t["draft"], impl=t["impl"])
        return self.say("4 正文", T("write.parallel", rng=rng, k=len(batch)), self.brief_cmd(rng),
                        parallel=tasks, session=self.fresh_for(i, n))

    # ---------- 4 润色 ----------
    def polish(self):
        """口味项（AI 腔、套路反应、一个人连说太久）写的时候不拦，全季过了以后统一润色一轮。
        每集只派一次，派出去就记下：润色完还剩几条也往下走，不在口味上来回改。"""
        out, args = self.out, self.args
        ppath = os.path.join(out, "polished.json")
        done = set(load_sheet(ppath)) if os.path.exists(ppath) else set()
        tasks, seen = [], set()
        for n in self.window:
            if n in done:
                continue
            draft, impl = episode_files(out, n)
            _, res = _run(cmd_check, draft=draft, extract=self.ex, sheet=self.ba, impl=impl, min_total=args.min_total,
                          sec=args.sec, cast=self.L["cast"])
            seen.add(n)
            if not res.get("polish"):
                continue
            check = (f"python3 {self.me} check {draft} --extract {self.ex} --sheet {self.ba}"
                     + (f" --min-total {args.min_total}" if args.min_total else "") + (f" --sec {args.sec}" if args.sec else ""))
            tasks.append({"ep": n, "draft": draft, "polish": res.get("polishCount"), "model": self.tier_text(n),
                          "prompt": T("write.polish_prompt", n=n, draft=draft, check=check)})
            if len(tasks) >= max(1, args.parallel):
                break
        if seen:
            with open(ppath, "w", encoding="utf-8") as f:
                json.dump(sorted(done | seen), f)
        if not tasks:
            return None
        return self.say("4 润色", T("write.polish", k=len(tasks)), parallel=tasks)

    # ---------- 5 交付 ----------
    def deliver(self):
        if self.L["mode"] == "variant":
            return self.say("5 交付", T("deliver.variant"), f"python3 {self.me} deliver --project {self.P}"
                            + (f" --min-total {self.args.min_total}" if self.args.min_total else ""))
        return self.say("5 交付", T("deliver.legacy"),
                        f"python3 {self.me} gate <合并稿> --extract {self.ex} --sheet {self.ba} --pair-out 对照.md")


def cmd_next(args):
    """看项目目录里已经有什么，只告诉下一步做哪一件事、跑哪条命令。每一步先跑它，不用记整份流程。
    --project 可以是原剧工作区（提取、热播榜、出外壳、选剧名、立项），也可以是变体目录（写这一部新剧）。"""
    return Next(args).run()
