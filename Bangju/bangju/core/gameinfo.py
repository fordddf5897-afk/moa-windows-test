"""인터넷에서 게임 정보 찾기 (1.6.0, 사용자 결정 12-22): 원래 제목·만든 곳·장르·나온 날·표지.

방주에서 인터넷에 나가는 일은 이것과 'AI 설명' 둘뿐이고, 둘 다 사용자가 켜야만 한다.
- 켜고 [정보 찾기]를 누를 때만 묻는다. 저절로 묻지 않는다.
- 나가는 것은 작품 번호나 제목뿐이다. 폴더 경로·파일 목록·사용자 이름은 보내지 않는다.
- 묻는 곳은 HOSTS 에 적힌 사이트뿐이다 (다른 곳으로 넘기는 답도 따라가지 않는다). 받는 것은 글(JSON)과 표지 그림뿐이고,
  그림은 앞머리를 확인하고 저장한다. 실행 파일은 받지 않는다.
- 천천히 묻는다 (GAP). 사이트가 막으면(403·429 등) 그 사이트는 그만두고 까닭을 알린다 — 브라우저인 척하거나 돌아가지 않는다.
- 한 번 받은 작품은 기억해서 다시 묻지 않는다.

찾는 순서: 작품 번호(DLsite → VNDB) → Steam 번호 → 제목(일본어·영어·한국어로 DLsite·Steam·VNDB) → 후보에서 사람이 고르기.
표준 라이브러리(urllib)만 쓴다.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from typing import Callable

from bangju.core import jsonfile, winfs

VERSION = 1
HOSTS = ("www.dlsite.com", "img.dlsite.jp", "api.vndb.org", "t.vndb.org", "store.steampowered.com",
         "steamstatic.com")  # 끝이 이 이름인 곳만
SITE_NAME = {"dlsite": "DLsite", "steam": "Steam", "vndb": "VNDB", "own": "직접 고름"}
GAP = {"www.dlsite.com": 2.0, "store.steampowered.com": 2.0, "api.vndb.org": 1.6}  # 초. 그림은 0.4초
MAX_JSON = 6 * 1024 * 1024
MAX_IMAGE = 8 * 1024 * 1024
SURE, MAYBE, PERSON = "number", "title", "person"  # 번호로 찾음 · 제목으로 찾음(아마) · 사람이 고름

CODE = re.compile(r"(?<![A-Za-z0-9])((?:RJ|VJ|RE)\d{6,8})(?!\d)", re.I)
_STEAM_DIR = re.compile(r"\[(\d{5,8})\]")
_LOCK = threading.RLock()


class SiteBlocked(Exception):
    """이 물음에 답을 못 받았다 (사이트가 막았거나, 잠깐 안 됨). 막은 사이트는 이번에 그만 묻는다."""

    def __init__(self, site: str, why: str):
        super().__init__(why)
        self.site, self.why = site, why


class Offline(Exception):
    """인터넷에 나갈 수 없다."""


# ---------------------------------------------------------------- 저장 (%APPDATA%\Bangju\game_info.json, covers\)
def _path() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / "game_info.json")


def covers_dir() -> str:
    from bangju.paths import app_data_dir

    d = str(app_data_dir() / "covers")
    os.makedirs(d, exist_ok=True)
    return d


def load(strict: bool = False) -> dict:
    """{"options": {on, adult, cover}, "works": {"dlsite:RJ…": 작품}, "links": {폴더: {work, sure}}, "tries": {폴더: {…}}}"""
    d = jsonfile.read(_path()) if strict else jsonfile.peek(_path())
    if d.get("version") != VERSION:
        d = {}
    out = {"version": VERSION, "options": {"on": False, "adult": False, "cover": True, "folder": False}, "works": {}, "links": {}, "tries": {}}
    for k in ("options", "works", "links", "tries"):
        if isinstance(d.get(k), dict):
            out[k].update(d[k])
    return out


def update(fn: Callable[[dict], None]) -> dict:
    """읽어서 고치고 저장 (방주 창과 모아 주문이 같이 고쳐도 서로 지우지 않게 한 번에)."""
    with _LOCK:
        d = load(strict=True)  # 못 읽었는데 빈 것으로 덮어쓰지 않게
        fn(d)
        jsonfile.write(_path(), d)
        return d


def options() -> dict:
    return load()["options"]


def set_options(**kw) -> dict:
    def f(d):
        d["options"].update({k: bool(v) for k, v in kw.items() if k in ("on", "adult", "cover", "folder") and v is not None})
    return update(f)["options"]


def key_of(path: str) -> str:
    return winfs.norm(path)


def view(d: dict, path: str) -> dict | None:
    """이 게임에 이어진 작품 정보 (없으면 None). cover 는 전체 경로."""
    ln = d["links"].get(key_of(path))
    w = d["works"].get(ln.get("work", "")) if ln else None
    if not w:
        return None
    cover = ln.get("cover") or w.get("cover") or ""
    full = os.path.join(covers_dir(), os.path.basename(cover)) if cover else ""
    return {**{k: v for k, v in w.items() if k not in ("cover_url", "got")}, "sure": ln.get("sure", MAYBE), "when": ln.get("when", ""),
            "site_name": SITE_NAME.get(w.get("site", ""), w.get("site", "")),
            "cover": full if full and os.path.isfile(full) else ""}


def state(d: dict, path: str) -> str:
    """found 번호로 찾았거나 사람이 고름 · maybe 제목으로 찾음 · pick 후보 있음 · none 못 찾음 · "" 아직 안 찾아봄."""
    ln = d["links"].get(key_of(path))
    if ln and ln.get("work") in d["works"]:
        return "maybe" if ln.get("sure") == MAYBE else "found"
    t = d["tries"].get(key_of(path))
    if not t:
        return ""
    return "pick" if t.get("candidates") else "none"


def log_of(d: dict, path: str) -> dict:
    """찾은 기록 (1.7.0): 언제, 어디에 무엇이라고 물어봤는지. 1.6.0 때 찾은 것은 물어본 말이 없다."""
    k = key_of(path)
    x = d["links"].get(k) or d["tries"].get(k) or {}
    return {"when": x.get("when", ""), "asked": [str(a) for a in x.get("asked", [])][:20]}


# ---------------------------------------------------------------- 제목 다듬기
_BRACKET = re.compile(r"\[[^\]]*\]|\([^)]*\)|【[^】]*】|（[^）]*）|〔[^〕]*〕")
_NOISE = re.compile(
    r"(?i)\b(?:ver|version|v)\.?\s*\d[\w.]*|\bver\b|(?:최종|완전|무설치|통합)?\s*(?:한글화?|한국어|한패|번역|완역|자막|기계번역|AI번역)"
    r"(?:\s*(?:판|패치|버전|본|완료|적용))*|노모(?:자이크)?(?:\s*패치)?|무설치|체험판|製品版|体験版|DL版|ダウンロード版|\bDLsite\b|\bSteam\b"
    r"|\b(?:uncensored|portable|win(?:dows)?(?:32|64)?|x64|x86|pc)\b")
_VER = re.compile(r"(?<!\w)\d+(?:\.\d+)+[a-z]?(?!\w)")
_GENERIC = {"game", "play", "nw", "rpg_rt", "rpgrt", "launcher", "start", "main", "app", "index", "player", "run", "setup",
            "config", "data", "www", "bin", "win", "win64", "build", "windowsplayer", "unity", "exe", "krkr", "tvpwin32",
            "siglusengine", "nscripter", "renpy", "electron", "new folder", "새 폴더", "게임", "본편", "release", "unknown"}


def clean_title(s: str) -> str:
    """폴더·파일 이름에서 번호·버전·'한글판' 같은 말을 빼고 제목만."""
    s = re.sub(r"_+", " ", unicodedata.normalize("NFKC", s or ""))
    s = CODE.sub(" ", s)
    inner = _BRACKET.sub(" ", s)
    s = inner if re.search(r"\w", inner) else re.sub(r"[\[\]()【】]", " ", s)
    s = _VER.sub(" ", _NOISE.sub(" ", s))
    s = re.sub(r"\s+", " ", s).strip(" -–—~.,·+&!@#$%^=")
    return s


def lang_of(s: str) -> str:
    if re.search(r"[가-힣]", s):
        return "ko"
    if re.search(r"[ぁ-ゖァ-ヺ一-鿿]", s):
        return "ja"
    return "en" if re.search(r"[A-Za-z]{2}", s) else ""


def _words(s: str) -> str:
    """영어 낱말이 붙어 있으면 띄운다 (MyGreatGame → My Great Game)."""
    if " " not in s and re.fullmatch(r"[A-Za-z0-9'_-]+", s):
        s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return s.replace("-", " ").replace("_", " ").strip()


def titles_for(rec: dict) -> dict[str, list[str]]:
    """게임에 남아 있는 제목 후보 {ja: […], en: […], ko: […]}. 파일 이름과 유니티 app.info 만 읽는다."""
    raw = [rec.get("name", ""), rec.get("folder", "")]
    path = rec.get("path", "")
    parent = os.path.basename(os.path.dirname(path.rstrip("\\/"))) if path else ""
    if CODE.search(parent):
        raw.append(parent)
    exe = os.path.splitext(re.split(r"[\\/]", rec.get("exe", ""))[-1])[0]
    raw.append(_words(exe))
    if path and exe:
        try:
            with open(winfs.long_path(os.path.join(path, exe + "_Data", "app.info")), encoding="utf-8") as f:
                lines = f.read(2000).splitlines()
            if len(lines) > 1:
                raw.insert(0, _words(lines[1].strip()))
        except (OSError, UnicodeDecodeError):
            pass
    got: list[str] = [clean_title(s) for s in raw]
    # 1.7.0: 괄호 안의 원래 제목 '크리스타 (Christa)', 한글과 섞인 영어·일본어 제목도 후보로 (뒤 순서)
    for s in raw:
        for part in re.findall(r"[(（]([^()（）]{4,60})[)）]", s or ""):
            if lang_of(part) in ("en", "ja") and not _NOT_TITLE.search(part):
                got.append(clean_title(part))
    for t in list(got):
        if lang_of(t) == "ko":
            for m in re.findall(r"[A-Za-z][A-Za-z0-9'’&:!. ]{3,}|[ぁ-ゖァ-ヺー一-鿿・]{3,}", t):
                if not _NOT_TITLE.search(m):
                    got.append(m.strip(" .:&'"))
    best: dict[str, str] = {}
    for t in got:
        lang, k = lang_of(t), _key(t)
        if lang == "en":
            t = _words(t) if " " not in t else t
        if not lang or len(k) < (4 if lang == "en" else 2) or t.lower() in _GENERIC:
            continue
        # 같은 제목이면 띄어 쓴 쪽으로 묻는다 (CampWithMom 보다 Camp With Mom 이 잘 찾아진다)
        if k not in best or t.count(" ") > best[k].count(" "):
            best[k] = t
    out: dict[str, list[str]] = {"ja": [], "en": [], "ko": []}
    for t in best.values():
        out[lang_of(t)].append(t[:80])
    return out


_NOT_TITLE = re.compile(r"(?i)\b(?:patch(?:ed)?|version|english|korean|japanese|uncensored|update|mod|build|steam|final|remaster(?:ed)?|"
                        r"dlc|ver|beta|demo|full|crack)\b|\d{2,4}[.\-/]\d{1,2}|^[\d.\s]+$")
_SIDE = re.compile(r"(?i)\b(?:demo|soundtrack|ost|art\s?book|artbook|wallpapers?|prologue)\b|体験版|サウンドトラック")


def _key(s: str) -> str:
    s = re.sub(r"\s*&\s*", " and ", unicodedata.normalize("NFKC", s or "").lower())
    return "".join(ch for ch in s if ch.isalnum())


def similarity(a: str, b: str) -> float:
    """제목이 얼마나 같은지 0~1. 뒤에 붙은 번호(2편 등)가 다르면 같은 작품으로 보지 않는다."""
    x, y = _key(a), _key(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    r = difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()
    short, long_ = sorted((x, y), key=len)
    if len(short) >= 6 and short in long_:
        r = max(r, 0.86)
    if re.findall(r"\d+", x) != re.findall(r"\d+", y):
        r = min(r, 0.8)
    return round(r, 3)


def code_of(rec: dict) -> str:
    """작품 번호: 게임 폴더 이름 → 위 폴더 이름(3칸까지) 순서로 가장 가까운 것."""
    path = rec.get("path", "").replace("/", "\\").rstrip("\\")
    for part in reversed(path.split("\\")[-4:]):
        m = CODE.search(part)
        if m:
            return m.group(1).upper()
    m = CODE.search(rec.get("name", ""))
    return m.group(1).upper() if m else ""


def steam_of(rec: dict) -> str:
    if str(rec.get("steam_appid") or "").isdigit():
        return str(rec["steam_appid"])
    m = _STEAM_DIR.search(rec.get("folder", "") or os.path.basename(rec.get("path", "").rstrip("\\/")))
    return m.group(1) if m else ""


def parse_ref(text: str) -> tuple[str, str] | None:
    """사람이 붙여 넣은 번호나 주소 → (사이트, 번호)."""
    t = (text or "").strip()
    m = re.search(r"store\.steampowered\.com/(?:agecheck/)?app/(\d+)", t)
    if m:
        return "steam", m.group(1)
    m = re.search(r"vndb\.org/(v\d+)", t) or re.fullmatch(r"(v\d+)", t)
    if m:
        return "vndb", m.group(1)
    m = CODE.search(t)
    if m:
        return "dlsite", m.group(1).upper()
    return ("steam", t) if re.fullmatch(r"\d{4,8}", t) else None


def web_searches(rec: dict) -> list[dict]:
    """브라우저로 여는 검색 (한국어·일본어·영어). 방주는 검색 결과의 내용을 읽지 않는다 — 주소만 연다."""
    t = titles_for(rec)
    any_title = (t["ko"] or t["ja"] or t["en"] or [clean_title(rec.get("name", "")) or rec.get("folder", "")])[0]
    code = code_of(rec)
    out = []
    for lang, label, hl, tail in (("ko", "한국어", "ko", "게임"), ("ja", "일본어", "ja", "ゲーム"), ("en", "영어", "en", "game")):
        q = (t[lang][0] if t[lang] else any_title) + " " + tail
        if code:
            q = f"{code} {q}"
        out.append({"lang": lang, "label": label,
                    "url": "https://www.google.com/search?" + urllib.parse.urlencode({"q": q, "hl": hl})})
    return out


# ---------------------------------------------------------------- 묻기
def _allowed(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in HOSTS)


class _OnlyHosts(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise urllib.error.HTTPError(newurl, 403, "모르는 곳으로 넘기려고 해서 멈췄어요", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, data: bytes | None, headers: dict, limit: int) -> tuple[bytes, str]:
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.build_opener(_OnlyHosts()).open(req, timeout=20) as r:
        body = r.read(limit + 1)
        if len(body) > limit:
            raise ValueError("답이 너무 커요")
        return body, r.headers.get("Content-Type", "")


class Client:
    """사이트에 천천히 묻는 창구. opener 는 시험에서 가짜로 바꾼다."""

    def __init__(self, *, adult: bool = False, opener=None, sleep=None, cancel: Callable[[], bool] = lambda: False):
        self.adult = adult
        self.opener = opener or _open
        self.sleep = sleep or time.sleep
        self.cancel = cancel
        self.last: dict[str, float] = {}
        self.blocked: dict[str, str] = {}  # 사이트(또는 'dlsite/search' 처럼 그 일부) → 까닭
        self.asked = 0
        self.missed = 0  # 답을 못 받은 물음 수 — 그 게임은 '못 찾음'으로 적지 않고 다음에 다시
        self._bad: dict[str, int] = {}  # 잇달아 실패한 횟수
        self._net = 0

    def _fail(self, part: str, why: str, limit: int) -> SiteBlocked:
        """잇달아 limit 번 실패하면 이번에는 그만 묻는다."""
        self.missed += 1
        self._bad[part] = self._bad.get(part, 0) + 1
        msg = f"{SITE_NAME[part.split('/')[0]]}: {why}"
        if self._bad[part] >= limit:
            self.blocked[part] = msg
        return SiteBlocked(part, msg)

    def _wait(self, host: str) -> None:
        gap = GAP.get(host, 0.4)
        left = self.last.get(host, -1e9) + gap - time.monotonic()
        while left > 0 and not self.cancel():
            self.sleep(min(left, 0.25))
            left = self.last[host] + gap - time.monotonic()
        self.last[host] = time.monotonic()

    def get(self, part: str, url: str, *, body: dict | None = None, limit: int = MAX_JSON) -> tuple[bytes, str]:
        """part: 'dlsite', 'dlsite/search'(제목 찾기), 'dlsite/img'(표지) — 하나가 막혀도 나머지는 묻는다."""
        site = part.split("/")[0]
        for k in (site, part):
            if k in self.blocked:
                self.missed += 1
                raise SiteBlocked(k, self.blocked[k])
        if not _allowed(url):
            raise ValueError(f"묻지 않기로 한 곳이에요: {url}")
        from bangju import VERSION as APP

        headers = {"User-Agent": f"Bangju/{APP} (personal game library)", "Accept-Language": "ko,ja;q=0.8,en;q=0.6"}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if site == "dlsite" and self.adult:
            headers["Cookie"] = "adultchecked=1"  # 설정에서 '19세 이상이에요'에 체크한 사람만
        self._wait((urllib.parse.urlsplit(url).hostname or "").lower())
        self.asked += 1
        try:
            got = self.opener(url, data, headers, limit)
        except urllib.error.HTTPError as e:
            self._net = 0
            if e.code in (400, 404, 410):
                return b"", ""  # 그런 작품이 없음
            if e.code in (401, 403, 429, 451):
                raise self._fail(part, ("너무 많이 물어서 잠깐 막혔어요" if e.code == 429 else "사이트가 막았어요")
                                 + f" ({e.code})", 1) from None
            raise self._fail(part, f"사이트가 답을 못 했어요 ({e.code})", 3) from None
        except OSError as e:  # URLError·TimeoutError·ConnectionError·인증서 오류
            self._net += 1
            why = f"연결하지 못했어요 ({getattr(e, 'reason', e)})"
            if self._net >= 2:  # 다른 사이트까지 잇달아 안 되면 인터넷이 안 되는 것
                raise Offline(f"{SITE_NAME[site]}에 {why}") from None
            raise self._fail(part, why, 2) from None
        self._net = 0
        return got

    def json(self, part: str, url: str, body: dict | None = None):
        raw, _ct = self.get(part, url, body=body)
        if not raw:
            return None
        try:
            d = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            _keep_odd(part, url, raw)
            raise self._fail(part, "답의 모양이 예상과 달라요", 2) from None
        self._bad.pop(part, None)
        return d


def _keep_odd(site: str, url: str, raw: bytes) -> None:
    """알아보지 못한 답의 앞부분을 남긴다 (사이트가 바뀌었을 때 고칠 수 있게)."""
    from bangju.paths import app_data_dir

    try:
        with open(app_data_dir() / "game_info_odd.txt", "w", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {site} {url}\n{raw[:4000].decode('utf-8', 'replace')}\n")
    except OSError:
        pass


def _https(url: str) -> str:
    return "https:" + url if url.startswith("//") else url.replace("http://", "https://", 1)


def _strs(v, limit: int = 12) -> list[str]:
    out = []
    for x in v if isinstance(v, list) else []:
        s = x if isinstance(x, str) else (x.get("name") or x.get("description") or "") if isinstance(x, dict) else ""
        if isinstance(s, str) and s.strip() and s.strip() not in out:
            out.append(s.strip())
    return out[:limit]


# ----- DLsite
_AGE = {1: "all", 2: "15", 3: "18", "1": "all", "2": "15", "3": "18"}


def _dl(c: Client) -> str:
    """성인 작품을 받기로 했을 때만 성인 쪽(maniax), 아니면 모든 나이 쪽(home)."""
    return "https://www.dlsite.com/" + ("maniax" if c.adult else "home")


def dlsite_work(c: Client, code: str) -> dict | None:
    for no in dict.fromkeys((code, "RJ" + code[2:] if code.startswith("RE") else code)):
        d = c.json("dlsite", f"{_dl(c)}/api/=/product.json?"
                   + urllib.parse.urlencode({"workno": no, "locale": "ko_KR"}))
        if isinstance(d, dict):  # {"RJ…": {…}} 꼴로 올 때도 있다
            d = list(d.values())
        x = d[0] if isinstance(d, list) and d and isinstance(d[0], dict) else None
        if x and (x.get("work_name") or x.get("product_name")):
            break
    else:
        return None
    img = x.get("image_main") if isinstance(x.get("image_main"), dict) else {}
    thum = x.get("image_thum") if isinstance(x.get("image_thum"), dict) else {}
    site_id = x.get("site_id") if re.fullmatch(r"[a-z]{2,12}", str(x.get("site_id") or "")) else "maniax"
    genres = _strs(x.get("genres_replaced") or x.get("genres") or x.get("genre"))
    kind = str(x.get("work_type_string") or "")
    if kind and kind not in genres:
        genres.insert(0, kind)
    return {
        "site": "dlsite", "id": no, "title": str(x.get("work_name") or x.get("product_name")), "maker": str(x.get("maker_name") or ""),
        "genres": genres, "date": str(x.get("regist_date") or "")[:10], "age": _AGE.get(x.get("age_category"), ""),
        "url": f"https://www.dlsite.com/{site_id}/work/=/product_id/{no}.html",
        "cover_url": _https(str(img.get("url") or x.get("work_image") or thum.get("url") or "")),
    }


class _SearchList(HTMLParser):
    """DLsite 검색 결과 조각: 작품 번호·제목·만든 곳."""

    VOID = {"img", "br", "input", "hr", "meta", "link", "source", "wbr"}

    def __init__(self):
        super().__init__()
        self.items: list[dict] = []
        self.stack: list[tuple[str, str]] = []

    def _in(self, name: str) -> bool:
        return any(name in cls.split() for _t, cls in self.stack)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        no = a.get("data-product_id") or a.get("data-list_item_product_id") or ""
        if CODE.fullmatch(no) and not (self.items and self.items[-1]["id"] == no.upper()):
            self.items.append({"site": "dlsite", "id": no.upper(), "title": "", "maker": "", "date": ""})
        if tag not in self.VOID:
            self.stack.append((tag, a.get("class", "")))
        if tag == "a" and self.items and self._in("work_name") and a.get("title") and not self.items[-1]["title"]:
            self.items[-1]["title"] = a["title"].strip()

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        s = data.strip()
        if s and self.items and self._in("maker_name") and any(t == "a" for t, _c in self.stack) and not self.items[-1]["maker"]:
            self.items[-1]["maker"] = s


def dlsite_search(c: Client, q: str) -> list[dict]:
    kw = urllib.parse.quote(q, safe="")
    d = c.json("dlsite/search", f"{_dl(c)}/fsr/ajax/=/language/jp/keyword/{kw}"
                         "/work_type_category%5B0%5D/game/per_page/30")
    html = d.get("search_result") if isinstance(d, dict) else None
    if not isinstance(html, str):
        return []
    p = _SearchList()
    p.feed(html)
    out = [x for x in p.items if x["title"]]
    for x in out:
        x["url"] = f"{_dl(c)}/work/=/product_id/{x['id']}.html"
    return out


# ----- Steam
def steam_work(c: Client, appid: str) -> dict | None:
    d = c.json("steam", "https://store.steampowered.com/api/appdetails?"
               + urllib.parse.urlencode({"appids": appid, "l": "koreana", "cc": "kr"}))
    row = d.get(str(appid)) if isinstance(d, dict) else None
    x = row.get("data") if isinstance(row, dict) and row.get("success") else None
    if not isinstance(x, dict) or not x.get("name"):
        return None
    rel = x.get("release_date") if isinstance(x.get("release_date"), dict) else {}
    ids = (x.get("content_descriptors") or {}).get("ids") if isinstance(x.get("content_descriptors"), dict) else []
    try:
        age = int(str(x.get("required_age") or 0).rstrip("+") or 0)
    except ValueError:
        age = 0
    return {
        "site": "steam", "id": str(appid), "title": str(x["name"]), "maker": ", ".join(_strs(x.get("developers"), 3)),
        "genres": _strs(x.get("genres")), "date": _steam_date(str(rel.get("date") or "")),
        "age": "18" if age >= 18 or 3 in (ids or []) or 4 in (ids or []) else ("15" if age >= 15 else ""),
        "url": f"https://store.steampowered.com/app/{appid}/", "cover_url": _https(str(x.get("header_image") or "")),
    }


def _steam_date(s: str) -> str:
    m = re.search(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", s)
    if m:
        return f"{int(m[1]):04d}-{int(m[2]):02d}-{int(m[3]):02d}"
    m = re.search(r"(\d{4})", s)
    return m[1] if m else ""


def steam_search(c: Client, q: str, lang: str) -> list[dict]:
    d = c.json("steam/search", "https://store.steampowered.com/api/storesearch/?" + urllib.parse.urlencode(
        {"term": q, "l": {"ko": "koreana", "ja": "japanese"}.get(lang, "english"), "cc": "KR"}))
    out = []
    for x in d.get("items", []) if isinstance(d, dict) and isinstance(d.get("items"), list) else []:
        if isinstance(x, dict) and x.get("id") and x.get("name") and x.get("type", "app") == "app":
            out.append({"site": "steam", "id": str(x["id"]), "title": str(x["name"]), "maker": "", "date": "",
                        "url": f"https://store.steampowered.com/app/{x['id']}/"})
    return out


# ----- VNDB (공식 API https://api.vndb.org/kana)
_VN = ("title,alttitle,titles{lang,title,official},released,developers{name,original},"
       "tags{name,category,rating,spoiler},image{url,sexual,violence}")


def _vn(x: dict) -> dict:
    names = [t for t in x.get("titles") or [] if isinstance(t, dict) and t.get("title")]
    pick = {t.get("lang"): t["title"] for t in reversed(names)}
    title = x.get("alttitle") or pick.get("ja") or x.get("title") or ""
    img = x.get("image") if isinstance(x.get("image"), dict) else {}
    tags = [t for t in x.get("tags") or [] if isinstance(t, dict) and not t.get("spoiler") and t.get("category") != "ero"]
    tags.sort(key=lambda t: -(t.get("rating") or 0))
    devs = [d.get("original") or d.get("name") for d in x.get("developers") or [] if isinstance(d, dict)]
    return {
        "site": "vndb", "id": str(x.get("id") or ""), "title": str(title), "maker": ", ".join(d for d in devs[:3] if d),
        "genres": _strs(tags, 8), "date": str(x.get("released") or "")[:10], "age": "18" if (img.get("sexual") or 0) >= 1 else "",
        "url": f"https://vndb.org/{x.get('id')}", "cover_url": _https(str(img.get("url") or "")),
        "names": list(dict.fromkeys([str(x.get("title") or "")] + [t["title"] for t in names]))[:12],
    }


def _vndb(c: Client, what: str, filters, fields: str, **kw) -> list[dict]:
    d = c.json("vndb", f"https://api.vndb.org/kana/{what}", {"filters": filters, "fields": fields, "results": 8, **kw})
    return [x for x in d.get("results", []) if isinstance(x, dict)] if isinstance(d, dict) else []


def vndb_work(c: Client, vid: str) -> dict | None:
    r = _vndb(c, "vn", ["id", "=", vid], _VN)
    return _vn(r[0]) if r else None


def vndb_by_shop(c: Client, shop: str, no) -> dict | None:
    """다른 사이트 번호로: 그 번호로 파는 판(release)이 이어진 작품."""
    r = _vndb(c, "release", ["extlink", "=", [shop, no]], "id,vns{" + _VN + "}")
    vns = [v for x in r for v in x.get("vns") or [] if isinstance(v, dict)]
    return _vn(vns[0]) if vns else None


def vndb_search(c: Client, q: str) -> list[dict]:
    return [_vn(x) for x in _vndb(c, "vn", ["search", "=", q], _VN, sort="searchrank")]


def fetch_work(c: Client, site: str, no: str) -> dict | None:
    return {"dlsite": dlsite_work, "steam": steam_work, "vndb": vndb_work}[site](c, no)


# ----- 표지
_MAGIC = ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG\r\n\x1a\n", ".png"), (b"GIF8", ".gif"))


def image_ext(raw: bytes) -> str:
    """그림인지 앞머리로 확인 (확장자·Content-Type 은 믿지 않는다). 그림이 아니면 ''."""
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return next((ext for magic, ext in _MAGIC if raw.startswith(magic)), "")


def get_cover(c: Client, w: dict) -> str:
    """표지를 받아 covers 폴더에 두고 파일 이름을 돌려준다 (못 받으면 '')."""
    url = w.get("cover_url") or ""
    if not url or not _allowed(url):
        return ""
    raw, _ct = c.get(w["site"] + "/img", url, limit=MAX_IMAGE)
    ext = image_ext(raw)
    if not ext:
        return ""
    name = f"{w['site']}-{re.sub(r'[^A-Za-z0-9]', '', w['id'])}{ext}"
    tmp = os.path.join(covers_dir(), name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(raw)
    jsonfile.swap(tmp, os.path.join(covers_dir(), name))
    return name


# ---------------------------------------------------------------- 하나 찾기
@dataclass
class Found:
    work: dict | None = None
    sure: str = ""
    candidates: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)  # 1.7.0: 물어본 것 ('DLsite 번호 RJ…', 'Steam 제목 …')


GOOD = 0.92


def _rank(cands: list[dict], q: str) -> list[dict]:
    for x in cands:
        x["score"] = max([similarity(q, x["title"])] + [similarity(q, n) for n in x.get("names", [])])
    return cands


def search(c: Client, titles: dict[str, list[str]], limit: int = 3, asked: list[str] | None = None) -> list[dict]:
    """제목으로 찾기: 일본어·영어·한국어 제목을 저마다 맞는 사이트에. 닮은 순서로."""
    plan = []
    for lang, sites in (("ja", ("dlsite", "vndb")), ("en", ("steam", "vndb", "dlsite")), ("ko", ("steam", "dlsite", "vndb"))):
        for q in titles.get(lang, [])[:limit]:
            plan += [(site, q, lang) for site in sites]
    best: dict[tuple[str, str], dict] = {}
    for site, q, lang in plan:
        if c.cancel() or site in c.blocked or site + "/search" in c.blocked:
            continue
        if asked is not None:
            asked.append(f"{SITE_NAME[site]} 제목 '{q}'")
        try:
            got = {"dlsite": lambda: dlsite_search(c, q), "steam": lambda: steam_search(c, q, lang),
                   "vndb": lambda: vndb_search(c, q)}[site]()
        except SiteBlocked:
            continue
        for x in _rank(got[:20], q):
            if _SIDE.search(x["title"]) and not _SIDE.search(q):
                continue  # 데모·사운드트랙은 게임 자체가 아니다
            k = (x["site"], x["id"])
            if k not in best or best[k]["score"] < x["score"]:
                best[k] = x
        if any(x["score"] >= 1.0 for x in best.values()):
            break  # 똑같은 제목을 찾았다 — 더 묻지 않는다
    return sorted(best.values(), key=lambda x: -x["score"])


def find_one(c: Client, rec: dict, *, no: tuple[str, ...] = ()) -> Found:
    """게임 하나. no: 사람이 '아니에요' 한 작품들 — 다시 내밀지 않는다."""
    out = Found()

    def ok(w: dict | None) -> bool:
        return bool(w) and f"{w['site']}:{w['id']}" not in no

    code, app = code_of(rec), steam_of(rec)
    if code:
        out.asked.append(f"DLsite 번호 {code}")
        for fn in (lambda: dlsite_work(c, code), lambda: vndb_by_shop(c, "dlsite", code)):
            try:
                w = fn()
            except SiteBlocked:
                continue
            if ok(w) and w["age"] == "18" and not c.adult:
                out.notes.append("adult")  # 성인 작품은 받지 않기로 했다 — '못 찾음'이 아니다
                return out
            if ok(w):
                out.work, out.sure = w, SURE
                return out
        if "dlsite" in c.blocked:
            return out  # 번호를 못 물어봤으니 제목으로 짐작하지 않고 다음에 다시
    if app:
        out.asked.append(f"Steam 번호 {app}")
        for fn in (lambda: steam_work(c, app), lambda: vndb_by_shop(c, "steam", int(app))):
            try:
                w = fn()
            except SiteBlocked:
                continue
            if ok(w):
                out.work, out.sure = w, SURE
                return out
    cands = [x for x in search(c, titles_for(rec), asked=out.asked) if ok(x) and x["score"] >= 0.35]
    top = [x for x in cands if x["score"] >= GOOD]
    if top and (len(top) == 1 or top[0]["score"] - top[1]["score"] >= 0.03 or _key(top[0]["title"]) == _key(top[1]["title"])):
        try:
            w = top[0] if "cover_url" in top[0] else fetch_work(c, top[0]["site"], top[0]["id"])
        except SiteBlocked:
            w = None
        if w:
            out.work, out.sure = {k: v for k, v in w.items() if k != "score"}, MAYBE
    out.candidates = [slim(x) for x in cands[:8]]
    return out


def slim(x: dict) -> dict:
    return {k: x.get(k, "") for k in ("site", "id", "title", "maker", "date", "url")} | {"score": x.get("score", 0)}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def link(path: str, w: dict, sure: str, cover: str = "", candidates: list[dict] | None = None,
         asked: list[str] | None = None) -> None:
    """게임 폴더에 작품을 잇는다. candidates: '아마'일 때 다른 후보들 ('아니에요'를 누르면 보여 준다)."""
    wk = f"{w['site']}:{w['id']}"

    def f(d):
        old = d["works"].get(wk, {})
        d["works"][wk] = {**{k: v for k, v in w.items() if k != "score"}, "got": _now(), "cover": cover or old.get("cover", "")}
        d["links"][key_of(path)] = {"work": wk, "sure": sure, "when": _now(), "asked": list(asked or [])}
        old_t = d["tries"].pop(key_of(path), None) or {}
        if candidates:
            d["tries"][key_of(path)] = {"when": _now(), "candidates": candidates, "no": old_t.get("no", [])}
    update(f)


def unlink(path: str, refuse: bool = True) -> None:
    """이 게임에서 정보를 뗀다. refuse: 사람이 '아니에요' — 그 작품은 다시 내밀지 않는다."""
    def f(d):
        ln = d["links"].pop(key_of(path), None)
        t = d["tries"].setdefault(key_of(path), {"when": _now(), "candidates": []})
        if refuse and ln:
            t["no"] = list(dict.fromkeys([*t.get("no", []), ln.get("work", "")]))
            t["candidates"] = [x for x in t.get("candidates", []) if f"{x.get('site')}:{x.get('id')}" not in t["no"]]
    update(f)


def confirm(path: str) -> bool:
    ok = []

    def f(d):
        ln = d["links"].get(key_of(path))
        if ln:
            ln["sure"] = PERSON
            ok.append(1)
    update(f)
    return bool(ok)


def set_own_cover(path: str, image: str) -> str:
    """사람이 고른 그림을 표지로 (원본은 그대로 두고 베낀다). 정보가 없는 게임에도 된다."""
    with open(winfs.long_path(image), "rb") as f:
        raw = f.read(MAX_IMAGE + 1)
    ext = image_ext(raw)
    if not ext or len(raw) > MAX_IMAGE:
        raise ValueError("8MB 아래의 그림 파일(JPG·PNG·WebP·GIF)만 쓸 수 있어요.")
    import hashlib

    # 이름에 그림 내용도 넣는다: 그림을 바꾸면 이름도 바뀌어서, 모아가 기억해 둔 옛 그림을 보여 주지 않는다
    name = f"own-{hashlib.sha1(key_of(path).encode('utf-8') + raw).hexdigest()[:16]}{ext}"
    with open(os.path.join(covers_dir(), name), "wb") as f:
        f.write(raw)

    def f(d):
        ln = d["links"].get(key_of(path))
        if not ln:
            wk = f"own:{name}"
            d["works"][wk] = {"site": "own", "id": name, "title": "", "maker": "", "genres": [], "date": "", "age": "", "url": ""}
            ln = d["links"][key_of(path)] = {"work": wk, "sure": PERSON, "when": _now()}
        ln["cover"] = name
    update(f)
    return name


# ---------------------------------------------------------------- 여럿 찾기 (긴 일)
def find_many(records: list[dict], *, again: bool = False, client: Client | None = None,
              progress: Callable[[int, int, str], None] = lambda d, t, s: None,
              cancel: Callable[[], bool] = lambda: False) -> dict:
    """아직 정보가 없는 게임을 찾는다. again 이면 '못 찾음'도 다시. 이미 이어진 것은 다시 묻지 않는다."""
    d = load()
    opt = d["options"]
    c = client or Client(adult=opt["adult"], cancel=cancel)
    todo = []
    for r in records:
        s = state(d, r.get("path", ""))
        if s in ("found", "maybe") or (s in ("pick", "none") and not again):
            continue
        todo.append(r)
    todo.sort(key=lambda r: (not code_of(r), not steam_of(r)))  # 번호가 있는 것부터 (빠르고 확실)
    out = {"asked": len(todo), "found": 0, "maybe": 0, "pick": 0, "none": 0, "later": 0, "adult": 0, "covers": 0,
           "cancelled": False, "offline": ""}
    for i, r in enumerate(todo):
        if cancel():
            out["cancelled"] = True
            break
        how = "번호로" if code_of(r) or steam_of(r) else "제목으로"
        progress(i, len(todo), f"{i + 1}/{len(todo)} · {how} 찾는 중 · {r.get('name') or r.get('folder', '')}")
        path = r["path"]
        missed = c.missed
        try:
            wk = f"dlsite:{code_of(r)}"
            known = load()["works"].get(wk) if code_of(r) else None  # 같은 작품의 다른 폴더: 다시 묻지 않는다
            no = tuple(d["tries"].get(key_of(path), {}).get("no", []))
            f = Found(work=known, sure=SURE, asked=[f"DLsite 번호 {code_of(r)} (전에 받아 둔 것)"]) if known and wk not in no else find_one(c, r, no=no)
            if f.work:
                cover = f.work.get("cover", "")
                if opt["cover"] and not cover:
                    try:
                        cover = get_cover(c, f.work)
                    except (SiteBlocked, ValueError):
                        cover = ""
                    out["covers"] += bool(cover)
                link(path, f.work, f.sure, cover, f.candidates if f.sure == MAYBE else None, f.asked)
                out["found" if f.sure == SURE else "maybe"] += 1
                continue
        except Offline as e:
            out["offline"] = str(e)
            break
        if cancel():
            out["cancelled"] = True
            break
        if f.notes:
            out["adult"] += 1
            continue
        if c.missed > missed and not f.candidates:
            out["later"] += 1  # 답을 못 받아서 모르는 것 — '못 찾음'으로 적지 않는다
            if {"dlsite", "steam", "vndb"} <= set(c.blocked):
                out["later"] += len(todo) - i - 1
                break
            continue
        update(lambda s, p=path, cs=f.candidates, no=no, a=f.asked: s["tries"].__setitem__(
            key_of(p), {"when": _now(), "candidates": cs, "no": list(no), "asked": a}))
        out["pick" if f.candidates else "none"] += 1
    out["blocked"] = list(dict.fromkeys(c.blocked.values()))
    progress(len(todo), len(todo), "다 했어요")
    return out
