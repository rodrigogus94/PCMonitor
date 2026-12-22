"""Testes de claude_usage.py (usam pastas temporárias; não leem o ~/.claude de verdade)."""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import claude_usage as cu  # noqa: E402
from sensors import Metric, format_value  # noqa: E402

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 22, 10, 20, tzinfo=UTC)


def at(**kw):
    return T0 + dt.timedelta(**kw)


def line(ts, msg_id, inp=10, out=20, cc=30, cr=1000, kind="assistant"):
    o = {"type": kind, "timestamp": ts.isoformat().replace("+00:00", "Z"), "requestId": "r" + msg_id,
         "message": {"id": msg_id, "usage": {"input_tokens": inp, "output_tokens": out,
                                              "cache_creation_input_tokens": cc, "cache_read_input_tokens": cr}}}
    return json.dumps(o)


class ParseTests(unittest.TestCase):
    def test_counts_input_output_and_cache_creation_but_not_cache_read(self):
        key, ts, tok = cu.parse_line(line(T0, "a").encode())
        self.assertEqual(tok, 60)
        self.assertEqual(ts, T0)

    def test_ignores_other_lines(self):
        self.assertIsNone(cu.parse_line(line(T0, "a", kind="user").encode()))
        self.assertIsNone(cu.parse_line(b"isto nao e json com usage e assistant"))
        self.assertIsNone(cu.parse_line(b'{"type":"assistant","message":{"usage":{}},"timestamp":"lixo"}'))


class SummaryTests(unittest.TestCase):
    def test_block_starts_at_the_hour_and_lasts_five_hours(self):
        b = cu.blocks([(at(minutes=0), 100), (at(hours=1), 50)])
        self.assertEqual(len(b), 1)
        self.assertEqual(b[0][0], dt.datetime(2026, 12, 22, 10, 0, tzinfo=UTC))
        self.assertEqual(b[0][1], dt.datetime(2026, 12, 22, 15, 0, tzinfo=UTC))
        self.assertEqual(b[0][2], 150)

    def test_new_block_after_five_hours(self):
        b = cu.blocks([(at(), 100), (at(hours=5), 70)])    # 15:20 já é depois do fim (15:00)
        self.assertEqual([x[2] for x in b], [100, 70])

    def test_active_block_and_reset_time(self):
        ev = [(at(), 100), (at(hours=1), 50)]
        s = cu.summarize(ev, at(hours=2), 300, 0)
        self.assertEqual(s["claude.5h.tokens"], 150)
        self.assertAlmostEqual(s["claude.5h.pct"], 50.0)
        self.assertAlmostEqual(s["claude.5h.reset"], (3 * 3600) - 20 * 60)   # 12:20 -> 15:00

    def test_expired_block_is_empty(self):
        s = cu.summarize([(at(), 100)], at(hours=9), 300, 0)
        self.assertEqual(s["claude.5h.tokens"], 0)
        self.assertIsNone(s["claude.5h.reset"])
        self.assertEqual(s["claude.7d.tokens"], 100)

    def test_seven_day_window_drops_old_events(self):
        ev = [(at(days=-8), 1000), (at(days=-6), 200), (at(), 50)]
        s = cu.summarize(ev, at(hours=1), 0, 0)
        self.assertEqual(s["claude.7d.tokens"], 250)

    def test_auto_limit_uses_previous_peak(self):
        ev = [(at(days=-2), 400), (at(), 100)]
        s = cu.summarize(ev, at(hours=1), 0, 0)
        self.assertAlmostEqual(s["claude.5h.pct"], 25.0)     # 100 de 400
        self.assertAlmostEqual(s["claude.7d.pct"], 100.0)    # 500 é o próprio recorde

    def test_no_events(self):
        s = cu.summarize([], at(), 0, 0)
        self.assertEqual(s["claude.5h.tokens"], 0)
        self.assertIsNone(s["claude.5h.pct"])


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sub = os.path.join(self.tmp.name, "proj")
        os.makedirs(self.sub)
        self.path = os.path.join(self.sub, "s.jsonl")
        self.usage = cu.ClaudeUsage(lambda: {}, folder=self.tmp.name)

    def _append(self, *lines, partial=""):
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            for ln in lines:
                f.write(ln + "\n")
            f.write(partial)

    def _total(self):
        self.usage.refresh()
        return sum(t for _ts, t in self.usage._events.values())

    def test_duplicate_lines_of_same_message_count_once(self):
        now = dt.datetime.now(UTC)
        self._append(line(now, "m1"), line(now, "m1"), line(now, "m2"))
        self.assertEqual(self._total(), 120)

    def test_reads_only_what_was_appended_and_skips_half_written_line(self):
        now = dt.datetime.now(UTC)
        self._append(line(now, "m1"), partial=line(now, "m2")[:40])
        self.assertEqual(self._total(), 60)
        self._append("")                         # termina a linha parcial com "\n"... mas ela está truncada
        self.assertEqual(self._total(), 60)      # linha truncada é descartada sem quebrar
        self._append(line(now, "m3"))
        self.assertEqual(self._total(), 120)

    def test_missing_folder_is_unavailable(self):
        self.assertFalse(cu.ClaudeUsage(lambda: {}, folder=os.path.join(self.tmp.name, "nada")).available())


class FormatTests(unittest.TestCase):
    def test_tokens_format(self):
        m = Metric("x", "x", unit="tok")
        self.assertEqual(format_value(m, 950), "950")
        self.assertEqual(format_value(m, 12_400), "12k")
        self.assertEqual(format_value(m, 3_450_000), "3.45M")


if __name__ == "__main__":
    unittest.main()
