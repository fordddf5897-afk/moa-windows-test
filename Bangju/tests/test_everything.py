"""Everything IPC: 보내는 형식과 답 읽기 (윈도우가 아니어도 시험할 수 있는 부분)."""

import struct

from bangju.core import everything as ev


def _item(name, path, size, ft):
    out = b""
    for s in (name, path):
        out += struct.pack("<I", len(s)) + s.encode("utf-16-le") + b"\0\0"
    return out + struct.pack("<Q", size) + struct.pack("<Q", ft)


def test_build_query():
    q = ev.build_query(0x1234, 7, "*.mp4", ev.MATCH_PATH, 0, 50)
    head = struct.unpack_from("<7I", q, 0)
    assert head == (0x1234, 7, ev.MATCH_PATH, 0, 50, ev.REQ_NAME | ev.REQ_PATH | ev.REQ_SIZE | ev.REQ_DATE_MODIFIED,
                    ev.SORT_NAME_ASC)
    assert q[28:].decode("utf-16-le") == "*.mp4\0"


def test_parse_list2():
    req = ev.REQ_NAME | ev.REQ_PATH | ev.REQ_SIZE | ev.REQ_DATE_MODIFIED
    items = [(0, _item("영상.mp4", r"D:\받은 파일", 1234, 133_000_000_000_000_000)),
             (ev.ITEM_FOLDER, _item("사진", r"C:\Users\나", 0xFFFFFFFFFFFFFFFF, 0))]
    header = struct.pack("<5I", 42, len(items), 0, req, 1)
    table_len = 8 * len(items)
    data_start = len(header) + table_len
    table = b""
    blob = b""
    for flags, data in items:
        table += struct.pack("<2I", flags, data_start + len(blob))
        blob += data
    total, hits = ev.parse_list2(header + table + blob)
    assert total == 42 and len(hits) == 2
    a, b = hits
    assert a.path.endswith("영상.mp4") and a.size == 1234 and not a.is_folder and a.mtime and a.mtime > 1e9
    assert b.is_folder and b.size is None and b.mtime is None


def test_walk_search(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "제주 여행.mp4").write_bytes(b"x")
    (tmp_path / "제주.txt").write_bytes(b"x")
    ans = ev.walk_search(str(tmp_path), "제주 *.mp4")
    assert [h.name for h in ans.hits] == ["제주 여행.mp4"]
    assert ev.walk_search(str(tmp_path), "제주").total == 2


def test_advice_order():
    """확인 창 없이 쓰는 순서: 서비스 켜기 → 관리자로 실행 끄기 → 윈도우 확인 창 기본값."""
    bad = {"exe": "C:/Program Files/Everything/Everything.exe", "running": True, "version": "1.4.1.1026",
           "admin": True, "service": "none", "uac": "never", "total": 100}
    fine, todo = ev.advice(bad)
    assert not fine and len(todo) == 3
    assert "서비스" in todo[0] and "관리자로 실행" in todo[1] and "사용자 계정 컨트롤" in todo[2]
    good = dict(bad, admin=False, service="running", uac="default")
    assert ev.advice(good) == (True, [])
    assert not ev.advice(dict(good, total=0))[0]  # 켜져 있는데 목록이 비었으면
    assert "설치" in ev.advice(dict(good, exe=""))[1][0]
    assert ev.advice(dict(good, running=False, admin=None))[0]


def test_status_helpers_off_windows():
    import os

    if os.name == "nt":
        return
    assert ev.service_state() == "" and ev.uac_level() == ""
    assert ev.is_admin() is None and ev._ipc(ev.IPC_EXIT) is None
    assert ev.stop() is False  # 꺼져 있으면 아무것도 안 함
    assert ev.IPC_IS_ADMIN == 403 and ev.IPC_IS_DB_LOADED == 401 and ev.IPC_EXIT == 4


def test_walk_search_all_and_here(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.jpg").write_text("x")
    (tmp_path / "sub" / "b.jpg").write_text("x")
    all_ = ev.walk_search(str(tmp_path), "")
    assert {h.name for h in all_.hits} == {"sub", "a.jpg", "b.jpg"}
    here = ev.walk_search(str(tmp_path), "", recursive=False)
    assert {h.name for h in here.hits} == {"sub", "a.jpg"}
    assert {h.name for h in ev.walk_search(str(tmp_path), "jpg").hits} == {"a.jpg", "b.jpg"}
