"""打包前的冒烟检查：pack.sh 先跑它，不过不出包。只用标准库，不依赖任何项目数据。"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
bad = []

# 1. 模块顶层不许重名：1.11.10 新加的 EP_HEAD 盖掉了老的那个，中文集号「第四集」从此认不出，字数全算成 0
for fn in ("clone_check.py", "workspace.py"):
    seen = {}
    for node in ast.parse(open(os.path.join(ROOT, "scripts", fn), encoding="utf-8").read()).body:
        names = ([t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else
                 [node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else [])
        for nm in names:
            if nm in seen:
                bad.append(f"{fn}: {nm} 在第 {seen[nm]} 行和第 {node.lineno} 行定义了两次")
            seen[nm] = node.lineno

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

print("\n".join(bad) or "smoke ok")
sys.exit(1 if bad else 0)
