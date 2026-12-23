"""Testes de claude_usage.py (usam pastas temporárias; não leem o ~/.claude de verdade)."""
import datetime as dt
import json
import os
import sys
import tempfile
import time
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
        u = cu.ClaudeUsage(lambda: {}, folder=os.path.join(self.tmp.name, "nada"))
        u._token_path = os.path.join(self.tmp.name, "sem-credenciais.json")
        self.assertFalse(u.available())


class ServerTests(unittest.TestCase):
    SAMPLE = {"five_hour": {"utilization": 14.0, "resets_at": "2026-12-22T14:30:00+00:00"},
              "seven_day": {"utilization": 3.0, "resets_at": "2026-12-24T05:00:00+00:00"},
              "seven_day_opus": None}

    def test_parse_limits(self):
        lim = cu.parse_limits(self.SAMPLE)
        self.assertEqual(lim["5h"][0], 14.0)
        self.assertEqual(lim["7d"][1], dt.datetime(2026, 12, 24, 5, 0, tzinfo=UTC))

    def test_parse_limits_ignores_garbage(self):
        self.assertEqual(cu.parse_limits(None), {})
        self.assertEqual(cu.parse_limits({"five_hour": {"utilization": "x", "resets_at": "y"}}), {})
        self.assertEqual(cu.parse_limits({"seven_day": {"utilization": True, "resets_at": "2026-12-24T05:00:00Z"}}), {})

    def test_from_server_gives_pct_and_countdown(self):
        now = dt.datetime(2026, 12, 22, 13, 4, tzinfo=UTC)
        v = cu.from_server(cu.parse_limits(self.SAMPLE), now)
        self.assertEqual(v["claude.7d.pct"], 3.0)
        self.assertEqual(v["claude.5h.reset"], 86 * 60)            # 1 h 26 min
        self.assertAlmostEqual(v["claude.7d.reset"], (39 * 3600) + 56 * 60)   # até 24/12 05:00 UTC
        self.assertRegex(v["claude.5h.reset_at"], r"^\d\d:\d\d$")

    def test_expired_window_resets_to_zero(self):
        now = dt.datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
        v = cu.from_server(cu.parse_limits(self.SAMPLE), now)
        self.assertEqual(v["claude.5h.pct"], 0.0)
        self.assertIsNone(v["claude.5h.reset"])

    def _creds(self, token="segredo", exp_ms=None, extra=None):
        d = {"claudeAiOauth": {"accessToken": token, "expiresAt": exp_ms}}
        path = os.path.join(self.tmp.name, "c.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f)
        return path

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_read_token(self):
        far = (time.time() + 3600) * 1000
        self.assertEqual(cu.read_token(self._creds(exp_ms=far)), "segredo")

    def test_expired_or_missing_token_is_not_used(self):
        self.assertIsNone(cu.read_token(self._creds(exp_ms=(time.time() - 10) * 1000)))
        self.assertIsNone(cu.read_token(os.path.join(self.tmp.name, "nada.json")))
        self.assertIsNone(cu.read_token(self._creds(token="")))

    def test_server_overrides_local_and_falls_back_when_stale(self):
        u = cu.ClaudeUsage(lambda: {"use_api": True}, folder=self.tmp.name)
        u._api_next = u._next = time.monotonic() + 1e6          # não dispara threads
        u.ready = True
        now = dt.datetime(2026, 12, 22, 13, 4, tzinfo=UTC)
        self.assertEqual(u.values(now)["claude.source"], "Estimativa local")
        u._limits, u._limits_t = cu.parse_limits(self.SAMPLE), time.monotonic()
        v = u.values(now)
        self.assertEqual((v["claude.source"], v["claude.7d.pct"]), ("Servidor", 3.0))
        u._limits_t = time.monotonic() - cu.API_STALE_S - 1      # dado velho demais
        self.assertEqual(u.values(now)["claude.source"], "Estimativa local")

    def test_idle_window_without_reset_is_zero_not_missing(self):
        lim = cu.parse_limits({"five_hour": {"utilization": 0, "resets_at": None},
                               "seven_day": {"utilization": 3.0, "resets_at": "2026-12-24T05:00:00+00:00"}})
        v = cu.from_server(lim, dt.datetime(2026, 12, 22, 13, 4, tzinfo=UTC))
        self.assertEqual((v["claude.5h.pct"], v["claude.5h.reset"], v["claude.5h.reset_at"]), (0.0, None, None))

    def test_refetches_when_a_window_expires_and_gives_up_after_a_few_tries(self):
        u = cu.ClaudeUsage(lambda: {}, folder=self.tmp.name)
        u._limits = cu.parse_limits(self.SAMPLE)                 # 5 h vence às 14:30 UTC
        before = dt.datetime(2026, 12, 22, 14, 29, tzinfo=UTC)
        after = dt.datetime(2026, 12, 22, 14, 31, tzinfo=UTC)
        self.assertIsNone(u._rollover_due(before, 100.0))
        self.assertIsNotNone(u._rollover_due(after, 100.0))      # venceu: busca já
        self.assertIsNone(u._rollover_due(after, 105.0))         # mas não mais de uma vez a cada 15 s
        tries = 1
        for i in range(1, 10):
            tries += u._rollover_due(after, 100.0 + 20 * i) is not None
        self.assertEqual(tries, cu.ROLLOVER_TRIES)               # e para depois de algumas tentativas

    def test_api_can_be_turned_off(self):
        u = cu.ClaudeUsage(lambda: {"use_api": False}, folder=self.tmp.name)
        u._api_next = u._next = time.monotonic() + 1e6
        u.ready = True
        u._limits, u._limits_t = cu.parse_limits(self.SAMPLE), time.monotonic()
        self.assertEqual(u.values()["claude.source"], "Estimativa local")


class FormatTests(unittest.TestCase):
    def test_tokens_format(self):
        m = Metric("x", "x", unit="tok")
        self.assertEqual(format_value(m, 950), "950")
        self.assertEqual(format_value(m, 12_400), "12k")
        self.assertEqual(format_value(m, 3_450_000), "3.45M")


if __name__ == "__main__":
    unittest.main()
