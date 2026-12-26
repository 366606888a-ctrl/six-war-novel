"""检查离线副本只携带工作稿，并能无损取回。"""
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import check
import pack
from serve import Problem


class PackTests(unittest.TestCase):
    def test_returned_copy(self):
        files = {
            '正文/001.md': '# 第一回　测试\n\n<&> </script>\n',
            '设定/名字.md': '# 名字\n\n## 标题\n\n甲乙丙\n',
        }
        with patch.object(pack, 'manuscripts', return_value=files):
            html = pack.pack()
        self.assertNotIn('<&> </script>', html)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / '返回稿'
            pack.unpack(html, out)
            for file, data in files.items():
                self.assertEqual((out / file).read_text(encoding='utf8'), data)
            with self.assertRaises(FileExistsError):
                pack.unpack(html, out)

    def test_untrusted_path(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(Problem):
                pack.unpack('<script id="seed">{"files":{"顺稿/../../old.md":"x"}}</script>', root / '回传')
            self.assertEqual(list(root.iterdir()), [])

    def test_quote_detection(self):
        notes = {'顺稿/笔记.md': '## 场景\n〔1·通报〕'}
        with redirect_stdout(StringIO()):
            for t, result in [('通报', 0), ('报信', 1), ('通报通报', 1)]:
                self.assertEqual(check.check({'正文/001.md': '# 回目\n'+t}, notes, []), result)


if __name__ == '__main__':
    unittest.main()
