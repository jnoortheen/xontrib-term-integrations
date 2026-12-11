"""VS Code integrated terminal shell integration (OSC 633)."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from xonsh.built_ins import XSH

from . import cmd_durations, utils

if TYPE_CHECKING:
    from xonsh.environ import Env


def _read_and_clear_nonce() -> str:
    """Read and clear `VSCODE_NONCE` so child processes cannot spoof OSC 633;E."""
    nonce = ""
    if XSH.env and "VSCODE_NONCE" in XSH.env:
        nonce = str(XSH.env.pop("VSCODE_NONCE") or "")
    env_nonce = os.environ.pop("VSCODE_NONCE", "")
    return nonce or env_nonce


_VSCODE_NONCE = _read_and_clear_nonce()


def write_osc633_cwd(path: str) -> None:
    """Emit OSC 633 Cwd property update for VS Code."""
    escaped = utils.escape_osc633_value(path)
    utils.write_osc633(f"P;Cwd={escaped}")


class VSCodePrompt:
    """Wraps a xonsh prompt with VS Code OSC 633 start/end markers."""

    def __init__(
        self,
        env: Env,
        prompt_name: str = "PROMPT",
        start_mark: str = "A",
        end_mark: str = "B",
    ) -> None:
        self.env = env
        self.prompt_name = prompt_name
        self.start_mark = start_mark
        self.end_mark = end_mark
        self.old_prompt = env[prompt_name]

    def __call__(self, **_) -> str:
        prompt = self.old_prompt() if callable(self.old_prompt) else self.old_prompt
        prefix = utils.ansi_esc(utils.term_osc633(self.start_mark))
        suffix = utils.ansi_esc(utils.term_osc633(self.end_mark))
        return prefix + prompt + suffix


@XSH.builtins.events.on_precommand
def vscode_precmd(cmd: str = "", **_) -> None:
    """Emit command line (OSC 633;E) and pre-execution marker (OSC 633;C)."""
    cleaned_cmd = cmd.rstrip("\r\n")
    if cleaned_cmd:
        escaped_cmd = utils.escape_osc633_value(cleaned_cmd)
        if _VSCODE_NONCE:
            utils.write_osc633(f"E;{escaped_cmd};{_VSCODE_NONCE}")
        else:
            utils.write_osc633(f"E;{escaped_cmd}")
    utils.write_osc633("C")


@XSH.builtins.events.on_postcommand
def vscode_postcmd(rtn: int = 0, **_) -> None:
    """Inform VS Code of command completion and exit code (OSC 633;D)."""
    utils.write_osc633(f"D;{rtn}")


@XSH.builtins.events.on_chdir
def vscode_onchdir(olddir, newdir, **_) -> None:
    """Report updated working directory to VS Code (OSC 633;P;Cwd=...)."""
    write_osc633_cwd(newdir)


@XSH.builtins.events.on_post_init
def vscode_onpostinit(**_) -> None:
    """Report initial shell properties and CWD to VS Code."""
    if os.name == "nt":
        utils.write_osc633("P;IsWindows=True")
    cwd = (XSH.env or {}).get("PWD") or os.getcwd()
    write_osc633_cwd(cwd)


XSH.env["PROMPT"] = VSCodePrompt(XSH.env, "PROMPT", "A", "B")
if XSH.env.get("MULTILINE_PROMPT"):
    XSH.env["MULTILINE_PROMPT"] = VSCodePrompt(XSH.env, "MULTILINE_PROMPT", "F", "G")

cmd_durations.set_notifier(cmd_durations.notify_osc9)
