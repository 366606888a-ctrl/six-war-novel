"""把当前稿打包成离线工作台；从作者交回的离线副本提取文件，供对稿。"""
import argparse
from base64 import b64encode
from datetime import datetime
from html.parser import HTMLParser
import json
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from serve import ROOT, manuscripts, check_name
from word import SOURCE


def pack(*, seed_id=None):
    page = (ROOT / '工作台.html').read_text(encoding='utf8')
    seed = {'id': seed_id or uuid4().hex, 'files': manuscripts()}
    # 只嵌入排版所需部件。正文来自工作稿。
    with ZipFile(SOURCE) as template:
        parts = {n: b64encode(template.read(n)).decode('ascii') for n in template.namelist()
                 if n not in ('word/document.xml', 'docProps/core.xml')}
    js = (ROOT / '工具/offline-word.js').read_text(encoding='utf8')
    page = page.replace('<!--portable-->', f'<script>window.wordParts={json.dumps(parts)};\n{js}</script>')
    data = json.dumps(seed, ensure_ascii=False).replace('<', r'\u003c')
    return page.replace('id="seed">{}</script>', f'id="seed">{data}</script>')


class SeedParser(HTMLParser):
    # 只读取数据，副本内的脚本不运行。
    def __init__(self):
        super().__init__()
        self.reading = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        self.reading = tag == 'script' and dict(attrs).get('id') == 'seed'

    def handle_data(self, data):
        if self.reading:
            self.parts.append(data)

    def handle_endtag(self, tag):
        self.reading = False


def unpack(page, out):
    parser = SeedParser()
    parser.feed(page)
    files = json.loads(''.join(parser.parts))['files']
    for name, body in files.items():
        check_name(name)
        if not isinstance(body, str):
            raise ValueError('副本中的稿件必须是纯文本。')
    out.mkdir(parents=True, exist_ok=False)
    for name, body in files.items():
        file = out / name
        file.parent.mkdir(exist_ok=True)
        with file.open('x', encoding='utf8', newline='') as f:
            f.write(body)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--extract', type=Path, help='提取到全新目录，不会写回工作稿')
    args = cli.parse_args()
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    if args.extract:
        out = ROOT / '导出' / ('回传稿_' + stamp)
        unpack(args.extract.read_text(encoding='utf8'), out)
    else:
        out = ROOT / '导出' / f'六国志_创作台_{stamp}.html'
        out.parent.mkdir(exist_ok=True)
        with out.open('x', encoding='utf8') as f:
            f.write(pack())
    print(out)
