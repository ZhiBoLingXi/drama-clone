"""备料：scaffold 节拍骨架、cast 选角表、brief 任务包、outline 集纲、seam 衔接、progress 进度。"""
import json
import os


from workspace import layout  # noqa: E402
from common import (  # noqa: E402
    CHARS_PER_SEC,
    CLI,
    EP_TITLE,
    EXIT_STATE,
    GENERIC_SPEAKER,
    HAN,
    IMPL_HOOK_NEW,
    NEW_PAYOFF,
    ONE_TURN,
    PLAY,
    PLAY_DONE,
    PLAY_MAX,
    PLAY_MIN,
    PLOT_MIN,
    STOCK_GAP,
    TIER_TEXT,
    _read,
    _run,
    apply_targets,
    cast_file,
    cast_for,
    cn_num,
    counter_examples,
    episode_files,
    episode_stats,
    fingerprint_terms,
    gone_before,
    has_speech,
    load_shapes,
    load_sheet,
    model_tier,
    open_seams,
    outline_block,
    outline_file_gaps,
    outline_gaps,
    packet_extras,
    parse_range,
    paywall_eps,
    pick_shapes,
    presence_model,
    seam_digest,
    season_stock,
    shared_labels,
    source_field,
    source_turns,
    split_episodes,
    tone_marks,
    tone_profile,
)
from checks import (  # noqa: E402
    cmd_check,
)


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
                  f"- **写完跑**：`python3 {CLI} check{os.path.join(args.out, f'draft-{n:03d}.md')} "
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
