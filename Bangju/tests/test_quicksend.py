"""탐색기 메뉴 빠른 넘기기: PySide6 없이 본 창의 로컬 연결로 한 줄 보내기."""

import os
import subprocess
import sys
import threading
import time
import uuid

import pytest

from bangju import quicksend


def test_args():
    assert quicksend.folder_action(["main.py", "--convert", '"D:"']) == ("convert", os.path.normpath("D:\\"))
    assert quicksend.folder_action(["main.py", "--rename-in", "/a/b"])[0] == "rename-in"
    assert quicksend.folder_action(["main.py"]) is None
    assert quicksend.try_forward(["main.py", "--elevated", "--rename", "/x"]) is False


def test_no_window_claims_once(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(quicksend, "server_name", lambda: "Bangju-test-" + uuid.uuid4().hex)
    monkeypatch.setattr(quicksend, "WAIT_FOR_WINDOW", 0.6)
    # 창이 없으면 처음 것이 켤 차례 (False = 앱을 정상으로 켠다)
    assert quicksend.try_forward(["m", "--rename", str(tmp_path)]) is False
    assert os.path.exists(tmp_path / quicksend.CLAIM_NAME)
    # 다른 것이 켜는 중이면 기다리다가, 표시가 오래되면 이어받는다
    os.utime(tmp_path / quicksend.CLAIM_NAME, (time.time() - 100, time.time() - 100))
    assert quicksend.launch_claim() is True
    assert quicksend.launch_claim() is False
    quicksend.release_claim()
    assert not os.path.exists(tmp_path / quicksend.CLAIM_NAME)


def test_light_import():
    code = "import sys; import bangju.quicksend; print('PySide6' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=os.path.dirname(os.path.dirname(__file__)), check=True)
    assert out.stdout.strip() == "False"


@pytest.mark.skipif(os.name == "nt", reason="리눅스에서 QLocalServer(유닉스 소켓)로 확인")
def test_send_to_qlocalserver(tmp_path, monkeypatch):
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtNetwork import QLocalServer

    app = QCoreApplication.instance() or QCoreApplication([])
    name = "Bangju-test-" + uuid.uuid4().hex
    monkeypatch.setattr(quicksend, "server_name", lambda: name)
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    got = []
    server = QLocalServer()
    assert server.listen(name)

    def on_conn():
        while server.hasPendingConnections():
            s = server.nextPendingConnection()

            def read(s=s):
                if s.canReadLine():
                    got.append(bytes(s.readLine().data()).decode("utf-8").strip())
                    s.write(b'{"ok": true}\n')
                    s.flush()
            s.readyRead.connect(read)

    server.newConnection.connect(on_conn)
    files = [str(tmp_path / f"사진 {i}.jpg") for i in range(12)]
    results = []

    def worker(p):
        results.append(quicksend.try_forward(["main.py", "--convert", p]))

    threads = [threading.Thread(target=worker, args=(p,)) for p in files]
    for t in threads:
        t.start()
    end = time.time() + 10
    while any(t.is_alive() for t in threads) and time.time() < end:
        app.processEvents()
        time.sleep(0.005)
    server.close()
    assert results == [True] * len(files)
    assert sorted(got) == sorted(f"open convert {p}" for p in files)
