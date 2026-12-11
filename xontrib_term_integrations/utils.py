import base64
import sys
from typing import Optional

from xonsh.built_ins import XSH
from xonsh.cli_utils import Annotated, Arg, ArgParserAlias


class Codes:
    # https://iterm2.com/documentation-escape-codes.html equivalents
    ESC = "\x1b"  # Escape, starts all the escape sequences
    BEL = "\x07"  # Bell
    ST = ESC + "\\"  # 0x9C String Terminator: terminates S in other controls
    OSC = ESC + "]"  # \x5d Operating System Command
    CSI = ESC + "["  #      Control Sequence Introducer
    DCS = ESC + "P"  # 0x90 Device Control String (terminated by ST)
    # User-Defined Keys; get/set Termcap/Terminfo data


def opt_dict_to_str(opt):
    # convert options dictionary to `options ::= (";" option)*`, where
    # option is a simple string when dictionary value is 'None'
    # option is a `named-option ::= option-name "=" value` otherwise
    # (allows for named options with empty string values when dictionary value is '')
    if not isinstance(opt, dict):
        return ""
    if s := ";".join(
        [str(k) + ("=" + str(v) if v is not None else "") for k, v in opt.items()]
    ):
        return ";" + s
    return ""


def ansi_esc(code: str):
    return "\001" + code + "\002"


def term_mark(code):
    return f"{Codes.OSC}133;{code}{Codes.BEL}"


def term_osc_cmd(code):
    return f"{Codes.OSC}1337;{code}{Codes.BEL}"


def term_osc7_cmd(code):
    return f"{Codes.OSC}7;{code}{Codes.ST}"


def escape_osc633_value(value: str) -> str:
    """Escape a value for VS Code OSC 633 E/P sequences."""
    out = []
    for ch in value:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == ";":
            out.append("\\x3b")
        elif code < 0x20:
            out.append(f"\\x{code:02x}")
        else:
            out.append(ch)
    return "".join(out)


def term_osc633(code: str) -> str:
    return f"{Codes.OSC}633;{code}{Codes.BEL}"


def term_dcs_cmd(code):
    return f"{Codes.DCS}{code}{Codes.ST}"


def term_tmux_cmd(code):
    # github.com/tmux/tmux/wiki/FAQ#what-is-the-passthrough-escape-sequence-and-how-do-i-use-it
    # ESC in the wrapped sequence must be doubled
    return term_dcs_cmd(esc_esc(code))


def esc_esc(code):  # doubles ESC (or escapes ESC with another ESC)
    return code.replace(Codes.ESC, Codes.ESC + Codes.ESC)


def form_term_prompt_prefix():
    # FTCS_PROMPT        Sent just before start of shell prompt
    # OSC 133 ; A ST
    return term_mark("A")


def form_term_prompt_suffix():
    # FTCS_COMMAND_START Sent just after end of shell prompt,
    # before the user-entered command
    # OSC 133 ; B ST
    return term_mark("B")


def write_term_mark(code):
    return write_to_out(term_mark(code))


def write_osc_cmd(code):
    return write_to_out(term_osc_cmd(code))


def write_osc7_cmd(code):
    return write_to_out(term_osc7_cmd(code))


def write_osc633(code: str) -> None:
    write_to_out(term_osc633(code))


def write_dcs_cmd(code):
    return write_to_out(term_dcs_cmd(code))


def write_tmux_cmd(code):
    return write_to_out(term_tmux_cmd(code))


def write_osc_output_prefix():
    return write_term_mark("C")


def write_osc_cmd_status(status):
    return write_term_mark(f"D;{status}")


def write_to_out(code: str):
    sys.stdout.write(code)
    sys.stdout.flush()


def write_maybe_tmux(code: str) -> None:
    if XSH.env and XSH.env.get("TMUX"):
        write_dcs_cmd(f"tmux;{esc_esc(code)}")
    else:
        write_to_out(code)


def term_osc9_notify(message: str) -> str:
    return f"{Codes.OSC}9;{message}{Codes.BEL}"


def term_osc777_notify(title: str, message: str) -> str:
    return f"{Codes.OSC}777;notify;{title};{message}{Codes.ST}"


def write_osc9_notify(message: str) -> None:
    write_maybe_tmux(term_osc9_notify(message))


def write_osc777_notify(title: str, message: str) -> None:
    write_maybe_tmux(term_osc777_notify(title, message))


def write_osc99_notify(title: str, message: str, notif_id: str) -> None:
    write_maybe_tmux(
        f"{Codes.OSC}99;i={notif_id}:d=0:p=title:o=unfocused;{title}{Codes.ST}"
    )
    write_maybe_tmux(
        f"{Codes.OSC}99;i={notif_id}:d=1:p=body:o=unfocused;{message}{Codes.ST}"
    )


def write_osc_shell_integration():
    # OSC 1337 ; ShellIntegrationVersion=[Pn] ; [Ps] ST
    write_osc_cmd("ShellIntegrationVersion=15;shell=xonsh")


def write_osc_cwd(newdir):
    # OSC 1337 ; CurrentDir=[current directory] ST
    write_osc_cmd(f"CurrentDir={newdir}")


def write_osc7_cwd(host, newdir):
    # OSC 7 ; [Ps] ST
    #         [Ps] is a file URL with a hostname and a path
    #         like file://example.com/usr/bin
    write_osc7_cmd(f"file://{host}{newdir}")


def write_osc_user_host(env):
    user = env.get("USER")
    host = env.get("HOSTNAME")
    if user and host:
        write_osc_cmd(f"RemoteHost={user}@{host}")


def set_user_var(
    var, val
):  # emit an OSC 1337 sequence to set a user var associated with the current
    # terminal pane
    if not isinstance(val, str):
        val = str(val)
    val_b = val.encode("utf8")
    val_b64 = base64.b64encode(val_b)
    val_s64 = val_b64.decode("utf8")
    user_var = f"SetUserVar={var}={val_s64}"
    if XSH.env.get("TMUX", ""):
        # github.com/tmux/tmux/wiki/FAQ
        # #what-is-the-passthrough-escape-sequence-and-how-do-i-use-it
        # Add "set -g allow-passthrough on" to your tmux.conf
        write_tmux_cmd(term_osc_cmd(user_var))
    else:
        write_osc_cmd(user_var)


def set_user_var_fn(
    var: str,
    val: Annotated[Optional[str], Arg(nargs="?")] = "",  # noqa
):
    """Sets a terminal pane's user `Variable` to a given `Value`
    (see ``wezfurlong.org/wezterm/shell-integration.html#user-vars`` for details)

    Parameters
    ----------
    var
        Variable name
    val
        Variable value (defaults to an empty string)
    """

    set_user_var(var, val)


set_user_var_alias = ArgParserAlias(
    func=set_user_var_fn, has_args=True, prog="set_user_var"
)
set_wezterm_user_var_alias = ArgParserAlias(
    func=set_user_var_fn, has_args=True, prog="set_wezterm_user_var"
)
