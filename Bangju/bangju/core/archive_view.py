"""압축파일 안 목록 (풀지 않고 읽기만, 1.1.4). [파일 찾기]에서 압축파일 줄을 펼쳐 안을 볼 때 쓴다.

- zip: 파이썬 zipfile. 이름 인코딩 표시(UTF-8)가 없으면 UTF-8·CP949(한국어)·CP932(일본어) 중
  글자가 가장 자연스럽게 읽히는 쪽을 고른다.
- 7z·rar 등: 7-Zip(7z.exe)이 있으면 `7z l -slt`로 목록만 읽는다 (풀지 않음, 창 없이).
- 1.1.6 암호: 사용자가 넣은 암호는 방주를 닫을 때까지 메모리에만 둔다(파일·설정·기록에 쓰지 않음).
  암호가 걸린 zip은 7-Zip으로 꺼낸다(파이썬은 1MB에 1초쯤으로 느리고 AES는 못 풂). 7-Zip이 없으면
  옛 방식(ZipCrypto)만 파이썬으로.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
import zipfile
from dataclasses import dataclass, field

from bangju.core import winfs

ZIP_EXT = (".zip", ".cbz")
SEVEN_EXT = (".7z", ".rar", ".cbr", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".iso")
ARCHIVE_EXT = ZIP_EXT + SEVEN_EXT
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
LIMIT = 200_000  # 이보다 많으면 앞의 것만


def is_archive(path: str) -> bool:
    low = path.lower()
    return low.endswith(ARCHIVE_EXT) or low.endswith((".tar.gz", ".tar.bz2", ".tar.xz"))


@dataclass
class Entry:
    name: str  # 이 칸에서 보이는 이름 (마지막 조각)
    inner: str  # 압축 안 경로 ('/'로, 폴더는 끝에 '/' 없이)
    is_dir: bool
    size: int = 0  # 폴더면 안의 파일 크기 합
    mtime: float = 0.0
    files: int = 0  # 폴더면 안의 파일 수
    raw: str = ""  # 1.1.5: 압축파일 안의 원래 이름 (꺼낼 때 씀)
    encrypted: bool = False  # 1.1.6: 암호가 걸린 파일


@dataclass
class Listing:
    children: dict[str, list[Entry]] = field(default_factory=dict)  # 폴더 경로('' = 맨 위) → 바로 안
    total_files: int = 0
    total_size: int = 0
    note: str = ""  # 알릴 말 (못 읽음, 일부만 등)
    encoding: str = ""
    encrypted: int = 0  # 1.1.6: 암호가 걸린 파일 수
    need_password: bool = False  # 1.1.6: 이름까지 암호로 감싸여 있어서 암호 없이는 목록도 못 봄
    wrong_password: bool = False  # 1.1.6: 넣어 둔 암호로 목록을 못 엶

    def files_under(self, inner: str = "") -> list[Entry]:
        """inner 폴더 아래(하위 폴더까지)의 파일 모두."""
        out: list[Entry] = []
        stack = [inner]
        while stack:
            d = stack.pop()
            for e in self.children.get(d, []):
                if e.is_dir:
                    stack.append(e.inner)
                else:
                    out.append(e)
        return out

    def all_under(self, inner: str = "") -> list[Entry]:
        """inner 폴더 아래의 폴더와 파일 모두 (이름으로 찾을 때)."""
        out: list[Entry] = []
        stack = [inner]
        while stack:
            d = stack.pop()
            for e in self.children.get(d, []):
                out.append(e)
                if e.is_dir:
                    stack.append(e.inner)
        return out


# ---------- 이름 인코딩 고르기 ----------
_GOOD = re.compile(r"[\uac00-\ud7a3\u3040-\u30ff\u4e00-\u9fff\w\s.\-_()\[\]{}!@#$%&+=,;'~`^]")


def _score(names: list[str]) -> float:
    """읽기 좋은 글자(한글·가나·한자·영숫자·흔한 기호)의 비율. 깨진 이름일수록 낮다."""
    text = "".join(names[:400])
    if not text:
        return 0.0
    good = len(_GOOD.findall(text))
    bad = text.count("\ufffd") * 5
    return (good - bad) / len(text)


def _zip_infos(path: str) -> tuple[list[zipfile.ZipInfo], str]:
    lp = winfs.long_path(path)
    best: list[zipfile.ZipInfo] = []
    best_enc, best_score = "", -1.0
    try:
        with zipfile.ZipFile(lp) as z:
            infos = z.infolist()
        if all((i.flag_bits & 0x800) or i.filename.isascii() for i in infos):
            return infos, "utf-8"
        best, best_enc = infos, "cp437"
    except UnicodeDecodeError:  # UTF-8이라고 표시했는데 아닌 이름
        pass
    for enc in ("utf-8", "cp949", "cp932"):
        try:
            with zipfile.ZipFile(lp, metadata_encoding=enc) as z:
                cand = z.infolist()
        except (UnicodeDecodeError, ValueError, TypeError):
            continue
        sc = _score([i.filename for i in cand])
        if sc > best_score:
            best, best_enc, best_score = cand, enc, sc
    if not best_enc:
        raise OSError("이름을 읽지 못했어요")
    return best, best_enc


def _zip_entries(path: str) -> tuple[list[tuple], str]:
    infos, enc = _zip_infos(path)
    out = []
    for i in infos[:LIMIT]:
        try:
            mt = time.mktime(i.date_time + (0, 0, -1))
        except (OverflowError, ValueError):
            mt = 0.0
        out.append((i.filename, i.is_dir(), i.file_size, mt, bool(i.flag_bits & 0x1)))
    return out, enc


# ---------- 암호 (1.1.6) ----------
# 사용자가 넣은 암호는 방주를 닫을 때까지 이 안(메모리)에만 둔다. 파일·설정·기록·오류 글 어디에도 쓰지 않는다.
_PASSWORDS: dict[str, str] = {}


class NeedPassword(OSError):
    """암호가 필요하거나(wrong=False), 넣은 암호가 맞지 않음(wrong=True)."""

    def __init__(self, wrong: bool = False):
        super().__init__("암호가 맞지 않아요" if wrong else "암호가 걸려 있어요")
        self.wrong = wrong


def _pw_key(arc: str) -> str:
    return os.path.normcase(os.path.abspath(arc))


def set_password(arc: str, password: str) -> None:
    _PASSWORDS[_pw_key(arc)] = password


def password_for(arc: str) -> str | None:
    return _PASSWORDS.get(_pw_key(arc))


def forget_passwords() -> None:
    _PASSWORDS.clear()


# ---------- 7-Zip ----------
_DUMMY_PW = "BangjuNoPassword"  # 암호를 모를 때: 7-Zip이 암호를 묻고 기다리지 않게 아무 암호나 준다
_PW_FAIL = re.compile(rb"wrong password|encrypted archive", re.I)
_ZIP_CP = {"utf-8": "65001", "cp949": "949", "cp932": "932"}  # zip 이름 글자 → 7-Zip -mcp


def _arg7(a: str) -> str:
    # 7-Zip은 명령줄을 스스로 나눈다: 따옴표는 묶기만 하고 역슬래시는 그냥 글자로 본다
    return f'"{a}"' if (not a or " " in a or "\t" in a) else a


def _run7(seven: str, cmd: str, switches: list[str], arc: str, names: list[str], password: str | None,
          timeout: int) -> subprocess.CompletedProcess:
    """7-Zip을 창 없이, 입력은 닫고 부른다. '--' 뒤는 모두 이름으로만 본다('-'·'@'로 시작하는 이름도)."""
    pw = password or _DUMMY_PW
    if '"' in pw:
        raise OSError('따옴표(")가 든 암호는 7-Zip에 넘길 수 없어요')
    args = [cmd, *switches, "-sccUTF-8", f"-p{pw}", "--", arc, *names]
    try:
        if os.name == "nt":
            line = f'"{seven}" ' + " ".join(_arg7(a) for a in args)
            return subprocess.run(line, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
                                  creationflags=_NO_WINDOW, check=False)
        return subprocess.run([seven, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
                              check=False)
    except subprocess.TimeoutExpired:
        # 오류 글에 명령줄(암호가 든)이 남지 않게 새 오류로 바꾼다
        raise OSError("7-Zip이 너무 오래 걸려서 멈췄어요") from None


def _seven_entries(path: str, seven: str, password: str | None = None) -> tuple[list[tuple], str]:
    cp = _run7(seven, "l", ["-slt"], path, [], password, 120)
    text = cp.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    out: list[tuple] = []
    body = text.split("\n----------\n", 1)
    if len(body) == 2:
        for block in re.split(r"\n\s*\n", body[1]):
            info: dict[str, str] = {}
            for line in block.splitlines():
                if " = " in line:
                    k, v = line.split(" = ", 1)
                    info[k.strip()] = v.strip()
            if "Path" not in info:
                continue
            is_dir = info.get("Folder") == "+" or info.get("Attributes", "").startswith("D")
            try:
                size = int(info.get("Size") or 0)
            except ValueError:
                size = 0
            mt = 0.0
            m = info.get("Modified", "")
            if m:
                try:
                    mt = time.mktime(time.strptime(m[:19], "%Y-%m-%d %H:%M:%S"))
                except (ValueError, OverflowError):
                    mt = 0.0
            out.append((info["Path"].replace("\\", "/"), is_dir, size, mt, info.get("Encrypted") == "+"))
            if len(out) >= LIMIT:
                break
    if cp.returncode != 0 and not out:
        if _PW_FAIL.search(cp.stdout[-4000:] + cp.stderr[-4000:]):
            raise NeedPassword(wrong=bool(password))
        raise OSError("목록을 읽지 못했어요 (손상됐을 수 있어요)")
    return out, "7-Zip"


def seven_zip() -> str | None:
    from bangju.core import gamelib

    return gamelib.seven_zip()


# ---------- 나무 모양으로 ----------
def read(path: str, password: str | None = None) -> Listing:
    """압축파일 안 목록을 폴더별로. 실패하면 note에 이유. password가 없으면 넣어 둔 암호를 쓴다."""
    low = path.lower()
    pw = password if password is not None else password_for(path)
    try:
        if low.endswith(ZIP_EXT):
            raw, enc = _zip_entries(path)
        else:
            seven = seven_zip()
            if not seven:
                return Listing(note="7-Zip이 없어서 이 압축파일 안은 못 봐요 (zip은 7-Zip 없이도 돼요)")
            raw, enc = _seven_entries(path, seven, pw)
    except NeedPassword as e:
        return Listing(note="🔒 암호가 맞지 않아요" if e.wrong else
                       "🔒 암호가 걸려 있어서, 암호를 넣어야 안이 보여요",
                       need_password=True, wrong_password=e.wrong)
    except (OSError, zipfile.BadZipFile, subprocess.TimeoutExpired, RuntimeError) as e:
        return Listing(note=f"열 수 없어요 ({e})")
    return build(raw, enc)


def build(raw: list[tuple], encoding: str = "") -> Listing:
    """raw: (이름, 폴더인지, 크기, 시각[, 암호 걸림]) 목록."""
    lst = Listing(encoding=encoding)
    dirs: dict[str, Entry] = {}
    files: dict[str, list[Entry]] = {}

    def ensure_dir(inner: str):
        if not inner or inner in dirs:
            return
        parent, _, name = inner.rpartition("/")
        ensure_dir(parent)
        dirs[inner] = Entry(name, inner, True)

    for t in raw:
        name, is_dir, size, mt = t[:4]
        locked = len(t) > 4 and bool(t[4])
        inner = name.replace("\\", "/").strip("/")
        if not inner or inner.startswith("../") or "/../" in inner:
            continue
        if is_dir:
            ensure_dir(inner)
            if mt:
                dirs[inner].mtime = max(dirs[inner].mtime, mt)
            continue
        parent, _, base = inner.rpartition("/")
        ensure_dir(parent)
        files.setdefault(parent, []).append(Entry(base, inner, False, size, mt, raw=name, encrypted=locked))
        lst.total_files += 1
        lst.encrypted += locked
        lst.total_size += size
        # 위 폴더들에 크기·개수 더하기
        p = parent
        while p:
            d = dirs[p]
            d.size += size
            d.files += 1
            d.mtime = max(d.mtime, mt)
            p = p.rpartition("/")[0]
    kids: dict[str, list[Entry]] = {}
    for inner, d in dirs.items():
        kids.setdefault(inner.rpartition("/")[0], []).append(d)
    for parent, fl in files.items():
        kids.setdefault(parent, []).extend(fl)
    for k in kids:
        kids[k].sort(key=lambda e: (not e.is_dir, e.name.casefold()))
    lst.children = kids
    if len(raw) >= LIMIT:
        lst.note = f"항목이 너무 많아서 앞의 {LIMIT:,}개만 봐요"
    return lst


# ---------- 하나만 꺼내기 (1.1.5) ----------
# 꺼내 연 것은 임시 폴더(%TEMP%\Bangju-압축-미리보기)에 둔다. 1.1.7부터: 방주를 닫을 때, 그리고 30분 지난 것은
# 10분마다·켤 때 지운다. 다른 프로그램이 열고 있거나(지워지지 않음) 사용자가 고친 것은 남긴다.
# 썸네일·꺼내기 중간 작업은 %TEMP%\Bangju-임시 안에서 하고 끝나면 바로 지운다(꺼지거나 멈춰 남은 것은 1시간 뒤).
PREVIEW_DIR = "Bangju-압축-미리보기"
WORK_DIR = "Bangju-임시"
MARK = ".bangju-extracted"
OLD_WORK_PREFIXES = ("bangju-thumb-", "bangju-x-")  # 1.1.5~1.1.6은 %TEMP% 바로 아래에 만들었다


def preview_root() -> str:
    import tempfile

    return os.path.join(tempfile.gettempdir(), PREVIEW_DIR)


def work_root() -> str:
    import tempfile

    return os.path.join(tempfile.gettempdir(), WORK_DIR)


def make_work_dir(prefix: str) -> str:
    """썸네일·꺼내기에 잠깐 쓰는 폴더 (끝나면 remove_tree로 지운다)."""
    import tempfile

    os.makedirs(work_root(), exist_ok=True)
    return tempfile.mkdtemp(prefix=f"{prefix}-", dir=work_root())


def remove_tree(path: str, tries: int = 3) -> bool:
    """방주가 만든 임시 폴더를 지운다. 읽기 전용이면 풀고, 백신 검사 등으로 잠깐 잠겨 있으면 조금 기다렸다 다시."""
    import shutil
    import stat

    def writable(func, p, _exc):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass

    lp = winfs.long_path(path)
    for i in range(max(1, tries)):
        try:
            shutil.rmtree(lp, onexc=writable)
        except TypeError:  # Python 3.11 이하
            shutil.rmtree(lp, onerror=writable)
        except OSError:
            pass
        if not os.path.exists(lp):
            return True
        if i + 1 < tries:
            time.sleep(0.2 * (i + 1))
    return False


def _zip_open(arc: str, enc: str) -> zipfile.ZipFile:
    lp = winfs.long_path(arc)
    if enc in ("cp949", "cp932"):
        return zipfile.ZipFile(lp, metadata_encoding=enc)
    if enc == "utf-8":
        try:
            return zipfile.ZipFile(lp)
        except UnicodeDecodeError:
            return zipfile.ZipFile(lp, metadata_encoding="utf-8")
    return zipfile.ZipFile(lp)


def _pw_bytes(pw: str) -> list[bytes]:
    """zip 옛 암호(ZipCrypto)는 만든 프로그램에 따라 UTF-8·CP949·CP932로 적힌다."""
    out: list[bytes] = []
    for enc in ("utf-8", "cp949", "cp932"):
        try:
            b = pw.encode(enc)
        except UnicodeEncodeError:
            continue
        if b not in out:
            out.append(b)
    return out


def _seven_extract(seven: str, arc: str, raw: str, password: str | None, to_dir: str | None = None,
                   mcp: str | None = None, timeout: int = 3600):
    """7-Zip으로 하나 꺼내기. to_dir가 없으면 메모리로(bytes), 있으면 그 폴더에 꺼낸 파일 경로(없으면 None)."""
    sw = ["-spd"] + ([f"-mcp={mcp}"] if mcp else [])
    if to_dir is None:
        cp = _run7(seven, "e", ["-so", *sw], arc, [raw], password, timeout)
    else:
        cp = _run7(seven, "e", ["-y", f"-o{to_dir}", *sw], arc, [raw], password, timeout)
    if cp.returncode != 0:
        if _PW_FAIL.search(cp.stderr[-4000:] + (b"" if to_dir is None else cp.stdout[-4000:])):
            raise NeedPassword(wrong=bool(password))
        raise OSError("꺼내지 못했어요 (손상됐을 수 있어요)")
    if to_dir is None:
        return cp.stdout
    got = [os.path.join(to_dir, f) for f in os.listdir(to_dir)]
    return got[0] if got else None


def _zip_locked(arc: str, raw: str, enc: str, password: str | None, to_dir: str | None = None):
    """암호가 걸린 zip 안 파일 하나 (to_dir가 없으면 bytes, 있으면 꺼낸 파일 경로)."""
    if not password:
        raise NeedPassword()
    seven = seven_zip()
    if seven:
        try:
            got = _seven_extract(seven, arc, raw, password, to_dir, _ZIP_CP.get(enc))
            if got:
                return got
        except NeedPassword:
            raise
        except OSError:
            pass  # 7-Zip이 이름을 다르게 읽었을 수 있다 → 아래 파이썬으로
    with _zip_open(arc, enc) as z:
        info = z.getinfo(raw)
        if info.compress_type == 99:
            raise OSError("7-Zip이 이 파일을 찾지 못했어요" if seven else
                          "AES 암호가 걸린 zip이라 7-Zip이 있어야 열 수 있어요")
        if to_dir is None and info.file_size == 0:
            return b""
        import shutil
        import zlib

        name = winfs.safe_component(raw.rstrip("/").rpartition("/")[2] or "file")
        for b in _pw_bytes(password):
            out = os.path.join(to_dir, name) if to_dir else ""
            try:
                with z.open(info, pwd=b) as src:  # 파이썬은 느리다 (1MB에 1초쯤)
                    if to_dir is None:
                        return src.read()  # 끝에서 CRC로 암호가 맞았는지 한 번 더 본다
                    with open(winfs.long_path(out), "wb") as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
                return out
            except (RuntimeError, zipfile.BadZipFile, zlib.error, EOFError):
                if out and os.path.exists(out):
                    os.remove(out)
                continue
    raise NeedPassword(wrong=True)


def read_member(arc: str, raw: str, enc: str, limit: int = 64 * 1024 * 1024, password: str | None = None) -> bytes:
    """압축 안 파일 하나를 메모리로 (썸네일용). limit보다 크면 OSError. 암호가 필요하면 NeedPassword."""
    pw = password if password is not None else password_for(arc)
    if arc.lower().endswith(ZIP_EXT):
        with _zip_open(arc, enc) as z:
            info = z.getinfo(raw)
            if info.file_size > limit:
                raise OSError("파일이 너무 커요")
            if not info.flag_bits & 0x1:
                return z.read(info)
        return _zip_locked(arc, raw, enc, pw)
    seven = seven_zip()
    if not seven:
        raise OSError("7-Zip이 없어요")
    data = _seven_extract(seven, arc, raw, pw, timeout=120)
    if not data:
        raise OSError("꺼내지 못했어요")
    if len(data) > limit:
        raise OSError("파일이 너무 커요")
    return data


def extract_member(arc: str, raw: str, enc: str, dest_dir: str, password: str | None = None) -> str:
    """압축 안 파일 하나를 dest_dir에 꺼낸다 (안쪽 폴더 구조 없이 이름만). 꺼낸 파일 경로를 돌려준다."""
    pw = password if password is not None else password_for(arc)
    os.makedirs(dest_dir, exist_ok=True)
    name = winfs.safe_component(raw.replace("\\", "/").rstrip("/").rpartition("/")[2] or "file")
    out = os.path.join(dest_dir, name)
    is_zip = arc.lower().endswith(ZIP_EXT)
    if is_zip:
        import shutil

        with _zip_open(arc, enc) as z:
            info = z.getinfo(raw)
            if not info.flag_bits & 0x1:
                with z.open(info) as src, open(winfs.long_path(out), "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                return out
    else:
        seven = seven_zip()
        if not seven:
            raise OSError("7-Zip이 없어서 꺼내지 못했어요")
    import tempfile

    tmp = tempfile.mkdtemp(prefix=".bangju-x-", dir=dest_dir)
    try:
        got = _zip_locked(arc, raw, enc, pw, tmp) if is_zip else _seven_extract(seven, arc, raw, pw, tmp)
        if not got:
            raise OSError("꺼내지 못했어요")
        os.replace(got, out)
    finally:
        remove_tree(tmp)  # 방주가 만든 임시 폴더
    return out


def extract_for_preview(arc: str, raw: str, enc: str, locked: bool = False) -> str:
    """미리 보기(열기)용으로 임시 폴더에 꺼낸다. 같은 것을 다시 열면 이미 꺼낸 것을 쓴다.
    locked: 암호가 걸린 파일이었는지 표시해 둔다 (1.1.6). 정리는 clean_temp (1.1.7)."""
    import json

    import xxhash

    st = os.stat(winfs.long_path(arc))
    key = xxhash.xxh3_64_hexdigest(f"{os.path.abspath(arc)}|{st.st_size}|{st.st_mtime_ns}|{raw}".encode("utf-8"))
    d = os.path.join(preview_root(), key)
    mark = os.path.join(d, MARK)
    if os.path.exists(mark):
        try:
            with open(mark, encoding="utf-8") as f:
                info = json.load(f)
            p = os.path.join(d, info["name"])
            if os.path.exists(p):
                return p
        except (OSError, ValueError, KeyError):
            pass
    out = extract_member(arc, raw, enc, d)
    with open(mark, "w", encoding="utf-8") as f:
        st = os.stat(out)
        json.dump({"name": os.path.basename(out), "mtime_ns": st.st_mtime_ns, "size": st.st_size, "from": arc,
                   "member": raw, "locked": bool(locked)}, f, ensure_ascii=False)
    return out


@dataclass
class TempStats:
    """압축에서 꺼낸 임시 사본 정리 결과 (1.1.7)."""

    removed: int = 0  # 지운 사본
    removed_bytes: int = 0
    edited: int = 0  # 사용자가 고쳐서 남긴 것
    busy: int = 0  # 다른 프로그램이 열고 있어 못 지움 (다음에 다시)
    young: int = 0  # 아직 기다리는 것
    kept_bytes: int = 0
    leftovers: int = 0  # 꺼내다 만 것·작업 폴더를 지운 수


def _edited(p: str, info: dict) -> bool:
    """꺼낸 뒤 고쳐 저장했는지. 수정 시각이나(1.1.7) 크기가 꺼낼 때와 다르면 고친 것.
    윈도우는 시각이 몇 ms 단위로만 바뀌어서, 꺼내자마자 고치면 시각이 같을 수 있다 → 크기도 본다."""
    st = os.stat(p)
    if st.st_mtime_ns != info.get("mtime_ns"):
        return True
    return "size" in info and st.st_size != info["size"]


def _newest_mtime(d: str) -> float:
    t = os.path.getmtime(d)
    for root, dirs, files in os.walk(d):
        for n in dirs + files:
            try:
                t = max(t, os.path.getmtime(os.path.join(root, n)))
            except OSError:
                pass
    return t


def _dir_size(d: str) -> int:
    n = 0
    for root, _dirs, files in os.walk(d):
        for f in files:
            try:
                n += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return n


def clean_temp(min_age: float = 1800.0, leftover_age: float = 3600.0, dry_run: bool = False) -> TempStats:
    """방주가 만든 임시 사본·작업 폴더를 지운다 (사용자 파일 아님).
    - 꺼내 연 사본: 꺼낸 지 min_age초 넘었고, 고치지 않았고, 다른 프로그램이 열고 있지 않은 것.
      (고쳐 저장했거나 그 폴더에 다른 것을 넣었으면 남긴다.)
    - 꺼내다 만 것(표시 파일이 없음)·작업 폴더: leftover_age초 동안 안 바뀐 것.
    dry_run이면 세기만 한다."""
    import json

    now = time.time()
    st = TempStats()
    root = preview_root()
    names = os.listdir(root) if os.path.isdir(root) else []
    for name in names:
        d = os.path.join(root, name)
        mark = os.path.join(d, MARK)
        try:
            if not os.path.isdir(d):
                continue
            if not os.path.isfile(mark):  # 꺼내다 만 것 (실패·방주가 꺼짐)
                if now - _newest_mtime(d) >= leftover_age:
                    if dry_run or remove_tree(d):
                        st.leftovers += 1
                continue
            with open(mark, encoding="utf-8") as f:
                info = json.load(f)
            p = os.path.join(d, info["name"])
            size = os.path.getsize(p) if os.path.exists(p) else 0
            if os.path.exists(p) and _edited(p, info):
                st.edited += 1  # 꺼낸 뒤 사용자가 고쳐 저장함 → 그대로 둔다
                st.kept_bytes += size
                continue
            others = [x for x in os.listdir(d) if x not in (MARK, info["name"]) and not x.startswith(".bangju-x-")]
            if others:
                st.edited += 1  # 그 폴더에 다른 것을 저장해 둠 → 그대로 둔다
                st.kept_bytes += size + sum(os.path.getsize(os.path.join(d, x)) for x in others
                                            if os.path.isfile(os.path.join(d, x)))
                continue
            if now - os.path.getmtime(mark) < min_age:
                st.young += 1
                st.kept_bytes += size
                continue
            if dry_run:
                st.removed += 1
                st.removed_bytes += size
                continue
            if os.path.exists(p):
                try:
                    os.remove(winfs.long_path(p))
                except OSError:
                    try:  # 읽기 전용으로 꺼내졌으면 풀고 한 번 더
                        import stat

                        os.chmod(winfs.long_path(p), stat.S_IWRITE)
                        os.remove(winfs.long_path(p))
                    except OSError:
                        st.busy += 1  # 다른 프로그램이 열고 있음 → 다음에
                        st.kept_bytes += size
                        continue
            remove_tree(d)
            st.removed += 1
            st.removed_bytes += size
        except (OSError, ValueError, KeyError):
            continue
    # 썸네일·꺼내기 작업 폴더 (끝나면 바로 지우지만, 방주가 그 사이에 꺼지면 남는다)
    import tempfile

    for base, prefixes in ((work_root(), None), (tempfile.gettempdir(), OLD_WORK_PREFIXES)):
        try:
            entries = os.listdir(base) if os.path.isdir(base) else []
        except OSError:
            continue
        for name in entries:
            if prefixes and not name.startswith(prefixes):
                continue
            d = os.path.join(base, name)
            try:
                if os.path.isdir(d) and now - _newest_mtime(d) >= leftover_age:
                    if dry_run or remove_tree(d):
                        st.leftovers += 1
            except OSError:
                continue
    return st


def temp_usage() -> tuple[int, int, int]:
    """(꺼내 연 사본 수, 임시로 쓰는 전체 크기, 사용자가 고쳐서 남긴 것 수) — 설정 창에 보여 줄 것."""
    copies = edited = 0
    total = 0
    root = preview_root()
    if os.path.isdir(root):
        for name in os.listdir(root):
            d = os.path.join(root, name)
            if not os.path.isdir(d):
                continue
            total += _dir_size(d)
            if os.path.isfile(os.path.join(d, MARK)):
                copies += 1
    if os.path.isdir(work_root()):
        total += _dir_size(work_root())
    edited = clean_temp(dry_run=True, min_age=0).edited
    return copies, total, edited


def clean_previews(min_age: float = 1800.0) -> int:
    """예전 이름 (지운 사본 수)."""
    return clean_temp(min_age).removed
