"""썸네일 만들기와 저장.

- 중복 그룹의 파일은 내용이 똑같으므로, 썸네일은 그룹(내용 해시)당 한 번만 만든다.
- 큰 썸네일(설명 패널용)은 %APPDATA%\\Bangju\\thumbs에 jpg로 저장하고,
  목록용 작은 아이콘은 메모리에만 둔다.
- 영상 썸네일은 ffmpeg가 있어야 만들 수 있다. 없으면 '실패'로 기억했다가
  ffmpeg를 설치한 뒤 다시 시도한다.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

import xxhash
from PySide6.QtCore import QEvent, QObject, QPoint, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QImageReader, QPainter, QPixmap

from bangju.core import mediainfo
from bangju.paths import app_data_dir

LARGE = QSize(320, 200)
SMALL = QSize(88, 50)
_FAILED = object()


def key_for(digest: str) -> str:
    return xxhash.xxh3_64_hexdigest(digest.encode("utf-8"))


def key_for_file(group, entry) -> str:
    """완전 중복 그룹은 내용이 같으니 그룹당 하나, 비슷한 그룹은 파일마다."""
    if group.kind == "exact":
        return key_for(group.digest)
    return key_for(f"{entry.path}|{entry.size}|{entry.mtime}")


def cache_file(key: str) -> Path:
    d = app_data_dir() / "thumbs"
    d.mkdir(exist_ok=True)
    return d / f"g-{key}.jpg"


def _make_large(path: str, kind: str, out: Path) -> bool:
    if out.exists():
        from bangju.core import cachedb

        cachedb.touch_thumb(out)  # 1.1: 쓴 날짜를 고쳐 두면 60일 정리에서 빠진다
        return True
    # 같은 썸네일을 두 작업이 동시에 만들 수 있으므로 임시 파일에 쓰고 바꿔 넣는다
    tmp = out.with_name(f"{out.stem}.{threading.get_ident()}.tmp.jpg")
    try:
        if "\x00" in path:  # 1.1.5: 압축파일 안의 파일 ("압축파일\0인코딩\0안쪽 이름")
            ok = _make_from_archive(path, kind, str(tmp))
        elif kind == "image":
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(LARGE, Qt.AspectRatioMode.KeepAspectRatio))
            img = reader.read()
            ok = not img.isNull() and img.save(str(tmp), "JPG", 85)
            if not ok:
                ok = _pillow_thumbnail(path, str(tmp))  # Qt가 못 여는 HEIC(아이폰 사진) 등
        elif kind == "video":
            ok = mediainfo.video_thumbnail(path, str(tmp))
        else:
            ok = False
        if ok:
            os.replace(tmp, out)
        return ok
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def archive_member_path(arc: str, enc: str, raw: str, locked: bool = False) -> str:
    """압축 안 파일을 썸네일 요청에 넘기는 경로 꼴 (윈도우 경로에는 \\0이 없어서 안 겹친다).
    locked: 암호가 걸린 파일 (1.1.6) → 썸네일을 디스크에 저장하지 않고 메모리에만 둔다."""
    return f"{arc}\x00{enc}\x00{raw}" + ("\x00locked" if locked else "")


def is_locked_member(path: str) -> bool:
    return path.endswith("\x00locked") and path.count("\x00") == 3


VIDEO_IN_ARCHIVE_LIMIT = 2 * 1024 ** 3


def _make_from_archive(path: str, kind: str, out: str) -> bool:
    """압축파일 안 사진은 메모리로 읽어서, 영상은 임시로 꺼내 첫 장면을 뽑고 바로 지운다 (풀지 않고)."""
    from bangju.core import archive_view

    arc, enc, raw = path.split("\x00")[:3]
    if kind == "image":
        data = archive_view.read_member(arc, raw, enc)
        img = QImage.fromData(data)
        if img.isNull():
            try:
                import io

                from PIL import Image, ImageOps

                from bangju.core import photos

                photos.enable_heif()
                with Image.open(io.BytesIO(data)) as im:
                    im = ImageOps.exif_transpose(im).convert("RGB")
                    im.thumbnail((LARGE.width(), LARGE.height()))
                    im.save(out, "JPEG", quality=85)
                return True
            except Exception:  # noqa: BLE001
                return False
        img = img.scaled(LARGE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return img.save(out, "JPG", 85)
    if kind == "video":
        d = archive_view.make_work_dir("thumb")  # %TEMP%\Bangju-임시 (1.1.7)
        try:
            got = archive_view.extract_member(arc, raw, enc, d)
            if os.path.getsize(got) > VIDEO_IN_ARCHIVE_LIMIT:
                return False
            return mediainfo.video_thumbnail(got, out)
        finally:
            archive_view.remove_tree(d)  # 썸네일용으로 잠깐 꺼낸 사본(방주가 만든 임시 파일)
    return False


def _pillow_thumbnail(path: str, out: str) -> bool:
    try:
        from PIL import Image, ImageOps

        from bangju.core import photos

        photos.enable_heif()
        with Image.open(path) as im:
            im.draft("RGB", (LARGE.width(), LARGE.height()))
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((LARGE.width(), LARGE.height()))
            im.save(out, "JPEG", quality=85)
        return True
    except Exception:  # noqa: BLE001
        return False


def _fit_small(img: QImage) -> QImage:
    """목록 아이콘: 가로세로 비율을 지키고 88×50 칸 가운데에 놓는다."""
    scaled = img.scaled(SMALL, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    canvas = QImage(SMALL, QImage.Format.Format_ARGB32_Premultiplied)
    canvas.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas)
    p.drawImage((SMALL.width() - scaled.width()) // 2, (SMALL.height() - scaled.height()) // 2, scaled)
    p.end()
    return canvas


class _Signals(QObject):
    done = Signal(str, object, object)  # 키, 작은 QImage 또는 None, (암호 걸린 것만) 큰 QImage


class _Task(QRunnable):
    def __init__(self, key: str, path: str, kind: str, signals: _Signals):
        super().__init__()
        self.key, self.path, self.kind, self.signals = key, path, kind, signals

    def run(self):
        small = big = None
        try:
            if is_locked_member(self.path):
                big = _make_in_memory(self.path, self.kind)
                if big is not None:
                    small = _fit_small(big)
            else:
                out = cache_file(self.key)
                if _make_large(self.path, self.kind, out):
                    img = QImage(str(out))
                    if not img.isNull():
                        small = _fit_small(img)
        except Exception:  # noqa: BLE001 - 썸네일 하나 실패는 무시 (암호를 아직 안 넣었을 때도)
            small = big = None
        self.signals.done.emit(self.key, small, big)


def _make_in_memory(path: str, kind: str) -> QImage | None:
    """암호가 걸린 압축 안의 것: 썸네일도 디스크(thumbs 폴더)에 남기지 않는다. 잠깐 쓴 임시 파일은 바로 지운다."""
    from bangju.core import archive_view

    d = archive_view.make_work_dir("thumb")
    try:
        out = os.path.join(d, "t.jpg")
        if _make_from_archive(path, kind, out):
            img = QImage(out)
            if not img.isNull():
                return img  # 파일에서 다 읽어 온 그림이라 파일을 지워도 된다
        return None
    finally:
        archive_view.remove_tree(d)


class ThumbnailService(QObject):
    """썸네일 요청을 받아 뒤에서 만들고, 다 되면 ready(키)를 보낸다."""

    ready = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._icons: dict[str, object] = {}
        self._pending: set[str] = set()
        self._mem: dict[str, QImage] = {}  # 1.1.6: 암호 걸린 압축 안의 큰 썸네일 (디스크에 안 씀)
        self._signals = _Signals()
        self._signals.done.connect(self._on_done)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)

    def icon(self, key: str) -> QIcon | None:
        v = self._icons.get(key)
        return v if isinstance(v, QIcon) else None

    def failed(self, key: str) -> bool:
        return self._icons.get(key) is _FAILED

    def memory_image(self, key: str) -> QImage | None:
        return self._mem.get(key)

    def forget_memory(self) -> None:
        """암호 걸린 것의 썸네일을 메모리에서도 지운다."""
        for k in self._mem:
            self._icons.pop(k, None)
        self._mem.clear()

    def request(self, key: str, path: str, kind: str) -> None:
        if kind not in ("image", "video") or key in self._icons or key in self._pending:
            return
        self._pending.add(key)
        self._pool.start(_Task(key, path, kind, self._signals))

    def cancel_pending(self) -> None:
        """아직 시작하지 않은 요청을 버린다 (새로 검사할 때)."""
        self._pool.clear()
        self._pending.clear()

    def forget_failures(self) -> None:
        """ffmpeg를 설치한 뒤 실패했던 썸네일을 다시 시도할 수 있게 한다."""
        self._icons = {k: v for k, v in self._icons.items() if v is not _FAILED}

    def _on_done(self, key: str, small, big=None):
        self._pending.discard(key)
        if big is not None:
            self._mem[key] = big
        self._icons[key] = QIcon(QPixmap.fromImage(small)) if small is not None else _FAILED
        self.ready.emit(key)

    def wait(self, ms: int = 3000) -> None:
        self._pool.clear()
        self._pool.waitForDone(ms)


class TreeThumbs(QObject):
    """QTreeWidget 줄에 썸네일 아이콘을 붙인다. 보이는 줄부터 요청하고, 다 되면 아이콘을 바꾼다.

    info(item) → (키, 경로, 종류) 또는 None
    """

    def __init__(self, tree, service: ThumbnailService, info, parent=None):
        super().__init__(parent or tree)
        self.tree = tree
        self.service = service
        self.info = info
        self.items: dict[str, list] = {}
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._request_visible)
        service.ready.connect(self._on_ready)
        tree.verticalScrollBar().valueChanged.connect(lambda _v: self.timer.start())
        tree.itemExpanded.connect(lambda _i: self.timer.start())
        tree.viewport().installEventFilter(self)

    def reset(self):
        self.items = {}

    def register(self, item, key: str):
        self.items.setdefault(key, []).append(item)
        icon = self.service.icon(key)
        if icon is not None:
            item.setIcon(0, icon)

    def schedule(self):
        self.timer.start()

    def _request_visible(self):
        limit = self.tree.viewport().height() + 300
        item = self.tree.itemAt(QPoint(10, 2))
        count = 0
        while item is not None and count < 300:
            if self.tree.visualItemRect(item).top() > limit:
                break
            got = self.info(item)
            if got:
                self.service.request(*got)
            item = self.tree.itemBelow(item)
            count += 1

    def _on_ready(self, key: str):
        icon = self.service.icon(key)
        if icon is None:
            return
        for it in self.items.get(key, []):
            try:
                it.setIcon(0, icon)
            except RuntimeError:
                pass

    def eventFilter(self, obj, event):
        try:
            if event.type() == QEvent.Type.Resize and obj is self.tree.viewport():
                self.timer.start()
        except RuntimeError:  # 창을 닫는 중
            pass
        return False
