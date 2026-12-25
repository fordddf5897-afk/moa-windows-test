"""1.18.0: 모아 갤러리에서 고른 것을 보관함으로 (search.hold 의 place), 화면 글의 애매한 말."""

import ast
import os
import pathlib
import re

from bangju.core import journal

from test_1120 import _check, disk  # noqa: F401 — 고정 장치
from test_130 import counter  # noqa: F401 — 고정 장치


def test_gallery_hold_has_its_own_place(disk):
    app, c, cl, pc, jr = disk
    item = str(pc / "자료/영상/a.mp4")
    assert _check(cl, pc, "자료/영상/a.mp4")["자료/영상/a.mp4"]["level"] == "ok"
    r = cl.ask("search.hold", {"items": [item], "place": "gallery", "confirmed": True})
    e = cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") in ("job.done", "job.failed"))
    assert e["result"]["ok"] == 1 and not os.path.exists(item)
    j = jr()
    b = j.batches()[0]
    assert (b.kind, journal.screen_of(b.kind)) == ("gallery", "모아 갤러리") and b.title.startswith("갤러리에서 지우기: ")
    assert "모아 갤러리" in j.moves(b.id)[0].dst, "보관함에서도 그 이름의 폴더에"
    assert not j.restore_batch(b.id).failed and os.path.exists(item)
    j.close()
    # 모르는 이름이면 전과 같이 [파일 찾기]
    r = cl.ask("search.hold", {"items": [item], "place": "x", "confirmed": True})
    cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") in ("job.done", "job.failed"))
    j = jr()
    assert j.batches()[0].kind == "search"
    j.close()


def test_no_odd_words_on_screen():
    """사용자 요청: 번역체·애매한 말 대신 흔히 쓰는 말로 (화면에 보이는 글만 — 설명 글과 주석은 보지 않는다)."""
    odd = re.compile("단추|까닭|낱말|저절로|닮은 정도|주인 없는|담기만|표식|그릇이에요|타일")
    bad = []
    for f in pathlib.Path(journal.__file__).parents[1].rglob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}
        bad += [f"{f.name}:{n.lineno} {n.value[:60]}" for n in ast.walk(tree)
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and odd.search(n.value)]
    assert not bad, bad
