from __future__ import annotations

import importlib
import io
import os
import sys
import types
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = TESTS_DIR.parent
for _path in (ROOT_DIR, TESTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from test_cmd_durations import (  # noqa: E402
    FakeCommandsCache,
    FakeEvents,
    _install_xonsh_stubs,
)

_install_xonsh_stubs()

from xonsh.built_ins import XSH  # noqa: E402

from xontrib_term_integrations import cmd_durations, utils  # noqa: E402


class VSCodeIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.orig_env = XSH.env
        self.orig_builtins = XSH.builtins
        self.orig_commands_cache = XSH.commands_cache
        self.orig_completers = XSH._completers
        self.orig_notifier = cmd_durations._notifier

    def tearDown(self) -> None:
        XSH.env = self.orig_env
        XSH.builtins = self.orig_builtins
        XSH.commands_cache = self.orig_commands_cache
        XSH._completers = self.orig_completers
        cmd_durations.set_notifier(self.orig_notifier)

    def _load_vscode(
        self,
        *,
        prompt="$ ",
        multiline_prompt="",
        extra_env: dict | None = None,
        os_env: dict[str, str] | None = None,
    ):
        env = {
            "XONSH_INTERACTIVE": True,
            "PROMPT_FIELDS": {},
            "PROMPT": prompt,
            "MULTILINE_PROMPT": multiline_prompt,
            "PWD": "/tmp/work",
        }
        if extra_env:
            env.update(extra_env)

        XSH.env = env
        XSH.builtins = types.SimpleNamespace(events=FakeEvents(), evalx=None)
        XSH.commands_cache = FakeCommandsCache()
        XSH._completers = OrderedDict()

        for mod_name in [
            "xontrib.term_integration",
            "xontrib_term_integrations.vscode",
            "xontrib_term_integrations.iterm2",
        ]:
            sys.modules.pop(mod_name, None)

        env_vars = {
            "TERM": "xterm-256color",
            "TERMINFO": "",
            "TERM_PROGRAM": "vscode",
        }
        if os_env:
            env_vars.update(os_env)

        with patch.dict(os.environ, env_vars, clear=False):
            importlib.import_module("xontrib.term_integration")
            return sys.modules["xontrib_term_integrations.vscode"]

    def test_escape_osc633_value(self) -> None:
        self.assertEqual(utils.escape_osc633_value("git status"), "git status")
        self.assertEqual(
            utils.escape_osc633_value("echo a; b\\c\nd\x1b"),
            r"echo a\x3b b\\c\x0ad\x1b",
        )

    def test_prompt_and_multiline_prompt_markers(self) -> None:
        self._load_vscode(prompt=lambda: ">>> ", multiline_prompt="... ")

        expected_prompt = (
            f"{utils.ansi_esc(utils.term_osc633('A'))}"
            ">>> "
            f"{utils.ansi_esc(utils.term_osc633('B'))}"
        )
        expected_multiline = (
            f"{utils.ansi_esc(utils.term_osc633('F'))}"
            "... "
            f"{utils.ansi_esc(utils.term_osc633('G'))}"
        )

        self.assertEqual(XSH.env["PROMPT"](), expected_prompt)
        self.assertEqual(XSH.env["MULTILINE_PROMPT"](), expected_multiline)
        self.assertNotIn("xontrib_term_integrations.iterm2", sys.modules)

    def test_empty_multiline_prompt_not_wrapped(self) -> None:
        self._load_vscode(prompt="$ ", multiline_prompt="")
        self.assertEqual(XSH.env["MULTILINE_PROMPT"], "")

    def test_precmd_postcmd_chdir_and_postinit(self) -> None:
        self._load_vscode(os_env={"VSCODE_NONCE": ""})
        buf = io.StringIO()
        with patch.object(sys, "stdout", buf):
            XSH.builtins.events.on_precommand.fire(cmd="echo 1; echo 2\n")
            self.assertEqual(
                buf.getvalue(),
                (
                    f"{utils.Codes.OSC}633;E;echo 1\\x3b echo 2{utils.Codes.BEL}"
                    f"{utils.Codes.OSC}633;C{utils.Codes.BEL}"
                ),
            )

            buf.seek(0)
            buf.truncate(0)
            XSH.builtins.events.on_precommand.fire(cmd="")
            self.assertEqual(
                buf.getvalue(),
                f"{utils.Codes.OSC}633;C{utils.Codes.BEL}",
            )

            buf.seek(0)
            buf.truncate(0)
            XSH.builtins.events.on_postcommand.fire(rtn=1)
            self.assertEqual(
                buf.getvalue(),
                f"{utils.Codes.OSC}633;D;1{utils.Codes.BEL}",
            )

            buf.seek(0)
            buf.truncate(0)
            XSH.builtins.events.on_chdir.fire(olddir="/tmp", newdir="/tmp/a;b\\c")
            self.assertEqual(
                buf.getvalue(),
                f"{utils.Codes.OSC}633;P;Cwd=/tmp/a\\x3bb\\\\c{utils.Codes.BEL}",
            )

            buf.seek(0)
            buf.truncate(0)
            XSH.builtins.events.on_post_init.fire()
            expected_init = f"{utils.Codes.OSC}633;P;Cwd=/tmp/work{utils.Codes.BEL}"
            if os.name == "nt":
                expected_init = (
                    f"{utils.Codes.OSC}633;P;IsWindows=True{utils.Codes.BEL}"
                    + expected_init
                )
            self.assertEqual(buf.getvalue(), expected_init)

    def test_vscode_nonce_is_used_and_cleared(self) -> None:
        vscode_mod = self._load_vscode(
            extra_env={"VSCODE_NONCE": "secret-nonce"},
            os_env={"VSCODE_NONCE": "secret-nonce"},
        )
        self.assertEqual(vscode_mod._VSCODE_NONCE, "secret-nonce")
        self.assertNotIn("VSCODE_NONCE", XSH.env)

        buf = io.StringIO()
        with patch.object(sys, "stdout", buf):
            XSH.builtins.events.on_precommand.fire(cmd="ls -la")
            self.assertEqual(
                buf.getvalue(),
                (
                    f"{utils.Codes.OSC}633;E;ls -la;secret-nonce{utils.Codes.BEL}"
                    f"{utils.Codes.OSC}633;C{utils.Codes.BEL}"
                ),
            )


if __name__ == "__main__":
    unittest.main()
