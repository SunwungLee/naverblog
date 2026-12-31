"""앱 아이콘 만들기: 프로젝트 루트 ico/ 폴더의 PNG → app/assets/app.png, app.ico

사용: app 폴더에서  .venv\\Scripts\\python make_icon.py   (build_exe.py 가 자동으로 부른다)
- 원본 둘레의 흰 여백을 잘라 정사각형으로 맞춘다.
- .ico 는 여러 크기(16~256)를 PNG 로 담는다. Pillow 없이 PyQt6 만 쓴다.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QRect, QRectF, Qt
from PyQt6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath

APP_DIR = Path(__file__).resolve().parent
SRC_DIR = APP_DIR.parent / "ico"
OUT_DIR = APP_DIR / "assets"
SIZES = (16, 24, 32, 48, 64, 128, 256)
WHITE_LEVEL = 240   # 이보다 어두운 픽셀이 있는 범위를 아이콘 본체로 본다 (옅은 그림자는 잘라낸다)


def _content_rect(img: QImage) -> QRect:
    w, h = img.width(), img.height()

    def dark(x: int, y: int) -> bool:
        c = img.pixelColor(x, y)
        return c.alpha() > 20 and min(c.red(), c.green(), c.blue()) < WHITE_LEVEL

    step = max(1, min(w, h) // 400)
    xs = [x for x in range(0, w, step) if any(dark(x, y) for y in range(0, h, step))]
    ys = [y for y in range(0, h, step) if any(dark(x, y) for x in range(0, w, step))]
    if not xs or not ys:
        return img.rect()
    left, right, top, bottom = xs[0], xs[-1], ys[0], ys[-1]
    side = max(right - left, bottom - top)
    pad = side // 40
    side += pad * 2
    cx, cy = (left + right) // 2, (top + bottom) // 2
    return QRect(cx - side // 2, cy - side // 2, side, side)


def _png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def _write_ico(path: Path, images: list[QImage]) -> None:
    pngs = [_png_bytes(i) for i in images]
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries = b""
    for img, png in zip(images, pngs):
        s = img.width() % 256  # 256 은 0 으로 적는다 (ICO 규칙)
        entries += struct.pack("<BBBBHHII", s, s, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    path.write_bytes(header + entries + b"".join(pngs))


def main() -> int:
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    sources = sorted(SRC_DIR.glob("*.png"))
    if not sources:
        print(f"아이콘 원본 PNG 가 없습니다: {SRC_DIR}")
        return 1
    src = QImage(str(sources[0])).convertToFormat(QImage.Format.Format_ARGB32)
    rect = _content_rect(src)
    square = QImage(rect.width(), rect.height(), QImage.Format.Format_ARGB32)
    square.fill(Qt.GlobalColor.transparent)
    p = QPainter(square)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    # 둥근 카드 바깥(흰 모서리)은 투명하게 — 작업 표시줄에서 흰 사각형으로 보이지 않게
    side = rect.width()
    inset = side / 48
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(inset, inset, side - 2 * inset, side - 2 * inset), side * 0.17, side * 0.17)
    p.setClipPath(clip)
    p.drawImage(0, 0, src, rect.x(), rect.y(), rect.width(), rect.height())
    p.end()

    def scaled(n: int) -> QImage:
        return square.scaled(n, n, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

    OUT_DIR.mkdir(exist_ok=True)
    scaled(256).save(str(OUT_DIR / "app.png"), "PNG")
    _write_ico(OUT_DIR / "app.ico", [scaled(n) for n in SIZES])
    print(f"아이콘 생성: {OUT_DIR / 'app.ico'} (원본: {sources[0].name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
