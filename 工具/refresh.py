"""同步仓库里的离线工作台和完整包，不读取历史或其他导出文件。"""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from pack import pack
from serve import ROOT, manuscripts
from word import SOURCE

PAGE = '导出/六国志_创作台.html'
ARCHIVE = '导出/六国志_完整创作环境.zip'


def outputs():
    # 工作稿不变时沿用同一份浏览器存档，换稿后避免旧缓存覆盖新版。
    template = pack(seed_id='__VERSION__')
    version = sha256(template.encode()).hexdigest()[:32]
    page = template.replace('"id": "__VERSION__"', f'"id": "{version}"', 1).encode()
    names = ['README.md', 'AGENTS.md', '.gitignore', '工作台.html',
             SOURCE.relative_to(ROOT).as_posix(), *manuscripts()]
    names.extend(f'工具/{p.name}' for p in (ROOT / '工具').iterdir()
                 if p.suffix in ('.py', '.js') and not p.name.startswith('.') and not p.is_symlink())
    data = {name: (ROOT / name).read_bytes() for name in names}
    data[PAGE] = page
    buf = BytesIO()
    with ZipFile(buf, 'w') as archive:
        for name, contents in sorted(data.items()):
            info = ZipInfo('六国志/' + name)
            info.external_attr = 0o100644 << 16
            archive.writestr(info, contents, compress_type=ZIP_DEFLATED)
    return {PAGE: page, ARCHIVE: buf.getvalue()}


def refresh(check):
    files = outputs()
    changes = [name for name, contents in files.items()
               if not (ROOT / name).is_file() or (ROOT / name).read_bytes() != contents]
    if not changes:
        print('离线工作台和完整包均与工作目录一致。')
        return 0
    if check:
        print('需要更新', *changes)
        return 1
    (ROOT / '导出').mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / '导出') as tmp:
        for name in changes:
            (Path(tmp) / Path(name).name).write_bytes(files[name])
        for name in changes:
            (Path(tmp) / Path(name).name).replace(ROOT / name)
            print('已更新', name)
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='只检查两个文件是否需要更新')
    raise SystemExit(refresh(parser.parse_args().check))
