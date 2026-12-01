"""拉取和提取：stash 收窗口、source 落逐集原文、build 合成节拍表。"""
import hashlib
import json
import os
import re


from common import (  # noqa: E402
    CLI,
    GENERIC_ROLES,
    PAREN_NAME,
    TOOL_RESULTS,
    _find_episode_list,
    _find_key,
    _window_eps,
    is_proper_name,
    load_sheet,
    parse_episode,
    pull_state,
    render_dialogue_map,
    turn_span,
    safe_title,
)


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
        for b in j["beats"]:
            if turn_span(b.get("turns")):  # 逐个列举的轮次收成 [起, 止]，下游只认区间；认不出的留给 sheet 报
                b["turns"] = turn_span(b["turns"])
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
    me = CLI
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
