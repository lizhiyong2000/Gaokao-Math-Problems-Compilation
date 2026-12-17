#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按年导出单文件试卷：output/<年份>/<卷名>.tex + .pdf

对 content/<年份>/ 下的每一份试卷源文件：
  1. 生成可独立编译的 tex（= documentclass 头 + styles.tex（字体替换）
     + \\showanswerfalse + 正文原样），写入 output/<年份>/<卷名>.tex；
  2. 在仓库根目录用 latexmk（xelatex）渲染出同名 PDF。

增量规则：tex 内容与目标一致时不改写（避免 mtime 变动触发重编）；
PDF 缺失、tex 更新或 --force 时才重新编译。导出前先整体清理
output/<年份>/ 目录（整目录删除后重建，旧产物包括另一种版本的
文件都会被清掉，需要两种版本时连续跑两次即可）。

用法：
  python3 tools/export/export_year.py 2013           # 导出 2013 年试卷版
  python3 tools/export/export_year.py 2021-2026       # 年份闭区间
  python3 tools/export/export_year.py 2013 --answers # 只导出解析版
  python3 tools/export/export_year.py 2013 --force   # 强制重编全部 PDF
  python3 tools/export/export_year.py 2013 --no-pdf  # 只生成 tex
  python3 tools/export/export_year.py --all          # content/ 下所有年份
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # tools/export/export_year.py → 仓库根


def find_latexmk() -> str:
    """定位 latexmk：优先 PATH，然后常见 TeX 发行版目录（TeX Live 未加 PATH 也可用）。"""
    found = shutil.which("latexmk")
    if found:
        return found
    candidates = [
        "/Library/TeX/texbin/latexmk",  # MacTeX
    ]
    import glob
    candidates += sorted(
        glob.glob("/usr/local/texlive/*/bin/*/latexmk"), reverse=True
    )
    for path in candidates:
        if Path(path).is_file():
            return path
    sys.exit("错误：找不到 latexmk（PATH 与 /usr/local/texlive/*/bin 均未发现）")

# styles.tex → 单文件自包含卷的字体替换（按字体文件名解析，绕过字体族名匹配）
FONT_SUBS = [
    ("\\setCJKmainfont{SimSun}[", "\\setCJKmainfont{Songti SC}["),
    ("BoldFont = SimHei,", "BoldFont = Heiti SC,"),
    ("ItalicFont = KaiTi", "ItalicFont = Kaiti SC"),
    ("\\setmathfont{TeX Gyre Termes Math}", "\\setmathfont{texgyretermes-math.otf}"),
    ("\\setmathfont{STIX}[", "\\setmathfont{STIXMath-Regular.otf}["),
    ("\\setmathfont{Latin Modern Math}[", "\\setmathfont{latinmodern-math.otf}["),
    ("\\setmathfont{Asana Math}[", "\\setmathfont{Asana-Math.otf}["),
]


def build_preamble(styles_text: str, src_rel: str, answers: bool) -> str:
    body = styles_text
    for old, new in FONT_SUBS:
        count = body.count(old)
        if count != 1:
            sys.exit(f"错误：styles.tex 中字体替换项出现 {count} 次（期望 1 次）：{old}")
        body = body.replace(old, new)
    head = (
        f"% 自动生成：单文件试卷（源 {src_rel}，可独立编译）\n"
        "\\documentclass[12pt, oneside, UTF8]{ctexbook}\n"
    )
    showanswer = "\\showanswertrue" if answers else "\\showanswerfalse"
    return head + body + f"\n{showanswer}\n\\tallpagefalse\n\\begin{{document}}\n\\mainmatter\n"


def chapter_title(source_text: str, src: Path) -> str:
    for line in source_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("\\chapter{") and stripped.endswith("}"):
            return stripped[len("\\chapter{"): -1]
    sys.exit(f"错误：{src} 里找不到 \\chapter{{…}} 卷名行")


def render_tex(styles_text: str, source: Path, src_rel: str, year: str,
               answers: bool = False) -> tuple[str, str]:
    """返回 (卷名, 完整单文件 tex 文本)。answers=True 时开启答案与解析渲染。"""
    body = source.read_text(encoding="utf-8")
    title = chapter_title(body, source)
    doc = (
        build_preamble(styles_text, src_rel, answers)
        + f"\\examyear{{{year}年}}\n"
        + body
        + "\n\\end{document}"
    )
    return title, doc


def ensure_tex(out_tex: Path, doc: str) -> str:
    """内容一致时不改写，避免无谓的 PDF 重编。返回 'kept' / 'written'。"""
    if out_tex.exists() and out_tex.read_text(encoding="utf-8") == doc:
        return "kept"
    out_tex.parent.mkdir(parents=True, exist_ok=True)
    out_tex.write_text(doc, encoding="utf-8")
    return "written"


def compile_pdf(out_tex: Path, force: bool = False) -> int:
    """渲染 PDF，返回日志中的错误数（>0 表示带错产出，与旧行为一致不阻断）。"""
    rel = out_tex.relative_to(REPO)
    latexmk = find_latexmk()
    # TeX Live 不在 PATH 时，把 latexmk 所在 bin 目录补进子进程 PATH，
    # 否则 latexmk 能被直接路径调起，但它再去调 xelatex 时会 command not found。
    env = dict(os.environ)
    texbin = Path(latexmk).parent
    env["PATH"] = f"{texbin}{os.pathsep}{env.get('PATH', '')}"
    started = time.time()
    cmd = [
        latexmk, "-xelatex", "-interaction=nonstopmode",
        # -f：xelatex 带错（如 center 包裹 float 图的历史问题）时继续跑完
        # xdv→PDF 转换，与旧导出的“带错产出”行为一致
        "-f",
        "-e", '$xelatex = "xelatex -cnf-line=extra_mem_bot=10000000 %O %S"',
        # 注意：这里的 latexmk 只认等号连写（-output-directory=dir），空格分开会报 unknown option
        f"-output-directory={out_tex.parent.relative_to(REPO)}",
        str(rel),
    ]
    if force:
        # -g：无视 up-to-date 状态强制重编（也绕开上次失败的残留状态）
        cmd.append("-g")
    run = subprocess.run(
        cmd, cwd=REPO, env=env, capture_output=True, text=True, timeout=1800
    )
    # 与旧导出一致：nonstopmode 不加 -halt-on-error，带错继续出 PDF；
    # 成败以「PDF 是否更新」判定，日志错误数只作提示。
    out_pdf = out_tex.with_suffix(".pdf")
    ok = (
        out_pdf.exists()
        and out_pdf.stat().st_size > 0
        and out_pdf.stat().st_mtime >= started - 2
    )
    log = out_tex.with_suffix(".log")
    err_lines = []
    if log.exists():
        err_lines = [line for line in log.read_text(errors="ignore").splitlines()
                     if line.startswith("!")]
    if not ok:
        detail = f"（日志：{log.relative_to(REPO)}）" if log.exists() else ""
        raise RuntimeError(f"latexmk 未产出 PDF{detail}\n{run.stdout[-1500:]}")
    # 清理本卷辅助文件：无错不留 log，有错保留 log 供排查（与旧导出一致）
    stem = out_tex.stem
    for extra in out_tex.parent.iterdir():
        name = extra.name
        if not name.startswith(stem + ".") and name != stem:
            continue
        if extra.suffix in (".tex", ".pdf"):
            continue
        if extra.suffix == ".log" and err_lines:
            continue
        if extra.is_file():
            extra.unlink()
    return len(err_lines)


def export_paper(source: Path, year: str, styles_text: str, make_pdf: bool,
                 force: bool, answers: bool = False) -> dict:
    rel = source.relative_to(REPO).as_posix()
    title, doc = render_tex(styles_text, source, rel, year, answers=answers)
    # 解析版加前缀，与试卷版同目录共存；命名与题库 App 档案约定一致
    file_title = f"解析版-{title}" if answers else title
    out_tex = REPO / "output" / year / f"{file_title}.tex"
    if out_tex.resolve() == source.resolve():
        return {"title": file_title, "status": "skipped-dup"}
    state = ensure_tex(out_tex, doc)
    if not make_pdf:
        return {"title": file_title, "status": state}
    out_pdf = out_tex.with_suffix(".pdf")
    need = force or not out_pdf.exists() or out_pdf.stat().st_mtime < out_tex.stat().st_mtime
    if not need:
        return {"title": file_title, "status": "up-to-date"}
    errors = compile_pdf(out_tex, force=force)
    result = {"title": file_title, "status": "compiled" if state == "written" else "recompiled",
              "errors": errors}
    return result


def year_dirs() -> list[str]:
    content = REPO / "content"
    if not content.is_dir():
        return []
    return sorted(
        d.name for d in content.iterdir()
        if d.is_dir() and d.name.isdigit() and len(d.name) == 4
    )


def expand_year_spec(spec: str, years: list[str]) -> list[str]:
    """单年（2013）或闭区间（2021-2026）；返回范围内实际存在的年份列表。"""
    if "-" in spec:
        parts = spec.split("-")
        if len(parts) != 2 or not all(p.isdigit() and len(p) == 4 for p in parts):
            sys.exit(f"错误：无法识别的年份「{spec}」（应为 2013 或 2021-2026）")
        lo, hi = int(parts[0]), int(parts[1])
        if lo > hi:
            sys.exit(f"错误：年份区间起点大于终点（{spec}）")
        hit = [y for y in years if lo <= int(y) <= hi]
        if not hit:
            sys.exit(f"错误：{spec} 范围内没有可用年份。可用：{', '.join(years)}")
        return hit
    if spec not in years:
        sys.exit(f"错误：content/{spec} 不存在。可用年份：{', '.join(years)}")
    return [spec]


def main() -> None:
    ap = argparse.ArgumentParser(description="按年导出单文件试卷（tex + pdf）")
    ap.add_argument("year", nargs="?", help="年份：2013 单年、2021-2026 闭区间；或用 --all")
    ap.add_argument("--all", action="store_true", help="导出 content/ 下所有年份")
    ap.add_argument("--force", action="store_true", help="强制重编 PDF（忽略增量）")
    ap.add_argument("--no-pdf", action="store_true", help="只生成 tex，不编译 PDF")
    ap.add_argument("--answers", action="store_true",
                    help="只输出解析版（解析版-卷名.tex/pdf，含答案与解析），不导出试卷版")
    ap.add_argument("--jobs", type=int, default=2, help="并行编译数（默认 2）")
    args = ap.parse_args()

    years = year_dirs()
    if args.all:
        targets = years
    elif args.year:
        targets = expand_year_spec(args.year, years)
    else:
        sys.exit("用法：export_year.py <年份或区间> [--all] [--answers] [--force] [--no-pdf] [--jobs N]")

    styles_path = REPO / "styles.tex"
    if not styles_path.exists():
        sys.exit("错误：找不到 styles.tex")
    styles_text = styles_path.read_text(encoding="utf-8")

    any_fail = False
    for year in targets:
        sources = sorted((REPO / "content" / year).glob("*.tex"))
        if not sources:
            print(f"[{year}] 没有试卷源文件，跳过")
            continue
        # 先清理目标目录（用户拍板：整目录清理，无论导出哪种版本都先删后建；
        # 更名/删除的旧卷产物随之清掉，产物永远与本次导出模式一致）
        out_dir = REPO / "output" / year
        if out_dir.exists():
            shutil.rmtree(out_dir)
            print(f"[{year}] 已清理 {out_dir.relative_to(REPO)}/")
        print(f"[{year}] {len(sources)} 份试卷，"
              f"{'仅生成 tex' if args.no_pdf else 'tex + pdf'}"
              + ("，仅解析版" if args.answers else "，仅试卷版")
              + f"，并行 {args.jobs}")
        results: list[dict] = []
        tag = {
            "kept": "tex 已最新", "written": "tex 已生成",
            "up-to-date": "PDF 已最新", "compiled": "tex+PDF 已生成",
            "recompiled": "PDF 已重编译", "skipped-dup": "跳过（源即目标）",
        }
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            # --answers：只出解析版，不再同时导出试卷版（用户拍板）
            jobs = ([(s, True) for s in sources] if args.answers
                    else [(s, False) for s in sources])
            futures = {
                pool.submit(export_paper, s, year, styles_text,
                            not args.no_pdf, args.force, ans): s
                for s, ans in jobs
            }
            for fut in as_completed(futures):
                src = futures[fut]
                try:
                    r = fut.result()
                    results.append(r)
                    errs = r.get("errors", 0)
                    note = f"，⚠️ 带错产出（{errs} 处，log 已留）" if errs else ""
                    print(f"  ✓ {r['title']}：{tag[r['status']]}{note}")
                except Exception as exc:  # noqa: BLE001
                    results.append({"title": src.name, "failed": True})
                    print(f"  ✗ {src.name}：{exc}")
        fails = [r for r in results if r.get("failed")]
        errored = [r for r in results if r.get("errors")]
        done = len(results) - len(fails)
        print(f"[{year}] 完成 {done}/{len(results)}"
              + (f"，失败：{[f['title'] for f in fails]}" if fails else "")
              + (f"；带错产出：{[e['title'] for e in errored]}" if errored else ""))
        any_fail = any_fail or bool(fails)
    if any_fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
