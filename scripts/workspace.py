"""原剧工作区和裂变变体：一部原剧只拉一次，裂变出的每部新剧一个文件夹。只用标准库。

<根目录>/<原剧名>/                 原剧工作区（init 建）
  source/                          原剧，只拉一次，所有变体共用
    template.json                  模板 id、库、剧名、拉了哪些集
    extract/                       source 命令的产物（raw/ source/ beats/ dialogue/ manifest.json corpus.txt）
    beat-sheet.json beats-all.json fingerprints-all.json
  market/hot-YYYYMMDD.md           热播榜，一周内所有变体共用
  shells.md                        外壳候选，每轮一节，用户选定的写「选定：候选X」
  variants.json                    已立项的变体登记
  V01-<新剧名>/                     一个变体一个文件夹（variant 建）
    variant.json bible.md season-map.md cast.json approved-sample.txt
    out/                           任务包、正文骨架、实现表
    delivery/                      交付件（deliver 写），命名见 references/naming.md
"""
import datetime
import glob
import json
import os
import re

ILLEGAL = re.compile(r'[\\/:*?"<>|\s]+')
CONF = os.path.expanduser("~/.config/drama-clone.json")  # 记住放原剧工作区的根目录，换会话也找得到
SESSION_DIR = re.compile(r"/WorkBuddy(?: AI)?/(?:automation-)?\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}")


def remembered_root():
    return _load(CONF, {}).get("root")


def remember_root(root):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    c = _load(CONF, {})
    c["root"] = os.path.abspath(root)
    _dump(CONF, c)
HAN = re.compile("[一-鿿]")


def _load(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _read_text(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def _dump(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def safe(name):
    """文件夹名：去掉书名号和文件系统不认的字符。中文冒号、逗号保留。"""
    return ILLEGAL.sub("-", name.strip().strip("《》")).strip("-")


def layout(P):
    """三种目录都认：变体目录（有 variant.json）、原剧工作区（有 source/）、老的单项目目录（extract/ 直接在里面）。"""
    P = os.path.abspath(P)
    if os.path.exists(os.path.join(P, "variant.json")):
        mode, W = "variant", os.path.dirname(P)
    elif os.path.isdir(os.path.join(P, "source")):
        mode, W = "workspace", P
    else:
        mode, W = "legacy", P
    src = os.path.join(W, "source") if mode != "legacy" else P
    ex = os.path.join(src, "extract")
    return {"mode": mode, "P": P, "W": W, "src": src, "ex": ex,
            "base": os.path.join(src, "beat-sheet.json"), "ba": os.path.join(src, "beats-all.json"),
            "fp": os.path.join(src, "fingerprints-all.json"), "market": os.path.join(W, "market"),
            "cast": os.path.join(P, "cast.json") if mode == "variant" else os.path.join(ex, "cast.json"),
            "out": os.path.join(P, "out"), "delivery": os.path.join(P, "delivery"),
            "shells": os.path.join(W, "shells.md"), "variants": os.path.join(W, "variants.json")}


def variants(W):
    return _load(os.path.join(W, "variants.json"), {"variants": []})["variants"]


def find_workspace(root, title, template_id=None):
    """根目录下已经有这部原剧的工作区就复用：先按模板 id 找，再按原剧名找。"""
    for p in glob.glob(os.path.join(root, "*", "source", "template.json")):
        t = _load(p, {})
        if (template_id and t.get("templateId") == template_id) or safe(t.get("title", "")) == safe(title):
            return os.path.dirname(os.path.dirname(p))
    return None


def cmd_init(args):
    """建原剧工作区，或者找到已有的。已经拉过、提取过的，告诉调用方不用再拉。"""
    args.root = args.root or remembered_root()
    if not args.root:
        print(json.dumps({"error": "没给 --root，也没记住过根目录。问用户所有原剧工作区放在哪个目录（固定一个，下次换会话才找得到），"
                                   "不要用宿主给这次会话建的临时目录"}, ensure_ascii=False))
        return 2
    if SESSION_DIR.search(os.path.abspath(args.root)) and not args.here:
        print(json.dumps({"error": f"{args.root} 是宿主给这次会话建的临时目录，下次开会话就换了，工作区会找不到、模板要重拉。"
                                   f"改用固定的根目录{'（上次用的是 ' + remembered_root() + '）' if remembered_root() else ''}，"
                                   "没有就问用户放在哪；用户坚持放这里再加 --here"}, ensure_ascii=False))
        return 2
    # 模型常把剧名当成根目录传进来，工作区就多套一层「剧名/剧名」：根目录名就是剧名时退到上一级
    # 已经在这一层建过工作区的不动，免得找不到老工作区又重拉
    if (re.sub(r"[\W_]", "", os.path.basename(os.path.abspath(args.root))) == re.sub(r"[\W_]", "", args.source_title)
            and not find_workspace(args.root, args.source_title, args.template_id)):
        args.root = os.path.dirname(os.path.abspath(args.root))
    os.makedirs(args.root, exist_ok=True)
    remember_root(args.root)
    W = find_workspace(args.root, args.source_title, args.template_id)
    created = W is None
    if created:
        W = os.path.join(os.path.abspath(args.root), safe(args.source_title))
        for d in ("source/extract/raw", "market"):
            os.makedirs(os.path.join(W, d), exist_ok=True)
    tp = os.path.join(W, "source", "template.json")
    t = _load(tp, {})
    t.update({k: v for k, v in (("title", args.source_title.strip("《》")), ("templateId", args.template_id),
                                ("library", args.library), ("episodesTotal", getattr(args, "episodes_total", None)))
              if v and not t.get(k)})
    t.setdefault("createdAt", datetime.date.today().isoformat())
    _dump(tp, t)
    L = layout(W)
    raw = sorted(os.path.basename(p) for p in glob.glob(os.path.join(L["ex"], "raw", "*.json")))
    extracted = os.path.exists(os.path.join(L["ex"], "manifest.json"))
    vs = variants(W)
    me = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clone_check.py")
    todo = ("这部原剧已经拉过、提取过，不要再拉模板。" if extracted else
            ("已经拉了一部分窗口（见 pulled），只补缺的窗口，拉过的不要重拉。" if raw else
             "还没拉。跑 next，它给拉模板的完整做法。原剧在 mali-story 的拉片模板里（search_deconstruction_templates / get_deconstruction_template），"
             "不是剧本项目（list_projects、get_project 不要用）。"))
    res = {"workspace": W, "created": created, "template": t, "pulled": raw, "extracted": extracted,
           "variants": [f"{v['id']} 《{v['title']}》 {v.get('status', '')}" for v in vs]}
    going = continue_cmds(W, me)
    if going:
        # 有在写的新剧：接着写它，next 指向变体目录。回工作区跑 next 是再裂变一部，用户没要就别去
        res["todo"] = todo + "已经有在写的新剧，接着写就用下面 continue 里那部的命令（最近动过的排第一）。" \
                             "用户明确要再裂变一部新剧时，才回工作区跑 next 出新一轮外壳。init 开工跑一次就够，之后每一步都跑 next。"
        res["continue"] = going
        res["next"] = going[0]["next"]
    else:
        res["todo"] = todo
        res["next"] = f"python3 {me} next --project {W}"
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


def continue_cmds(W, me):
    """工作区里没交付的新剧，最近动过的排前面：[{id, title, next}]。"""
    rows = []
    for v in variants(W):
        d = os.path.join(W, v["dir"])
        if (v.get("status") or "").startswith("已交付") or not os.path.isdir(d):
            continue
        mt = max((os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(d) for f in fs), default=os.path.getmtime(d))
        rows.append((mt, {"id": v["id"], "title": v["title"], "next": f"python3 {me} next --project {d}"}))
    return [r for _, r in sorted(rows, key=lambda x: -x[0])]


def hot_titles(W):
    """最近一份热播榜里的剧名，新剧名不能和它们撞。"""
    ps = sorted(glob.glob(os.path.join(W, "market", "hot-*.json")))
    return [x["title"] for x in (_load(ps[-1], {}).get("items", []) if ps else [])]


def check_title(title, W, fp_terms=()):
    """剧名规范（references/naming.md）。返回问题列表，空就是过。"""
    t = title.strip().strip("《》")
    errs = []
    n = len(HAN.findall(t))
    if not 4 <= n <= 16:
        errs.append(f"汉字 {n} 个，剧名要 4-16 个汉字")
    if len(t) > 20:
        errs.append(f"连标点 {len(t)} 个字，太长，最多 20 个")
    if re.search(r'[《》\\/:*?"<>|]', t):
        errs.append("不要带书名号和 / \\ : * ? \" < > | 这些字符")
    tpl = _load(os.path.join(W, "source", "template.json"), {})
    src = (tpl.get("title") or "").strip("《》")
    if src and (src in t or t in src):
        errs.append(f"和原剧《{src}》重名或互相包含")
    for h in hot_titles(W):
        core = re.sub(r"(第[一二三四五六七八九十0-9]+季|[0-9]+$|完结篇)", "", h)
        if t == h or (len(core) >= 4 and (core in t or t in core)):
            errs.append(f"和热播榜上的《{h}》重名或太像")
    for v in variants(W):
        if v["title"] == t:
            errs.append(f"和本工作区已立项的 {v['id']}《{t}》重名")
    hits = sorted({w for w in fp_terms if len(w) >= 2 and w in t})
    if hits:
        errs.append(f"带了原剧指纹词：{'、'.join(hits)}")
    return errs


def fp_terms_of(L):
    out = set()
    fp = _load(L["fp"], {}) or {}
    for f in fp.get("fingerprints", []):
        out |= set(f.get("terms", []))
    m = _load(os.path.join(L["ex"], "manifest.json"), {}) or {}
    out |= set(m.get("names", []))
    return out


def cmd_title_check(args):
    L = layout(args.workspace)
    res = {t: check_title(t, L["W"], fp_terms_of(L)) for t in args.titles}
    print(json.dumps({"passed": all(not v for v in res.values()), "titles": res,
                      "note": "过了的剧名才拿给用户选；没过的换掉，不要硬给"}, ensure_ascii=False, indent=1))
    return 0 if all(not v for v in res.values()) else 2


def cmd_variant(args):
    """用户选定外壳和剧名以后立项：建 V<编号>-<剧名>/，登记进 variants.json。"""
    L = layout(args.workspace)
    if L["mode"] != "workspace":
        print(json.dumps({"error": f"{args.workspace} 不是原剧工作区（里面要有 source/）。先跑 init"}, ensure_ascii=False))
        return 1
    W = L["W"]
    shells = _read_text(L["shells"])
    picks = len(re.findall(r"^选定[:：]", shells, re.M))
    last = shells.split(f"## 第{len(variants(W)) + 1}轮")[-1] if f"## 第{len(variants(W)) + 1}轮" in shells else ""
    if re.search(r"^方向[:：]", last, re.M) and not re.search(r"^梗概确认[:：]", last, re.M):
        picks = 0  # 迭代五闸的一轮：用户确认了迭代梗概才能立项
    if picks <= len(variants(W)):
        me = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clone_check.py")
        print(json.dumps({"error": "这一轮还没走完迭代五闸（问方向、拆骨、方案三选一、档位复核、迭代梗概），用户也没确认，不能立项。"
                                   "回工作区跑 next，照它一闸一闸做；用户确认了迭代梗概，next 会给立项命令。"
                                   "不要自己问用户「要什么题材」再拿题材名当剧名立项。",
                          "next": f"python3 {me} next --project {W}"}, ensure_ascii=False, indent=1))
        return 2
    t = args.title.strip().strip("《》")
    errs = check_title(t, W, fp_terms_of(L))
    if errs:
        print(json.dumps({"error": "剧名不合规范", "problems": errs}, ensure_ascii=False, indent=1))
        return 2
    reg = _load(L["variants"], {"variants": []})
    vid = f"V{len(reg['variants']) + 1:02d}"
    d = os.path.join(W, f"{vid}-{safe(t)}")
    os.makedirs(os.path.join(d, "out"), exist_ok=True)
    os.makedirs(os.path.join(d, "delivery"), exist_ok=True)
    meta = {"id": vid, "title": t, "shell": args.shell, "axes": args.axes or "", "dir": os.path.basename(d),
            "createdAt": datetime.date.today().isoformat(), "status": "写作中"}
    _dump(os.path.join(d, "variant.json"), meta)
    reg["variants"].append(meta)
    _dump(L["variants"], reg)
    print(json.dumps({"variant": d, "id": vid, "title": t,
                      "next": f"python3 {os.path.join(os.path.dirname(os.path.abspath(__file__)), 'clone_check.py')} next --project {d}",
                      "note": "以后这部新剧的所有命令都用 --project 指向这个变体目录，下一步就跑上面的 next，不要再跑 init，也不要回工作区跑 next。"
                              "原剧提取和热播榜从工作区共用，不要再拉。别的变体目录（V01 的选角表、圣经、正文）一律不读：这部的人物从原剧提取和自己的圣经来，"
                              "选角表用 next 给的 cast 命令现生成"},
                     ensure_ascii=False, indent=1))
    return 0


def set_status(P, status):
    """变体状态同时写进 variant.json 和工作区的 variants.json。"""
    vp = os.path.join(P, "variant.json")
    meta = _load(vp, {})
    meta["status"] = status
    _dump(vp, meta)
    W = os.path.dirname(P)
    reg = _load(os.path.join(W, "variants.json"), {"variants": []})
    for v in reg["variants"]:
        if v["id"] == meta.get("id"):
            v["status"] = status
    _dump(os.path.join(W, "variants.json"), reg)
