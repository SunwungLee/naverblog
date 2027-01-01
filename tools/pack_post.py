"""완성한 글의 작업 폴더를 구글 드라이브에 보관하고, 다른 대화에서 다시 꺼내는 도구.

  python tools/pack_post.py "output/2026-12-31-주제"          # zip 을 만들고 올릴 파일 정보를 출력
  python tools/pack_post.py --unpack 내려받은.zip             # output/ 아래에 작업 폴더를 되살림

output/ 은 저장소에 올라가지 않고 클라우드 작업 공간은 지워지므로, 글이 완성될 때마다 보관한다.
업로드 자체는 Claude 가 구글 드라이브 연결로 한다. 이 도구는 인터넷에 접속하지 않는다.
"""
import argparse
import hashlib
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
IMAGE = r"\d\d-(대표|본문|출처)\.png"


def ref(path):
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}:{path.resolve().as_posix()}"


def make_zip(folder):
    """(완성본, 작업 파일 zip) 경로. 문제가 있으면 ValueError. (앱도 이 함수를 쓴다)"""
    folder = folder.resolve()
    if folder.parent != OUTPUT or not folder.is_dir():
        raise ValueError("output/ 바로 아래의 글 폴더만 보관합니다.")
    files = sorted(p for p in folder.iterdir() if p.is_file() and (p.suffix in (".md", ".html") or p.name == "images.json"
                                                  or re.fullmatch(r"\d\d-출처\.png", p.name)))  # 출처 캡처는 PC 에서 다시 못 만들 수 있다
    posts = [p for p in files if p.suffix == ".html" and p.name != "06-final.html"]
    if len(posts) != 1:
        raise ValueError(f"완성본(글 제목.html)이 1개여야 합니다. 지금 {len(posts)}개.")
    target = OUTPUT / f"{folder.name}.zip"  # 프로젝트 밖(/tmp)의 파일은 드라이브로 올릴 수 없다
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, f"{folder.name}/{p.name}")
    return posts[0], target


def pack(folder):
    try:
        post, target = make_zip(folder)
    except ValueError as e:
        print(f"❌ {e}")
        return 1
    print(f"완성본 이름: {post.name}\n완성본: {ref(post)}")
    print(f"작업 파일 이름: {target.name}\n작업 파일: {ref(target)}")
    print(f"드라이브 글 폴더 이름: {post.stem}")  # 완성본과 이미지를 함께 담는다
    if (folder / "images.json").is_file():
        pngs = [p for p in sorted(folder.glob("*.png")) if re.fullmatch(IMAGE, p.name)]
        for png in pngs:
            print(f"이미지 이름: {png.name}\n이미지: {ref(png)}")
        if pngs:  # PC 에 한 번에 내려받는 묶음. PNG 는 이미 압축돼 있어 그대로 담는다
            bundle = OUTPUT / f"{folder.resolve().name}-images.zip"
            with zipfile.ZipFile(bundle, "w") as z:
                for png in pngs:
                    z.write(png, png.name)
            print(f"이미지 묶음 이름: {post.stem} 이미지.zip\n이미지 묶음: {ref(bundle)}")
    return 0


def extract(archive, suffix=False):
    """작업 파일 zip 을 output/ 아래에 되살리고 폴더를 돌려준다. 문제가 있으면 ValueError. (앱도 이 함수를 쓴다)
    suffix=True 면 같은 이름 폴더가 있을 때 -2, -3 … 을 붙인다."""
    with zipfile.ZipFile(archive) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        parts = [PurePosixPath(n).parts for n in names]
        # 폴더 하나 + 글 파일만 받는다. (밖으로 나가는 경로를 막는다)
        ok = names and all(len(p) == 2 and ".." not in p and "\\" not in n and (n.endswith((".md", ".html")) or p[-1] == "images.json"
                                                                    or re.fullmatch(r"\d\d-출처\.png", p[-1]))
                           for n, p in zip(names, parts)) and len({p[0] for p in parts}) == 1
        if not ok or parts[0][0] in ("/", "."):
            raise ValueError("글 작업 파일 형식이 아닙니다. 풀지 않았습니다.")
        folder, n_ = OUTPUT / parts[0][0], 2
        while suffix and folder.exists():
            folder, n_ = OUTPUT / f"{parts[0][0]}-{n_}", n_ + 1
        if folder.exists():
            raise ValueError(f"이미 있는 폴더입니다. 덮어쓰지 않았습니다: {folder.relative_to(ROOT)}")
        folder.mkdir(parents=True)
        for n, p in zip(names, parts):
            (folder / p[1]).write_bytes(z.read(n))
    return folder


def unpack(archive):
    try:
        folder = extract(archive)
    except ValueError as e:
        print(f"❌ {e}")
        return 1
    print(f"✅ 되살림: {folder.relative_to(ROOT)} (파일 {len(list(folder.iterdir()))}개)")
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--unpack", action="store_true")
    a = ap.parse_args()
    return unpack(Path(a.path)) if a.unpack else pack(Path(a.path))


if __name__ == "__main__":
    sys.exit(main())
