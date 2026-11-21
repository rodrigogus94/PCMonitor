"""Testes de config.py e history.py (usam pastas temporárias; não tocam em %APPDATA% de verdade)."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import history  # noqa: E402

TS = "%Y-%m-%d %H:%M:%S"


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("APPDATA")
        os.environ["APPDATA"] = self.tmp.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self._old
        self.tmp.cleanup()

    def _write(self, text):
        with open(config.config_path(), "w", encoding="utf-8") as f:
            f.write(text)

    def _backups(self):
        return [n for n in os.listdir(config.data_dir()) if "corrompido" in n]

    def test_defaults_when_missing(self):
        cfg = config.load()
        self.assertEqual(cfg["interval_ms"], 1000)
        self.assertEqual(len(cfg["widgets"]), 1)
        self.assertFalse(self._backups())

    def test_roundtrip(self):
        cfg = config.load()
        cfg["interval_ms"] = 2500
        config.save(cfg)
        self.assertEqual(config.load()["interval_ms"], 2500)

    def test_invalid_json_is_backed_up(self):
        self._write("{ isto não é json")
        cfg = config.load()
        self.assertEqual(cfg["interval_ms"], 1000)
        self.assertEqual(len(self._backups()), 1)

    def test_non_object_root_does_not_crash(self):
        self._write("[1, 2, 3]")
        self.assertEqual(config.load()["interval_ms"], 1000)
        self.assertEqual(len(self._backups()), 1)

    def test_bad_thresholds_fall_back(self):
        self._write(json.dumps({"thresholds": {"temp": "quente", "pct": [80]}}))
        th = config.load()["thresholds"]
        self.assertEqual(th, config.DEFAULT["thresholds"])

    def test_partial_config_keeps_other_defaults(self):
        self._write(json.dumps({"thresholds": {"temp": [60, 70]}}))
        cfg = config.load()
        self.assertEqual(cfg["thresholds"]["temp"], [60, 70])
        self.assertEqual(cfg["thresholds"]["pct"], config.DEFAULT["thresholds"]["pct"])

    def test_widget_fields_are_filled_in(self):
        self._write(json.dumps({"widgets": [{"name": "A", "id": "x1"}]}))
        w = config.load()["widgets"][0]
        self.assertEqual(w["id"], "x1")
        self.assertIn("opacity", w)


def _write_session(folder, name, start, minutes, step_s=60, clean=True, temp=50.0):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(f"# inicio={start.strftime(TS)}\n")
        f.write('# legenda={"cpu.temp": "CPU temp [°C]", "ram.pct": "RAM [%]"}\n')
        f.write("timestamp,cpu.temp,ram.pct\n")
        t = start
        for _ in range(minutes * 60 // step_s + 1):
            f.write(f"{t.strftime(TS)},{temp:.2f},40.00\n")
            t += dt.timedelta(seconds=step_s)
        if clean:
            f.write(f"{history.END_MARK}={t.strftime(TS)}\n")
    return path


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_and_unclean_sessions(self):
        now = dt.datetime.now().replace(microsecond=0)
        _write_session(self.folder, "sessao-20260101-000000.csv", now - dt.timedelta(hours=3), 10, clean=True)
        bad = _write_session(self.folder, "sessao-20260102-000000.csv", now - dt.timedelta(hours=1), 10, clean=False)
        info = history.find_unclean(self.folder)
        self.assertIsNotNone(info)
        self.assertEqual(info["path"], bad)
        s = history.summarize(bad)
        self.assertFalse(s["clean"])
        self.assertEqual(s["rows"], 11)

    def test_clean_latest_session_means_no_crash(self):
        now = dt.datetime.now().replace(microsecond=0)
        _write_session(self.folder, "sessao-20260102-000000.csv", now, 5, clean=True)
        self.assertIsNone(history.find_unclean(self.folder))

    def test_recent_stats_reports_real_hours_even_with_other_interval(self):
        now = dt.datetime.now().replace(microsecond=0)
        # 2 h de sessão gravada a cada 60 s (e não a cada 5 s)
        _write_session(self.folder, "sessao-20260102-000000.csv", now - dt.timedelta(hours=2), 120, step_s=60, temp=70.0)
        st = history.recent_stats(self.folder, 24)
        self.assertAlmostEqual(st["hours"], 2.0, places=2)
        self.assertEqual(st["cpu.temp"]["max"], 70.0)
        self.assertEqual(st["rows"], 121)

    def test_recent_stats_sums_sessions(self):
        now = dt.datetime.now().replace(microsecond=0)
        _write_session(self.folder, "sessao-20260101-000000.csv", now - dt.timedelta(hours=5), 60)
        _write_session(self.folder, "sessao-20260102-000000.csv", now - dt.timedelta(hours=2), 30)
        self.assertAlmostEqual(history.recent_stats(self.folder, 24)["hours"], 1.5, places=2)

    def test_logger_writes_and_marks_normal_end(self):
        class M:
            label, unit = "CPU temp", "°C"
        lg = history.HistoryLogger(self.folder)
        lg.start({"cpu.temp": M()})
        lg.write({"cpu.temp": 55.5})
        lg.close()
        self.assertTrue(history.quick_info(lg.path)["clean"])
        self.assertEqual(history.summarize(lg.path)["max"]["cpu.temp"][1], 55.5)

    def test_cleanup_removes_old_sessions(self):
        now = dt.datetime.now().replace(microsecond=0)
        old = _write_session(self.folder, "sessao-20200101-000000.csv", now, 1)
        os.utime(old, (0, 0))
        new = _write_session(self.folder, "sessao-20260102-000000.csv", now, 1)
        history.cleanup(self.folder, 30)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(new))


if __name__ == "__main__":
    unittest.main()
