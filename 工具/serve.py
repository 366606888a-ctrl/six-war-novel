"""《六国志》本机工作台。运行 python3 工具/serve.py，按 Ctrl+C 退出。"""

import argparse
import json
import os
import re
import tempfile
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("正文", "设定", "顺稿")
NAME = re.compile(r'正文/[0-9]{3}\.md|(?:设定|顺稿)/(?![. ])[^/\\:*?"<>|\x00-\x1f]{1,80}\.md')
STAMP = "%Y-%m-%d_%H-%M-%S_%f"
LOCK = threading.Lock()


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def safe(*parts):
    path = ROOT
    for part in parts:
        path = path / part
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise Problem(403, "不允许通过链接访问稿件。")
    return path


def check_name(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise Problem(400, "文件名无效。请使用正文/001.md 这样的回目，或设定、顺稿目录里的 Markdown 文件。")
    return name.split("/")


def read(path):
    if not path.is_file():
        raise Problem(400, "该路径不是普通文件。")
    return path.read_bytes().decode("utf-8")


def manuscripts(folders=FOLDERS):
    files = {}
    for folder in folders:
        directory = safe(folder)
        if not directory.exists():
            continue
        for file in sorted(directory.glob("*.md")):
            name = folder + "/" + file.name
            if NAME.fullmatch(name) and not file.is_symlink() and file.is_file():
                files[name] = read(safe(folder, file.name))
    return files


def history(name):
    directory = safe(".历史", *check_name(name))
    items = []
    for file in sorted(directory.glob("*.md"), reverse=True):
        if file.is_symlink() or not file.is_file():
            continue
        try:
            when = datetime.strptime(file.stem, STAMP)
        except ValueError:
            continue
        items.append({"time": when.strftime("%Y-%m-%d %H:%M:%S"), "text": read(file)})
        if len(items) == 30:
            break
    return items


def stage(file, data):
    with file.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def publish_new(source, target):
    # Windows 的 rename 已保证目标不存在，POSIX 下使用不覆盖同名文件的 link。
    if os.name == "nt":
        os.rename(source, target)
    else:
        os.link(source, target)


def save(payload):
    if not isinstance(payload, dict) or "base" not in payload:
        raise Problem(400, "保存时须提供原稿，创建时请传入空值 null。")
    parts = check_name(payload.get("path"))
    base, text = payload["base"], payload.get("text")
    if not isinstance(text, str) or (base is not None and not isinstance(base, str)):
        raise Problem(400, "稿件内容须为文本。")
    data = text.encode("utf-8")
    file = safe(*parts)
    conflict = Problem(409, "磁盘稿件已变化，请先另存手头的修改，再刷新核对。")
    current = read(file) if file.exists() else None
    if current != base:
        raise conflict
    if text == current:
        return

    file.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".save-", dir=file.parent) as folder:
        pending = Path(folder) / "new"
        stage(pending, data)
        if current is None:
            # 新建时决不替换另一个编辑器刚刚创建的同名文件。
            try:
                publish_new(pending, file)
            except FileExistsError:
                raise conflict
        else:
            backups = safe(".历史", *parts)
            backups.mkdir(parents=True, exist_ok=True)
            previous = Path(folder) / "old"
            stage(previous, current.encode("utf-8"))
            if not safe(*parts).exists() or read(file) != current:
                raise conflict
            publish_new(previous, backups / datetime.now().strftime(STAMP + ".md"))
            os.replace(pending, file)


class Desk(BaseHTTPRequestHandler):
    def reply(self, body, mime="application/json; charset=utf-8", status=200, filename=None):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'none'")
        if filename:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        self.reply({"error": "请求格式或方法不受支持。"}, status=code)

    def dispatch(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        if (host not in (f"127.0.0.1:{port}", f"localhost:{port}")
                or self.headers.get("Origin", f"http://{host}") != f"http://{host}"
                or self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin")):
            raise Problem(403, "请从本机工作台访问。")

        url = urlsplit(self.path)
        if self.command == "POST":
            if url.path != "/api":
                raise Problem(404, "找不到保存入口。")
            if self.headers.get_content_type() != "application/json":
                raise Problem(415, "保存请求需要 JSON 格式。")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16 * 1024 * 1024:
                raise Problem(413, "保存请求为空或超过 16 MB。")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            with LOCK:
                save(payload)
            return self.reply({"ok": True})

        if url.path == "/":
            return self.reply(safe("工作台.html").read_bytes(), "text/html; charset=utf-8")
        if url.path == "/api":
            with LOCK:
                files = manuscripts()
            return self.reply({"files": files})
        if url.path == "/history":
            name = parse_qs(url.query).get("path", [None])[0]
            with LOCK:
                items = history(name)
            return self.reply({"items": items})
        if url.path == "/word":
            from word import render
            with LOCK:
                chapters = list(manuscripts(("正文",)).values())
            if not chapters:
                raise Problem(400, "还没有可供导出的正文。")
            try:
                doc = render(chapters)
            except ValueError as exc:
                raise Problem(400, f"请检查回目格式。{exc}") from exc
            return self.reply(doc, "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              filename="六国志_阅读版.docx")
        raise Problem(404, "找不到该页面。")

    def do_GET(self):
        try:
            self.dispatch()
        except Problem as exc:
            self.reply({"error": str(exc)}, status=exc.status)
        except (ConnectionError, TimeoutError):
            return
        except UnicodeError:
            self.reply({"error": "请检查文件名和内容是否为 UTF-8 文本。"}, status=400)
        except (ValueError, RecursionError):
            self.reply({"error": "请求格式有误。"}, status=400)
        except OSError:
            self.reply({"error": "读写文件失败，请检查文件路径、权限和可用空间。"}, status=500)
        except Exception:
            self.reply({"error": "操作失败，请检查工作台和原稿文件是否完整。"}, status=500)

    do_POST = do_GET

    def log_message(self, *args):
        # 不在日志中记录文稿名。
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Desk) as server:
        print(f"工作台已启动，请打开 http://127.0.0.1:{server.server_port}/ ，按 Ctrl+C 退出。", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
