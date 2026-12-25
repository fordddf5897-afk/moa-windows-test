"""작업 관리 (0.13): 분류·경고·시작 프로그램 값."""

import os

from bangju.core import health, startup, tasks
from bangju.core.health import GB, Checker, Memory, Snapshot


def test_classify_known_and_unknown():
    assert tasks.classify("svchost.exe", "")[2] == tasks.CORE
    assert tasks.classify("Explorer.EXE", r"C:\Windows\explorer.exe")[2] == tasks.WINDOWS
    name, desc, safety = tasks.classify("foo.exe", os.path.join(os.sep, "apps", "foo.exe"), "Foo 앱", "Foo Inc")
    assert (name, safety) == ("Foo 앱", tasks.APP) and "Foo Inc" in desc
    assert tasks.classify("mystery.exe", "")[2] == tasks.UNKNOWN


def test_sampler_groups_and_self():
    if not tasks.available():
        return
    s = tasks.Sampler()
    groups = s.sample(details=True)
    me = [g for g in groups if g.key == tasks.SELF_KEY]
    assert me and me[0].safety == tasks.SELF and not me[0].can_end
    assert os.getpid() in tasks.protected_pids(groups)
    assert all(g.mem >= 0 and g.count >= 1 for g in groups)


def _g(key, mem, cpu=0.0, hung=False, safety=tasks.APP):
    return tasks.Group(key=key, name=key, desc="", safety=safety, mem=mem, cpu=cpu, hung=hung,
                       procs=[tasks.Proc(1, key)])


def _snap(t, used=4 * GB, commit=8 * GB, cpu=10.0, groups=(), disk=(100 * GB, 500 * GB), gpus=()):
    total = 16 * GB
    return Snapshot(at=t, mem=Memory(total=total, used=used, cache=(total - used) // 2, free=(total - used) // 2,
                                     commit=commit, commit_limit=32 * GB),
                    cpu=cpu, groups=list(groups), gpus=list(gpus), disk_free=disk[0], disk_total=disk[1])


def test_checker_calm():
    assert Checker().check(_snap(0)) == []


def test_checker_ram_commit_disk_gpu():
    c = Checker()
    a = c.check(_snap(0, used=int(15.2 * GB), commit=int(31 * GB), disk=(3 * GB, 500 * GB),
                      gpus=[health.GPU("RTX", temp=91, mem_used=int(15.6 * GB), mem_total=16 * GB)],
                      groups=[_g("chrome", 5 * GB)]))
    keys = {x.key: x.level for x in a}
    assert keys["ram"] == health.DANGER and keys["commit"] == health.DANGER
    assert keys["disk"] == health.DANGER and keys["gputemp0"] == health.DANGER and "vram0" in keys
    assert a[0].level == health.DANGER  # 위험이 먼저
    ram = next(x for x in a if x.key == "ram")
    assert "chrome" in ram.text


def test_checker_cpu_needs_time_and_hung():
    c = Checker()
    assert not [x for x in c.check(_snap(0, cpu=99)) if x.key == "cpu"]
    assert [x for x in c.check(_snap(61, cpu=99, groups=[_g("game", GB, cpu=80)])) if x.key == "cpu"]
    assert not [x for x in c.check(_snap(62, cpu=20)) if x.key == "cpu"]
    c.check(_snap(100, groups=[_g("app", GB, hung=True)]))
    a = c.check(_snap(112, groups=[_g("app", GB, hung=True)]))
    assert [x for x in a if x.key == "hung:app"]


def test_checker_leak():
    c = Checker()
    out = []
    for i in range(11):  # 10분 동안 1분마다 +0.2GB
        out = c.check(_snap(i * 60, groups=[_g("leaky", int((1.0 + 0.2 * i) * GB))]))
    assert [x for x in out if x.key == "leak:leaky"]
    c2 = Checker()
    for i in range(11):  # 그대로면 경고 없음
        out = c2.check(_snap(i * 60, groups=[_g("calm", 3 * GB)]))
    assert not [x for x in out if x.key.startswith("leak")]


def test_startup_values_and_commands():
    assert startup.is_enabled_value(startup.approved_value(True))
    assert not startup.is_enabled_value(startup.approved_value(False, 0))
    assert startup.is_enabled_value(None) and not startup.is_enabled_value(bytes([7] + [0] * 11))
    assert len(startup.approved_value(False)) == 12
    assert startup.exe_from_command('"C:\\A B\\x.exe" --tray') == "C:\\A B\\x.exe"
    assert startup.exe_from_command("C:\\Program Files\\S\\s.exe -silent") == "C:\\Program Files\\S\\s.exe"
    assert startup.exe_from_command("cmd /c c:\\t\\run.bat") == "c:\\t\\run.bat"


def test_watch_state_health(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    from bangju.core import watchctl

    st = watchctl.load_state()
    assert st["health"] is False and not watchctl.needed(st)
    st = watchctl.save_state(health=True)
    assert watchctl.needed(st) and st["enabled"] is False


def test_disk_uses_free_gb_not_percent():
    """0.13.1: 큰 드라이브에서 19GB 남았다고 경고하지 않는다."""
    c = Checker()
    assert not [x for x in c.check(_snap(0, disk=(int(19.3 * GB), 1000 * GB))) if x.key == "disk"]
    a = [x for x in c.check(_snap(1, disk=(8 * GB, 1000 * GB))) if x.key == "disk"]
    assert a and a[0].level == health.WARN and "남은 용량" in a[0].title
    a = [x for x in c.check(_snap(2, disk=(3 * GB, 1000 * GB))) if x.key == "disk"]
    assert a and a[0].level == health.DANGER


def test_notify_gate(tmp_path):
    path = tmp_path / "seen.json"
    g = health.NotifyGate(path)
    disk = health.Alert("disk", health.WARN, "d", "")
    ram = health.Alert("ram", health.WARN, "r", "")
    assert [a.key for a in g.pick([disk, ram], now=0)] == ["disk", "ram"]
    assert g.pick([disk, ram], now=60) == []  # 바로 다시는 안 알림
    assert [a.key for a in g.pick([disk, ram], now=31 * 60)] == ["ram"]  # 메모리는 30분 뒤, 드라이브는 아직
    g2 = health.NotifyGate(path)  # 트레이를 다시 켜도 기억
    assert g2.pick([disk], now=2 * 3600) == []
    assert [a.key for a in g2.pick([disk], now=25 * 3600)] == ["disk"]  # 하루 뒤
    worse = health.Alert("ram", health.DANGER, "r", "")
    assert [a.key for a in g2.pick([worse], now=31 * 60 + 10)] == ["ram"]  # 더 위험해지면 바로
    assert g2.pick([health.Alert("cpu", health.WARN, "c", "")], muted=["cpu"], now=99) == []
    assert health.kind("leak:chrome.exe") == "leak" and health.kind("gputemp0") == "gputemp"


def test_cpu_temp_from_lhm_and_alert():
    d = {"Text": "Sensor", "Children": [{"Text": "PC", "Children": [
        {"Text": "AMD Ryzen 7 7800X3D", "ImageURL": "images_icon/cpu.png", "Children": [
            {"Text": "Temperatures", "Children": [
                {"Text": "Core (Tctl/Tdie)", "Value": "96.5 °C", "SensorId": "/amdcpu/0/temperature/2",
                 "Type": "Temperature"},
                {"Text": "CCD1 (Tdie)", "Value": "90,0 °C", "SensorId": "/amdcpu/0/temperature/3"}]}]},
        {"Text": "RTX", "ImageURL": "images_icon/nvidia.png", "Children": [
            {"Text": "GPU Core", "Value": "99.0 °C", "SensorId": "/gpu-nvidia/0/temperature/0"}]}]}]}
    t = health.parse_lhm(d)
    assert t is not None and t.temp == 96.5 and "Ryzen" in t.name
    c = Checker()
    s0 = _snap(0)
    s0.cpu_temp = t
    assert not [x for x in c.check(s0) if x.key == "cputemp"]  # 잠깐 뜨거운 건 괜찮음
    s1 = _snap(61)
    s1.cpu_temp = t
    assert [x for x in c.check(s1) if x.key == "cputemp"]
    assert health.parse_lhm({"Text": "x"}) is None


def test_store_startup_names():
    assert startup.store_display("5319275A.WhatsAppDesktop_cv1g1gvanyjgm\\WhatsAppStartupTask") == "WhatsAppDesktop"
    e = startup.Entry("Foo", "", "", "store", True)
    assert e.ident == "store|Foo" and not e.machine


def test_lhm_hint_states(monkeypatch):
    monkeypatch.setattr(health, "lhm_state", "ok")
    assert health.lhm_hint(True) == ""
    monkeypatch.setattr(health, "lhm_state", "server_off")
    assert "꺼져 있어요" in health.lhm_hint(False)
    assert "웹 서버" in health.lhm_hint(True)
    monkeypatch.setattr(health, "lhm_state", "no_cpu")
    monkeypatch.setattr(health, "pawnio_installed", lambda: False)
    assert "PawnIO" in health.lhm_hint(True)
    monkeypatch.setattr(health, "pawnio_installed", lambda: True)
    assert "관리자" in health.lhm_hint(True)


def test_cpu_temp_tries_other_addresses(monkeypatch):
    """0.13.3: 127.0.0.1이 안 받아도 이 PC의 다른 주소에서 읽고, 된 주소를 앞으로."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    body = json.dumps({"Text": "Sensor", "Children": [{"Text": "CPU X", "ImageURL": "images_icon/cpu.png", "Children": [
        {"Text": "CPU Package", "Value": "55.0 °C", "SensorId": "/intelcpu/0/temperature/0"}]}]}).encode()

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        monkeypatch.setattr(health, "LHM_PORT", srv.server_address[1])
        monkeypatch.setattr(health, "_lhm_hosts", ["127.0.0.9", "127.0.0.1"])  # 앞 주소는 안 받음
        monkeypatch.setattr(health, "_lhm_retry", 0.0)
        t = health.cpu_temp()
        assert t is not None and t.temp == 55.0 and health.lhm_state == "ok"
        assert health._lhm_hosts[0] == "127.0.0.1"
    finally:
        srv.shutdown()
