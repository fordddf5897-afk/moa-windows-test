"""방주 윈도우 점검 (손으로만 돌림: Actions → '윈도우 점검' → Run workflow).

pytest와 달리 '통과/실패'가 아니라 진짜 윈도우에서 돌려 보고 본 것을 적는다.
  A. 화면: 진짜 윈도우 글꼴·모양(QT_QPA_PLATFORM 없이)으로 모든 화면·설정 칸을 창 크기 셋으로 그려
     글이 잘린 칸·가로 스크롤을 찾고 화면 사진을 남긴다.
  B. 실제 데이터: 시험기 PC의 레지스트리·휴지통·설치 목록·바로 가기·Program Files로
     읽기 기능을 돌려 오류·시간을 본다. 쓰기는 시험기에만(보관함·휴지통·탐색기 메뉴는 다시 되돌림).
쓰는 법: python tests/win/audit.py <결과 폴더>
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "audit_out")
os.makedirs(os.path.join(OUT, "screens"), exist_ok=True)
os.environ.setdefault("BANGJU_DATA_DIR", tempfile.mkdtemp(prefix="bangju-audit-data-"))
WIN = os.name == "nt"

report: list[str] = []
summary: dict = {}
errors: list[str] = []


def say(line: str = "") -> None:
    print(line, flush=True)
    report.append(line)


def check(title: str, limit: float = 180):
    """점검 하나: 오류가 나도 다음으로. limit초 넘게 멈추면 기록을 남기고 끝낸다."""

    def deco(fn):
        def run():
            say(f"\n### {title}")
            t = time.perf_counter()
            guard = threading.Timer(limit, _stuck, args=(title,))  # 윈도우 창(확인 등)이 떠서 멈추면 기록을 남기고 끝낸다
            guard.daemon = True
            guard.start()
            try:
                fn()
                say(f"- 걸린 시간 {time.perf_counter() - t:.1f}초")
            except Exception:  # noqa: BLE001
                tb = traceback.format_exc()
                say("- **오류**\n```\n" + tb[-2500:] + "\n```")
                errors.append(f"{title}: {tb.strip().splitlines()[-1]}")
            finally:
                guard.cancel()
        run.__name__ = fn.__name__
        run.title = title
        CHECKS.append(run)
        return run

    return deco


CHECKS: list = []


def _write_report():
    with open(os.path.join(OUT, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    step = os.environ.get("GITHUB_STEP_SUMMARY")
    if step:
        with open(step, "a", encoding="utf-8") as f:
            f.write("\n".join(report) + "\n")


def _stuck(title: str):
    frames = "".join(traceback.format_stack(sys._current_frames()[threading.main_thread().ident])[-6:])
    say(f"- **너무 오래 멈춤** — 윈도우 창(확인 등)이 떠서 기다리는 것으로 보임. 그때 코드:\n```\n{frames}\n```")
    errors.append(f"{title}: 멈춤")
    _write_report()
    os._exit(3)


# ---------------------------------------------------------------- A. 화면
def _pump(app, n=6):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.01)


def _clipped(root) -> list[str]:
    """보이는 칸 중 글이 잘린 것: 버튼·체크 상자·한 줄 글이 원래 폭보다 좁음, 여러 줄 글이 아래가 잘림, 탭 이름이 다 안 보임."""
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QSizePolicy, QTabBar, QWidget

    out = []
    for c in root.findChildren(QWidget):
        if not c.isVisible() or c.width() <= 1:
            continue
        cls = type(c).__name__
        if isinstance(c, QAbstractButton) and c.text().strip():
            if c.width() + 1 < c.sizeHint().width():
                out.append(f"{cls} '{c.text()[:40]}' 폭 {c.width()} < 필요 {c.sizeHint().width()}")
        elif isinstance(c, QLabel) and c.text().strip() and cls != "ElidedLabel" and c.pixmap().isNull():
            if c.wordWrap():
                need = c.heightForWidth(c.width())
                if need > c.height() + 2:
                    out.append(f"{cls}(여러 줄) '{c.text()[:40]}' 높이 {c.height()} < 필요 {need}")
            elif c.sizePolicy().horizontalPolicy() != QSizePolicy.Policy.Ignored and c.width() + 1 < c.sizeHint().width():
                out.append(f"{cls} '{c.text()[:40]}' 폭 {c.width()} < 필요 {c.sizeHint().width()}")
        elif isinstance(c, QComboBox) and c.width() + 1 < c.minimumSizeHint().width():
            out.append(f"{cls} '{c.currentText()[:30]}' 폭 {c.width()} < 최소 {c.minimumSizeHint().width()}")
        elif isinstance(c, QTabBar) and c.count() and c.width() + 1 < c.sizeHint().width():
            out.append(f"{cls} 탭 이름이 다 안 보임 ({', '.join(c.tabText(i) for i in range(c.count()))[:60]})")
    return out


@check("A1. 화면 글 잘림·가로 스크롤 (진짜 윈도우 글꼴)")
def ui_pages():
    from PySide6.QtGui import QFont, QFontInfo
    from PySide6.QtWidgets import QApplication, QScrollArea

    app = QApplication.instance() or QApplication([])
    hooked = []
    sys.excepthook = lambda t, v, tb: hooked.append("".join(traceback.format_exception(t, v, tb))[-800:])
    from bangju.ui import theme

    theme.install()
    theme.apply("light")
    f = app.font()
    say(f"- 플랫폼 {app.platformName()}, 스타일 {app.style().name()}, 글꼴 {f.family()} {f.pointSizeF()}pt"
        f" → 실제 {QFontInfo(f).family()}, 화면 배율 {app.primaryScreen().devicePixelRatio()}"
        f", 논리 DPI {app.primaryScreen().logicalDotsPerInch():.0f}")
    hangul = QFont(f)
    from PySide6.QtGui import QFontMetrics

    say(f"- '가나다라마바사' 폭 {QFontMetrics(hangul).horizontalAdvance('가나다라마바사')}px,"
        f" 'Hello World' 폭 {QFontMetrics(hangul).horizontalAdvance('Hello World')}px")
    t = time.perf_counter()
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.show()
    _pump(app, 10)
    say(f"- 창 만들기 {time.perf_counter() - t:.2f}초 (부품 불러오기 포함)")
    total = 0
    for (w, h) in ((1400, 860), (1000, 720), (560, 720)):
        win.resize(w, h)
        _pump(app)
        say(f"\n**창 {w}×{h}** (실제 {win.width()}×{win.height()})")
        for i, page in enumerate(win.pages):
            win.tabs.setCurrentIndex(i)
            _pump(app, 4)
            name = type(page).__name__
            area = win.tabs.stack.currentWidget()
            hs = area.horizontalScrollBar().maximum() if isinstance(area, QScrollArea) else 0
            bad = _clipped(win)
            win.grab().save(os.path.join(OUT, "screens", f"{w}x{h}_{i:02d}_{name}.png"))
            if hs or bad:
                total += len(bad) + (1 if hs else 0)
                say(f"- {name}: " + (f"가로 스크롤 {hs}px. " if hs else "") + (f"잘린 칸 {len(bad)}개" if bad else ""))
                for b in bad[:12]:
                    say(f"  - {b}")
        if not any(line.startswith("- ") and ":" in line for line in report[-len(win.pages) - 2:]):
            pass
    summary["ui_clipped"] = total
    # 어둡게도 한 번 (사진만)
    theme.apply("dark")
    win.resize(1400, 860)
    _pump(app, 8)
    for i, page in enumerate(win.pages):
        win.tabs.setCurrentIndex(i)
        _pump(app, 3)
        win.grab().save(os.path.join(OUT, "screens", f"dark_{i:02d}_{type(page).__name__}.png"))
    theme.apply("light")
    _pump(app)
    # 설정 창 다섯 칸
    from bangju.settings import Settings
    from bangju.ui.settings_dialog import SettingsDialog

    for (w, h) in ((900, 700), (560, 640)):
        dlg = SettingsDialog(Settings.load(), win)
        dlg.resize(w, h)
        dlg.show()
        _pump(app, 6)
        for i in range(dlg.stack.count()):
            dlg.nav.setCurrentRow(i)
            _pump(app, 3)
            sa = dlg.stack.currentWidget()
            hs = sa.horizontalScrollBar().maximum() if isinstance(sa, QScrollArea) else 0
            bad = _clipped(dlg)
            dlg.grab().save(os.path.join(OUT, "screens", f"settings_{w}x{h}_{i}.png"))
            if hs or bad:
                total += len(bad) + (1 if hs else 0)
                say(f"- 설정 {w}×{h} 칸 {i}: " + (f"가로 스크롤 {hs}px. " if hs else "") + (f"잘린 칸 {len(bad)}개" if bad else ""))
                for b in bad[:12]:
                    say(f"  - {b}")
        dlg.close()
    summary["ui_clipped"] = total
    win.close()
    _pump(app)
    if hooked:
        say(f"- **화면을 오가는 동안 난 파이썬 오류 {len(hooked)}개**")
        for h_ in hooked[:5]:
            say("```\n" + h_ + "\n```")
    summary["ui_errors"] = len(hooked)
    say(f"- 문제 칸 모두 {total}개 (사진: screens/)")


@check("A2. 어두운 화면 체크 상자 (창이 비활성일 때·다른 화면을 다녀온 뒤)")
def dark_checkboxes():
    """1.1.12 사용자: 어둡게에서 다른 화면(모니터)을 쓰면 체크한 상자의 표시가 안 보임(빈 칸은 그대로).
    창이 비활성이 되면 Qt 윈도우 테마의 체크 상자 팔레트가 체크 바탕을 창 바탕색으로 준다 → 1.1.13 theme.fix_check_palettes."""
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QWidget

    app = QApplication.instance() or QApplication([])
    from bangju.ui import theme

    theme.install()
    theme.FIX_CHECK = False  # 먼저 고치기 전 모습
    theme.apply("dark")
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    win.activateWindow()
    _pump(app, 10)
    dup = win.dup
    G, R = QPalette.ColorGroup, QPalette.ColorRole

    def pal(p):
        return (f"Button 활성 {p.color(G.Active, R.Button).name(QColor.NameFormat.HexArgb)} / 비활성 "
                f"{p.color(G.Inactive, R.Button).name(QColor.NameFormat.HexArgb)} (따로 정함 {p.isBrushSet(G.Inactive, R.Button)})"
                f", Window {p.color(G.Inactive, R.Window).name()}, Accent 활성 {p.color(G.Active, R.Accent).name()}"
                f" / 비활성 {p.color(G.Inactive, R.Accent).name()}")

    def stats(cb: QCheckBox) -> tuple[int, int]:
        img = cb.grab().toImage()
        bright = colored = 0
        for x in range(min(22, img.width())):
            for y in range(img.height()):
                c = img.pixelColor(x, y)
                bright += c.lightness() > 150
                colored += c.saturation() > 80 and c.value() > 120
        return bright, colored

    dup.audio.setChecked(True)
    dup.fine_audio.setChecked(False)
    dup.show_keeper.setChecked(True)
    win.show_page(dup)
    _pump(app, 8)
    boxes = [dup.audio, dup.fine_audio, dup.show_keeper]
    say(f"- 스타일 {app.style().name()}, 색 구성 {app.styleHints().colorScheme()}")
    say(f"- QCheckBox 팔레트: {pal(QApplication.palette('QCheckBox'))}")
    say(f"- 앱 팔레트: {pal(app.palette())}")

    def look(tag):
        res = {b.text(): stats(b) for b in boxes}
        say(f"- {tag} (창 활성 {win.isActiveWindow()}): " + " · ".join(
            f"{k}{' ☑' if b.isChecked() else ' ☐'} 밝은 점 {v[0]}, 색 점 {v[1]}" for (k, v), b in zip(res.items(), boxes)))
        return res

    look("활성")
    dup.grab().save(os.path.join(OUT, "screens", "A2_활성.png"))
    other = QWidget()
    other.setWindowTitle("다른 창")
    QLabel("다른 창 (방주 창을 비활성으로)", other)
    other.resize(360, 160)
    other.show()
    other.raise_()
    other.activateWindow()
    _pump(app, 20)
    before = look("비활성 · 고치기 전")
    dup.grab().save(os.path.join(OUT, "screens", "A2_비활성_고치기전.png"))
    theme.FIX_CHECK = True
    fixed = theme.fix_check_palettes()
    _pump(app, 10)
    say(f"- 고침 적용 {fixed} · QCheckBox 팔레트: {pal(QApplication.palette('QCheckBox'))}")
    say(f"- '소리도 비교' 자기 팔레트: {pal(dup.audio.palette())}")
    after = look("비활성 · 고친 뒤")
    dup.grab().save(os.path.join(OUT, "screens", "A2_비활성_고친뒤.png"))
    k = dup.audio.text()
    summary["dark_checkbox_inactive"] = {"before": before[k], "after": after[k]}
    other.close()
    win.activateWindow()
    _pump(app, 10)
    look("다시 활성")
    # 화면을 돌아다닌 뒤에도
    changed_at = []
    first = {b.text(): stats(b) for b in boxes}
    for i, page in enumerate(win.pages):
        if page is dup:
            continue
        win.tabs.setCurrentIndex(i)
        _pump(app, 6)
        win.show_page(dup)
        _pump(app, 6)
        now = {b.text(): stats(b) for b in boxes}
        if now != first:
            changed_at.append(type(page).__name__)
            first = now
    say(f"- 다른 화면을 다녀온 뒤 바뀐 곳: {', '.join(changed_at) or '없음'}")
    # 밝게 → 어둡게를 다시 해도 고침이 남는지
    theme.apply("light")
    _pump(app, 6)
    theme.apply("dark")
    _pump(app, 10)
    say(f"- 밝게 → 어둡게 다시: QCheckBox 팔레트 {pal(QApplication.palette('QCheckBox'))}")
    theme.apply("light")
    _pump(app, 10)
    lw = QApplication.palette("QCheckBox").color(G.Active, R.Window).name()
    say(f"- 다시 밝게: QCheckBox 바탕 {lw} · 앱 바탕 {app.palette().color(G.Active, R.Window).name()}"
        f" · '소리도 비교' 밝은 점·색 점 {stats(dup.audio)}")
    dup.grab().save(os.path.join(OUT, "screens", "A2_다시밝게.png"))
    win.server.close()
    win.close()
    _pump(app)


# ---------------------------------------------------------------- B. 실제 데이터
def _need_windows():
    if not WIN:
        say("- 윈도우가 아니라 건너뜀")
        return False
    return True


@check("A3. 사진 고르기 보기 네 가지 (1.2.0, 진짜 윈도우 글꼴로 사진·AI 그림 넣고)", 300)
def photos_modes():
    """시험용 사진(서울·오사카·교토 GPS, 실패 사진, 이름 날짜)과 AI 그림(NAI 글·숨은 정보, SD, ComfyUI)으로
    [사진 고르기]의 보기마다 묶음·잘린 칸·화면 사진을 본다. 밝게·어둡게, 넓은 창·좁은 창."""
    from PySide6.QtWidgets import QApplication, QScrollArea

    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_120 as T

    app = QApplication.instance() or QApplication([])
    from bangju.ui import theme

    theme.install()
    root = os.path.join(_work_root(), "사진 시험")
    if not os.path.isdir(root):
        import pathlib

        T._make_library(pathlib.Path(root))
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    _pump(app, 10)
    tab = win.photos
    win.show_page(tab)
    tab.root_edit.setText(root)
    t = time.perf_counter()
    tab.start()
    while (tab.result is None or tab.is_busy()) and time.perf_counter() - t < 120:
        _pump(app, 2)
    _pump(app, 20)
    say(f"- 읽기 {time.perf_counter() - t:.1f}초 · {tab.status.text()}")
    total = 0
    for dark in (False, True):
        theme.apply("dark" if dark else "light")
        for (w, h) in ((1400, 860), (640, 820)):
            win.resize(w, h)
            for key in ("all", "similar", "fail", "trips", "ai"):
                tab.mode.setCurrentIndex(tab.mode.findData(key))
                _pump(app, 10)
                gi = tab.tree.topLevelItem(0)
                if gi is not None and gi.childCount():
                    tab.tree.setCurrentItem(gi.child(0))
                _pump(app, 6)
                titles = [tab.tree.topLevelItem(i).text(0) for i in range(tab.tree.topLevelItemCount())]
                area = win.tabs.stack.currentWidget()
                hs = area.horizontalScrollBar().maximum() if isinstance(area, QScrollArea) else 0
                bad = _clipped(win)
                tag = f"{'dark' if dark else 'light'}_{w}x{h}_{key}"
                win.grab().save(os.path.join(OUT, "screens", f"A3_{tag}.png"))
                if not dark and w == 1400:
                    say(f"- {key}: 묶음 {len(titles)}개 — " + " / ".join(x[:60] for x in titles[:6]))
                if hs or bad:
                    total += len(bad) + (1 if hs else 0)
                    say(f"  - {tag}: " + (f"가로 스크롤 {hs}px. " if hs else "") + (f"잘린 칸 {len(bad)}개" if bad else ""))
                    for b_ in bad[:8]:
                        say(f"    - {b_}")
    theme.apply("light")
    summary["photos_clipped"] = total
    win.server.close()
    win.close()
    _pump(app)


@check("B1. 설치된 프로그램 목록·분류·남은 폴더 (프로그램 지우기)", 600)
def programs_real():
    if not _need_windows():
        return
    from bangju.core import programs, regtool

    reg = regtool.WinRegistry()
    t = time.perf_counter()
    progs = programs.read_programs(reg)
    programs.classify(progs)
    say(f"- 설치 목록 {len(progs)}개 ({time.perf_counter() - t:.1f}초), 숨김·업데이트 제외 "
        f"{sum(1 for p in progs if not p.hidden and not p.is_update)}개")
    no_dir = [p for p in progs if not p.hidden and not p.is_update and not programs.install_dir_of(p)]
    say(f"- 설치 폴더를 못 찾은 것 {len(no_dir)}개")
    t = time.perf_counter()
    n = programs.fill_msi_dirs(progs)
    dt = time.perf_counter() - t
    say(f"- 1.1.10 MSI 설치 관리자에 물어 찾음: {n}개 ({dt:.1f}초, MSI {sum(1 for p in no_dir if p.msi)}개 중)")
    for p in no_dir:
        if p.msi_dir:
            sure = programs.name_key(os.path.basename(p.msi_dir)) in programs._program_keys(p, programs.Env.current())
            say(f"  - ✅ {p.name} → {p.msi_dir}" + ("" if sure else " (이름이 달라 공용 폴더일 수 있음 → 남은 것 찾기엔 안 씀)"))
    say(f"- 숨은 MSI 구성요소 {sum(1 for p in progs if p.msi and p.hidden)}개는 묻지 않음")
    from bangju.core import msiinfo as _mi

    api = _mi._msi()
    slow = []
    for p in [p for p in no_dir if p.msi and p.msi_code][:30]:
        t0 = time.perf_counter()
        pkg = api.product_info(p.msi_code, "LocalPackage")
        t1 = time.perf_counter()
        ids = api.component_ids(pkg) if pkg else []
        t2 = time.perf_counter()
        for c in _mi.sample(ids):
            api.component_path(p.msi_code, c)
        t3 = time.perf_counter()
        slow.append((t3 - t0, p.name, len(ids), t1 - t0, t2 - t1, t3 - t2))
    slow.sort(reverse=True)
    say("- 오래 걸린 것: " + ", ".join(f"{n} {a:.2f}초(구성요소 {k}개: 정보 {b:.2f}·표 {c:.2f}·경로 {d:.2f})"
                                     for a, n, k, b, c, d in slow[:5]))
    still = [p for p in no_dir if not programs.install_dir_of(p)]
    say(f"- 그래도 못 찾은 것 {len(still)}개")
    for p in still[:20]:
        say(f"  - {p.name} [{p.scope}{' MSI' if p.msi else ''}] 위치={p.location!r} 아이콘={p.icon[:90]!r} "
            f"제거={p.uninstall[:90]!r}")
    t = time.perf_counter()
    programs.fill_msi_dirs(progs)
    say(f"- 두 번째(기억해 둔 것): {time.perf_counter() - t:.2f}초")
    # 맞게 고르는지: 설치 목록에 폴더가 적힌 MSI 프로그램으로 구성요소 방식만 써서 견준다
    from bangju.core import msiinfo

    known = [p for p in progs if p.msi and p.msi_code and p.location and not programs.too_general(p.location)]
    same = diff = none = 0
    t = time.perf_counter()
    for p in known[:40]:
        got = msiinfo.components_dir(p.msi_code)
        want = p.location.rstrip("\\/")
        if not got:
            none += 1
            say(f"  - ? {p.name}: 구성요소로 못 찾음 (목록 {want})")
        elif os.path.normcase(got) == os.path.normcase(want):
            same += 1
        else:
            diff += 1
            say(f"  - ≠ {p.name}: 구성요소 {got} · 목록 {want}")
    say(f"- 목록에 폴더가 있는 MSI {len(known[:40])}개로 견줌: 같음 {same}, 다름 {diff}, 못 찾음 {none} "
        f"({time.perf_counter() - t:.1f}초)")
    t = time.perf_counter()
    orphans = programs.find_orphans(progs, reg)
    say(f"- 남은 폴더 {len(orphans)}개 ({time.perf_counter() - t:.1f}초): "
        + ", ".join(f"{o.name}" for o in orphans[:10]))
    summary["programs"] = len(progs)
    summary["orphans"] = len(orphans)


@check("B2. 시작할 때 켜지는 프로그램 읽기 (작업 관리)")
def startup_real():
    if not _need_windows():
        return
    from bangju.core import startup

    es = startup.list_entries()
    say(f"- {len(es)}개: " + ", ".join(f"{e.display}({e.where})" for e in es[:10]))


@check("B3. 바로 가기(.lnk) 읽기 — 시작 메뉴 전체")
def lnk_real():
    if not _need_windows():
        return
    from bangju.core import lnk

    roots = [os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu"),
             os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu"),
             os.path.expandvars(r"%PUBLIC%\Desktop")]
    ok = none = err = 0
    bad = []
    for r in roots:
        for dp, _dn, fn in os.walk(r):
            for f in fn:
                if not f.lower().endswith(".lnk"):
                    continue
                p = os.path.join(dp, f)
                try:
                    tgt = lnk.target(p)
                    if tgt:
                        ok += 1
                    else:
                        none += 1
                        data = open(p, "rb").read()
                        fl = int.from_bytes(data[0x14:0x18], "little") if len(data) > 0x18 else 0
                        sigs = [n for n, sig in (("env", 0xA0000001), ("known", 0xA000000B), ("props", 0xA0000009),
                                                 ("special", 0xA0000005), ("darwin", 0xA0000006))
                                if sig.to_bytes(4, "little") in data]
                        bad.append(f"{f} (flags {fl:#x} {'/'.join(sigs)})")
                except Exception as e:  # noqa: BLE001
                    err += 1
                    bad.append(f"{f} ({e})")
    say(f"- 대상 읽음 {ok}개, 대상 없음 {none}개, 오류 {err}개")
    for b in bad[:25]:
        say(f"  - {b}")
    summary["lnk"] = {"ok": ok, "none": none, "err": err}


@check("B4. 보관함 → 되돌리기 → 휴지통 → 영구 삭제 (한글·긴 경로·읽기 전용, 시험기 C:)")
def journal_real():
    if not _need_windows():
        return
    import stat

    from bangju.core import journal, recycle, winfs

    base = r"C:\bangju-점검"
    deep = os.path.join(base, *[f"아주_긴_폴더_이름_{i:02d}_가나다라마바사" for i in range(12)])  # 260자 넘게
    os.makedirs(winfs.long_path(deep), exist_ok=True)
    files = [os.path.join(base, "한글 이름 (1).txt"), os.path.join(deep, "긴 경로 안의 파일.txt"),
             os.path.join(base, "읽기 전용.txt")]
    for i, p in enumerate(files):
        with open(winfs.long_path(p), "w", encoding="utf-8") as f:
            f.write("점검 " * (i + 1))
    os.chmod(winfs.long_path(files[2]), stat.S_IREAD)
    say(f"- 긴 경로 길이 {len(files[1])}자")
    j = journal.Journal(os.path.join(os.environ["BANGJU_DATA_DIR"], "journal.db"))
    items = [journal.MoveItem(src=p, size=os.path.getsize(winfs.long_path(p)), reason="점검") for p in files]
    bid, res = j.move_files("external", "윈도우 점검", items)
    say(f"- 보관함으로: 됨 {res.ok}, 실패 {res.failed}")
    rows = j.moves(bid)
    r2 = j.restore_moves(rows)
    back = [os.path.exists(winfs.long_path(p)) for p in files]
    say(f"- 되돌리기: 됨 {r2.ok}, 실패 {r2.failed}, 원래 위치에 있음 {back}")
    bid, res = j.move_files("external", "윈도우 점검 2", [
        journal.MoveItem(src=p, size=os.path.getsize(winfs.long_path(p)), reason="점검") for p in files])
    rows = j.moves(bid)
    r3 = j.recycle_moves(rows, silent=True)
    rows = j.moves(bid)
    say(f"- 휴지통으로: 됨 {r3.ok}, 실패 {r3.failed}, 상태 {[r.state for r in rows]}")
    changed = j.verify()
    rows = j.moves(bid)
    say(f"- 기록 맞추기(verify): 바뀐 줄 {changed}, 상태 {[r.state for r in rows]}")
    r4 = j.purge_moves(rows)
    rows = j.moves(bid)
    say(f"- 영구 삭제: 됨 {r4.ok}, 실패 {r4.failed}, 상태 {[r.state for r in rows]}, 알림 {r4.notes}")
    idx = recycle.recycle_bin_index("C:\\") or {}
    left = [k for k in idx if "bangju-점검" in str(k)]
    say(f"- 휴지통에 남은 점검 파일 {len(left)}개")
    j.close()
    summary["journal"] = {"moved": res.ok, "restored": r2.ok, "recycled": r3.ok, "purged": r4.ok}


@check("B4b. 휴지통으로 보낸 것을 휴지통에서 찾기 — 짧은 경로·긴 경로 따로")
def recycle_detail():
    if not _need_windows():
        return
    import glob

    from bangju.core import journal, recycle, winfs

    root = "C:\\"
    say(f"- C: 휴지통 정보(있음, 최대 크기, 이유): {recycle._drive_recycle_info(root)}")
    sid_dirs = glob.glob(r"C:\$Recycle.Bin\S-*")
    say(f"- 휴지통 폴더: {[os.path.basename(d) for d in sid_dirs]}")
    j = journal.Journal(os.path.join(os.environ["BANGJU_DATA_DIR"], "journal-b4b.db"))
    base = r"C:\bangju-휴지통점검"
    cases = {"짧은 경로": os.path.join(base, "짧은 한글 이름.txt"),
             "긴 경로": os.path.join(base, *[f"긴_폴더_{i:02d}_가나다라마바사아자차카" for i in range(10)], "긴 경로 파일.txt")}
    for label, src in cases.items():
        os.makedirs(winfs.long_path(os.path.dirname(src)), exist_ok=True)
        with open(winfs.long_path(src), "w", encoding="utf-8") as f:
            f.write(label)
        before = {d: len(os.listdir(d)) for d in sid_dirs if os.path.isdir(d)}
        bid, res = j.move_files("external", f"휴지통 점검 {label}", [
            journal.MoveItem(src=src, size=os.path.getsize(winfs.long_path(src)), reason="점검")])
        rows = j.moves(bid)
        dst = rows[0].dst if rows else ""
        say(f"- [{label}] 원래 {len(src)}자 → 보관함 {len(dst)}자, 보관함으로 됨 {res.ok}")
        say(f"  - 휴지통에 넣을 수 있나: {recycle.can_recycle(dst, rows[0].size) if rows else '-'}")
        r = j.recycle_moves(rows, only=lambda row: recycle.can_recycle(row.dst, row.size), silent=True)
        rows = j.moves(bid)
        after = {d: len(os.listdir(d)) for d in sid_dirs if os.path.isdir(d)}
        say(f"  - 휴지통으로: 됨 {r.ok}, 실패 {r.failed}, 알림 {r.notes}, 상태 {[x.state for x in rows]}")
        say(f"  - 보관함에 남음 {os.path.exists(winfs.long_path(dst))}, 휴지통 폴더 항목 수 {before} → {after}")
        recycle.clear_cache() if hasattr(recycle, "clear_cache") else None
        idx = recycle.recycle_bin_index(root)
        found = recycle.find_in_bin(idx, dst) if idx is not None else None
        say(f"  - 휴지통 읽기: {'못 읽음' if idx is None else f'{len(idx)}개'}, 이 파일 찾음 {found}")
        if idx:
            sample = [k for k in idx if "bangju" in k.lower() or "정리대기" in k][:3]
            say(f"  - 휴지통 안 방주 것(원래 경로): {sample}")
        changed = j.verify()
        say(f"  - verify 뒤 상태 {[x.state for x in j.moves(bid)]} (바뀐 줄 {changed})")
    # 폴더째: 폴더 경로는 짧지만 안에 260자 넘는 파일이 있을 때
    fold = os.path.join(base, "폴더째")
    deep = os.path.join(fold, *[f"안쪽_긴_폴더_{i:02d}_가나다라마바사아자" for i in range(10)], "깊은 파일.txt")
    os.makedirs(winfs.long_path(os.path.dirname(deep)), exist_ok=True)
    with open(winfs.long_path(deep), "w", encoding="utf-8") as f:
        f.write("깊은 파일")
    bid, res = j.move_files("folders", "휴지통 점검 폴더째", [journal.MoveItem(src=fold, size=10, reason="점검")])
    rows = j.moves(bid)
    say(f"- [폴더째] 폴더 {len(rows[0].dst) if rows else '-'}자, 안의 파일 {len(deep) + 30}자쯤, 보관함으로 됨 {res.ok}")
    r = j.recycle_moves(rows, silent=True)
    rows = j.moves(bid)
    idx = recycle.recycle_bin_index(root) or {}
    hit = recycle.find_in_bin(idx, rows[0].dst) if rows else []
    inner_ok = None
    if hit:
        rpath = hit[0][1]
        inner = [os.path.join(dp, fn) for dp, _d, fs in os.walk(winfs.long_path(rpath)) for fn in fs]
        inner_ok = [os.path.basename(x) for x in inner]
    say(f"  - 휴지통으로: 됨 {r.ok}, 실패 {r.failed}, 알림 {r.notes}, 상태 {[x.state for x in rows]}, "
        f"휴지통에서 찾음 {bool(hit)}, 휴지통 안 폴더 속 파일 {inner_ok}")
    j.close()


@check("B5. 탐색기 오른쪽 클릭 메뉴 등록 → 확인 → 지우기 (HKCU, 시험기)")
def shellmenu_real():
    if not _need_windows():
        return
    from bangju.core import shellmenu

    err = shellmenu.register()
    say(f"- 등록: {err or '됨'}, 등록됨 {shellmenu.is_registered()}, 명령 {shellmenu.registered_command()}")
    err = shellmenu.unregister()
    say(f"- 지우기: {err or '됨'}, 등록됨 {shellmenu.is_registered()}")


@check("B6. 용량 보기: C:\\Program Files 계산 — 디스크로 vs Everything으로 (1.1.10)", 900)
def usage_real():
    if not _need_windows():
        return
    from bangju.core import everything, usage

    def run(use_ev):
        db = os.path.join(tempfile.mkdtemp(), "u.db")
        notes = []
        t = time.perf_counter()
        meta = usage.scan(r"C:\Program Files", db, progress=lambda p: p.note and notes.append(p.note),
                          use_everything=use_ev)
        dt = time.perf_counter() - t
        u = usage.UsageDB(db)
        r = u.root()
        kids = {c.name: (c.size, c.files) for c in u.children(r, 500).dirs}
        out = (dt, r.size, r.files, r.dirs_total, meta, kids, u.largest_files(r, 3), notes[-1:] if notes else [])
        u.close()
        return out

    d = run(False)
    say(f"- 디스크로: {d[0]:.1f}초, {d[1] / 1e9:.2f}GB, 파일 {d[2]:,}개, 폴더 {d[3]:,}개, 못 읽음 {d[4].get('errors')}")
    exe = everything.find_exe()
    if not exe:
        say("- Everything 없음")
        return
    everything.start(exe)
    t = time.time()
    while time.time() - t < 60 and not everything.is_db_loaded():
        time.sleep(0.5)
    say(f"- Everything 켬, 색인 {time.time() - t:.1f}초")
    try:
        e = run(True)
        say(f"- Everything으로: {e[0]:.1f}초 (방식 {e[4].get('engine')}), {e[1] / 1e9:.2f}GB, 파일 {e[2]:,}개, "
            f"폴더 {e[3]:,}개, 마지막 안내 {e[7]}")
        say(f"- 차이: 크기 {(e[1] - d[1]) / 1e6:+,.1f}MB, 파일 {e[2] - d[2]:+,}개, 폴더 {e[3] - d[3]:+,}개")
        diffs = [(n, e[5].get(n, (0, 0)), d[5].get(n, (0, 0))) for n in sorted(set(e[5]) | set(d[5]))]
        for n, (es, ef), (ds, df) in diffs:
            if es != ds or ef != df:
                say(f"  - {n}: Everything {es / 1e6:,.1f}MB·{ef:,}개 · 디스크 {ds / 1e6:,.1f}MB·{df:,}개")
        say("- 가장 큰 파일(Everything): " + ", ".join(f"{b.name} {b.size / 1e6:.0f}MB" for b in e[6]))
        summary["usage"] = f"디스크 {d[0]:.0f}초 → Everything {e[0]:.0f}초"
    finally:
        say(f"- 끄기 {everything.stop(exe)}")


@check("B7. PC 상태: 메모리(PDH)·드라이브·그래픽카드·CPU 온도·프로그램 목록")
def health_real():
    if not _need_windows():
        return
    from bangju.core import health, tasks

    m = health.memory()
    say(f"- 메모리: { {k: getattr(m, k) for k in vars(m) if not k.startswith('_')} }")
    say(f"- PDH 목록(대기·수정됨·비어 있음): {health._page_lists()}")
    say(f"- 시스템 드라이브 {health.system_drive()} 남은/전체 {health.drive_free()}")
    say(f"- 그래픽카드 {health.gpus()} · CPU 온도 {health.cpu_temp()}")
    s = tasks.Sampler()
    s.sample()
    time.sleep(1.0)
    t = time.perf_counter()
    groups = s.sample()
    say(f"- 실행 중인 프로그램 묶음 {len(groups)}개 ({time.perf_counter() - t:.2f}초): "
        + ", ".join(getattr(g, "name", "?") for g in groups[:8]))


@check("B8. Everything 켜기 → 찾기 → 끄기 (시험기에 choco로 설치)")
def everything_real():
    if not _need_windows():
        return
    from bangju.core import everything

    exe = everything.find_exe()
    say(f"- 찾은 Everything: {exe}")
    if not exe:
        return
    started = everything.start(exe)
    t = time.time()
    while time.time() - t < 30 and not everything.is_db_loaded():
        time.sleep(0.5)
    say(f"- 켬 {started}, 버전 {everything.version()}, 색인 끝 {everything.is_db_loaded()} ({time.time() - t:.1f}초)")
    say(f"- 상태: {everything.health()}")
    for q in ("notepad.exe", "ext:dll windows\\system32", "한글"):
        t = time.perf_counter()
        try:
            ans = everything.query(q, max_results=50)
            say(f"- '{q}': 전체 {getattr(ans, 'total', '?')}개, 받은 {len(getattr(ans, 'hits', []) or [])}개 "
                f"({time.perf_counter() - t:.2f}초)" + (f", 첫 줄 {ans.hits[0].path}" if getattr(ans, 'hits', None) else ""))
        except Exception as e:  # noqa: BLE001
            say(f"- '{q}': 오류 {e!r}")
    say(f"- 끄기 {everything.stop(exe)}")


@check("B9. 탐색기에서 여러 파일을 고르면: 파일마다 이름 있는 파이프로 본 창에 넘기기 (quicksend)")
def pipe_real():
    if not _need_windows():
        return
    from PySide6.QtWidgets import QApplication

    from bangju import quicksend
    from bangju.ui.main_window import MainWindow

    app = QApplication.instance()
    for w in app.topLevelWidgets():  # 앞 점검의 창이 같은 이름으로 받고 있지 않게
        if hasattr(w, "server"):
            w.server.close()
    win = MainWindow()
    win.show()
    got = []
    win.open_action = lambda a, p: got.append((a, p))
    _pump(app, 10)
    paths = [r"C:\한글 폴더\파일 1.txt", r"C:\빈칸 있는 폴더\b (2).png", r"D:\x.mp4"]
    results = []

    def send_all():
        ths = [threading.Thread(target=lambda p=p: results.append(quicksend.send_line(f"open rename {p}")))
               for p in paths]
        for t in ths:
            t.start()
        for t in ths:
            t.join()

    th = threading.Thread(target=send_all)
    th.start()
    t = time.time()
    while (th.is_alive() or len(got) < len(paths)) and time.time() - t < 10:
        app.processEvents()
        time.sleep(0.01)
    say(f"- 보낸 결과 {results}, 본 창이 받은 것 {len(got)}/{len(paths)}: {got}")
    win.server.close()
    win.close()


@check("B10. 같은 파일 찾기: C:\\Windows\\Fonts·System32 일부")
def dup_real():
    if not _need_windows():
        return
    from bangju.core import dupes, hashing, scanner

    opts = scanner.ScanOptions(roots=[r"C:\Windows\Fonts", r"C:\Windows\System32\drivers"], kinds=None, min_size=1)
    t = time.perf_counter()
    entries, _stats = scanner.collect_files(opts)
    cache = hashing.HashCache(os.path.join(os.environ["BANGJU_DATA_DIR"], "cache.db"))
    res = dupes.find_exact_duplicates(entries, cache)
    say(f"- 파일 {len(entries)}개, 같은 묶음 {len(res.groups)}개 ({time.perf_counter() - t:.1f}초)")
    cache.close()


# ---------------------------------------------------------------- C. 소리
_sound: dict = {}


def _work_root() -> str:
    """시험 파일 둘 곳: AppData의 임시 폴더는 [중복 찾기]가 '주의'로 보는 곳이라 시험기 작업 폴더(D:)에 둔다."""
    return os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()


@check("C1. 소리 파일·영상 소리: 형식만 다른 같은 소리, 화면 같고 소리만 다른 영상 ([중복 찾기] 화면 그대로)", 1200)
def sound_real():
    import sound_check

    work = tempfile.mkdtemp(prefix="bangju-sound-", dir=_work_root())
    m = sound_check.make_media(work, say)
    _sound["media"] = m
    roots = [os.path.join(work, d) for d in ("소리", "영상1", "영상2") if os.path.isdir(os.path.join(work, d))]
    rows, win, outcome = sound_check.run_dup_tab(roots, os.path.join(OUT, "screens", "C1_중복찾기.png"), say)
    ok, total = sound_check.evaluate(m, rows, outcome, say)
    say(f"\n- 기대대로 {ok}/{total}")
    summary["sound"] = f"{ok}/{total}"
    win.server.close()
    win.close()


@check("C4. 효과음(SE)만 다른 판·더빙이 다른 영상 — 소리 정밀 비교 (1.1.11)", 1500)
def sound_fine():
    import sound_check

    ok, total = sound_check.fine_experiment(tempfile.mkdtemp(prefix="bangju-fine-", dir=_work_root()), say,
                                            os.path.join(OUT, "screens", "C4_정밀비교.png"))
    say(f"\n- 기대대로 {ok}/{total}")
    summary["fine"] = f"{ok}/{total}"


@check("C3. 윈도우 소리 전부(0.55~20초)를 WAV·MP3·OGG·M4A로 — 방주 코드로 묶기 (1.1.10)", 1200)
def sound_short():
    import sound_check

    sound_check.short_experiment(tempfile.mkdtemp(prefix="bangju-short-", dir=_work_root()), say)


@check("C2. 소리 지문 방식 견주기 (C1에서 만든 파일로)", 1200)
def sound_chains():
    import sound_check

    m = _sound.get("media")
    if m is None:
        say("- C1이 시험 파일을 못 만들어서 건너뜀")
        return
    sound_check.chain_experiment(m, say)


# ---------------------------------------------------------------- 실행
def main():
    os.environ.pop("QT_QPA_PLATFORM", None) if WIN else os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    import platform

    import bangju

    say(f"# 방주 {bangju.VERSION} 윈도우 점검")
    say(f"- {platform.platform()} · Python {platform.python_version()} · {time.strftime('%Y-%m-%d %H:%M:%S')}")
    only = [x.strip() for x in os.environ.get("AUDIT_ONLY", "").split(",") if x.strip()]
    for run in CHECKS:
        if only and not any(run.title.startswith(o) for o in only):
            continue
        run()
    say("\n## 요약")
    say(f"- 오류 난 점검 {len(errors)}개" + ("".join(f"\n  - {e}" for e in errors) if errors else ""))
    say(f"- {json.dumps(summary, ensure_ascii=False)}")
    _write_report()
    # 결과는 report.md가 전부. 윈도우 시험기에서 A2 뒤 Qt를 정리하다 종료 코드 1이 나서(앱과 무관) 바로 끝낸다
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
