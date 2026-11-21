"""Testes de setup_lhm.py (sem rede), cmd_suggestions.py e applog.py."""
import logging
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import applog  # noqa: E402
import cmd_suggestions  # noqa: E402
import setup_lhm  # noqa: E402


class SetupLhmTests(unittest.TestCase):
    def test_download_is_pinned_and_hash_is_valid(self):
        self.assertRegex(setup_lhm.LHM_TAG, r"^v\d+\.\d+\.\d+$")
        self.assertRegex(setup_lhm.LHM_SHA256, r"^[0-9a-f]{64}$")
        self.assertIn(setup_lhm.LHM_TAG, setup_lhm.URL)
        self.assertNotIn("latest", setup_lhm.URL)

    def test_main_rejects_wrong_hash(self):
        old_get, old_libs = setup_lhm.get, setup_lhm.LIBS
        with tempfile.TemporaryDirectory() as tmp:
            setup_lhm.get = lambda url: b"conteudo-adulterado"
            setup_lhm.LIBS = tmp
            try:
                self.assertEqual(setup_lhm.main(), 1)
                self.assertEqual(os.listdir(tmp), [])      # nada foi extraído
            finally:
                setup_lhm.get, setup_lhm.LIBS = old_get, old_libs


class CommandSuggestionTests(unittest.TestCase):
    def test_changing_commands_are_marked(self):
        for c in cmd_suggestions.COMMANDS:
            self.assertIn(c.kind, ("leitura", "altera"))
        names = {c.title for c in cmd_suggestions.COMMANDS if c.kind == "altera"}
        self.assertIn("Reparar arquivos do sistema (SFC)", names)

    def test_suggest_orders_hypothesis_group_first(self):
        items = cmd_suggestions.suggest({"net"}, {"disk"})
        groups = [g for _c, g in items]
        self.assertEqual(groups, sorted(groups, key=lambda g: ["Ligados às causas prováveis", "Do foco escolhido"].index(g)))

    def test_show_all_returns_every_command(self):
        self.assertEqual(len(cmd_suggestions.suggest(None, None, True)), len(cmd_suggestions.COMMANDS))


class AppLogTests(unittest.TestCase):
    def test_setup_writes_to_file_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("APPDATA")
            os.environ["APPDATA"] = tmp
            logger = logging.getLogger(applog.LOGGER_NAME)
            for h in list(logger.handlers):
                logger.removeHandler(h)
            old_hook = sys.excepthook
            try:
                applog.setup()
                n = len(logger.handlers)
                applog.setup()
                self.assertEqual(len(logger.handlers), n)
                logger.error("mensagem de teste")
                for h in logger.handlers:
                    h.flush()
                with open(applog.log_path(), encoding="utf-8") as f:
                    self.assertIn("mensagem de teste", f.read())
            finally:
                for h in list(logger.handlers):
                    h.close()
                    logger.removeHandler(h)
                sys.excepthook = old_hook
                if old is None:
                    os.environ.pop("APPDATA", None)
                else:
                    os.environ["APPDATA"] = old


if __name__ == "__main__":
    unittest.main()
