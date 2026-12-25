"""[파일 찾기]의 압축파일 안 보기 (1.1.4~1.1.6). 1.1.6에서 search_tab.py에서 나눴다.

압축을 풀지 않고 목록만 읽어 폴더처럼 보여 주고, 파일을 하나씩 꺼내서 열거나 고른 폴더에 꺼낸다.
1.1.6: 암호가 걸린 압축은 암호를 묻는다. 암호는 방주를 닫을 때까지 메모리에만 두고(파일·설정에 안 씀),
       암호 걸린 것의 썸네일도 디스크에 저장하지 않는다.
1.1.7: 꺼내 연 임시 사본은 닫을 때·30분 뒤 정리(고치지 않았고 열려 있지 않은 것만, archive_view.clean_temp).
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QLabel, QLineEdit, QMessageBox, QTreeWidgetItem,
    QTreeWidgetItemIterator, QVBoxLayout,
)

from bangju.core import archive_view, fmt, winfs
from bangju.ui import util

# 목록 줄에 붙이는 값 (search_tab.py도 여기 것을 쓴다)
PATH_ROLE = Qt.ItemDataRole.UserRole + 1
DIR_ROLE = Qt.ItemDataRole.UserRole + 30  # 1.1.3: 폴더 줄 (펼치면 안을 보여 줌)
LOADED_ROLE = Qt.ItemDataRole.UserRole + 31  # 1.1.3: 안을 이미 읽음
ARC_ROLE = Qt.ItemDataRole.UserRole + 32  # 1.1.4: 압축파일 경로 (압축파일 줄과 그 안의 줄)
INNER_ROLE = Qt.ItemDataRole.UserRole + 33  # 1.1.4: 압축 안 폴더 경로 ('' = 맨 위)
MEMBER_ROLE = Qt.ItemDataRole.UserRole + 34  # 1.1.5: 압축 안 파일 (원래 이름, 인코딩, 크기, 시각, 암호 걸림)
PW_ROLE = Qt.ItemDataRole.UserRole + 35  # 1.1.6: '암호 넣기' 줄 (압축파일 경로)
MAX_RESULTS = 2000
MAX_CHILDREN = 3000
PROBE_LIMIT = 64 * 1024 * 1024  # 암호 확인용으로 꺼내 볼 파일의 최대 크기


class ArchiveThread(QThread):
    """압축파일 안 목록을 읽는다 (풀지 않음, 1.1.4)."""

    done = Signal(str, object)

    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def run(self):
        try:
            listing = archive_view.read(self.path)
        except Exception as e:  # noqa: BLE001
            listing = archive_view.Listing(note=f"열 수 없어요 ({e})")
        self.done.emit(self.path, listing)


class ExtractThread(QThread):
    """압축파일에서 파일 몇 개를 꺼낸다 (1.1.5). dest가 비면 미리 보기용 임시 폴더에."""

    done = Signal(list, list, list)  # 꺼낸 경로들, [(이름, 이유)], 암호가 필요한 것 [(member, 틀렸는지)]

    def __init__(self, members: list[tuple], dest: str = ""):
        super().__init__()
        self.members, self.dest = members, dest

    def run(self):
        paths, errors, need = [], [], []
        for m in self.members:
            arc, raw, enc, _size, locked = m
            try:
                if self.dest:
                    import shutil

                    tmp = archive_view.make_work_dir("x")  # %TEMP%\Bangju-임시 (1.1.7)
                    try:
                        got = archive_view.extract_member(arc, raw, enc, tmp)
                        out = winfs.unique_path(os.path.join(self.dest, os.path.basename(got)))
                        shutil.move(got, out)
                    finally:
                        archive_view.remove_tree(tmp)
                    paths.append(out)
                else:
                    paths.append(archive_view.extract_for_preview(arc, raw, enc, locked))
            except archive_view.NeedPassword as e:
                need.append((m, e.wrong))
            except Exception as e:  # noqa: BLE001
                errors.append((raw.rpartition("/")[2] or raw, str(e)))
        self.done.emit(paths, errors, need)


class PasswordCheck(QThread):
    """넣은 암호가 맞는지 뒤에서 확인한다 (1.1.6). probe가 없으면 목록을 읽어 보고, 있으면 그 작은 파일을 꺼내 본다."""

    done = Signal(str, str, object, str)  # 압축파일, 암호, 새 목록(목록으로 확인했을 때) 또는 None, ok|wrong|이유

    def __init__(self, arc: str, password: str, probe: tuple[str, str] | None):
        super().__init__()
        self.arc, self.password, self.probe = arc, password, probe

    def run(self):
        listing, result = None, "ok"
        try:
            if self.probe is None:
                listing = archive_view.read(self.arc, password=self.password)
                if listing.need_password:
                    listing, result = None, "wrong"
            else:
                raw, enc = self.probe
                archive_view.read_member(self.arc, raw, enc, PROBE_LIMIT, password=self.password)
        except archive_view.NeedPassword:
            result = "wrong"
        except Exception as e:  # noqa: BLE001 - 확인은 못 했지만 암호는 넣어 둔다
            result = str(e) or "알 수 없음"
        self.done.emit(self.arc, self.password, listing, result)


class PasswordDialog(QDialog):
    """압축파일 암호 넣기 (1.1.6)."""

    def __init__(self, parent, arc: str, wrong: bool = False):
        super().__init__(parent)
        self.setWindowTitle("압축파일 암호")
        lay = QVBoxLayout(self)
        name = os.path.basename(arc)
        if len(name) > 60:
            name = name[:28] + "…" + name[-28:]
        msg = QLabel(f"‘{name}’\n" + ("암호가 맞지 않아요. 다시 넣어 주세요." if wrong else
                                      "암호가 걸려 있어요. 암호를 넣어 주세요."))
        msg.setWordWrap(True)
        if wrong:
            msg.setStyleSheet("color:#cf222e")
        lay.addWidget(msg)
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setPlaceholderText("암호")
        lay.addWidget(self.edit)
        show = QCheckBox("암호 보이기")
        show.toggled.connect(lambda on: self.edit.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        lay.addWidget(show)
        note = QLabel("암호는 방주를 닫을 때까지만 기억하고, 파일이나 설정 어디에도 저장하지 않아요.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#57606a")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = bb.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("확인")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        ok.setEnabled(False)
        self.edit.textChanged.connect(lambda t: ok.setEnabled(bool(t)))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.setMinimumWidth(min(420, max(300, self.sizeHint().width())))
        self.edit.setFocus()

    @staticmethod
    def ask(parent, arc: str, wrong: bool = False) -> str | None:
        dlg = PasswordDialog(parent, arc, wrong)
        try:
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            return dlg.edit.text() or None
        finally:
            dlg.edit.clear()
            dlg.deleteLater()


class ArchiveMixin:
    """SearchTab에 섞어 쓰는 압축파일 안 보기. self.tree·status·scope·thumb_service 등은 SearchTab 것."""

    def _init_archive(self):
        self._arc_cache: dict = {}
        self._arc_wait: dict = {}
        self._arc_threads: dict = {}
        self._pw_declined: set[str] = set()  # 이번 실행에서 암호 창을 취소한 압축 (들어갈 때 다시 묻지 않음)
        self._pw_busy: dict = {}  # 암호를 확인하는 중인 압축
        # 1.1.7: 압축에서 꺼내 열었던 임시 사본은 켜고 20초 뒤·10분마다 30분 지난 것을, 닫을 때는 모두 정리한다
        # (고친 것·다른 프로그램이 열고 있는 것은 남김). 썸네일·꺼내기 작업 폴더 남은 것도.
        QTimer.singleShot(20000, self, self._clean_previews)
        self._clean_timer = QTimer(self)
        self._clean_timer.setInterval(10 * 60 * 1000)
        self._clean_timer.timeout.connect(self._clean_previews)
        self._clean_timer.start()

    def _keep(self, t):
        """끝날 때까지 붙잡아 두는 일꾼 (닫을 때 shutdown이 기다린다)."""
        t.finished.connect(lambda t=t: self._threads.remove(t) if t in self._threads else None)
        self._threads.append(t)

    @staticmethod
    def _clean_previews():
        import threading

        threading.Thread(target=archive_view.clean_temp, daemon=True).start()

    def _archive_shutdown(self):
        """닫을 때: 꺼내 연 사본 중 지금 열려 있지 않고 고치지 않은 것은 모두 지운다 (열려 있으면 다음에 켤 때)."""
        self._clean_timer.stop()
        try:
            archive_view.clean_temp(min_age=0)
        except Exception:  # noqa: BLE001 - 정리 때문에 닫기가 막히면 안 된다
            pass

    @staticmethod
    def _mark_archive(it, arc: str, inner: str = ""):
        it.setData(0, ARC_ROLE, arc)
        it.setData(0, INNER_ROLE, inner)
        it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

    @staticmethod
    def _note_item(text: str, warn: bool = False):
        n = util.SortItem()
        n.setText(0, text)
        n.setFlags(Qt.ItemFlag.ItemIsEnabled)
        n.setForeground(0, util.risk_color("caution") if warn else util.risk_color(""))
        util.set_sort_keys(n, {0: "\uffff", 2: -2, 3: -1})
        return n

    @staticmethod
    def _pw_item(arc: str, listing):
        n = util.SortItem()
        n.setText(0, ("🔒 암호가 맞지 않아요" if listing.wrong_password else "🔒 암호가 걸려 있어요")
                  + " — 두 번 누르면 암호를 넣어요")
        n.setToolTip(0, f"{arc}\n파일 이름까지 암호로 감싼 압축이라, 암호를 넣어야 안이 보여요")
        n.setData(0, PW_ROLE, arc)
        n.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        n.setForeground(0, util.risk_color("caution"))
        util.set_sort_keys(n, {0: "\uffff", 2: -2, 3: -1})
        return n

    # ---------- 목록 읽기 ----------
    def _with_listing(self, arc: str, then):
        """목록을 읽어 두었으면 바로, 아니면 뒤에서 읽고 then(listing)을 부른다."""
        if arc in self._arc_cache:
            then(self._arc_cache[arc])
            return
        self._arc_wait.setdefault(arc, []).append(then)
        if arc in self._arc_threads:
            return
        t = ArchiveThread(arc)
        t.done.connect(self._on_archive)
        t.finished.connect(lambda a=arc: self._arc_threads.pop(a, None))
        self._arc_threads[arc] = t
        t.start()

    def _on_archive(self, arc: str, listing):
        self._arc_cache[arc] = listing
        while len(self._arc_cache) > 20:  # 최근 것만 기억
            self._arc_cache.pop(next(iter(self._arc_cache)))
        for then in self._arc_wait.pop(arc, []):
            try:
                then(listing)
            except RuntimeError:  # 그사이 목록을 새로 채워 줄이 없어짐
                continue
        self._maybe_ask_password(arc, listing)

    def _load_archive(self, item):
        item.setData(0, LOADED_ROLE, True)
        arc = item.data(0, ARC_ROLE)
        if arc not in self._arc_cache:
            item.addChild(self._note_item("압축파일 안을 읽는 중…"))

        def fill(listing, item=item):
            item.takeChildren()
            self._fill_archive(item, listing)

        self._with_listing(arc, fill)

    def _archive_item(self, arc: str, e, enc: str, where: str):
        ch = util.SortItem()
        ch.setText(0, f"{e.name}  🔒" if e.encrypted else e.name)
        ch.setText(1, where)
        ch.setText(2, fmt.size(e.size) if (e.size or not e.is_dir) else "")
        ch.setText(3, fmt.when(e.mtime) if e.mtime else "")
        util.set_sort_keys(ch, {2: e.size, 3: e.mtime or 0})
        ch.setData(0, ARC_ROLE, arc)
        tip = f"{arc}\n압축 안: {e.inner}"
        if e.is_dir:
            tip += f"\n파일 {e.files:,}개"
        else:
            tip += "\n🔒 암호가 걸린 파일이에요" if e.encrypted else ""
            tip += "\n두 번 누르면 꺼내서 열어요"
        ch.setToolTip(0, tip)
        ch.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        if e.is_dir:
            f = ch.font(0)
            f.setBold(True)
            ch.setFont(0, f)
            self._mark_archive(ch, arc, e.inner)
        else:
            ch.setData(0, MEMBER_ROLE, (e.raw, enc, e.size, e.mtime, e.encrypted))
        return ch

    def _fill_archive(self, item, listing):
        arc = item.data(0, ARC_ROLE)
        inner = item.data(0, INNER_ROLE) or ""
        entries = listing.children.get(inner, [])
        base = os.path.basename(arc)
        where = f"{base} › {inner}" if inner else base
        kids = [self._archive_item(arc, e, listing.encoding, where) for e in entries[:MAX_CHILDREN]]
        note = listing.note if not inner else ""
        if listing.need_password and not inner:
            kids.append(self._pw_item(arc, listing))
            note = ""
        elif not note and not entries:
            note = "(비어 있어요)"
        elif len(entries) > MAX_CHILDREN:
            note = f"… {len(entries) - MAX_CHILDREN:,}개 더 있어요"
        if note:
            kids.append(self._note_item(note, bool(listing.note)))
        item.addChildren(kids)
        if not inner and not listing.note:
            self.status.setText(f"‘{base}’ 안: 파일 {listing.total_files:,}개 · 풀면 {fmt.size(listing.total_size)} "
                                "(풀지 않고 목록만 봤어요)" + self._lock_hint(arc, listing))

    @staticmethod
    def _lock_hint(arc: str, listing) -> str:
        if not listing.encrypted:
            return ""
        if archive_view.password_for(arc) is not None:
            return f" · 🔒 암호 걸린 파일 {listing.encrypted:,}개 (암호 넣음)"
        return f" · 🔒 암호 걸린 파일 {listing.encrypted:,}개 (열 때 암호를 물어요)"

    def _show_archive_scope(self):
        """찾을 곳이 압축파일(안)일 때: 그 안의 목록을 결과 칸에 보여 준다 (1.1.5)."""
        arc, inner = self.scope, self.scope_inner or ""
        seq = self._seq
        if arc not in self._arc_cache:
            self.tree.clear()
            self._sync_gallery()
            self.status.setText(f"‘{os.path.basename(arc)}’ 안을 읽는 중…")

        def show(listing, seq=seq):
            if seq != self._seq or self.scope != arc:
                return
            text = self.box.text().strip().casefold()
            deep = self.scope_deep.isChecked()
            if text:
                import fnmatch

                pat = text if any(c in text for c in "*?") else f"*{text}*"
                entries = [e for e in listing.all_under(inner) if fnmatch.fnmatch(e.name.casefold(), pat)]
            elif deep:
                entries = listing.files_under(inner)
            else:
                entries = listing.children.get(inner, [])
            base = os.path.basename(arc)
            items = []
            for e in entries[:MAX_RESULTS]:
                parent = e.inner.rpartition("/")[0]
                items.append(self._archive_item(arc, e, listing.encoding, f"{base} › {parent}" if parent else base))
            if listing.need_password:
                items.append(self._pw_item(arc, listing))
            self.tree.setUpdatesEnabled(False)
            self.tree.clear()
            self.tree.addTopLevelItems(items)
            self.sorter.apply()
            self.tree.setUpdatesEnabled(True)
            self._sync_gallery()
            if listing.note and not entries:
                self.status.setText(listing.note + (" · 아래 줄을 두 번 누르면 암호를 넣어요"
                                                    if listing.need_password else ""))
                return
            more = f" (앞의 {MAX_RESULTS:,}개만 보여요)" if len(entries) > MAX_RESULTS else ""
            where = "안 전체" if deep or text else "바로 안"
            self.status.setText(f"‘{base}{' › ' + inner if inner else ''}’ {where} {len(entries):,}개{more} · "
                                "압축을 풀지 않고 목록만 봐요. 파일을 두 번 누르면 꺼내서 열어요"
                                + self._lock_hint(arc, listing))

        self._with_listing(arc, show)

    # ---------- 압축 안 파일 꺼내기 (1.1.5) ----------
    @staticmethod
    def _members(items) -> list[tuple]:
        out = []
        for it in items:
            mem = it.data(0, MEMBER_ROLE)
            if mem and it.data(0, ARC_ROLE):
                raw, enc, size = mem[0], mem[1], mem[2]
                locked = bool(mem[4]) if len(mem) > 4 else False
                out.append((it.data(0, ARC_ROLE), raw, enc, size, locked))
        return out

    def _extract(self, items, open_after: bool = False, dest: str = ""):
        self._extract_members(self._members(items), open_after, dest)

    def _extract_members(self, members: list[tuple], open_after: bool = False, dest: str = ""):
        if not members:
            return
        if open_after and len(members) > 10:
            members = members[:10]
        # 1.1.6: 암호가 걸린 것이 있는데 암호를 아직 모르면 먼저 묻는다
        ask = next((m[0] for m in members if m[4] and archive_view.password_for(m[0]) is None), None)
        if ask:
            self._ask_password(ask, after=lambda ok: ok and self._extract_members(members, open_after, dest))
            return
        t = ExtractThread(members, dest)
        t.done.connect(lambda paths, errors, need, o=open_after, d=dest: self._on_extracted(paths, errors, need, o, d))
        self._keep(t)
        size = sum(m[3] for m in members)
        self.status.setText(f"압축파일에서 {len(members):,}개({fmt.size(size)})를 꺼내는 중…")
        t.start()

    def _on_extracted(self, paths: list, errors: list, need: list, open_after: bool, dest: str):
        if open_after:
            for p in paths:
                util.open_path(p)
            if paths:
                self.status.setText("꺼내서 열었어요 (임시 사본이라 방주를 닫으면 지워져요. 고쳐서 저장할 거면 "
                                    "다른 곳에 '다른 이름으로 저장' 해 주세요).")
        elif paths:
            self.status.setText(f"{len(paths):,}개를 꺼냈어요: {dest}")
            if dest:
                util.reveal(paths[0])
        if errors:
            QMessageBox.information(self, "압축파일에서 꺼내기", "꺼내지 못한 것:\n" + "\n".join(
                f"• {name}: {why}" for name, why in errors[:10]))
        if need:  # 1.1.6: 암호가 없거나 틀렸음 → 다시 묻고, 맞으면 그것만 다시 꺼낸다
            arc = need[0][0][0]
            again = [m for m, _w in need if m[0] == arc]
            wrong = any(w for _m, w in need)
            self._ask_password(arc, wrong=wrong,
                               after=lambda ok: ok and self._extract_members(again, open_after, dest))

    def _extract_to(self, items):
        members = self._members(items)  # 폴더 고르는 사이에 목록이 바뀌어도 되게 먼저 적어 둔다
        d = QFileDialog.getExistingDirectory(self, "꺼낼 폴더 고르기")
        if d:
            self._extract_members(members, dest=os.path.normpath(d))

    # ---------- 암호 (1.1.6) ----------
    def _locked(self, arc: str) -> bool:
        lst = self._arc_cache.get(arc)
        return bool(lst and (lst.need_password or lst.encrypted))

    def _maybe_ask_password(self, arc: str, listing):
        """압축 안을 처음 볼 때 암호가 걸려 있으면 한 번 묻는다 (취소하면 이번 실행 동안 들어갈 때는 다시 안 물음)."""
        if arc in self._pw_declined or arc in self._pw_busy or not self.isVisible():
            return
        if listing.need_password or (listing.encrypted and archive_view.password_for(arc) is None):
            QTimer.singleShot(0, self, lambda: self._ask_password(arc, wrong=listing.wrong_password))

    def _ask_password(self, arc: str, wrong: bool = False, after=None):
        """암호 창. 넣으면 뒤에서 맞는지 확인하고, 맞으면 목록·썸네일을 다시 그린다. after(맞았는지)."""
        if arc in self._pw_busy or getattr(self, "_pw_open", False):
            return
        self._pw_open = True
        try:
            pw = PasswordDialog.ask(self, arc, wrong)
        finally:
            self._pw_open = False
        if pw is None:
            self._pw_declined.add(arc)
            lst = self._arc_cache.get(arc)
            if lst is not None and lst.need_password:
                self.status.setText("🔒 암호를 넣지 않았어요. '암호가 걸려 있어요' 줄을 두 번 누르면 다시 물어요.")
            else:
                self.status.setText("🔒 암호를 넣지 않았어요. 이름만 보이고, 파일을 열 때 다시 물어요 "
                                    "(오른쪽 클릭 → '암호 넣기…').")
            if after:
                after(False)
            return
        listing = self._arc_cache.get(arc)
        by_list = listing is None or listing.need_password
        probe = None
        if not by_list:
            small = [e for e in listing.files_under("") if e.encrypted and e.size <= PROBE_LIMIT]
            if small:
                e = min(small, key=lambda e: e.size)
                probe = (e.raw, listing.encoding)
            else:  # 확인해 볼 작은 파일이 없음 → 그냥 넣어 둔다 (틀리면 열 때 다시 물음)
                self._password_ok(arc, pw, None)
                if after:
                    after(True)
                return
        t = PasswordCheck(arc, pw, probe)
        t.done.connect(lambda a, p, lst, res, after=after: self._on_pw_checked(a, p, lst, res, after))
        t.finished.connect(lambda a=arc, t=t: self._pw_busy.pop(a, None) if self._pw_busy.get(a) is t else None)
        self._pw_busy[arc] = t
        self._keep(t)
        self.status.setText("🔒 암호가 맞는지 확인하는 중…")
        t.start()

    def _on_pw_checked(self, arc: str, pw: str, listing, result: str, after):
        self._pw_busy.pop(arc, None)
        if result == "wrong":
            self._ask_password(arc, wrong=True, after=after)
            return
        self._password_ok(arc, pw, listing)
        if result != "ok":
            self.status.setText(f"🔒 암호를 넣어 두었어요 (맞는지 확인하지 못했어요: {result})")
        if after:
            after(True)

    def _password_ok(self, arc: str, pw: str, listing):
        archive_view.set_password(arc, pw)
        self._pw_declined.discard(arc)
        if listing is not None:
            self._arc_cache[arc] = listing
        self.thumb_service.forget_failures()  # 암호가 없어 못 만든 썸네일을 다시
        self.status.setText("🔒 암호가 맞아요. 방주를 닫을 때까지 기억해요.")
        self._reload_archive(arc)

    def _reload_archive(self, arc: str):
        """암호를 넣은 뒤 그 압축의 목록을 다시 그린다 (찾을 곳이면 결과 칸, 펼친 줄이면 그 아래)."""
        if self.scope_inner is not None and os.path.normcase(self.scope) == os.path.normcase(arc):
            self._search()
            return
        rows = []
        itr = QTreeWidgetItemIterator(self.tree)
        while itr.value():
            it = itr.value()
            if it.data(0, PATH_ROLE) and it.data(0, ARC_ROLE) == arc and it.data(0, LOADED_ROLE):
                rows.append(it)
            itr += 1
        for it in rows:
            it.takeChildren()
            it.setData(0, LOADED_ROLE, False)
            if it.isExpanded():
                self._load_archive(it)
        self._sync_gallery()

    def _archive_menu(self, m, arc: str):
        """압축 줄의 오른쪽 클릭 메뉴에 '암호 넣기…' (암호가 걸린 압축일 때)."""
        if self._locked(arc):
            has = archive_view.password_for(arc) is not None
            m.addAction("🔒 암호 다시 넣기…" if has else "🔒 암호 넣기…", lambda: self._ask_password(arc))
