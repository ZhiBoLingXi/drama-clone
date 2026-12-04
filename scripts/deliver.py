"""交付：deliver 合并全季稿、命名、对照表、交付说明、变体间查重。"""
import json
import os
import re
import sys


import workspace  # noqa: E402
from workspace import layout, variants  # noqa: E402
from common import (  # noqa: E402
    COMMENT,
    GENERIC_ROLES,
    _run,
    apply_targets,
    bible_bios,
    episode_files,
    has_speech,
    load_sheet,
    parse_range,
    split_speech_lines,
)
from checks import (  # noqa: E402
    cmd_check,
    cmd_dup,
    cmd_gate,
    cmd_rules,
    cmd_voice,
)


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
    by_turn = apply_targets(P, args).get("lock") == "turn"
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
                min_line_ratio=0.7 if by_turn else 0, min_speech_ratio=0.6, max_speech_ratio=1.3, min_total=getattr(args, "min_total", None))
    _, vo = _run(cmd_voice, draft=script, min_total=round(args.min_total * 0.95) if args.min_total else None,  # 和 check 一个口径
                 min_speech=None, max_speech=None, max_tics=None, max_run=None)
    # 制作规则里的单句 20 字、每场开口 4 人：精简档写的时候不拦，拆完行在这里数一遍，剩下的列进交付说明给人定
    _, pr = _run(cmd_rules, draft=script, max_speakers=4, max_han=20, require_annotation=False, splittable=True)
    prod = ([f"第 {x['line']} 行 {x['speaker']} 有一小句 {x['han']} 字，中间没有标点，拆不开" for x in pr.get("tooLong", [])]
            + [f"{x['scene']} 开口的有 {len(x['speakers'])} 人：{'、'.join(x['speakers'])}" for x in pr.get("tooManySpeakers", [])])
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
             "- 制作规则（单句不超 20 字、每场开口不超 4 人）：" + (f"还有 {len(prod)} 处，见下" if prod else "全部符合"),
             "- 和其他变体查重（连续 8 字）：" + ("没有其他变体" if not others else "对照 %s，重合 %d 处" % ("、".join(others), len(dup_hits))),
             "- 和其他变体撞名：" + ("；".join("%s（%s）" % (k, "、".join(v)) for k, v in clash.items()) or "无"),
             f"- 剧本审查：{'`' + os.path.basename(review[0]) + '`' if review else '没另做审查（可选），有审查报告就存成《' + t + '》审查报告_v' + str(v) + '.md 放进 delivery/'}",
             f"- 以前的版本：{'、'.join(f'v{x}' for x in prev) or '无（这是第一版）'}", ""]
    if prod:
        notes += ["## 制作规则还差的地方（行号是合并后剧本里的）", ""] + [f"- {x}" for x in prod[:40]] + [""]
    if dup_hits:
        notes += ["## 和其他变体重合最多的地方", ""] + [f"- 第 {h['line']} 行：{h['ngram']}" for h in dup_hits[:10]] + [""]
    with open(name("交付说明"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes))
    workspace.set_status(P, f"已交付 v{v}")
    print(json.dumps({"version": v, "files": [os.path.basename(p) for p in (script, docx, pair, name("交付说明")) if os.path.exists(p)],
                      "dir": dv, "crossVariantDup": len(dup_hits), "nameClash": clash, "production": prod[:40],
                      "todo": "把 delivery/ 里这一版的文件交给用户，汇报时贴交付说明里的数，不要转述成“全部达标”"}, ensure_ascii=False, indent=1))
    return 0
