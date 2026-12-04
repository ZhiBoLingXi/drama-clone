#!/usr/bin/env python3
"""DramaClone 检查工具：节拍表校验、节拍对齐、指纹扫描。只用标准库，不联网。

  clone_check.py source <模板.json|逐集evidence目录> --out extract/
  clone_check.py sheet <beat-sheet.json> [--manifest extract/manifest.json]
  clone_check.py align <beat-sheet.json> <集纲.md> [--min 0.85]
  clone_check.py fingerprint <beat-sheet.json> <稿件.md> [--ignore 词1,词2]
  clone_check.py voice <正文.md> [--min-total N] [--min-speech N] [--max-speech N] [--max-tics N]
  clone_check.py rules <正文.md> [--max-speakers 4] [--max-han 20] [--require-annotation]
  clone_check.py dup <新稿.md> <原剧语料.txt> [--k 8]
  clone_check.py build <extract目录> <beat-sheet.json> --out-beats beats-all.json --out-fp fingerprints-all.json
  clone_check.py gate <正文.md> --extract extract/ --sheet beats-all.json --impl 实现表.md [--pair-out 对照.md]
  clone_check.py presence <正文.md> --extract extract/ --sheet beats-all.json [--impl 实现表.md]

退出码：0 通过；1 输入错误；2 有违反项。输出为 JSON。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # noqa: E402
import workspace  # noqa: E402
from common import (  # noqa: E402
    PLOT_MIN,
)
from checks import (  # noqa: E402
    cmd_align,
    cmd_check,
    cmd_dup,
    cmd_fingerprint,
    cmd_gate,
    cmd_library,
    cmd_presence,
    cmd_rules,
    cmd_sheet,
    cmd_voice,
)
from pull import (  # noqa: E402
    cmd_build,
    cmd_source,
    cmd_stash,
)
from prep import (  # noqa: E402
    cmd_brief,
    cmd_cast,
    cmd_outline,
    cmd_progress,
    cmd_scaffold,
    cmd_seam,
)
from deliver import (  # noqa: E402
    cmd_deliver,
)
from flow import (  # noqa: E402
    cmd_next,
)
from common import (  # noqa: E402,F401  再导出
    AI_TICS,
    AI_TICS_ANY,
    BEAT_ID,
    BEAT_LINE,
    BIO_HEAD,
    CAST_LINE,
    CHARS_PER_SEC,
    CHECK_RUNS,
    CLI,
    CN_NUM,
    COMMENT,
    COMMON_WORDS,
    CastMap,
    ENTER_ACT,
    EP_HEAD,
    EP_TITLE,
    EP_TITLE_OK,
    EXIT_ACT,
    EXIT_STATE,
    FIX_HOW,
    GENERIC_LABEL,
    GENERIC_ROLES,
    GENERIC_SPEAKER,
    HAN,
    HOOK_SRC,
    IMPL_DECL,
    IMPL_HOOK_NEW,
    IMPL_HOOK_SRC,
    KINDS,
    LOOK_SKIP,
    LOOK_TERMS,
    MARKET_TTL_DAYS,
    NEW_PAYOFF,
    OFFSCREEN,
    ONE_TURN,
    ORIG_PAYOFF,
    OUTLINE_HEAD,
    PAREN_NAME,
    PARTICLE,
    PAYOFFS,
    PAYWALL,
    PLACEHOLDER,
    PLAY,
    PLAY_DONE,
    PLAY_MAX,
    PLAY_MIN,
    PLAY_QUOTE,
    PLOT_MAX,
    RANGE_IN_TEXT,
    REF_K,
    REJECTED,
    REL_LEFT,
    ROLE_SUFFIX,
    ROUND_MARK,
    SCENE_HEAD,
    SELF_FIX,
    SKILL_DIR,
    SPEECH,
    STD_LINE,
    STOCK_GAP,
    STOCK_RE,
    STOCK_REACTIONS,
    SUBTEXT,
    SURNAMES,
    TARGETS,
    THREE_CHECK,
    TIC_RE,
    TIER_TEXT,
    TIMECODE,
    TIME_JUMP,
    TITLE_SUFFIX,
    TONE_HEAD,
    TOOL_RESULTS,
    TRAIL,
    TURN,
    VISUAL_TERMS,
    visual_in,
    VOICE_SAMPLE,
    VOLUME,
    WEAR_RE,
    WHO_AGENT,
    WHO_USER,
    WIN,
    _REL,
    _REL_FILES,
    _block,
    _blocks,
    _cast_names,
    _content_lines,
    _decls,
    _field,
    _find_episode_list,
    _find_key,
    _items,
    _norm,
    _read,
    _run,
    _sections,
    _window_eps,
    absolute_paths,
    apply_targets,
    bible_bios,
    cast_file,
    cast_for,
    cn_num,
    cn_to_int,
    counter_examples,
    episode_files,
    episode_stats,
    fingerprint_terms,
    generic_speaker,
    gone_before,
    has_speech,
    is_proper_name,
    iterate_gaps,
    load_manifest,
    load_shapes,
    load_sheet,
    look_in,
    market_ready,
    model_tier,
    name_variants,
    one_turn_mode,
    open_seams,
    outline_block,
    outline_file_gaps,
    outline_gaps,
    output_violations,
    packet_extras,
    parse_episode,
    parse_range,
    paywall_eps,
    pick_shapes,
    placeholders,
    presence_model,
    pull_state,
    record_rejected,
    ref_hits,
    render_dialogue_map,
    repeat_count,
    safe_title,
    same_place,
    scan_scenes,
    scene_place,
    seam_digest,
    season_stock,
    shared_labels,
    source_field,
    source_turns,
    speech_cap,
    split_clauses,
    split_episodes,
    split_speech_lines,
    stock_uses,
    stray_rounds,
    tic_in,
    tone_marks,
    tone_profile,
    tone_rows,
    turn_coverage,
    voiceless_leads,
)
from flow import (  # noqa: E402,F401  再导出
    Next,
    T,
    TODOS_PATH,
    _TODOS,
)


class Parser(argparse.ArgumentParser):
    """参数错了不只报 usage：模型卡住时会猜子命令和参数（--force-step、outline --target…），把它领回 next。"""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n参数不对。不要猜子命令和参数：跑 python3 {os.path.abspath(__file__)} next "
                     "--project <项目目录>，照它给的 cmd 原样跑；它卡在同一步，就照它的 todo 改文件。\n")


def main():
    ap = Parser(description="DramaClone 检查工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("next", help="看项目进度，只给下一步做什么、跑什么命令")
    p.add_argument("--project", default=".")
    p.add_argument("--range", help="这一轮要做的集数，如 1-14；不给就是全季")
    p.add_argument("--legacy", action="store_true", help="用户明确要接着做老的单项目目录（extract/ 直接在里面）时才给")
    p.add_argument("--batch", type=int, help="已停用：正文一次只发一集。留着只为旧命令不报错")
    p.add_argument("--min-total", type=int, help="每集全文字数下限（和用户定的）")
    p.add_argument("--sec", type=int, help="单集时长上限（秒），用户明确要求压缩时才给")
    p.add_argument("--pack", choices=("lean", "full"),
                   help="全季任务包档位，记进 targets.json：lean 精简（目标、材料、几行格式），full 完整（逐条守则）。不给就按每集的模型档")
    # 默认并行：后台派子代理（一条回复一个调用）在 WorkBuddy 上验证过（12-01），只有宿主派不了子代理才给 --parallel 1
    p.add_argument("--parallel", type=int, default=6,
                   help="一轮派几个子代理（拉窗口、提取、集纲、正文、改稿），默认 6，后台同时跑；宿主派不了子代理才给 1，一集一集来")
    p = sub.add_parser("outline", help="实现表拼成分集大纲给用户审：每拍怎么演、钩子、出口状态，太薄的集列出来")
    p.add_argument("--project", default=".")
    p.add_argument("--range")
    p.add_argument("--file", help="检查一份现成的集纲文档（第N集：…），逐集数情节字数，不读实现表")
    p.add_argument("--min", type=int, help=f"--file 时每集情节字数下限，默认 {PLOT_MIN}，用户定了就用用户的")
    p.add_argument("--max", type=int, help="--file 时每集情节字数上限，不给就不限")
    p = sub.add_parser("seam", help="并行写完的相邻两集：上一集结尾和下一集开头接不接得上")
    p.add_argument("--project", default=".")
    p.add_argument("--range", required=True, help="下一集的集号范围，如 12-15 就看 11|12 … 14|15")
    p.add_argument("--mark", action="store_true", help="看过、改好了，记下来，next 不再要")
    p = sub.add_parser("init", help="建原剧工作区，或找到已有的（同一部原剧只拉一次模板）")
    p.add_argument("--root", help="放所有原剧工作区的根目录；不给就用上次记住的")
    p.add_argument("--here", action="store_true", help="用户坚持把工作区放在这次会话的临时目录时才给")
    p.add_argument("--source-title", required=True, help="原剧名（模板的剧名）")
    p.add_argument("--template-id")
    p.add_argument("--library", help="personal / official")
    p.add_argument("--episodes-total", type=int, help="搜模板时结果里的 episodesTotal；有了它 next 才能一次把所有窗口分给子代理")
    p = sub.add_parser("title-check", help="核对新剧名合不合规范（references/naming.md）")
    p.add_argument("--workspace", required=True)
    p.add_argument("titles", nargs="+")
    p = sub.add_parser("variant", help="用户选定外壳和剧名后立项：建 V<编号>-<剧名>/ 变体目录")
    p.add_argument("--workspace", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--shell", required=True, help="选定的候选，如 候选B")
    p.add_argument("--axes", help="外壳四轴一句话：地域行业·主角身份·底牌形式·关系载体")
    p = sub.add_parser("deliver", help="变体交付：合并全季、规范命名、版本号加一、对照表、交付说明、跨变体查重")
    p.add_argument("--project", required=True, help="变体目录")
    p.add_argument("--range")
    p.add_argument("--min-total", type=int)
    p = sub.add_parser("progress", help="一页进度表：每集过没过、全文/口播字数、模型档，主线程汇报用")
    p.add_argument("--project", default=".")
    p.add_argument("--range")
    p.add_argument("--min-total", type=int)
    p.add_argument("--sec", type=int)
    p = sub.add_parser("scaffold", help="生成预填的节拍骨架（原剧钩子、轮次切片已填好）")
    p.add_argument("range")
    p.add_argument("--extract", required=True)
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("cast", help="生成/补全 原剧说话人→新剧人名 的选角表")
    p.add_argument("range")
    p.add_argument("--extract", required=True)
    p.add_argument("--cast", help="选角表路径；变体目录里是 <变体>/cast.json，不给就用 extract/cast.json")
    p = sub.add_parser("brief", help="逐集生成写手任务单 + 正文骨架 + 实现表骨架（一集一套文件）")
    p.add_argument("range")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--force", action="store_true", help="重出空的正文/实现表骨架（任务单总是重写）；写过台词、填过集纲的不覆盖")
    p.add_argument("--pack", choices=("lean", "full"),
                   help="任务包档位：lean 只给目标、材料、几行格式；full 带逐条守则和口语示例。不给就用 targets.json 里的，"
                        "再没有按模型档：主力 lean、轻量 full。这里给的不记进项目，要全季统一用 next --pack")
    p.add_argument("--min-total", type=int, help="每集全文字数下限，写进任务包里的 check 命令")
    p.add_argument("--cast", help="选角表路径（变体目录的 cast.json）")
    p.add_argument("--sec", type=int, help="单集时长上限（秒）。不给就照原剧每集时长；用户或制作方明确要压时才给")
    p.add_argument("--lock", choices=("beat", "turn"),
                   help="骨架锁到哪一层：beat（默认）每拍只定功能、谁说话、大概几轮；turn 逐轮排好说话顺序和字数（1.13 及以前的做法）")
    p = sub.add_parser("check", help="写完一集马上跑：五项检查合一，fix 必须改，polish 只提醒")
    p.set_defaults(log=True)
    p.add_argument("draft")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True)
    p.add_argument("--impl")
    p.add_argument("--min-total", type=int)
    p.add_argument("--sec", type=int, help="单集时长上限（秒）；不给就只和原剧比（不超过原剧口播的 1.3 倍）")
    p.add_argument("--pack", choices=("lean", "full"), help="按哪一档查；不给就用 targets.json 里的，再没有按这一集的模型档")
    p.add_argument("--cast", help="选角表路径（变体目录的 cast.json）")
    p = sub.add_parser("presence", help="出场逻辑：场内在场一致、每集出场对原剧名册、离场后回来要交代")
    p.add_argument("draft")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True)
    p.add_argument("--cast", help="选角表路径（变体目录的 cast.json）")
    p.add_argument("--impl", help="实现表；同目录的 impl-*.md 会一起读，用来认「加人/离场/回归」声明")
    p = sub.add_parser("stash", help="把取到的模板窗口（宿主存的工具输出文件）原样收进 raw/")
    p.add_argument("files", nargs="*", help="不给就自己找最近 24 小时宿主存下的这部剧的窗口结果；也可以直接给「Full output saved to:」后面的路径")
    p.add_argument("--raw", required=True, help="工作区的 source/extract/raw")
    p = sub.add_parser("source", help="把拉片模板落成逐集原文 + manifest + 查重语料")
    p.add_argument("input", help="整份模板 JSON，或逐集 evidence JSON 所在目录")
    p.add_argument("--out", required=True, help="extract 目录")
    p = sub.add_parser("sheet", help="校验节拍表格式，并检查节拍里有没有混进原剧专名")
    p.add_argument("sheet")
    p.add_argument("--manifest", help="source 生成的 manifest.json，用来核对 gaps")
    p.add_argument("--min-beats", type=int, default=4, help="每集节拍下限，默认 4")
    p.add_argument("--range", help="分批提取时只核这一段，如 1-14；交付全季前不带它再跑一次")
    p = sub.add_parser("align", help="集纲与节拍表的逐集对齐率")
    p.add_argument("sheet")
    p.add_argument("draft")
    p.add_argument("--min", type=float, default=0.85, help="对齐率下限，默认 0.85")
    p = sub.add_parser("fingerprint", help="扫描稿件里的原剧指纹词")
    p.add_argument("sheet")
    p.add_argument("draft")
    p.add_argument("--ignore", help="逗号分隔，确认是公共词的指纹")
    p.add_argument("--manifest", help="把原剧说话人名（含去姓变体）也加进指纹")
    p = sub.add_parser("voice", help="每集全文字数、口播字数、场数、括注套路、AI 腔；给阈值就成闸门")
    p.add_argument("draft")
    p.add_argument("--min-total", type=int, help="每集全文汉字下限（含 △ 和括注）")
    p.add_argument("--min-speech", type=int, help="每集口播汉字下限")
    p.add_argument("--max-speech", type=int, help="每集口播汉字上限")
    p.add_argument("--max-tics", type=int, help="每集 AI 腔命中上限，交付时用 0")
    p.add_argument("--max-run", type=int, help="同一人连说行数上限（中间没动作没接话），建议 3")
    p = sub.add_parser("rules", help="客户制作规则：每场说话人数、单句长度")
    p.add_argument("draft")
    p.add_argument("--max-speakers", type=int, default=4)
    p.add_argument("--max-han", type=int, default=20)
    p.add_argument("--require-annotation", action="store_true", help="项目要求句句带括注时才开")
    p.add_argument("--splittable", action="store_true", help="只看每个小句（交付时按标点拆行）；一轮一行的稿子自动开")
    p = sub.add_parser("library", help="校验口语形状库 library/oral-shapes.json")
    p.add_argument("--workspace", help="原剧工作区，有专用的 oral-shapes.json 就一起校验")
    p = sub.add_parser("dup", help="字面查重：列出与原剧语料重合的 k 字片段")
    p.add_argument("draft")
    p.add_argument("source")
    p.add_argument("--k", type=int, default=8)
    p = sub.add_parser("build", help="合成全季节拍表和指纹表")
    p.add_argument("extract")
    p.add_argument("base")
    p.add_argument("--out-beats", required=True)
    p.add_argument("--out-fp", required=True)
    p = sub.add_parser("gate", help="闸门：前置产物、体量对原剧、钩子对位；可出逐句对照表")
    p.add_argument("draft")
    p.add_argument("--extract", required=True)
    p.add_argument("--sheet", required=True, help="build 合成的 beats-all.json")
    p.add_argument("--impl", help="实现表；给了就检查原剧钩子/新剧钩子两行")
    p.add_argument("--pair-out", help="输出原剧/新剧逐句对照 md，给人审")
    p.add_argument("--min-line-ratio", type=float, default=0.7, help="新剧台词行数 / 原剧台词轮数 下限")
    p.add_argument("--min-speech-ratio", type=float, default=0.6, help="新剧口播字数 / 原剧口播字数 下限")
    p.add_argument("--max-speech-ratio", type=float, default=1.3, help="新剧口播字数 / 原剧口播字数 上限（时长照原剧）")
    args = ap.parse_args()
    try:
        return {"sheet": cmd_sheet, "align": cmd_align, "fingerprint": cmd_fingerprint, "voice": cmd_voice,
                "rules": cmd_rules, "dup": cmd_dup, "build": cmd_build,
                "source": cmd_source, "gate": cmd_gate, "next": cmd_next, "scaffold": cmd_scaffold,
                "cast": cmd_cast, "brief": cmd_brief, "check": cmd_check, "presence": cmd_presence,
                "progress": cmd_progress, "init": workspace.cmd_init, "stash": cmd_stash, "title-check": workspace.cmd_title_check,
                "variant": workspace.cmd_variant, "deliver": cmd_deliver, "seam": cmd_seam, "library": cmd_library,
                "outline": cmd_outline}[args.cmd](args)
    except (OSError, ValueError, KeyError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
