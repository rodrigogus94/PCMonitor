"""Dados sintéticos (sem informação pessoal) para testar diagnostics.analyze()."""
import datetime as dt

NOW = dt.datetime(2026, 11, 20, 12, 0, 0)


def _t(days_ago, hour=3):
    return (NOW - dt.timedelta(days=days_ago)).replace(hour=hour, minute=0, second=0).isoformat(timespec="seconds")


def bad_pc():
    """PC com muitos problemas ao mesmo tempo (exercita quase todas as regras)."""
    codes = [0x1A, 0x50, 0x3B, 0x0A, 0x139, 0x1E]
    return {
        "os": {"caption": "Microsoft Windows 11 Pro", "build": "26300", "version": "10.0.26300", "display": "25H2",
               "ubr": 100, "boot": _t(20), "branch": "rs_prerelease", "ring": "Dev", "content": "Mainline",
               "flight": "True", "ramKb": 16 * 1048576, "ramFreeKb": 1 * 1048576},
        "board": {"maker": "ASUS", "model": "System Product", "board": "PRIME", "biosVersion": "1001",
                  "biosDate": _t(500), "cpu": "AMD Ryzen 7 7800X3D", "cores": 8, "threads": 16},
        "ram": [{"slot": "A1", "gb": 16, "rated": 6000, "configured": 6000, "maker": "X", "part": "P1", "type": 34},
                {"slot": "B1", "gb": 16, "rated": 6000, "configured": 6000, "maker": "X", "part": "P2", "type": 34}],
        "disks": [{"name": "SSD1", "media": "SSD", "bus": "NVMe", "health": "Warning", "op": "OK", "gb": 500,
                   "temp": 70, "wear": 85, "readErr": 3, "writeErr": 0, "hours": 100}],
        "volumes": [{"letter": "C", "label": "", "fs": "NTFS", "gb": 500, "freeGb": 10}],
        "gpus": [{"name": "NVIDIA RTX", "driver": "1.0", "date": _t(900)},
                 {"name": "AMD Radeon(TM) Graphics", "driver": "2.0", "date": _t(30)}],
        "pnp": [{"cls": "Net", "name": "Adaptador", "status": "Error", "problem": "CM_PROB_FAILED"}],
        "power": {"fastStartup": 1, "pendingReboot": True, "plan": "Equilibrado"},
        "hotfix": [{"id": "KB1", "on": _t(200)}],
        "minidumps": [],
        "ev_power": [{"t": _t(d), "id": 41, "p": "Kernel-Power", "m": ""} for d in (0, 1, 2, 3, 5, 8, 12, 20)],
        "ev_bugcheck": [{"t": _t(i, 3), "id": 1001, "p": "WER", "m": f"verificação de bugs 0x{c:08X}"}
                        for i, c in enumerate(codes)],
        "ev_whea": [{"t": _t(1), "id": 18, "p": "WHEA-Logger", "m": "Erro de hardware fatal"}],
        "ev_disk": [{"t": _t(2), "id": 153, "p": "disk", "m": "x"}, {"t": _t(3), "id": 7, "p": "disk", "m": "y"}],
        "ev_dump": [{"t": _t(1), "id": 161, "p": "volmgr", "m": ""}],
        "ev_memdiag": [{"t": _t(10), "id": 1201, "p": "MemoryDiagnostics-Results", "m": "memória defeituosa"}],
        "ev_gpu": [{"t": _t(2), "id": 4101, "p": "Display", "m": "driver timeout"}] * 3,
        "ev_exhaust": [{"t": _t(2), "id": 2004, "p": "Resource", "m": ""}],
        "ev_apps": [{"t": _t(i % 5), "app": a, "module": m, "code": c} for i, (a, m, c) in enumerate([
            ("dwm.exe", "ntdll.dll", "c0000005"), ("MsMpEng.exe", "x.dll", "c0000374"),
            ("chrome.exe", "nvlddmkm.sys", "c0000005"), ("game.exe", "nvwgf2um.dll", "c0000374"),
            ("svchost.exe", "a.dll", "c0000374"), ("steam.exe", "b.dll", "c0000005"),
            ("code.exe", "c.dll", "c0000005"), ("explorer.exe", "d.dll", "c0000409"),
            ("a.exe", "nvd3dum.dll", "c0000005"), ("b.exe", "e.dll", "c0000005")])],
        "ev_hangs": [{"t": _t(1), "app": "chrome.exe"}] * 11,
        "ev_update": [{"t": _t(i), "id": 20, "p": "WindowsUpdateClient", "m": "falha"} for i in (1, 2, 3)],
        "startup": [{"name": f"App{i}", "loc": "HKLM", "cmd": "x"} for i in range(21)],
        "perf": {"cpuAvg": 91.0, "diskQueue": 3.0, "diskLatMs": 40.0, "diskBusy": 95.0, "commit": 93.0,
                 "topCpu": [{"name": "miner", "cpu": 60.0, "ramMb": 500, "n": 1}],
                 "topRam": [{"name": "chrome", "cpu": 5.0, "ramMb": 4000, "n": 20}]},
        "net": {"adapters": [{"name": "Ethernet", "desc": "x", "status": "Up", "speed": "100 Mbps", "media": "802.3"},
                             {"name": "Wi-Fi", "desc": "y", "status": "Up", "speed": "300 Mbps", "media": "Native 802.11"}],
                "gateway": "192.168.0.1", "dns": ["1.1.1.1"], "wifiSignal": 30, "dnsOk": False, "dnsMs": 900,
                "pingGw": {"addr": "192.168.0.1", "sent": 5, "ok": 3, "avg": 50.0, "max": 90},
                "pingNet1": {"addr": "1.1.1.1", "sent": 5, "ok": 5, "avg": 20.0, "max": 30},
                "pingNet2": {"addr": "8.8.8.8", "sent": 5, "ok": 5, "avg": 22.0, "max": 30}},
        "update": {"wuStatus": "Stopped", "wuStart": "Disabled"},
        "security": {"av": "False", "rtp": "False", "sigAge": 30, "quickAge": 40,
                     "fw": [{"name": "Public", "on": "False"}]},
        "threats": [{"t": _t(3), "id": "123"}],
        "errors": ["exemplo: aviso de coleta"],
        "collected": NOW.isoformat(timespec="seconds"),
    }


def healthy_pc():
    return {
        "os": {"caption": "Microsoft Windows 11 Home", "build": "26100", "display": "24H2", "ubr": 1,
               "boot": _t(1), "branch": "", "ring": "", "flight": "", "ramKb": 32 * 1048576, "ramFreeKb": 20 * 1048576},
        "board": {"maker": "Dell", "model": "XPS", "board": "0X", "biosVersion": "2.0", "biosDate": _t(100),
                  "cpu": "Intel Core i7", "cores": 8, "threads": 16},
        "ram": [{"slot": "A1", "gb": 16, "rated": 3200, "configured": 3200, "maker": "K", "part": "P", "type": 26}] * 2,
        "disks": [{"name": "SSD", "media": "SSD", "bus": "NVMe", "health": "Healthy", "op": "OK", "gb": 500,
                   "temp": 40, "wear": 5, "readErr": 0, "writeErr": 0, "hours": 10}],
        "volumes": [{"letter": "C", "label": "", "fs": "NTFS", "gb": 500, "freeGb": 300}],
        "gpus": [{"name": "NVIDIA RTX", "driver": "1.0", "date": _t(30)}],
        "pnp": [], "power": {"fastStartup": 0, "pendingReboot": False, "plan": "x"},
        "hotfix": [{"id": "KB1", "on": _t(10)}], "ev_power": [], "ev_bugcheck": [], "ev_whea": [],
        "ev_disk": [], "ev_dump": [], "ev_memdiag": [{"t": _t(5), "id": 1101, "p": "x", "m": "sem erros"}],
        "ev_gpu": [], "ev_exhaust": [], "ev_apps": [], "ev_hangs": [], "ev_update": [],
        "startup": [{"name": "A", "loc": "x", "cmd": "y"}],
        "perf": {"cpuAvg": 10.0, "diskQueue": 0.1, "diskLatMs": 2.0, "diskBusy": 5.0, "commit": 30.0,
                 "topCpu": [], "topRam": [{"name": "chrome", "cpu": 1, "ramMb": 800, "n": 3}]},
        "net": {"adapters": [{"name": "Wi-Fi", "desc": "y", "status": "Up", "speed": "866 Mbps", "media": "Native 802.11"}],
                "gateway": "192.168.0.1", "dns": ["1.1.1.1"], "wifiSignal": 80, "dnsOk": True, "dnsMs": 20,
                "pingGw": {"addr": "g", "sent": 5, "ok": 5, "avg": 2.0, "max": 3},
                "pingNet1": {"addr": "a", "sent": 5, "ok": 5, "avg": 15.0, "max": 20},
                "pingNet2": {"addr": "b", "sent": 5, "ok": 5, "avg": 16.0, "max": 20}},
        "update": {"wuStatus": "Running", "wuStart": "Manual"},
        "security": {"av": "True", "rtp": "True", "sigAge": 1, "quickAge": 2, "fw": [{"name": "Public", "on": "True"}]},
        "threats": [], "errors": [], "collected": NOW.isoformat(timespec="seconds"),
    }


def net_down():
    d = healthy_pc()
    d["net"] = {"adapters": [{"name": "Ethernet", "desc": "x", "status": "Up", "speed": "1 Gbps", "media": "802.3"}],
                "gateway": "192.168.0.1", "dns": [], "wifiSignal": None, "dnsOk": False, "dnsMs": 5000,
                "pingGw": {"addr": "g", "sent": 5, "ok": 5, "avg": 2.0, "max": 3},
                "pingNet1": {"addr": "a", "sent": 5, "ok": 0, "avg": None, "max": None},
                "pingNet2": {"addr": "b", "sent": 5, "ok": 0, "avg": None, "max": None}}
    return d


def history_info():
    return [{"ts": "2026-11-19 10:00:00", "start": NOW, "values": {"cpu.temp": 93.0, "nv0.temp": 60.0, "ram.pct": 90.0}}]


RECENT = {"rows": 720, "interval_s": 5, "cpu.temp": {"max": 96.0, "avg": 60.0}, "nv0.temp": {"max": 70.0, "avg": 50.0}}
MILESTONE = {"ts": (NOW - dt.timedelta(days=3)).isoformat(timespec="seconds"), "note": "EXPO desativado"}

FIXTURES = {"bad": bad_pc, "healthy": healthy_pc, "net_down": net_down, "empty": lambda: {}}
