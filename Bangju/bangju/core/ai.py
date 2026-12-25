"""AI 설명 ("AI에게 묻기").

- 기본은 꺼짐. 설정에서 켜고 Claude API 키를 넣어야 쓴다. 쓴 만큼 API 비용이 든다.
- 보내는 것은 이름·경로·크기·날짜·버전 같은 정보뿐이다. 파일 내용은 절대 보내지 않는다.
- 같은 질문(같은 모델·같은 정보)은 캐시(ai_cache.db)에서 바로 꺼내고 다시 묻지 않는다.
- API 키는 윈도우 DPAPI로 암호화해 settings.json에 넣는다 (이 PC·이 사용자만 풀 수 있다).
- 표준 라이브러리(urllib)만 쓴다: 따로 설치할 것이 없고, 백신이 의심할 만한 동작도 없다.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-haiku-5-5"
MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]

SYSTEM_PROMPT = (
    "당신은 윈도우 PC 정리 프로그램 '방주' 안의 도우미입니다. 사용자는 파일·폴더·프로그램을 정리하기 전에 "
    "그것이 무엇인지 알고 싶어 합니다. 받는 정보는 이름·경로·크기·날짜 같은 겉정보뿐이고 파일 내용은 없습니다.\n"
    "다음 세 가지를 한국어로, 전부 합쳐 6문장 안쪽으로 답하세요.\n"
    "1. 무엇인지 (어느 프로그램·게임·윈도우 기능의 것인지)\n"
    "2. 정리해도 되는지, 정리하면 생기는 일\n"
    "3. 정리하기 전에 확인할 점\n"
    "확실하지 않으면 '추측'이라고 밝히세요. 게임 세이브·개인 문서·설정일 가능성이 있으면 꼭 알려 주세요. "
    "모르면 모른다고 답하세요. 꾸밈말 없이, 마크다운 제목 없이 쓰세요."
)

KIND_LABEL = {
    "file": "파일", "folder": "폴더", "program": "설치된 프로그램", "leftover": "제거한 프로그램의 남은 흔적",
    "orphan": "어느 프로그램에도 속하지 않는 것으로 보이는 폴더", "game": "게임 폴더", "registry": "레지스트리 키",
    "process": "지금 실행 중인 프로그램(프로세스). 정리 대신 '끝내도 되는지, 시작할 때 안 켜지게 해도 되는지'를 답하세요",
}


class AIError(Exception):
    pass


@dataclass
class Answer:
    text: str
    cached: bool
    model: str


# ---------- API 키 보관 ----------
def protect(secret: str) -> str:
    if not secret:
        return ""
    raw = secret.encode("utf-8")
    if os.name == "nt":
        try:
            return "dpapi:" + base64.b64encode(_dpapi(raw, encrypt=True)).decode("ascii")
        except OSError:
            pass
    return "plain:" + base64.b64encode(raw).decode("ascii")


def unprotect(stored: str) -> str:
    if not stored:
        return ""
    kind, _, data = stored.partition(":")
    try:
        raw = base64.b64decode(data)
        if kind == "dpapi":
            raw = _dpapi(raw, encrypt=False)
        return raw.decode("utf-8")
    except (ValueError, OSError):
        return ""


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    crypt = ctypes.windll.crypt32
    fn = crypt.CryptProtectData if encrypt else crypt.CryptUnprotectData
    ok = fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out))  # CRYPTPROTECT_UI_FORBIDDEN
    if not ok:
        raise OSError("DPAPI 실패")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


# ---------- 질문 만들기 ----------
def build_prompt(kind: str, info: dict[str, object]) -> str:
    lines = [f"종류: {KIND_LABEL.get(kind, kind)}"]
    for k, v in info.items():
        if v in (None, "", [], {}):
            continue
        if isinstance(v, (list, tuple)):
            v = ", ".join(str(x) for x in v[:20])
        lines.append(f"{k}: {str(v)[:500]}")
    return "\n".join(lines)


# ---------- 캐시 ----------
class AnswerCache:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.execute("CREATE TABLE IF NOT EXISTS answers (k TEXT PRIMARY KEY, text TEXT, model TEXT, created REAL)")
        self.conn.commit()

    @staticmethod
    def key(model: str, prompt: str) -> str:
        return hashlib.sha256(f"{model}\n{SYSTEM_PROMPT}\n{prompt}".encode("utf-8")).hexdigest()

    def get(self, model: str, prompt: str) -> str | None:
        row = self.conn.execute("SELECT text FROM answers WHERE k=?", (self.key(model, prompt),)).fetchone()
        return row[0] if row else None

    def put(self, model: str, prompt: str, text: str):
        self.conn.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?,?)",
                          (self.key(model, prompt), text, model, time.time()))
        self.conn.commit()

    def forget(self, model: str, prompt: str):
        self.conn.execute("DELETE FROM answers WHERE k=?", (self.key(model, prompt),))
        self.conn.commit()

    def clear(self):
        self.conn.execute("DELETE FROM answers")
        self.conn.commit()

    def close(self):
        self.conn.close()


# ---------- API 호출 ----------
Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


def _urllib_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _error_message(status: int, body: bytes) -> str:
    detail = ""
    try:
        detail = json.loads(body.decode("utf-8")).get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        pass
    msg = {
        400: "요청이 잘못됐어요. 모델 이름을 확인해 주세요.",
        401: "API 키가 맞지 않아요. 설정에서 키를 다시 넣어 주세요.",
        403: "이 API 키로는 쓸 수 없어요 (권한·워크스페이스 설정을 확인해 주세요).",
        404: "모델을 찾지 못했어요. 설정에서 모델 이름을 확인해 주세요.",
        429: "요청이 너무 많거나 사용 한도에 닿았어요. 잠시 뒤에 다시 해 주세요.",
        500: "AI 서버에 문제가 있어요. 잠시 뒤에 다시 해 주세요.",
        529: "AI 서버가 바빠요. 잠시 뒤에 다시 해 주세요.",
    }.get(status, f"AI 서버 오류 ({status})")
    return f"{msg}\n{detail}" if detail else msg


def ask(
    key: str,
    model: str,
    kind: str,
    info: dict[str, object],
    cache: AnswerCache | None = None,
    transport: Transport | None = None,
    refresh: bool = False,
) -> Answer:
    if not key:
        raise AIError("API 키가 없어요. 설정 → AI 설명에서 키를 넣어 주세요.")
    model = model or DEFAULT_MODEL
    prompt = build_prompt(kind, info)
    if cache and not refresh:
        hit = cache.get(model, prompt)
        if hit:
            return Answer(hit, True, model)
    text = _post(key, {
        "model": model,
        "max_tokens": 600,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": prompt}],
    }, transport)
    if not text:
        raise AIError("AI가 빈 답을 보냈어요.")
    if cache:
        cache.put(model, prompt, text)
    return Answer(text, False, model)


def _post(key: str, payload: dict, transport: Transport | None) -> str:
    body = json.dumps(payload).encode("utf-8")
    headers = {"x-api-key": key, "anthropic-version": API_VERSION, "content-type": "application/json"}
    try:
        status, raw = (transport or _urllib_transport)(API_URL, headers, body, 60.0)
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise AIError(f"인터넷에 연결하지 못했어요 ({getattr(e, 'reason', e)}).") from e
    if status != 200:
        raise AIError(_error_message(status, raw))
    try:
        data = json.loads(raw.decode("utf-8"))
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
    except (ValueError, AttributeError) as e:
        raise AIError("AI 답을 읽지 못했어요.") from e


def test_key(key: str, model: str, transport: Transport | None = None) -> str:
    """키·모델이 맞는지 아주 짧은 요청으로 확인. 맞으면 '', 아니면 오류 문장."""
    if not key:
        return "API 키를 넣어 주세요."
    try:
        _post(key, {"model": model or DEFAULT_MODEL, "max_tokens": 5,
                    "messages": [{"role": "user", "content": "OK라고만 답하세요."}]}, transport)
        return ""
    except AIError as e:
        return str(e)
