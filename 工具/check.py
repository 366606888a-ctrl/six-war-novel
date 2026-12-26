"""核对回目、分场和卡片短引。可附关键词，逐项查找正文与相关卡片。"""

import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
QUOTE = re.compile(r"〔([0-9]{1,3})·([^〔〕]+)〕")


def cards(text):
    """按二级标题返回起始行号、标题及该卡全部行。"""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith("## ")]
    for i, end in zip(starts, starts[1:] + [len(lines)]):
        yield i + 1, lines[i][3:].strip(), lines[i:end]


def check(chapters, notes, words):
    issues = []
    n_cards = n_quotes = scenes = 0
    if not chapters:
        issues.append("未找到正文。")
    for file, text in chapters.items():
        lines = text.splitlines()
        if not lines or not re.match(r"^# \s*\S", lines[0]):
            issues.append(f"{file}:1 首行应为“# 回目”。")
        has_text = False
        last = 1
        for n, line in enumerate(lines[1:], 2):
            if not line.strip():
                continue
            if line.startswith("# "):
                issues.append(f"{file}:{n} 每个文件只放一回。")
            if "◆" in line:
                if "".join(line.split()) != "◆◆◆":
                    issues.append(f"{file}:{n} 转场请用独占一行的 ◆   ◆   ◆。")
                if not has_text:
                    issues.append(f"{file}:{n} 转场前缺少正文。")
                has_text = False
                last = n
            elif not has_text:
                scenes += 1
                has_text = True
        if not has_text:
            issues.append(f"{file}:{last} 回目或末次转场后缺少正文。")

    for file, text in notes.items():
        for start, title, lines in cards(text):
            n_cards += 1
            for n, line in enumerate(lines, start):
                here = f"{file}:{n} {title}"
                if re.search("[〔〕]", QUOTE.sub("", line)):
                    issues.append(f"{here} 短引格式应为〔回数·原文〕。")
                for m in QUOTE.finditer(line):
                    n_quotes += 1
                    target = f"正文/{int(m[1]):03d}.md"
                    source = chapters.get(target, "")
                    pos = source.find(m[2])
                    if pos < 0:
                        issues.append(f"{here} {m[0]} 在 {target} 未找到。")
                    elif source.find(m[2], pos + 1) >= 0:
                        issues.append(f"{here} {m[0]} 在 {target} 有多处，请加长短引。")

    print(f"{len(chapters)} 回，{scenes} 场，{n_cards} 张卡，{n_quotes} 条短引。")
    for issue in issues:
        print(issue)
    print(f"格式和短引共 {len(issues)} 处待核。情节与因果仍需通读。")
    for word in words:
        print(f"\n【{word}】")
        hits = 0
        for file, text in chapters.items():
            for n, line in enumerate(text.splitlines(), 1):
                if word in line:
                    print(f"{file}:{n} {line}")
                    hits += 1
        for file, text in notes.items():
            for start, title, lines in cards(text):
                if any(word in line for line in lines):
                    print(f"{file}:{start} {title}")
                    hits += 1
        if not hits:
            print("正文和卡片均无匹配。")
    return int(bool(issues))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("words", nargs="*", metavar="关键词")
    args = parser.parse_args()
    chapters, notes = {}, {}
    for folder in ("正文", "设定", "顺稿"):
        for p in sorted((ROOT / folder).glob("*.md")):
            if folder == "正文" and not re.fullmatch(r"[0-9]{3}", p.stem):
                parser.error(f"{p.name} 请按 001.md 格式命名。")
            files = chapters if folder == "正文" else notes
            files[p.relative_to(ROOT).as_posix()] = p.read_text(encoding="utf-8-sig")
    raise SystemExit(check(chapters, notes, args.words))
