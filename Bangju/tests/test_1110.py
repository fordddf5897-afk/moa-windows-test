"""1.1.10: MSI 프로그램 설치 폴더 찾기, 비슷한 소리 묶음 이름."""

import os

import pytest

from bangju.core import msiinfo, programs


@pytest.fixture
def env(tmp_path):
    w = str(tmp_path / "w")
    u = os.path.join(w, "u")
    e = programs.Env(
        program_files=[os.path.join(w, "Program Files"), os.path.join(w, "Program Files (x86)")],
        program_data=os.path.join(w, "ProgramData"),
        appdata=os.path.join(u, "AppData", "Roaming"), local_appdata=os.path.join(u, "AppData", "Local"),
        local_low=os.path.join(u, "AppData", "LocalLow"), documents=os.path.join(u, "Documents"),
        start_menus=[os.path.join(w, "ProgramData", "Microsoft", "Windows", "Start Menu", "Programs")],
        desktops=[os.path.join(u, "Desktop"), os.path.join(w, "Public", "Desktop")],
        windir=os.path.join(w, "Windows"), home=u,
    )
    programs.set_env(e)
    msiinfo._memo.clear()
    yield e
    programs.set_env(None)
    msiinfo._memo.clear()


def _j(e, *parts):
    return os.path.join(e.program_files[0], *parts)


def test_pick_dir_skips_system_common_and_registry(env):
    paths = [
        _j(env, "Vendor", "App", "bin", "app.exe"),
        _j(env, "Vendor", "App", "lib", "x.dll"),
        _j(env, "Vendor", "App") + os.sep,  # 키 경로가 없는 구성요소는 폴더가 온다
        os.path.join(env.windir, "System32", "vendor.dll"),
        _j(env, "Common Files", "Vendor", "shared.dll"),
        "01:\\Software\\Vendor\\App",
        os.path.join(env.program_data, "Microsoft", "Windows", "Start Menu", "Programs", "App.lnk"),
        os.path.join(env.desktops[0], "App.lnk"),
        "",
    ]
    assert msiinfo.pick_dir(paths, env) == _j(env, "Vendor", "App")


def test_pick_dir_majority_place_wins(env):
    paths = [_j(env, "Big", "a.exe"), _j(env, "Big", "sub", "b.dll"), _j(env, "Big", "sub", "c.dll"),
             os.path.join(env.program_data, "Big", "settings.ini")]
    assert msiinfo.pick_dir(paths, env) == _j(env, "Big")


def test_pick_dir_nothing_usable(env):
    assert msiinfo.pick_dir([os.path.join(env.windir, "System32", "a.dll"), _j(env, "tool.exe"),
                             "02:\\SOFTWARE\\X"], env) == ""


def test_install_dir_off_windows_is_empty(env):
    if os.name == "nt":
        pytest.skip("윈도우에서는 진짜 msi.dll에 물어본다")
    assert msiinfo.install_dir("{12345678-1234-1234-1234-123456789012}") == ""
    assert msiinfo.known("{12345678-1234-1234-1234-123456789012}") == ""


def test_fill_msi_dirs(env, monkeypatch):
    asked = []
    target = _j(env, "GitHub CLI")

    def fake(code):
        asked.append(code)
        return target if code == "{A}" else ""

    monkeypatch.setattr(msiinfo, "install_dir", fake)
    a = programs.Program(key="k\\{A}", scope="64", name="GitHub CLI", msi=True, msi_code="{A}",
                         uninstall="MsiExec.exe /X{A}")
    b = programs.Program(key="k\\{B}", scope="64", name="Has Location", msi=True, msi_code="{B}",
                         location=_j(env, "HasLoc"), uninstall="MsiExec.exe /X{B}")
    c = programs.Program(key="k\\c", scope="64", name="Not MSI", uninstall=_j(env, "C", "unins000.exe"))
    d = programs.Program(key="k\\{D}", scope="64", name="Unknown", msi=True, msi_code="{D}",
                         uninstall="MsiExec.exe /X{D}")
    assert programs.install_dir_of(a) == ""
    assert programs.fill_msi_dirs([a, b, c, d]) == 1
    assert asked == ["{A}", "{D}"]  # 폴더를 이미 아는 것·MSI가 아닌 것은 묻지 않는다
    assert programs.install_dir_of(a) == target and a.install_dir == target
    assert programs.install_dir_of(d) == ""
    # 이미 찾은 것은 다시 묻지 않는다
    asked.clear()
    programs.fill_msi_dirs([a])
    assert asked == []


def test_fill_msi_dirs_cached_only(env):
    msiinfo._memo["{A}"] = _j(env, "Tool")
    a = programs.Program(key="k\\{A}", scope="64", name="Tool", msi=True, msi_code="{A}", uninstall="MsiExec /X{A}")
    e = programs.Program(key="k\\{E}", scope="64", name="E", msi=True, msi_code="{E}", uninstall="MsiExec /X{E}")
    hidden = programs.Program(key="k\\{H}", scope="64", name="H", msi=True, msi_code="{H}", system_component=True,
                              uninstall="MsiExec /X{H}")
    assert not programs.needs_msi_lookup([hidden])  # 숨은 구성요소(수백 개)는 묻지 않는다
    assert programs.needs_msi_lookup([a, e])
    assert programs.fill_msi_dirs([a, e], compute=False) == 1
    assert a.msi_dir == _j(env, "Tool") and e.msi_dir == ""
    assert programs.needs_msi_lookup([e])
    msiinfo._memo["{E}"] = ""
    assert not programs.needs_msi_lookup([a, e])


def test_msi_dir_claims_folder_for_orphans(env, tmp_path):
    """MSI 설치 폴더를 찾으면 그 폴더는 '남은 폴더'가 아니다."""
    from bangju.core import regtool

    folder = _j(env, "Odd Vendor Name", "Tool Thing")
    os.makedirs(folder)
    with open(os.path.join(folder, "tool.exe"), "wb") as f:
        f.write(b"x" * 10)
    p = programs.Program(key="k\\{T}", scope="64", name="Completely Different", msi=True, msi_code="{T}",
                         uninstall="MsiExec.exe /X{T}")
    reg = regtool.FakeRegistry()
    found = [o.path for o in programs.find_orphans([p], reg, env)]
    assert any(winfs_eq(x, _j(env, "Odd Vendor Name")) for x in found)
    msiinfo._memo["{T}"] = folder
    p.msi_dir = ""
    found = [o.path for o in programs.find_orphans([p], reg, env)]
    assert not any(winfs_eq(x, _j(env, "Odd Vendor Name")) for x in found)


def test_msi_guess_leftovers_are_careful(env, monkeypatch):
    """MSI로 짐작한 폴더가 회사 공용 폴더(예: Microsoft SQL Server)면 지운 뒤 남은 것으로 내밀지 않는다."""
    from bangju.core import regtool

    shared = _j(env, "Vendor Shared")
    own = _j(env, "Fancy Tool")
    for d in (shared, own):
        os.makedirs(d)
        with open(os.path.join(d, "x.dll"), "wb") as f:
            f.write(b"x")
    local = programs.Program(key="k\\{L}", scope="64", name="Vendor Shared LocalDB", msi=True, msi_code="{L}",
                             uninstall="MsiExec /X{L}", msi_dir=shared)  # 이름 일부만 겹치는 것도 안 됨
    odbc = programs.Program(key="k\\{O}", scope="64", name="Vendor ODBC Driver 17", msi=True, msi_code="{O}",
                            uninstall="MsiExec /X{O}", msi_dir=shared)
    tool = programs.Program(key="k\\{T}", scope="64", name="Fancy Tool", msi=True, msi_code="{T}",
                            uninstall="MsiExec /X{T}", msi_dir=own)
    assert programs.msi_guessed(odbc) and programs.install_dir_of(odbc) == shared
    found = programs.find_leftovers([odbc, tool, local], [], regtool.FakeRegistry(), env)
    dirs = {(winfs_norm(lo.path), lo.confidence) for lo in found if lo.kind == "dir"}
    assert (winfs_norm(own), "medium") in dirs
    assert not any(p == winfs_norm(shared) for p, _c in dirs)
    # 설치 목록에 적힌 폴더는 예전처럼 '높음'
    listed = programs.Program(key="k\\x", scope="64", name="Vendor Shared", location=shared, uninstall="u.exe")
    found = programs.find_leftovers([listed], [], regtool.FakeRegistry(), env)
    assert any(winfs_norm(lo.path) == winfs_norm(shared) and lo.confidence == "high" for lo in found)


def winfs_norm(p):
    return os.path.normcase(os.path.abspath(p))


def winfs_eq(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def test_sound_group_title():
    from bangju.core.dupes import DuplicateGroup
    from bangju.core.scanner import FileEntry
    from bangju.ui.dup_tab import DupTab

    f1 = FileEntry(path="/m/a.wav", size=10, mtime=0.0, ctime=0.0, kind="audio")
    f2 = FileEntry(path="/m/a.mp3", size=5, mtime=0.0, ctime=0.0, kind="audio")
    g = DuplicateGroup(gid=3, size=10, digest="", files=[f1, f2], keeper=0, kind="similar")
    assert DupTab._group_title(g).startswith("비슷한 소리 3")


# ---------- 용량 보기: Everything 목록으로 센 것이 디스크로 센 것과 같은지 ----------
def _tree(root):
    files = {
        "a/b/c.mp4": 3000, "a/b/d.txt": 10, "a/e.jpg": 500, "f.zip": 700,
        "game/Game.exe": 100, "game/www/x.png": 50, "game/data/y.dat": 9,
        "빈 폴더/.keep": 0, "한글 폴더/노래.mp3": 1234,
    }
    for rel, size in files.items():
        p = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"x" * size)
    os.makedirs(os.path.join(root, "진짜 빈 폴더"))


def _listing_from_disk(root):
    from bangju.core import usage

    lst = usage.EverythingListing(root)
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            lst.add(dirpath, d, True, None, None, 0x10)
        for f in filenames:
            st = os.stat(os.path.join(dirpath, f))
            lst.add(dirpath, f, False, st.st_size, st.st_mtime, 0x20)
    lst.add(root, "정션", True, None, None, 0x10 | 0x400)  # 바로가기 폴더는 빠져야
    lst.add(os.path.join(root, "a"), "온라인전용.mkv", False, 9999, 0.0, 0x400000)  # OneDrive 온라인 전용
    lst.total = 1
    return lst


def _dump(db_path):
    from bangju.core import usage

    u = usage.UsageDB(db_path)
    try:
        dirs = sorted((r[0], r[1], r[2], r[3], r[4]) for r in u.conn.execute(
            "SELECT path, size, files, subdirs, engine FROM dirs"))
        files = sorted(u.conn.execute("SELECT name, size, kind FROM files").fetchall())
        return dirs, files, u.meta
    finally:
        u.close()


def test_usage_everything_listing_matches_disk(tmp_path, monkeypatch):
    from bangju.core import usage

    root = str(tmp_path / "root")
    _tree(root)
    disk_db = str(tmp_path / "disk.db")
    usage.scan(root, disk_db, use_everything=False)
    lst = _listing_from_disk(root)
    notes = []
    monkeypatch.setattr(usage, "everything_listing", lambda r, progress=None, cancel=None: lst)
    ev_db = str(tmp_path / "ev.db")
    usage.scan(root, ev_db, progress=lambda p: notes.append(p.note))
    d1, f1, m1 = _dump(disk_db)
    d2, f2, m2 = _dump(ev_db)
    assert d1 == d2 and f1 == f2
    assert any(f[0] == "Game.exe" and f[2] == "game" for f in f2)  # 게임 엔진도 똑같이 알아본다
    assert m1["engine"] == "disk" and m2["engine"] == "everything"
    assert m2["cloud_files"] == 1 and m2["cloud_bytes"] == 9999


def test_everything_listing_off_windows():
    from bangju.core import usage

    if os.name == "nt":
        pytest.skip("윈도우에서는 Everything이 켜져 있는지에 따라 다르다")
    assert usage.everything_listing("/tmp") is None


def test_parse_list2_with_attributes():
    import struct

    from bangju.core import everything as ev

    req = ev.REQ_NAME | ev.REQ_PATH | ev.REQ_SIZE | ev.REQ_DATE_MODIFIED | ev.REQ_ATTRIBUTES

    def s(t):
        return struct.pack("<I", len(t)) + t.encode("utf-16-le") + b"\0\0"

    items = [(ev.ITEM_FOLDER, "Program Files", "C:", 0xFFFFFFFFFFFFFFFF, 0, 0x10),
             (0, "a.exe", "C:\\Program Files\\X", 1234, 133_000_000_000_000_000, 0x20)]
    head = struct.pack("<5I", 2, 2, 0, req, ev.SORT_PATH_ASC)
    table_size = 8 * len(items)
    blobs, offs = b"", []
    for flags, name, path, size, mt, at in items:
        offs.append((flags, 20 + table_size + len(blobs)))
        blobs += s(name) + s(path) + struct.pack("<QQI", size, mt, at)
    table = b"".join(struct.pack("<2I", f, o) for f, o in offs)
    total, hits = ev.parse_list2(head + table + blobs)
    assert total == 2 and hits[0].is_folder and hits[0].size is None and hits[0].attrs == 0x10
    assert hits[1].name == "a.exe" and hits[1].size == 1234 and hits[1].attrs == 0x20 and hits[1].mtime > 0


# ---------- 짧은 소리 (6초 미만): 통째 지문 하나 ----------
needs_ffmpeg = pytest.mark.skipif(not (__import__("shutil").which("ffmpeg")), reason="ffmpeg 없음")


@needs_ffmpeg
def test_short_sounds_grouped_by_whole_fingerprint(tmp_path):
    import subprocess

    from bangju.core import dupes, scanner, similar

    def make(name, expr, secs, *args):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={secs}",
                        "-ac", "2", *args, str(tmp_path / name)], check=True)

    chirp = "0.5*sin(2*PI*(300*t+900*t*t))*exp(-1.5*t)"
    knock = "0.6*(random(0)*2-1)*exp(-25*mod(t,0.4))+0.2*sin(2*PI*180*t)*exp(-3*t)"
    make("띵.wav", chirp, 1.6)
    make("띵.mp3", chirp, 1.6, "-c:a", "libmp3lame", "-b:a", "128k")
    make("띵.ogg", chirp, 1.6, "-c:a", "libvorbis", "-q:a", "3")
    make("똑똑.wav", knock, 1.6)
    make("조용.wav", "0", 1.6)
    entries = scanner.collect_files(scanner.ScanOptions(roots=[str(tmp_path)], kinds={"audio"}, min_size=1))[0]
    res = dupes.find_exact_duplicates(entries, None)
    feats, _ = similar.compute_features(similar.representatives(res.groups, entries), None, 2)
    wav = str(tmp_path / "띵.wav")
    assert feats[wav].duration < similar.SHORT_AUDIO and len(feats[wav].hashes) == 1
    groups = similar.build_groups(res.groups, entries, feats, 0.90)
    names = [sorted(os.path.basename(f.path) for f in g.files) for g in groups]
    assert names == [["띵.mp3", "띵.ogg", "띵.wav"]]
    assert all(groups[0].sims[f.path] >= 0.9 for f in groups[0].files if f.path != wav)


def test_short_and_long_rules():
    from bangju.core import similar

    short = similar.MediaFeatures("audio", 0, 0, 2.0, 0, [0b1011])
    short2 = similar.MediaFeatures("audio", 0, 0, 2.05, 0, [0b1011 ^ (1 << 40) ^ (1 << 41) ^ (1 << 42) ^ (1 << 43)])
    assert similar.is_match(short, short2, 0.9)[0] is True  # 4비트 다름 = 94%
    far = similar.MediaFeatures("audio", 0, 0, 2.0, 0, [0b1011 ^ sum(1 << i for i in range(20, 28))])  # 8비트 = 88%
    assert similar.is_match(short, far, 0.9)[0] is False  # 짧은 소리는 90%보다 낮추지 않는다
    assert similar.is_match(short, far, 0.85)[0] is False
    long_ = similar.MediaFeatures("audio", 0, 0, 60.0, 0, [1, 2, 3, 4, 5])
    assert similar.is_match(short, long_, 0.7)[0] is False
    assert similar._audio_window(2.0) == similar.SHORT_WINDOW and similar._audio_window(100) == 1.0
