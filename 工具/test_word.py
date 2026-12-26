"""独立测试 Word 排版，不假设作者尚未修改工作稿。"""
from io import BytesIO
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

if __package__:
    from . import word
else:
    import word


class WordTests(unittest.TestCase):
    def test_original_roundtrip(self):
        rows = word.read_rows(word.SOURCE)
        chapters = []
        for style, text in rows:
            if style == "Heading1":
                chapters.append("# " + text)
            else:
                chapters[-1] += "\n\n" + text
        self.assertEqual(len(rows), 300)
        self.assertEqual(word.read_rows(BytesIO(word.render(chapters))), rows)

    def test_chapter_and_cover_changes(self):
        chapters = [f"# 第{i}回　新题\n\n 新文〈甲〉 & <乙> \n\n◆   ◆   ◆\n" for i in range(1, 7)]
        doc = BytesIO(word.render(chapters))
        self.assertEqual(word.read_rows(doc), list(word.paragraphs(chapters)))
        with ZipFile(doc) as z:
            self.assertIsNone(z.testzip())
            self.assertNotIn("修订六稿", z.read("docProps/core.xml").decode())
            root = ET.fromstring(z.read("word/document.xml"))
            texts = list(t.text for t in root.iter(word.W + "t"))
            self.assertIn("共 6 回", texts)
            self.assertEqual(texts.count("第6回　新题"), 2)
            self.assertNotIn("第一回　北口失守", texts)

    def test_invalid_input(self):
        for chapters in [[], [""], ["无一级标题"], ["# 标题\n正文\x00"]]:
            with self.assertRaises(ValueError):
                word.render(chapters)


if __name__ == "__main__":
    unittest.main()
