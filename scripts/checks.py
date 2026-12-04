"""检查类子命令：sheet、align、fingerprint、library、voice、dup、rules、presence、gate、check。"""
import json
import os
import re
import time


from common import (  # noqa: E402
    AI_TICS_ANY,
    BEAT_ID,
    BEAT_LINE,
    CHANNEL,
    CHARS_PER_SEC,
    CHECK_RUNS,
    COMMENT,
    EP_HEAD,
    GENERIC_SPEAKER,
    HAN,
    IMPL_HOOK_NEW,
    IMPL_HOOK_SRC,
    KINDS,
    LOOK_TERMS,
    PAYOFFS,
    SPEECH,
    STD_LINE,
    STOCK_GAP,
    STOCK_RE,
    VISUAL_TERMS,
    visual_in,
    WEAR_RE,
    _decls,
    _norm,
    _read,
    _run,
    apply_targets,
    cast_file,
    episode_stats,
    fingerprint_terms,
    gone_before,
    load_manifest,
    load_shapes,
    load_sheet,
    look_in,
    model_tier,
    one_turn_mode,
    outline_gaps,
    pack_for,
    presence_model,
    record_rejected,
    same_place,
    scan_scenes,
    scene_place,
    season_stock,
    source_turns,
    speech_cap,
    split_clauses,
    split_episodes,
    stock_uses,
    turn_coverage,
)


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
        visual += [{"line": i, "term": t, "text": st[:40]} for t in VISUAL_TERMS if visual_in(t, zone)][:1]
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
        if not CHANNEL.match(m.group(1).strip()):  # 字幕、弹幕、旁白不是人，不占每场 4 人的名额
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
        cap = speech_cap(src["speechHan"], getattr(args, "min_total", None), args.max_speech_ratio)
        if han_ratio is not None and st["speechHan"] > cap:
            problems.append(f"第{n}集：口播 {st['speechHan']} 字，原剧 {src['speechHan']} 字，"
                            f"超过上限 {cap} 字，时长会比原剧长出一截，删短")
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


def cmd_check(args):
    """写完一集马上跑的快检：一次跑完 gate/voice/rules/fingerprint/dup，只打印要改的地方，省读输出的 token。
    分两档：fix 是硬伤（抄袭线、格式、体量、出场、没写完），不改不算过；polish 是口味（AI 腔、套路反应、一个人连说太久），
    只提醒不拦，全季写完由 next 的「4 润色」统一改一轮。口味项逐集卡，写手就一轮一轮地改了又报。"""
    ex, sh = args.extract, args.sheet
    out, soft = [], []
    targets = apply_targets(os.path.dirname(os.path.dirname(os.path.abspath(args.draft))), args)
    by_turn = targets.get("lock") == "turn"
    src_eps = (load_manifest(os.path.join(ex, "manifest.json")) or {}).get("episodes", {})
    # 精简档（主力模型的集，见 pack_for）：只拦抄袭线、出场、格式、字数；口播下限不查，单句 20 字、每场 4 人留到交付时报
    sheet_all = load_sheet(sh)
    sheet_eps = {e["ep"]: e for e in sheet_all.get("episodes", [])}
    last_ep = max((int(k) for k in src_eps), default=0)
    with open(args.draft, encoding="utf-8") as f:
        here = split_episodes(f.read())
    lean = bool(here) and all(pack_for(targets, model_tier(n, sheet_all, sheet_eps, last_ep)[0], getattr(args, "pack", None)) == "lean"
                                 for n in here)
    # 下限差 5% 以内放过：为四十个字再改一轮、再跑一次，不值
    floor = round(args.min_total * 0.95) if args.min_total else None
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
                # 原剧的轮是字幕碎片，锁到拍时按行数拦会逼写手把一句话拆成三四行；丢没丢拍看口播字数
                min_line_ratio=0.7 if by_turn else 0, min_speech_ratio=0 if lean else 0.6, max_speech_ratio=1.3,
                min_total=args.min_total)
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
    _, v = _run(cmd_voice, draft=args.draft, min_total=floor, min_speech=None,
                max_speech=round(args.sec * CHARS_PER_SEC * 1.1) if args.sec else None, max_tics=None, max_run=None)
    said = {r["ep"]: r["speechHan"] for r in v.get("episodes", [])}
    for x in v.get("failed", []):
        why = "；".join(x["why"])
        if "全文" in why:
            src = src_eps.get(str(x["ep"]))
            room = speech_cap(src["speechHan"], args.min_total) - said.get(x["ep"], 0) if src else 0
            why += ("：在本集的拍里补戏份，多一轮交锋、让人插话、把一个反应演足" + (f"（口播还能再写 {room} 字）" if room > 0 else "")
                    + "；不改剧情走向，不提前下一集的戏，不加人，也不拿小动作凑字")
        out.append(f"第{x['ep']}集：{why}")
    soft += [f"第{r['ep']}集同一人连说 {r['maxSameSpeakerRun']} 行，中间没人接话（原剧最多 {run_cap}）：让对方插一句、打断他"
             for r in v.get("episodes", []) if r["maxSameSpeakerRun"] > run_cap]
    tics = [(t, l) for r in v.get("episodes", []) for t, l in r.get("aiTics", [])]
    soft += [f"{at(lambda x, l=l: l.strip() and l.strip() in x)} AI 腔「{t}」：{l}" for t, l in tics]
    rejected = [{"kind": f"AI 腔「{t}」", "text": l} for t, l in tics]
    _, r = _run(cmd_rules, draft=args.draft, max_speakers=4, max_han=20, require_annotation=False)
    if not lean:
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
                soft.append(f"{where} 第{n}集「{k}」这类反应用了 {c} 次，一集只留一次，其余换成这个人自己的动作或一句话")
            elif near:
                soft.append(f"{where} 第{n}集又用了「{k}」这类反应，第{near[-1]}集刚用过（{STOCK_GAP} 集内不重复），换成这个人自己的反应")
    if args.impl and os.path.exists(args.impl):
        # 集纲的字数上下限只管出集纲那一步：正文写好了，集纲长短不再拦（1.13.0 上限从 200 收到 150，老项目不该因此全红）
        out += [f"实现表 {g}"
                for g in outline_gaps(_read(args.impl), need_exit=False) if not g.startswith("这一集的情节")]
    if rejected:
        record_rejected(os.path.dirname(os.path.abspath(args.draft)), rejected)
    # 只给前 20 条：改完再跑一次就会报剩下的，一次贴几十条只是让每一轮的上下文更长
    rep = {"passed": not out, "count": len(out), "fix": out[:20], "pack": "lean" if lean else "full"}
    if len(out) > 20:
        rep["more"] = f"还有 {len(out) - 20} 条，先改这 20 条再跑"
    if soft:
        rep.update({"polishCount": len(soft), "polish": soft[:12],
                    "polishNote": "polish 不拦：写这一集时不用改，全季写完统一润色一轮"})
    if getattr(args, "log", False):  # 只记命令行跑的：一集跑了几次 check，就是写手改了几轮；next、progress 内部复查不算
        m = re.search(r"draft-(\d{3})\.md$", args.draft)
        with open(os.path.join(os.path.dirname(os.path.abspath(args.draft)), CHECK_RUNS), "a", encoding="utf-8") as f:
            f.write(json.dumps({"ep": int(m.group(1)) if m else None, "t": int(time.time()), "passed": not out,
                                "fix": len(out), "polish": len(soft)}, ensure_ascii=False) + "\n")
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    return 0 if not out else 2
