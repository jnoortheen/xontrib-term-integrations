from __future__ import annotations

import importlib
import importlib.util
import io
import os
import sys
import types
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


class FakeEvent:
    def __init__(self) -> None:
        self._handlers: list = []

    def __call__(self, func):
        if func not in self._handlers:
            self._handlers.append(func)
        return func

    def __contains__(self, func) -> bool:
        return func in self._handlers

    def fire(self, **kwargs) -> None:
        for handler in list(self._handlers):
            handler(**kwargs)


class FakeEvents:
    def __init__(self) -> None:
        self.on_precommand = FakeEvent()
        self.on_postcommand = FakeEvent()
        self.on_chdir = FakeEvent()
        self.on_post_init = FakeEvent()
        self.on_pre_prompt = FakeEvent()


class FakeCommandsCache:
    def __init__(self) -> None:
        self.aliases: dict = {}

    def locate_binary(self, name: str, ignore_alias: bool = False):
        return None

    def lazy_locate_binary(self, name: str, ignore_alias: bool = False):
        return None

    def __contains__(self, item: object) -> bool:
        return False

    def __iter__(self):
        return iter(())


class FakeXonshSession:
    def __init__(self) -> None:
        self.env: dict = {"PROMPT_FIELDS": {}}
        self.history = types.SimpleNamespace(tss=[])
        self.builtins = types.SimpleNamespace(events=FakeEvents(), evalx=None)
        self.commands_cache: FakeCommandsCache | None = FakeCommandsCache()
        self._completers: OrderedDict | None = OrderedDict()

    @property
    def aliases(self):
        if self.commands_cache is None:
            return None
        return self.commands_cache.aliases

    @property
    def completers(self):
        return self._completers


def _install_xonsh_stubs() -> None:
    if "xonsh" in sys.modules or importlib.util.find_spec("xonsh") is not None:
        return

    xonsh_mod = types.ModuleType("xonsh")
    xonsh_mod.__path__ = []
    built_ins_mod = types.ModuleType("xonsh.built_ins")
    cli_utils_mod = types.ModuleType("xonsh.cli_utils")
    completers_mod = types.ModuleType("xonsh.completers")
    completers_mod.__path__ = []
    completer_mod = types.ModuleType("xonsh.completers.completer")
    tools_mod = types.ModuleType("xonsh.completers.tools")
    parsers_mod = types.ModuleType("xonsh.parsers")
    parsers_mod.__path__ = []
    comp_ctx_mod = types.ModuleType("xonsh.parsers.completion_context")

    built_ins_mod.XSH = FakeXonshSession()

    class Arg:
        def __init__(self, *args, **kwargs) -> None:
            pass

    class ArgParserAlias:
        def __init__(self, func=None, has_args=False, prog="") -> None:
            self.func = func
            self.has_args = has_args
            self.prog = prog

    class RichCompletion(str):
        def __new__(cls, value, description="", append_space=False):
            return super().__new__(cls, value)

    class CommandContext:
        pass

    from typing import Annotated

    cli_utils_mod.Annotated = Annotated
    cli_utils_mod.Arg = Arg
    cli_utils_mod.ArgParserAlias = ArgParserAlias
    completer_mod.add_one_completer = lambda *args, **kwargs: None
    tools_mod.RichCompletion = RichCompletion
    tools_mod.contextual_command_completer = lambda fn: fn
    comp_ctx_mod.CommandContext = CommandContext

    sys.modules["xonsh"] = xonsh_mod
    sys.modules["xonsh.built_ins"] = built_ins_mod
    sys.modules["xonsh.cli_utils"] = cli_utils_mod
    sys.modules["xonsh.completers"] = completers_mod
    sys.modules["xonsh.completers.completer"] = completer_mod
    sys.modules["xonsh.completers.tools"] = tools_mod
    sys.modules["xonsh.parsers"] = parsers_mod
    sys.modules["xonsh.parsers.completion_context"] = comp_ctx_mod


_install_xonsh_stubs()

from xonsh.built_ins import XSH  # noqa: E402

from xontrib_term_integrations import cmd_durations, utils  # noqa: E402


class CmdDurationsUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.orig_env = XSH.env
        self.orig_history = XSH.history
        self.orig_builtins = XSH.builtins
        self.orig_notifier = cmd_durations._notifier

        XSH.env = {"PROMPT_FIELDS": {}}
        XSH.history = types.SimpleNamespace(tss=[])
        XSH.builtins = types.SimpleNamespace(events=FakeEvents(), evalx=None)
        cmd_durations.set_notifier(cmd_durations.notify_osc9)

    def tearDown(self) -> None:
        XSH.env = self.orig_env
        XSH.history = self.orig_history
        XSH.builtins = self.orig_builtins
        cmd_durations.set_notifier(self.orig_notifier)

    def test_secs_to_readable(self) -> None:
        cases = [
            (0, "0s"),
            (0.2, "0s"),
            (5, "5s"),
            (5.6, "6s"),
            (60, "1m0s"),
            (100, "1m40s"),
            (3661, "1h1m1s"),
        ]
        for secs, expected in cases:
            with self.subTest(secs=secs):
                self.assertEqual(cmd_durations.secs_to_readable(secs), expected)

    def test_sanitize_osc_text(self) -> None:
        raw = "echo\x1b[31m\x07\t hello;\nworld  "
        self.assertEqual(
            cmd_durations._sanitize_osc_text(raw),
            "echo [31m hello; world",
        )
        self.assertEqual(
            cmd_durations._sanitize_osc_text(raw, strip_semicolon=True),
            "echo [31m hello world",
        )
        truncated = cmd_durations._sanitize_osc_text("a" * 120, max_len=10)
        self.assertEqual(truncated, "aaaaaaaaa…")
        self.assertEqual(len(truncated), 10)

    def test_long_cmd_duration_prompt_field(self) -> None:
        XSH.history = types.SimpleNamespace(tss=[])
        self.assertIsNone(cmd_durations.long_cmd_duration())

        # Equal to threshold (default 5): strictly greater required
        XSH.history = types.SimpleNamespace(tss=[(10.0, 15.0)])
        self.assertIsNone(cmd_durations.long_cmd_duration())

        # Below threshold
        XSH.history = types.SimpleNamespace(tss=[(10.0, 14.9)])
        self.assertIsNone(cmd_durations.long_cmd_duration())

        # Above threshold
        XSH.history = types.SimpleNamespace(tss=[(10.0, 16.2)])
        self.assertEqual(cmd_durations.long_cmd_duration(), "6s")

        # String and float threshold read dynamically from XSH.env
        XSH.env["XONTRIB_CD_LONG_DURATION"] = "1.5"
        XSH.history = types.SimpleNamespace(tss=[(10.0, 12.0)])
        self.assertEqual(cmd_durations.long_cmd_duration(), "2s")

        XSH.env["XONTRIB_CD_LONG_DURATION"] = 10.0
        self.assertIsNone(cmd_durations.long_cmd_duration())

    def test_on_postcommand_triggers_and_respects_config(self) -> None:
        received: list[tuple[str, str]] = []
        cmd_durations.set_notifier(lambda t, m: received.append((t, m)))

        # Below/equal threshold -> no notification
        cmd_durations.on_postcommand(cmd="sleep 5", rtn=0, ts=[0.0, 5.0])
        self.assertEqual(received, [])

        # Missing ts or blank cmd -> no notification
        cmd_durations.on_postcommand(cmd="sleep 6", rtn=0, ts=None)
        cmd_durations.on_postcommand(cmd="  \n\t ", rtn=0, ts=[0.0, 6.0])
        self.assertEqual(received, [])

        # Success notification
        cmd_durations.on_postcommand(cmd="sleep 6", rtn=0, ts=[0.0, 6.0])
        self.assertEqual(received, [("sleep 6", "Done in 6s")])

        # Failure notification
        received.clear()
        cmd_durations.on_postcommand(cmd="make test", rtn=2, ts=[0.0, 65.0])
        self.assertEqual(received, [("make test", "Failed in 1m5s")])

        # Disabled via bool and string env values
        received.clear()
        XSH.env["XONTRIB_CD_TRIGGER_NOTIFICATION"] = False
        cmd_durations.on_postcommand(cmd="sleep 10", rtn=0, ts=[0.0, 10.0])
        self.assertEqual(received, [])

        XSH.env["XONTRIB_CD_TRIGGER_NOTIFICATION"] = "false"
        cmd_durations.on_postcommand(cmd="sleep 10", rtn=0, ts=[0.0, 10.0])
        self.assertEqual(received, [])

    def test_osc_notifiers_and_tmux_passthrough(self) -> None:
        buf = io.StringIO()
        with patch.object(sys, "stdout", buf):
            cmd_durations.notify_osc9("sleep 6", "Done in 6s")
            self.assertEqual(
                buf.getvalue(),
                f"{utils.Codes.OSC}9;sleep 6 -> Done in 6s{utils.Codes.BEL}",
            )

            buf.seek(0)
            buf.truncate(0)
            cmd_durations.notify_osc777("echo 1; echo 2", "Done in 6s")
            self.assertEqual(
                buf.getvalue(),
                f"{utils.Codes.OSC}777;notify;echo 1 echo 2;Done in 6s{utils.Codes.ST}",
            )

            buf.seek(0)
            buf.truncate(0)
            cmd_durations.notify_osc99("pytest", "Failed in 10s")
            out = buf.getvalue()
            expected_id = f"cd-{next(cmd_durations._kitty_notif_counter) - 1}"
            self.assertEqual(
                out,
                (
                    f"{utils.Codes.OSC}99;i={expected_id}:d=0:p=title:o=unfocused;pytest{utils.Codes.ST}"
                    f"{utils.Codes.OSC}99;i={expected_id}:d=1:p=body:o=unfocused;Failed in 10s{utils.Codes.ST}"
                ),
            )

            # TMUX DCS passthrough wraps OSC and doubles ESC
            buf.seek(0)
            buf.truncate(0)
            XSH.env["TMUX"] = "/tmp/tmux-1000/default,123,0"
            cmd_durations.notify_osc9("ls", "Done in 6s")
            raw_osc = f"{utils.Codes.OSC}9;ls -> Done in 6s{utils.Codes.BEL}"
            expected_tmux = (
                f"{utils.Codes.DCS}tmux;{utils.esc_esc(raw_osc)}{utils.Codes.ST}"
            )
            self.assertEqual(buf.getvalue(), expected_tmux)


class TermIntegrationLoadingTests(unittest.TestCase):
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

    def _load_term_integration(
        self,
        *,
        interactive: bool = True,
        term: str = "xterm-256color",
        terminfo: str = "",
        term_program: str = "",
        extra_env: dict | None = None,
    ):
        env = {
            "XONSH_INTERACTIVE": interactive,
            "PROMPT_FIELDS": {},
            "PROMPT": "$ ",
            "RIGHT_PROMPT": "",
            "BOTTOM_TOOLBAR": "",
            "MULTILINE_PROMPT": "",
            "HOSTNAME": "testbox",
            "GHOSTTY_SHELL_FEATURES": "title,cursor",
        }
        if extra_env:
            env.update(extra_env)
        XSH.env = env
        XSH.builtins = types.SimpleNamespace(events=FakeEvents(), evalx=None)
        XSH.commands_cache = FakeCommandsCache()
        XSH._completers = OrderedDict()

        # Remove cached terminal integration submodules so each test triggers fresh wiring
        for mod_name in [
            "xontrib.term_integration",
            "xontrib_term_integrations.kitty",
            "xontrib_term_integrations.ghostty",
            "xontrib_term_integrations.wezterm",
            "xontrib_term_integrations.vscode",
            "xontrib_term_integrations.iterm2",
        ]:
            sys.modules.pop(mod_name, None)

        env_vars = {
            "TERM": term,
            "TERMINFO": terminfo,
            "TERM_PROGRAM": term_program,
        }
        with patch.dict(os.environ, env_vars, clear=False):
            return importlib.import_module("xontrib.term_integration")

    def test_terminal_notifier_selection(self) -> None:
        cases = [
            ("xterm-kitty", "", "", cmd_durations.notify_osc99),
            ("xterm-ghostty", "", "ghostty", cmd_durations.notify_osc777),
            ("xterm-256color", "", "WezTerm", cmd_durations.notify_osc777),
            ("xterm-256color", "", "vscode", cmd_durations.notify_osc9),
            ("xterm-256color", "", "iTerm.app", cmd_durations.notify_osc9),
            ("xterm-256color", "", "unknown-term", cmd_durations.notify_osc9),
        ]
        for term, terminfo, term_program, expected_notifier in cases:
            with self.subTest(term=term, term_program=term_program):
                self._load_term_integration(
                    interactive=True,
                    term=term,
                    terminfo=terminfo,
                    term_program=term_program,
                )
                self.assertIs(
                    XSH.env["PROMPT_FIELDS"]["long_cmd_duration"],
                    cmd_durations.long_cmd_duration,
                )
                self.assertIn(
                    cmd_durations.on_postcommand,
                    XSH.builtins.events.on_postcommand,
                )
                self.assertIs(cmd_durations._notifier, expected_notifier)

    def test_non_interactive_and_dumb_terminal(self) -> None:
        # Non-interactive: registers prompt field only, no notification hook
        self._load_term_integration(interactive=False, term="xterm-kitty")
        self.assertIs(
            XSH.env["PROMPT_FIELDS"]["long_cmd_duration"],
            cmd_durations.long_cmd_duration,
        )
        self.assertNotIn(
            cmd_durations.on_postcommand,
            XSH.builtins.events.on_postcommand,
        )

        # Dumb terminal: registers prompt field only, no OSC hook
        self._load_term_integration(interactive=True, term="dumb")
        self.assertIs(
            XSH.env["PROMPT_FIELDS"]["long_cmd_duration"],
            cmd_durations.long_cmd_duration,
        )
        self.assertNotIn(
            cmd_durations.on_postcommand,
            XSH.builtins.events.on_postcommand,
        )


if __name__ == "__main__":
    unittest.main()
