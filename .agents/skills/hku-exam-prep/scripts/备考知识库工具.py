"""通用 HKU 课程备考知识库与 Cheat Sheet 校验/辅助工具。

子命令:
  audit-pdf   导出 PDF 1-based 物理页目录，标记纯图/乱码/公式例题等高危页（可选渲染 PNG）。
  check-kb    校验 Obsidian 知识库的链接、PDF 页码、双向对称、父子冗余、表格锚点与渲染隐患。
  check-cheat 校验 Cheat Sheet 是否零跳转、章节升序、高频在前低频在后，并核对篇幅预算。
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader

WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")
MD_LINK = re.compile(r"(?<!!)\[[^\]]+\]\([^)]+\)")
BLOCK_ID = re.compile(r"(?:^|[ \t])(\^[a-zA-Z0-9-]+)[ \t]*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
QUESTION_RE = re.compile(
    r"^#{2,4}\s+(Q\d+(?:\([a-zA-Z0-9]+\)|\.[a-zA-Z0-9]+)?|MCQ\s*\d+|Part\s+[A-Z0-9]+\s+Q\d+)(?=\s|$)"
)
CHAPTER_FILE_RE = re.compile(r"^Ch\d+\b")
CHEAT_CHAPTER_RE = re.compile(r"^##\s+Ch(\d+)\b", re.M)
GARBLED_LATIN_RE = re.compile(r"[\u00c0-\u024f\u0370-\u05ff\ufffd]{4,}")
FORMULA_HINT_RE = re.compile(
    r"(?:\b(?:example|solution|exercise|formula|theorem|derive|calculate)\b|[∑∫√≈≠≤≥±×÷λμωηθΔΣ]|"
    r"[A-Za-z0-9_)]\s*=\s*[A-Za-z0-9_(+-])",
    re.I,
)
ANSWER_LABELS = {
    "**中文参考答案**": "zh",
    "**English sample answer**": "en",
    "**English Reference Answer**": "en",
    "**English answer**": "en",
}
EXAM_NAVIGATION = "真题（↳ 用法） "


def link_target(raw: str) -> str:
    return raw.replace(r"\|", "|").split("|", 1)[0].strip()


def resolve_password(explicit: str | None, pw_file: Path | None, search_dirs: list[Path]) -> str | None:
    if explicit:
        return explicit
    candidates = [pw_file] if pw_file else [d / "文档密码.txt" for d in search_dirs if d]
    for candidate in candidates:
        if candidate and candidate.is_file():
            return candidate.read_text(encoding="utf-8-sig").strip()
    return None


def open_pdf(pdf_path: Path, password: str | None) -> PdfReader:
    reader = PdfReader(pdf_path)
    if reader.is_encrypted:
        if not password or not reader.decrypt(password):
            raise RuntimeError(f"无法解密 PDF（请通过 --password 或 --password-file 提供密码）: {pdf_path}")
    return reader


def render_pages_to_png(pdf_path: Path, pages: list[int], out_dir: Path, password: str | None) -> str:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = pdf_path.stem

    try:
        import fitz  # type: ignore

        doc = fitz.open(pdf_path)
        if doc.is_encrypted and password:
            doc.authenticate(password)
        for p in pages:
            pix = doc[p - 1].get_pixmap(dpi=150)
            pix.save(out_dir / f"{stem}_p{p:03d}.png")
        return f"fitz ({len(pages)} PNG)"
    except ImportError:
        pass

    try:
        import pypdfium2 as pdfium  # type: ignore

        doc = pdfium.PdfDocument(pdf_path, password=password)
        for p in pages:
            bmp = doc[p - 1].render(scale=2.0).to_pil()
            bmp.save(out_dir / f"{stem}_p{p:03d}.png")
        return f"pypdfium2 ({len(pages)} PNG)"
    except ImportError:
        pass

    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        for p in pages:
            cmd = [pdftoppm, "-png", "-r", "150", "-f", str(p), "-l", str(p)]
            if password:
                cmd += ["-upw", password]
            cmd += [str(pdf_path), str(out_dir / f"{stem}_p{p:03d}")]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"pdftoppm ({len(pages)} PNG)"

    return "SKIPPED（未安装 fitz / pypdfium2 / pdftoppm，无法自动导出 PNG）"


def cmd_audit_pdf(args: argparse.Namespace) -> int:
    pdf_dir: Path = args.pdf_dir
    if not pdf_dir.is_dir():
        print(f"ERROR: 目录不存在: {pdf_dir}", file=sys.stderr)
        return 1

    pdfs = sorted(
        p for p in pdf_dir.rglob("*.pdf")
        if pdf_dir.name == "tmp" or "tmp" not in p.relative_to(pdf_dir).parts
    )
    if not pdfs:
        print(f"ERROR: 未找到 PDF 文件: {pdf_dir}", file=sys.stderr)
        return 1

    password = resolve_password(args.password, args.password_file, [pdf_dir, pdf_dir.parent])
    lines_out: list[str] = [f"# PDF 物理页目录与高危页体检（共 {len(pdfs)} 份）", ""]
    total_flagged = 0

    for pdf in pdfs:
        rel = pdf.relative_to(pdf_dir)
        reader = open_pdf(pdf, password)
        n_pages = len(reader.pages)
        lines_out.append(f"## {rel}（共 {n_pages} 页）")
        flagged_pages: list[int] = []

        for idx, page in enumerate(reader.pages, 1):
            raw_text = (page.extract_text() or "").strip()
            clean_lines = [
                ln.strip()
                for ln in raw_text.splitlines()
                if ln.strip() and "Pearson Education" not in ln and "Copyright" not in ln
            ]
            joined = " | ".join(clean_lines)
            meaningful_len = len(re.sub(r"[\s|\d.-]", "", joined))
            n_imgs = len(page.images)

            flags: list[str] = []
            if n_imgs > 0 and meaningful_len < 60:
                flags.append("IMAGE_HEAVY")
            if GARBLED_LATIN_RE.search(raw_text):
                flags.append("GARBLED_FONT")
            if FORMULA_HINT_RE.search(raw_text):
                flags.append("FORMULA_OR_EXAMPLE")

            if flags:
                flagged_pages.append(idx)
                total_flagged += 1
            tag = f" [{' / '.join(flags)}]" if flags else ""
            preview = joined[:120] if joined else "<无可读文本>"
            if flags or not args.flagged_only:
                lines_out.append(f"- P{idx}{tag}: {preview}")

        if args.render_dir and flagged_pages:
            render_msg = render_pages_to_png(pdf, flagged_pages, args.render_dir, password)
            lines_out.append(f"- 渲染结果: {render_msg}")
        lines_out.append("")

    report = "\n".join(lines_out)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"已写入体检报告: {args.out}（共扫描 {len(pdfs)} 份 PDF，标记高危页 {total_flagged} 页）")
    else:
        print(report)
    return 0


def strip_frontmatter_and_code(body: str) -> list[tuple[int, str, bool]]:
    """Return list of (1-based line_no, text, is_code_or_fm)."""
    lines = body.splitlines()
    result: list[tuple[int, str, bool]] = []
    in_fm = bool(lines and lines[0].strip() == "---")
    in_fence = False
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if idx == 1 and in_fm:
            result.append((idx, line, True))
            continue
        if in_fm:
            result.append((idx, line, True))
            if stripped == "---":
                in_fm = False
            continue
        if stripped.startswith("```"):
            in_fence = not in_fence
            result.append((idx, line, True))
            continue
        result.append((idx, line, in_fence))
    return result


def build_chapter_ancestors(body: str) -> dict[str, set[str]]:
    """Map each heading in a chapter file to the set of its strict ancestor headings."""
    ancestors: dict[str, set[str]] = {}
    stack: list[tuple[int, str]] = []
    for _, line, is_skip in strip_frontmatter_and_code(body):
        if is_skip:
            continue
        m = HEADING_RE.match(line)
        if not m:
            continue
        level = len(m.group(1))
        title = m.group(2).strip()
        while stack and stack[-1][0] >= level:
            stack.pop()
        ancestors[title] = {parent for _, parent in stack}
        stack.append((level, title))
    return ancestors


def find_pdf_path(pdf_name: str, notes_dir: Path, extra_pdf_dir: Path | None) -> Path | None:
    candidates = [
        notes_dir / "来源PDF" / pdf_name,
        notes_dir / pdf_name,
    ]
    if extra_pdf_dir:
        candidates.extend([
            extra_pdf_dir / pdf_name,
            extra_pdf_dir / "Past Papers" / pdf_name,
        ])
        candidates.extend(extra_pdf_dir.rglob(pdf_name))
    for path in candidates:
        if path.is_file():
            return path
    return None


def cmd_check_kb(args: argparse.Namespace) -> int:
    notes: Path = args.notes
    if not notes.is_dir():
        print(f"ERROR: 知识库目录不存在: {notes}", file=sys.stderr)
        return 1

    chapter_paths = sorted(p for p in notes.glob("*.md") if CHAPTER_FILE_RE.match(p.stem))
    exam_dir = notes / "试卷解析"
    exam_paths = sorted(exam_dir.glob("*.md")) if exam_dir.is_dir() else []

    if not chapter_paths:
        print(f"ERROR: 未在 {notes} 找到 Ch*.md 章节笔记", file=sys.stderr)
        return 1

    documents = {p.stem: p.read_text(encoding="utf-8-sig") for p in [*chapter_paths, *exam_paths]}
    chapter_names = {p.stem for p in chapter_paths}
    exam_names = {p.stem for p in exam_paths}

    errors: list[str] = []
    warnings: list[str] = []

    headings: dict[str, set[str]] = {}
    blocks_by_note: dict[str, set[str]] = {}
    ancestors_by_chapter: dict[str, dict[str, set[str]]] = {}

    for name, body in documents.items():
        headings[name] = set()
        blocks_by_note[name] = set()
        if name in chapter_names:
            ancestors_by_chapter[name] = build_chapter_ancestors(body)

        parsed = strip_frontmatter_and_code(body)
        raw_lines = body.splitlines()
        h1_lines = []
        for idx, line, is_skip in parsed:
            if is_skip:
                continue
            hm = HEADING_RE.match(line)
            if hm:
                headings[name].add(hm.group(2).strip())
                if len(hm.group(1)) == 1:
                    h1_lines.append(idx)
            bm = BLOCK_ID.search(line)
            if bm:
                bid = bm.group(1)
                if bid in blocks_by_note[name]:
                    errors.append(f"重复块标识 {name}: {bid}")
                blocks_by_note[name].add(bid)
                if line.strip() == bid:
                    prev_ok = idx >= 2 and not raw_lines[idx - 2].strip()
                    next_ok = idx < len(raw_lines) and not raw_lines[idx].strip()
                    if not (prev_ok and next_ok):
                        errors.append(f"独立块标识缺少前后空行 {name}:{idx} ({bid})")
                elif line.lstrip().startswith("|"):
                    errors.append(f"表格行末尾直接附带块标识（应另起一行并留空行）{name}:{idx} ({bid})")

            # Static Obsidian rendering lint
            if re.search(r"(?:HK)?\$\d", line) and re.search(r"\$\$|(?<!\\)\$[a-zA-Z\\]", line):
                warnings.append(f"同段疑似混用货币 $ 与公式 $...$ {name}:{idx}")
            for bm_bold in re.finditer(r"\*\*([^*\n]+)\*\*", line):
                inner = bm_bold.group(1)
                after = line[bm_bold.end() : bm_bold.end() + 1]
                if inner and inner[-1] in "，。；：、！？（）" and after and re.match(r"[\u4e00-\u9fffA-Za-z0-9]", after):
                    warnings.append(f"中文标点紧贴 ** 加粗，建议抽查阅读视图 {name}:{idx}")

        if h1_lines:
            warnings.append(f"正文出现一级标题 # （Obsidian 已显示文件名）{name}: 行 {h1_lines}")

    password = resolve_password(
        args.password,
        args.password_file,
        [notes, notes / "来源PDF", args.pdf_dir] if args.pdf_dir else [notes, notes / "来源PDF"],
    )
    page_counts: dict[str, int] = {}
    link_count = 0

    for name, body in documents.items():
        if "@@" in body:
            errors.append(f"存在未展开的 @@ 标记: {name}")
        for idx, line, is_skip in strip_frontmatter_and_code(body):
            if is_skip:
                continue
            if line.lstrip().startswith("|"):
                for raw_link in WIKILINK.findall(line):
                    if "|" in raw_link.replace(r"\|", ""):
                        errors.append(f"表格内 wikilink 别名未转义 \\| : {name}:{idx} [[{raw_link}]]")
            for raw_link in WIKILINK.findall(line):
                target = link_target(raw_link)
                t_name, _, anchor = target.partition("#")
                if t_name.endswith(".pdf"):
                    if "/" in t_name or "\\" in t_name:
                        errors.append(f"PDF 链接不要写路径，只写文件名: {name}:{idx} {target}")
                        continue
                    if t_name not in page_counts:
                        pdf_path = find_pdf_path(t_name, notes, args.pdf_dir)
                        if not pdf_path:
                            errors.append(f"找不到来源 PDF: {t_name}（引用于 {name}:{idx}）")
                            continue
                        try:
                            reader = open_pdf(pdf_path, password)
                            page_counts[t_name] = len(reader.pages)
                        except RuntimeError as exc:
                            errors.append(str(exc))
                            continue
                    if not anchor.startswith("page=") or not anchor[5:].isdigit():
                        errors.append(f"PDF 链接缺少 #page=N: {name}:{idx} {target}")
                    else:
                        pg = int(anchor[5:])
                        if not (1 <= pg <= page_counts[t_name]):
                            errors.append(f"PDF 页码越界 {name}:{idx} -> {target}（共 {page_counts[t_name]} 页）")
                else:
                    if not t_name:
                        t_name = name
                    if t_name not in documents:
                        errors.append(f"断链（目标笔记不存在）: {name}:{idx} -> {target}")
                    elif anchor:
                        pool = blocks_by_note[t_name] if anchor.startswith("^") else headings[t_name]
                        if anchor not in pool:
                            errors.append(f"断链（目标锚点/标题不存在）: {name}:{idx} -> {target}")
                link_count += 1

    # Bidirectional exam <-> chapter validation + REDUNDANT_PARENT_LINK + MCQ link count
    bilingual_links: dict[str, dict[str, set[str]]] = {}
    chapter_backlinks: set[tuple[str, str]] = set()
    answer_blocks: dict[str, tuple[str, set[str]]] = {}

    for name in sorted(exam_names):
        body = documents[name]
        cur_q: str | None = None
        cur_lang: str | None = None
        lines = body.splitlines()
        for idx, line in enumerate(lines):
            hm = HEADING_RE.match(line)
            if hm:
                qm = QUESTION_RE.match(line)
                cur_q = qm.group(1) if qm else None
                cur_lang = None
                continue
            stripped = line.strip()
            if stripped in ANSWER_LABELS:
                cur_lang = ANSWER_LABELS[stripped]
                continue
            if not cur_q:
                continue

            if cur_lang:
                exam_target = f"{name}#{cur_q}"
                bucket = bilingual_links.setdefault(exam_target, {"zh": set(), "en": set()})
                for raw_link in WIKILINK.findall(line):
                    t = link_target(raw_link)
                    if CHAPTER_FILE_RE.match(t):
                        bucket[cur_lang].add(t)

            bm = BLOCK_ID.search(line)
            if bm and cur_lang == "zh":
                content = [line]
                if stripped == bm.group(1):
                    t_idx = idx - 2
                    while t_idx >= 0 and lines[t_idx].lstrip().startswith("|"):
                        content.append(lines[t_idx])
                        t_idx -= 1
                    if len(content) == 1:
                        errors.append(f"孤立表格块标识（上方未检测到表格）: {name}#{bm.group(1)}")
                anchor = f"{name}#{bm.group(1)}"
                ch_targets = {link_target(lk) for lk in WIKILINK.findall("\n".join(content)) if CHAPTER_FILE_RE.match(link_target(lk))}
                answer_blocks[anchor] = (f"{name}#{cur_q}", ch_targets)

    for name in sorted(chapter_names):
        body = documents[name]
        cur_topic: str | None = None
        for line in body.splitlines():
            hm = HEADING_RE.match(line)
            if hm:
                cur_topic = f"{name}#{hm.group(2).strip()}"
                continue
            if not cur_topic:
                continue
            if line.startswith(EXAM_NAVIGATION):
                for entry in line.removeprefix(EXAM_NAVIGATION).split(" · "):
                    links = WIKILINK.findall(entry)
                    if len(links) != 2 or not links[1].endswith("|↳"):
                        errors.append(f"真题导航条目格式异常 {cur_topic}: {entry}")
                        continue
                    q_ref, usage_ref = map(link_target, links)
                    q_note, _, q_sec = q_ref.partition("#")
                    if q_note in exam_names and not q_sec.startswith("^"):
                        chapter_backlinks.add((cur_topic, q_ref))
                    if usage_ref not in answer_blocks:
                        errors.append(f"真题用法锚点不存在 {cur_topic} -> {usage_ref}")
                        continue
                    ans_q, ans_topics = answer_blocks[usage_ref]
                    if q_ref != ans_q or cur_topic not in ans_topics:
                        errors.append(f"真题双向跳转不对称 {cur_topic} -> {usage_ref}（答案所在题={ans_q}）")
            else:
                for raw_link in WIKILINK.findall(line):
                    t = link_target(raw_link)
                    note_part, _, q_part = t.partition("#")
                    if note_part in exam_names and not q_part.startswith("^"):
                        chapter_backlinks.add((cur_topic, t))

    answer_links: set[tuple[str, str]] = set()
    for exam_target, langs in bilingual_links.items():
        zh_set, en_set = langs["zh"], langs["en"]
        if zh_set and en_set and zh_set != en_set:
            errors.append(
                f"中英文答案链接知识点不一致 {exam_target}: "
                f"仅中文={sorted(zh_set - en_set)} 仅英文={sorted(en_set - zh_set)}"
            )
        elif args.strict_bilingual and bool(zh_set) != bool(en_set):
            errors.append(f"缺少单语答案知识点链接 {exam_target}")

        union_targets = zh_set | en_set
        for target in union_targets:
            answer_links.add((target, exam_target))

        # REDUNDANT_PARENT_LINK: check per chapter within this question unit
        by_ch: dict[str, set[str]] = {}
        for t in union_targets:
            ch_name, _, sec = t.partition("#")
            if ch_name in ancestors_by_chapter and sec:
                by_ch.setdefault(ch_name, set()).add(sec)
        for ch_name, secs in by_ch.items():
            for sec in secs:
                overlap = secs & ancestors_by_chapter[ch_name].get(sec, set())
                if overlap:
                    errors.append(
                        f"REDUNDANT_PARENT_LINK（同题同时挂了子小节和父大节）{exam_target}: "
                        f"子={ch_name}#{sec} vs 父={sorted(overlap)}"
                    )

        # MCQ over-linking warning
        if ("MCQ" in exam_target or "选择" in exam_target) and len(union_targets) > args.max_mcq_links:
            warnings.append(
                f"MCQ 链接偏多（{len(union_targets)} > {args.max_mcq_links}）{exam_target}: {sorted(union_targets)}"
            )

    if chapter_backlinks != answer_links:
        extra_ch = sorted(chapter_backlinks - answer_links)
        missing_ch = sorted(answer_links - chapter_backlinks)
        if extra_ch:
            errors.append(f"章节存在孤立真题入口（答案未实际使用）: {extra_ch}")
        if missing_ch:
            errors.append(f"答案用了知识点但章节缺对应入口: {missing_ch}")

    print(
        f"检查完成: {len(chapter_paths)} 份章节, {len(exam_paths)} 份试卷解析, "
        f"{len(answer_links)} 组题-点双向配对, {link_count} 处链接 | "
        f"Errors={len(errors)}, Warnings={len(warnings)}"
    )
    for err in errors:
        print(f"  [ERROR] {err}")
    for warn in warnings:
        print(f"  [WARN]  {warn}")
    return 1 if errors else 0


def cmd_check_cheat(args: argparse.Namespace) -> int:
    cheat_path: Path = args.cheat_md
    if not cheat_path.is_file():
        print(f"ERROR: 文件不存在: {cheat_path}", file=sys.stderr)
        return 1

    text = cheat_path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    errors: list[str] = []
    warnings: list[str] = []

    if "[[" in text or "]]" in text:
        errors.append("存在 Obsidian 双链 [[...]]（Cheat Sheet 必须零跳转）")
    if MD_LINK.search(text):
        errors.append("存在 Markdown 超链接 [...](...)（Cheat Sheet 必须零跳转）")
    if "#page=" in text:
        errors.append("存在 PDF 页码标记 #page=（Cheat Sheet 必须零跳转）")
    if not re.search(r"^\|[-|\s:]+\|$", text, re.M):
        warnings.append("未检测到顶部考题关键词速查表（Markdown 表格）")

    chapters = [(m.start(), int(m.group(1))) for m in CHEAT_CHAPTER_RE.finditer(text)]
    if not chapters:
        warnings.append("未检测到 `## ChN` 章节标题")
    else:
        nums = [n for _, n in chapters]
        if nums != sorted(nums):
            errors.append(f"章节顺序未按 Ch1 -> ChN 升序排列: {nums}")
        for idx, (pos, num) in enumerate(chapters):
            end = chapters[idx + 1][0] if idx + 1 < len(chapters) else len(text)
            sub = text[pos:end]
            hi = sub.find("【高频】")
            lo = sub.find("【低频】")
            if hi == -1 or lo == -1:
                warnings.append(f"Ch{num} 缺少【高频】或【低频】分层标签")
            elif hi > lo:
                errors.append(f"Ch{num} 顺序错误：【低频】排在了【高频】前面")

    budgets = {"a3-hand": 320, "a4-hand": 160, "a4-print": None}
    max_lines = args.max_lines if args.max_lines is not None else budgets[args.mode]
    if max_lines is not None and len(lines) > max_lines:
        warnings.append(f"行数超出 {args.mode} 推荐预算: {len(lines)} > {max_lines} 行")

    print(
        f"Cheat Sheet 检查完成: {cheat_path.name} | 行数={len(lines)}, 字符={len(text)} | "
        f"Errors={len(errors)}, Warnings={len(warnings)}"
    )
    for err in errors:
        print(f"  [ERROR] {err}")
    for warn in warnings:
        print(f"  [WARN]  {warn}")
    return 1 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit-pdf", help="导出 PDF 物理页目录并标记高危页")
    p_audit.add_argument("pdf_dir", type=Path)
    p_audit.add_argument("--password", default=None)
    p_audit.add_argument("--password-file", type=Path, default=None)
    p_audit.add_argument("--out", type=Path, default=None)
    p_audit.add_argument("--render-dir", type=Path, default=None)
    p_audit.add_argument("--flagged-only", action="store_true")

    p_kb = sub.add_parser("check-kb", help="校验 Obsidian 知识库与双向跳转")
    p_kb.add_argument("notes", type=Path)
    p_kb.add_argument("--pdf-dir", type=Path, default=None)
    p_kb.add_argument("--password", default=None)
    p_kb.add_argument("--password-file", type=Path, default=None)
    p_kb.add_argument("--max-mcq-links", type=int, default=2)
    p_kb.add_argument("--strict-bilingual", action="store_true")

    p_cheat = sub.add_parser("check-cheat", help="校验 Cheat Sheet 格式与篇幅")
    p_cheat.add_argument("cheat_md", type=Path)
    p_cheat.add_argument("--mode", choices=["a3-hand", "a4-hand", "a4-print"], default="a4-hand")
    p_cheat.add_argument("--max-lines", type=int, default=None)
    return parser


if __name__ == "__main__":
    cli_args = build_parser().parse_args()
    if cli_args.command == "audit-pdf":
        sys.exit(cmd_audit_pdf(cli_args))
    if cli_args.command == "check-kb":
        sys.exit(cmd_check_kb(cli_args))
    if cli_args.command == "check-cheat":
        sys.exit(cmd_check_cheat(cli_args))
