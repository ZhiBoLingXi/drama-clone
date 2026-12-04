"""备料：scaffold 节拍骨架、cast 选角表、brief 任务包、outline 集纲、seam 衔接、progress 进度。"""
import json
import os
import re


from workspace import layout  # noqa: E402
from common import (  # noqa: E402
    CHARS_PER_SEC,
    CHECK_RUNS,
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
    craft_shape,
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
    pack_for,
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
    speech_cap,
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
    # 锁到哪一层：beat（默认）只定每拍的功能、谁开口、大概几轮，台词怎么来回由写手定；
    # turn 是 1.13 及以前的做法，逐轮排好说话顺序、字数和口气（留着做对比，targets.json 写 "lock": "turn" 或 --lock turn）
    targets = apply_targets(os.path.dirname(os.path.abspath(args.out)), args)
    lock = getattr(args, "lock", None) or targets.get("lock") or "beat"
    head = ["这一集演什么已经定了：节拍、钩子、出场的人、集纲里每拍的戏。"
            + ("**台词怎么说由你定**：每拍里谁接谁的话、说几句、怎么吵怎么躲，照人物来，不用和原剧一轮一轮对上。" if lock == "beat" else
               "这个项目按轮对齐：下表每拍的说话顺序、每句的长短和口气（问、叹、语气词、没说完、被打断、改口）照原剧这一拍来，每句话自己写，不翻译原句。"), "",
            "只读这一份任务包就开写，一次只写这一集。写作守则、本集要用的人物和地图、样集都附在后面。", ""]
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
    files, skipped, kept = [], [], []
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
        s_lo, s_hi = round(src["speechHan"] * 0.8), speech_cap(src["speechHan"], args.min_total)
        hi = max(hi, round(hi * s_hi / max(1, round(src["speechHan"] * 1.3))))
        if cap:
            s_lo, s_hi = min(s_lo, round(cap * 0.8)), min(s_hi, cap)
        tier, why = model_tier(n, sheet, eps, last_ep)
        # 精简档：不给口播下限、单句和人数上限、口语示例、逐条守则；写完只查抄袭线、出场、格式、字数（见 pack_for）
        lean = pack_for({**targets, "lock": lock}, tier, getattr(args, "pack", None)) == "lean"
        said = turns
        if lock != "turn":
            # 原剧的轮是字幕碎片，一句话切成三四段，按碎片算问句和语气词会少一半：同一人连着的并成一句再算
            said = []
            for x in turns:
                if said and said[-1]["speaker"] == x["speaker"]:
                    said[-1] = {**said[-1], "line": said[-1]["line"] + x["line"]}
                else:
                    said.append(dict(x))
        prof = tone_profile(said)
        prev = EXIT_STATE.search(prior.get(n - 1, ""))
        draft_p, impl_p = (os.path.join(args.out, f"{k}-{n:03d}.md") for k in ("draft", "impl"))
        planned = PLAY_DONE(impl_p)
        check = (f"python3 {CLI} check {draft_p} --extract {args.extract} --sheet {args.sheet} --impl {impl_p}"
                 + (f" --cast {args.cast}" if getattr(args, "cast", None) else "")
                 + (f" --min-total {args.min_total}" if args.min_total else "") + (f" --sec {args.sec}" if args.sec else "")
                 + (f" --pack {args.pack}" if getattr(args, "pack", None) else ""))
        brief = [f"# 写作任务单 第{n}集", "", *head,
                  f"- **模型**：{TIER_TEXT[tier]}" + (f"（{'、'.join(why)}）" if why else ""),
                  f"- **体量**：" + (f"全文不少于 {args.min_total} 字（场头、△、括注、台词全算），" if args.min_total else "")
                  + (f"台词 {lo}-{hi} 行，" if lock == "turn" else "")
                  + (f"口播不超过 {s_hi} 字（再长，成片就比原剧长出一截）。" if lean else f"口播 {s_lo}-{s_hi} 字。")
                  + f"原剧这集 {src['durationSec']} 秒、"
                  + (f"{src['turns']} 轮、" if lock == "turn" else "") + f"口播 {src['speechHan']} 字。"
                  + ("字数不够就在本集的拍里补戏份：多一轮交锋、有人插话、把一个反应演足；不改剧情走向，不提前下一集的戏，不加人，也不拿小动作凑字。" if args.min_total else "")
                  + (f"用户定了单集 {args.sec} 秒上限，原剧这集更长：在本集节拍内压缩，少一轮、句子更短，不删拍。"
                     if cap and src["speechHan"] > cap else ""),
                  *(["- 一句话该多长就多长，交付时脚本按标点拆行，你不用拆。"] if lean else ["- **一轮话写成一行**，用标点断开，每个小句不超过 20 字；交付时脚本按标点拆行，你不用自己拆。"]),
                  (f"- **原剧这集的口气（参考）**：{prof['turns']} 句里问句 {prof['question']:.0%}，带语气词 {prof['particle']:.0%}，"
                   f"没说完或被打断 {prof['trail']} 句。") if lock == "turn" else
                  (f"- **原剧这集怎么说话**：十句里有 {round(prof['question'] * 10)} 句是问句、{round(prof['particle'] * 10)} 句带语气词"
                   "（啊、呀、吧、嘛）。人急了会反问、会抢话、会说半句，照这个松紧写。"),
                  f"- **原剧钩子**：{src['hookSrc']}",
                  f"- **上一集结尾状态**：{prev.group(1).strip() if prev else '（第一集）' if n == min(int(k) for k in manifest['episodes']) else f'（第{n - 1}集实现表还没写「出口状态」：先补上它，再写这一集）'}",
                  f"- **本集出场**（照原剧映射）：{'、'.join(sorted(roster.get(n, set()))) or '（选角表没填，先跑 cast 填好）'}。"
                  "要多加人，在实现表写「加人：名字 — 理由」；有人离开写「离场：名字 — 原因」；离场的人再出现先写「回归：名字 — 怎么回来的」。",
                  *([f"- **已离场，不能出场**：" + "；".join(f"{w}（第{s}集起，{y}）" for w, (s, y) in sorted(gone_before(events, n).items()))]
                    if gone_before(events, n) else []),
                  f"- **只写本集的拍**，下一集的戏不提前。",
                  *outline_block(_read(impl_p)),
                  f"- **不许出现的词**（原剧的人名、道具）：{'、'.join([t for t in fp if len(t) <= 8][:80])}",
                  f"- **写进**：正文 `{draft_p}`（骨架已在，每拍一个注释槽，在槽下面写这一拍）；实现表 `{impl_p}`"
                  + ("（集纲已定，不用动）。" if planned else
                     f"（先补每拍「怎么演」一两句 {PLAY_MIN}-{PLAY_MAX} 字、「新剧钩子」「出口状态」，再写台词）。"),
                  f"- **写完跑**：`{check}`",
                  "- **check 怎么看**：`fix` 是必须改的，按行号用编辑工具只改那几行，不整集重写，最多改两轮；两轮后还有剩就停，"
                  "把剩下的写进返回。`polish` 只是提醒，这一轮不用改，全季写完统一润色。", "",
                  *(["| 拍 | 功能 | 原剧这一拍怎么推进（只看手法，话自己写） |", "|---|---|---|"] if lean else
                    ["| 拍 | 功能 | " + ("原剧口播几字 | 谁说话（先开口的在前）" if lock == "beat" else "原剧几轮 | 说话顺序（新剧人名）")
                     + " | 作用 / 手法 |", "|---|---|---|---|---|"])]
        skel = [f"# 第{cn_num(n)}集\n", ONE_TURN + "\n"]
        impl = [f"## 第{n}集", "对标节拍：" + ", ".join(b["id"] for b in j["beats"]),
                f"原剧钩子：{src['hookSrc']}", f"原剧爽点：{source_field(args.extract, n, '核心爽点', 120)}",
                "集名：", "新剧钩子：", "新剧爽点：", "- 三查：", "- 出口状态：",
                *[f"- {b['id']} 怎么演：" for b in j["beats"]], ""]
        names = cast_for(cast, n)
        for b in j["beats"]:
            t = b.get("turns")
            seg = turns[t[0] - 1:t[1]] if t else []
            lo_t = (t[0] - 1) if t else 0

            def turn(x, i):
                k = len(HAN.findall(x["line"]))
                nxt = turns[lo_t + i + 1] if lo_t + i + 1 < len(turns) else None
                marks = tone_marks(x["line"], cut=bool(nxt and nxt["speaker"] != x["speaker"]))
                return (f"{names.get(x['speaker']) or x['speaker']}（{x['state'].split('，')[0].split('、')[0]}，{k}字"
                        + "".join("·" + mk for mk in marks) + "）")
            if lock == "turn":
                seq = " → ".join(turn(x, i) for i, x in enumerate(seg)) or "（无台词）"
                slot = f"{len(seg)} 轮：{seq}"
            else:
                # 只给这一拍谁说话、谁先开口、原剧说了多少字：原剧的「轮」是字幕碎片（一句话切三四段），
                # 给轮数等于叫写手把话剁碎；来回怎么排是写手的事
                seq = "、".join(dict.fromkeys(names.get(x["speaker"]) or x["speaker"] for x in seg)) or "（无台词）"
                size = sum(len(HAN.findall(x["line"])) for x in seg)
                slot = f"原剧口播约 {size} 字｜{seq}"
            if lean:
                # 每拍不给字数和说话人：数字到了写手那里就是配额，谁开口照集纲
                brief.append(f"| {b['id']} | {b['function']} | {craft_shape(b.get('craft', ''))} |")
                skel.append(f"<!-- {b['id']}｜{b['function']} -->\n")
                continue
            brief.append(f"| {b['id']} | {b['function']} | {len(seg) if lock == 'turn' else size} | {seq} | "
                         + (b.get("craft", "") if lock == "turn" else craft_shape(b.get("craft", ""))) + " |")
            skel.append(f"<!-- {b['id']}｜{b['function']}｜{slot} -->\n")
        skel.append(f"<!-- 钩子｜{j.get('hook', '')} -->\n")  # 用抽象钩子，原剧钩子带人名，留在任务单里
        # 一集一套文件：一次回复只写一集，长批次写到后面才不会缩水、写“略”
        paths = {k: os.path.join(args.out, f"{k}-{n:03d}.md") for k in ("brief", "draft", "impl")}
        # 口语示例从库里挑，不现场去原剧抽：和这一集节拍、原剧语气对得上的几条
        cue = " ".join(f"{b.get('function', '')} {b.get('craft', '')}" for b in j["beats"]) + " " + " ".join(x["state"] for x in turns)
        picked = [] if lean else pick_shapes([s for s in shapes if s.get("example")], cue)
        if picked:
            # 只给两条自编的口语：名剧原话（宫斗、反腐）和现代戏口气对不上，还要多一条「不许照抄」的规矩
            brief += ["", "## 人是这么说话的（听个口气，词句是别的场子的）", ""]
            for s in picked:
                if s.get("example"):
                    brief += [f"**{s['technique']}**", *[f"> {w}：{x}" for w, x in s["example"]], ""]
        # 精简档只带用户亲手圈的反例：check 记下的 AI 腔清单贴给写手，等于把这些词再念一遍
        bad = counter_examples(os.path.dirname(os.path.abspath(args.out)), args.out, auto=not lean)
        if bad:
            brief += ["", "## 别写成这样（" + ("用户圈出来的写法" if lean else "本项目被拦下、被用户圈出来的写法") + "）", "",
                      *[f"- {x}" for x in bad], ""]
        brief += packet_extras(args.out, n, roster.get(n, set()), lean=lean)
        with open(paths["brief"], "w", encoding="utf-8") as f:
            f.write("\n".join(brief) + "\n")
        for k, body in (("draft", skel), ("impl", impl)):
            if os.path.exists(paths[k]):
                # --force 只重出空骨架：写过台词的正文、填过集纲的实现表不覆盖（1.14.0 实测一条 --force 把认可过的集纲清空了）
                old = _read(paths[k])
                done = has_speech(paths[k]) if k == "draft" else bool(
                    any(w.strip() for _, w in PLAY.findall(old)) or IMPL_HOOK_NEW.search(old) or EXIT_STATE.search(old))
                if done and args.force:
                    kept.append(paths[k])
                if done or not args.force:
                    continue
            with open(paths[k], "w", encoding="utf-8") as f:
                f.write("\n".join(body))
        files.append({"ep": n, "model": tier, "pack": "lean" if lean else "full", "chars": len("\n".join(brief)), **paths})
    print(json.dumps({"files": files, "skipped": skipped,
                      **({"note": "原剧缺集或未提取，跳过了，告诉用户"} if skipped else {}),
                      **({"kept": kept, "keptNote": "这几份已经写了内容，--force 没有覆盖；确实要重出，先把文件改名或删掉再跑"}
                         if kept else {}),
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
    runs = {}  # 命令行跑过几次 check：写手这一集改了几轮
    for l in _read(os.path.join(out, CHECK_RUNS)).splitlines():
        if l.strip():
            k = json.loads(l).get("ep")
            runs[k] = runs.get(k, 0) + 1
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
                    f"{'主力' if tier == 'main' else '轻量'} | {res.get('polishCount', 0)} | {runs.get(n, 0)} |")
    done = [r for r in rows if "| 过 |" in r]
    stock = season_stock(out)
    heavy = sorted(((k, v) for k, v in stock.items() if len(v) > max(1, len(window) // STOCK_GAP)), key=lambda x: -len(x[1]))
    print("\n".join([f"已过 {len(done)} 集，没过 {len(rows) - len(done)} 集，没写 {len(todo)} 集"
                     + (f"（{todo[0]}-{todo[-1]}）" if todo else ""),
                     "套路反应超量（每 10 集最多一次）：" + ("；".join(f"「{k}」{len(v)} 集" for k, v in heavy) if heavy else "无"), "",
                     "| 集 | check | 全文字数 | 口播字数 | 模型 | 待润色 | check 次数 |", "|---|---|---|---|---|---|---|", *rows]))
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
