import json

import pytest

from bangju.core import ai


def test_protect_roundtrip():
    stored = ai.protect("sk-ant-secret")
    assert "sk-ant-secret" not in stored
    assert ai.unprotect(stored) == "sk-ant-secret"
    assert ai.unprotect("") == "" and ai.protect("") == ""


def test_ask_cache_and_errors(tmp_path):
    calls = []

    def transport(url, headers, body, timeout):
        payload = json.loads(body)
        calls.append((url, headers, payload))
        return 200, json.dumps({"content": [{"type": "text", "text": "카카오톡이 받은 파일을 모아 두는 폴더예요."}]}).encode()

    cache = ai.AnswerCache(str(tmp_path / "c.db"))
    info = {"이름": "KakaoTalk Downloads", "경로": "C:\\Users\\a\\Documents\\카카오톡 받은 파일", "크기": "1.2 GB", "빈 값": ""}
    a = ai.ask("k", "claude-haiku-5-5", "folder", info, cache, transport)
    assert not a.cached and "카카오톡" in a.text
    url, headers, payload = calls[0]
    assert url == ai.API_URL and headers["x-api-key"] == "k" and headers["anthropic-version"]
    assert payload["model"] == "claude-haiku-5-5" and "빈 값" not in payload["messages"][0]["content"]
    assert "파일 내용은 없습니다" in payload["system"]
    b = ai.ask("k", "claude-haiku-5-5", "folder", info, cache, transport)
    assert b.cached and len(calls) == 1
    ai.ask("k", "claude-haiku-5-5", "folder", info, cache, transport, refresh=True)
    assert len(calls) == 2

    def bad(url, headers, body, timeout):
        return 401, json.dumps({"error": {"message": "invalid x-api-key"}}).encode()

    with pytest.raises(ai.AIError, match="API 키가 맞지 않아요"):
        ai.ask("wrong", "claude-haiku-5-5", "file", {"이름": "x"}, None, bad)
    assert "API 키가 맞지 않아요" in ai.test_key("wrong", "m", bad)
    assert ai.test_key("k", "m", transport) == ""
    with pytest.raises(ai.AIError):
        ai.ask("", "m", "file", {"이름": "x"})
    cache.close()
