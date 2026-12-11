import os

from xonsh.built_ins import XSH

from xontrib_term_integrations import cmd_durations

# don't export any to xonsh context
__all__ = ()

env = XSH.env or {}

cmd_durations.register_prompt_field()

# load during interactive sessions only
if env.get("XONSH_INTERACTIVE", False):
    TERMINFO = os.getenv("TERMINFO", "").lower()
    TERM = os.getenv("TERM", "").lower()
    TERM_PROGRAM = os.getenv("TERM_PROGRAM", "").lower()
    # avoid terminals that don't like OSC sequences
    if TERM not in {"dumb", "linux"}:
        if ("kitty" in TERMINFO) or ("kitty" in TERM):
            import xontrib_term_integrations.kitty  # noqa
        elif (
            ("wezterm" in TERMINFO)
            or ("wezterm" in TERM)
            or ("wezterm" in TERM_PROGRAM)
        ):
            import xontrib_term_integrations.wezterm  # noqa

            # todo: fails in a root shell https://github.com/wez/wezterm/issues/3114
        elif (
            ("ghostty" in TERM)
            or ("ghostty" in TERMINFO)
            or ("ghostty" in TERM_PROGRAM)
        ):
            import xontrib_term_integrations.ghostty  # noqa
        elif "vscode" in TERM_PROGRAM:
            import xontrib_term_integrations.vscode  # noqa
        else:
            # fallback
            # if "iTerm" in os.getenv("TERM_PROGRAM", ""):
            import xontrib_term_integrations.iterm2  # noqa

        cmd_durations.register_notification_hook()
