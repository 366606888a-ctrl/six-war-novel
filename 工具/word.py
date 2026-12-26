"""把《六国志》当前各回排成 Word 阅读版，或与上传原稿逐段核对。"""

import argparse
import datetime as dt
from io import BytesIO
from itertools import zip_longest
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "原稿" / "六国志_前三回_微信阅读版.docx"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ET.register_namespace("w", W[1:-1])
ET.register_namespace("r", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
DC = "{http://purl.org/dc/elements/1.1/}"
DCT = "{http://purl.org/dc/terms/}"
ET.register_namespace("dc", DC[1:-1])
ET.register_namespace("dcterms", DCT[1:-1])
ET.register_namespace("cp", "http://schemas.openxmlformats.org/package/2006/metadata/core-properties")


def paragraphs(chapters: list[str]):
    """回目用一级标题，其余非空行各成一段，空格与标点原样保留。"""
    if not chapters:
        raise ValueError("没有找到正文。")
    for i, chapter in enumerate(chapters, 1):
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", chapter):
            raise ValueError(f"第 {i} 个文件含有 Word 无法保存的控制字符。")
        lines = chapter.splitlines()
        if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
            raise ValueError(f"第 {i} 个文件首行须以“# ”开头，后接回目。")
        yield "Heading1", lines[0][2:]
        for line in lines[1:]:
            if line.strip():
                yield ("SceneBreak" if "".join(line.split()) == "◆◆◆" else "Normal"), line


def _document(template: bytes, rows):
    root = ET.fromstring(template)
    body = root.find(W + "body")
    section = body.find(W + "sectPr")
    body.clear()

    def add(style, text="", new_page=False):
        p = ET.SubElement(body, W + "p")
        props = ET.SubElement(p, W + "pPr")
        ET.SubElement(props, W + "pStyle", {W + "val": style})
        if new_page:
            ET.SubElement(props, W + "pageBreakBefore")
        if text:
            run = ET.SubElement(p, W + "r")
            t = ET.SubElement(run, W + "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
            t.text = text

    titles = [text for style, text in rows if style == "Heading1"]
    add("CoverTitle", "六 国 志")
    add("CoverSubtitle", "工作稿 · 微信阅读版")
    add("CoverRule")
    # 回目过多时把目录移到封面之后，避免在封面拆页。
    separate = len(titles) > 5 or sum(map(len, titles)) > 60
    if separate:
        add("CoverMeta", f"共 {len(titles)} 回")
    for i, title in enumerate(titles):
        add("CoverTocItem", title, new_page=separate and i == 0)
    if not separate:
        add("CoverMeta", f"共 {len(titles)} 回 · 手机阅读")
    for style, text in rows:
        add(style, text)
    body.append(section)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _metadata(template: bytes):
    root = ET.fromstring(template)
    root.find(DC + "title").text = "六国志（微信阅读版）"
    root.find(DC + "subject").text = "工作稿"
    root.find(DC + "description").text = "A5 大字阅读版"
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for tag in ("created", "modified"):
        root.find(DCT + tag).text = now
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def render(chapters: list[str]) -> bytes:
    """按传入顺序导出。仅从原件读取模板，不写回任何文件。"""
    rows = list(paragraphs(chapters))
    buf = BytesIO()
    with ZipFile(SOURCE) as src, ZipFile(buf, "w") as dest:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "word/document.xml":
                data = _document(data, rows)
            elif info.filename == "docProps/core.xml":
                data = _metadata(data)
            dest.writestr(info, data)
    return buf.getvalue()


def read_rows(source):
    """读取微信阅读版中的回目及其后各段，忽略封面目录。"""
    with ZipFile(source) as doc:
        root = ET.fromstring(doc.read("word/document.xml"))
    rows = []
    for p in root.find(W + "body").findall(W + "p"):
        style = p.find(W + "pPr/" + W + "pStyle").get(W + "val")
        if rows or style == "Heading1":
            rows.append((style, "".join(t.text or "" for t in p.iter(W + "t"))))
    return rows


def check(chapters):
    original = read_rows(SOURCE)
    current = list(paragraphs(chapters))
    if current == original:
        print(f"与上传原稿逐段一致，共 {len(current)} 段（含回目和转场）。")
        return 0
    print(f"工作稿与上传原稿有差异。原稿 {len(original)} 段，当前 {len(current)} 段。")
    for n, (old, new) in enumerate(zip_longest(original, current), 1):
        if old != new:
            print(f"首处差异在第 {n} 段（含回目和转场）。")
            for label, row in [("原稿", old), ("当前", new)]:
                print(label, row[1] if row else "（无）")
            break
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="与原稿比较，有差异时返回 1，不导出")
    parser.add_argument("output", nargs="?", type=Path, help="新建的 .docx 文件路径")
    args = parser.parse_args()
    if args.check and args.output:
        parser.error("核对模式无需输出路径。")
    try:
        files = [p for p in (ROOT / "正文").glob("*.md") if p.stem.isdecimal()]
        chapters = [p.read_text(encoding="utf-8-sig") for p in sorted(files, key=lambda p: int(p.stem))]
        if args.check:
            return check(chapters)
        out = args.output or ROOT / "导出" / f"六国志_工作稿_{dt.datetime.now():%Y%m%d_%H%M%S}.docx"
        if out.suffix.lower() != ".docx":
            parser.error("请使用 .docx 后缀。")
        data = render(chapters)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as f:
            f.write(data)
        print(f"已导出 {len(chapters)} 回至 {out}")
        return 0
    except FileExistsError:
        parser.error("输出文件已存在，为保护旧稿，请换一个文件名。")
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
