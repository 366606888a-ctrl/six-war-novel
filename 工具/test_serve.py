"""python3 -B 工具/test_serve.py 在临时工作区检查保存、冲突和导出。"""

import io
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import quote
from unittest.mock import patch
from zipfile import ZipFile

import serve


class DeskTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        override = patch.object(serve, "ROOT", self.root)
        override.start()
        self.addCleanup(override.stop)
        (self.root / "工作台.html").write_bytes(b"<html></html>")
        for name in serve.FOLDERS:
            (self.root / name).mkdir()
        self.server = serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Desk)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, route="/api", data=None, **headers):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            if data is None:
                client.request("GET", route, headers=headers)
            else:
                headers.setdefault("Content-Type", "application/json")
                client.request("POST", route, json.dumps(data).encode(), headers)
            response = client.getresponse()
            body = response.read()
            if response.headers.get_content_type() == "application/json":
                body = json.loads(body)
            return response.status, body
        finally:
            client.close()

    def save(self, name, base, text):
        return self.request(data={"path": name, "base": base, "text": text})[0]

    def test_edit(self):
        self.assertEqual(self.request("/"), (200, b"<html></html>"))
        path = "正文/001.md"
        first = "# 第一回　初稿\r\n\r\n第一段。\r\n"
        self.assertEqual(self.save(path, None, first), 200)
        self.assertEqual(self.save(path, None, "冲突"), 409)
        self.assertEqual(self.request(), (200, {"files": {path: first}}))
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda x: self.save(path, first, x), ["改稿甲", "改稿乙"]))
        self.assertEqual(sorted(results), [200, 409])
        self.assertEqual(self.request("/history?path=" + quote(path))[1]["items"][0]["text"], first)
        self.assertEqual(self.request()[1]["files"][path], ["改稿甲", "改稿乙"][results.index(200)])

    def test_revisions(self):
        path = "设定/人物.md"
        for i in range(33):
            self.assertEqual(self.save(path, str(i - 1) if i else None, str(i)), 200)
        self.assertEqual(self.save(path, "32", "32"), 200)
        self.assertEqual(self.save(path, "31", "旧稿"), 409)
        items = self.request("/history?path=" + quote(path))[1]["items"]
        self.assertEqual([v["text"] for v in items], [str(i) for i in range(31, 1, -1)])

    def test_failed_backup(self):
        path = "顺稿/旧文.md"
        self.assertEqual(self.save(path, None, "旧文"), 200)
        (self.root / ".历史").write_bytes(b"unexpected")
        self.assertEqual(self.save(path, "旧文", "新文"), 500)
        self.assertEqual(self.request()[1]["files"][path], "旧文")
        self.assertEqual(list((self.root / "顺稿").iterdir()), [self.root / path])

    def test_word(self):
        self.assertEqual(self.save("正文/004.md", None, "# 测试回目\n\n天青。"), 200)
        self.assertEqual(self.save("顺稿/批注.md", None, "不公开的批注"), 200)
        status, data = self.request("/word")
        self.assertEqual(status, 200)
        with ZipFile(io.BytesIO(data)) as f:
            xml = f.read("word/document.xml").decode()
        self.assertIn("天青。", xml)
        self.assertNotIn("不公开的批注", xml)

    def test_boundaries(self):
        self.assertEqual(self.request(Host="example.com")[0], 403)
        self.assertEqual(self.request(data={}, Origin="https://example.com")[0], 403)
        self.assertEqual(self.request(data={}, **{"Content-Type": "text/plain"})[0], 415)
        for name in ("正文/../别处.md", "设定/.隐.md", "顺稿/越界\\稿.md", "正文/1.md", "/a.md"):
            self.assertEqual(self.save(name, None, "禁止"), 400)
        hidden = self.root / "设定/.隐.md"
        hidden.write_bytes(b"private")
        link = self.root / "设定/链接.md"
        link.symlink_to(hidden)
        self.assertEqual(self.request(), (200, {"files": {}}))
        self.assertEqual(self.save("设定/链接.md", "private", "禁止"), 403)
        self.assertEqual(hidden.read_bytes(), b"private")


if __name__ == "__main__":
    unittest.main()
