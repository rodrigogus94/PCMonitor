import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import diagnostics as d  # noqa: E402
from tests import sample_data as sd  # noqa: E402


def run(raw, scenario="geral", **kw):
    return d.analyze(raw, now=sd.NOW, scenario=scenario, **kw)


def titles(rep):
    return [f.title for f in rep.findings]


class AnalyzeTests(unittest.TestCase):
    def test_all_fixtures_and_scenarios_run(self):
        for name, make in sd.FIXTURES.items():
            for scn in d.SCENARIOS:
                with self.subTest(fixture=name, scenario=scn):
                    rep = run(make(), scn)
                    self.assertTrue(rep.to_text())
                    self.assertEqual(len(rep.findings), len(rep.relevant) + len(rep.others))

    def test_healthy_pc_has_no_problem(self):
        rep = run(sd.healthy_pc())
        self.assertIsNone(rep.top())
        self.assertFalse([f for f in rep.findings if f.sev in ("crit", "warn")])

    def test_bad_pc_points_to_ram_with_high_confidence(self):
        rep = run(sd.bad_pc())
        top = rep.top()
        self.assertEqual(top.key, "ram")
        self.assertEqual(rep.confidence, "alta")
        self.assertTrue(top.evidence and top.advice)
        self.assertEqual(top[1], top.name)          # Hypothesis continua indexável

    def test_hypotheses_sorted_by_score(self):
        scores = [h.score for h in run(sd.bad_pc()).hypotheses]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_findings_sorted_by_severity(self):
        order = [d.SEV_ORDER[f.sev] for f in run(sd.bad_pc()).findings]
        self.assertEqual(order, sorted(order))

    def test_scenario_focus_splits_findings(self):
        rep = run(sd.bad_pc(), "rede")
        self.assertTrue(all("net" in f.tags for f in rep.relevant))
        self.assertTrue(rep.others)

    def test_dns_failure_is_top_for_network_scenario(self):
        rep = run(sd.net_down(), "rede")
        self.assertIn(rep.top().key, {"netdns", "netisp"})

    def test_empty_input_does_not_crash(self):
        rep = run({})
        self.assertIsNone(rep.top())

    def test_unknown_scenario_falls_back_to_general(self):
        self.assertEqual(run(sd.healthy_pc(), "nao-existe").scenario, "geral")

    def test_shared_state_between_sections(self):
        """Com 10 GB livres no C: precisa gerar o aviso de espaço do Windows Update (valor vindo da seção de discos)."""
        self.assertTrue(any("Menos de 15 GB" in t for t in titles(run(sd.bad_pc(), "update"))))
        # e a seção de vídeo lê os códigos de tela azul da seção de telas azuis
        raw = sd.healthy_pc()
        raw["ev_bugcheck"] = [{"t": "2026-11-19T10:00:00", "id": 1001, "p": "x", "m": "0x116"},
                              {"t": "2026-11-18T10:00:00", "id": 1001, "p": "x", "m": "0x117"}]
        raw["ev_power"] = [{"t": "2026-11-19T10:00:05", "id": 41, "p": "x", "m": ""},
                           {"t": "2026-11-18T10:00:05", "id": 41, "p": "x", "m": ""}]
        rep = run(raw)
        self.assertIn("gpu", [h.key for h in rep.hypotheses])


class WheaTests(unittest.TestCase):
    def _whea(self, ids):
        raw = sd.healthy_pc()
        raw["ev_whea"] = [{"t": "2026-11-19T10:00:00", "id": i, "p": "WHEA-Logger", "m": "evento"} for i in ids]
        return run(raw)

    def test_corrected_errors_are_not_critical(self):
        rep = self._whea([19, 19, 17])
        self.assertFalse([f for f in rep.findings if f.sev == "crit"])
        self.assertIsNone(rep.top())
        self.assertTrue(any("corrigidos" in t for t in titles(rep)))

    def test_many_corrected_errors_only_warn_lightly(self):
        rep = self._whea([19] * 25)
        self.assertEqual(rep.top().key, "hw")
        self.assertLess(rep.top().score, 10)

    def test_uncorrected_error_is_critical(self):
        rep = self._whea([18])
        self.assertTrue([f for f in rep.findings if f.sev == "crit"])
        self.assertEqual(rep.top().key, "hw")


class WindowsBuildTests(unittest.TestCase):
    def test_new_stable_build_is_not_flagged(self):
        raw = sd.healthy_pc()
        raw["os"]["build"] = "26300"
        rep = run(raw)
        self.assertNotIn("os", [h.key for h in rep.hypotheses])
        self.assertFalse(any("pré-lançamento" in t for t in titles(rep)))

    def test_insider_is_flagged(self):
        raw = sd.healthy_pc()
        raw["os"]["ring"] = "Dev"
        self.assertIn("os", [h.key for h in run(raw).hypotheses])


class RamProfileTests(unittest.TestCase):
    def _ddr5(self, cpu):
        raw = sd.healthy_pc()
        raw["board"]["cpu"] = cpu
        raw["ram"] = [{"slot": "A1", "gb": 16, "rated": 6000, "configured": 6000, "maker": "K", "part": "P",
                       "type": 34}] * 2
        return [f for f in run(raw).findings if "MT/s" in f.title][0]

    def test_am5_note_only_for_ryzen_7000_9000(self):
        self.assertIn("AM5", self._ddr5("AMD Ryzen 7 7800X3D").detail)
        self.assertNotIn("AM5", self._ddr5("Intel Core i7-14700K").detail)
        self.assertNotIn("AM5", self._ddr5("AMD Ryzen 5 5600X").detail)


class RecentHoursTests(unittest.TestCase):
    def test_uses_real_hours_when_provided(self):
        recent = dict(sd.RECENT, hours=2.0)
        rep = run(sd.healthy_pc(), recent=recent)
        self.assertTrue(any("últimas ~2 h" in t for t in titles(rep)))

    def test_falls_back_to_rows_times_interval(self):
        rep = run(sd.healthy_pc(), recent=sd.RECENT)           # 720 linhas x 5 s = 1 h
        self.assertTrue(any("últimas ~1 h" in t for t in titles(rep)))


class CollectScriptTests(unittest.TestCase):
    def test_script_is_ascii_for_stdin(self):
        d.PS_SCRIPT.encode("ascii")

    def test_cancel_without_running_process_is_safe(self):
        d.cancel()


if __name__ == "__main__":
    unittest.main()
