"""How things look: the stylesheet and the text of the banner, table and details card."""
from rich.console import Group
from rich.table import Table
from rich.text import Text

from . import integrate
from .vm import GIB, VM, read_forwards

THEME = "tokyo-night"

# Colour names from the terminal palette, so they read well in any theme.
STATES = {"ssh ready": ("●", "bold green"), "running": ("●", "green"), "stopped": ("○", "dim")}


def status(state: str) -> Text:
    icon, style = STATES.get(state, ("◌", "bold yellow"))  # anything else is in progress
    return Text(f"{icon} {state}", style=style)


def banner(total: int, running: int, ram: int, disk: int) -> Text:
    text = Text()
    text.append(" ◆ quickemu ", style="bold reverse")
    text.append(f"  {total} VM{'s' if total != 1 else ''}", style="bold")
    text.append(f"  ● {running} running", style="green" if running else "dim")
    text.append(f"    RAM {ram / GIB:.1f} GiB free", style="yellow" if ram < 2 * GIB else "dim")
    text.append(f"    disk {disk / GIB:.0f} GiB free", style="yellow" if disk < 15 * GIB else "dim")
    return text


def _rows(rows) -> Table:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="dim", no_wrap=True)
    grid.add_column(overflow="fold")
    for label, value in rows:
        grid.add_row(label, Text(str(value)))
    return grid


def _section(title: str) -> Text:
    return Text(f"\n{title.upper()}", style="bold cyan")


def _keys(*pairs) -> Text:
    text = Text("\n")
    for key, label in pairs:
        text.append(f" {key} ", style="bold reverse")
        text.append(f" {label}   ")
    return text


def details(vm: VM, state: str, root) -> Group:
    s = vm.settings
    parts = [Text(vm.name, style="bold"), status(state), _section("machine"),
             _rows([("memory", s.get("ram", "auto")), ("cpu cores", s.get("cpu_cores", "auto")),
                    ("disk used", vm.disk_used), ("disk size", s.get("disk_size", "default"))])]

    network = [("forwards", ", ".join(f.replace(":", " → ") for f in read_forwards(vm.conf)) or "none")]
    if vm.running and vm.ssh_port:
        network.insert(0, ("ssh", f"ssh -p {vm.ssh_port} {s.get('tui_user', 'USER')}@localhost"))
    parts += [_section("network"), _rows(network)]

    if folder := s.get("tui_share"):
        parts += [_section("shared folder"), _rows([("here", folder), ("in VM", integrate.GUEST_MOUNT)]),
                  Text(f"Not mounted? Run in the VM:\n{integrate.MOUNT_COMMAND}", style="dim")]

    try:
        shown = vm.dir.relative_to(root)
    except ValueError:
        shown = vm.dir
    parts += [_section("files"), _rows([("folder", shown), ("config", vm.conf.name)])]

    if vm.running:
        parts.append(_keys(("c", "SSH"), ("o", "Code"), ("x", "Stop")))
    else:
        parts.append(_keys(("s", "Start"), ("h", "Headless"), ("e", "Config")))
    return Group(*parts)


CSS = """
Screen { background: $background; }
#banner { height: 1; margin: 0 1 1 1; }

#main { height: 1fr; padding: 0 1; }
#machines, #side, #activity, #jobs {
    border: round $panel-lighten-2;
    border-title-color: $text-muted;
    border-title-style: bold;
}
#machines { width: 1fr; padding: 0 1; }
#machines:focus-within, #side:focus-within { border: round $primary; border-title-color: $primary; }
#side { width: 38%; min-width: 30; max-width: 52; margin-left: 1; padding: 0 1; scrollbar-size-vertical: 1; }
#empty { width: 100%; height: 100%; content-align: center middle; text-align: center; }

DataTable { height: 1fr; background: transparent; }
DataTable > .datatable--header { background: transparent; color: $text-muted; text-style: bold; }
DataTable > .datatable--cursor { background: $primary 25%; text-style: bold; }

#jobs { height: auto; max-height: 7; margin: 0 1; padding: 0 1; border: round $accent; border-title-color: $accent; }
.job { height: 1; }
.job Label { width: auto; height: 1; margin-right: 2; }
.job ProgressBar { width: auto; }
#activity { height: 20%; min-height: 4; max-height: 10; margin: 0 1; padding: 0 1; }
#activity RichLog { background: transparent; color: $text-muted; scrollbar-size-vertical: 1; }

ModalScreen { align: center middle; background: $background 70%; }
.box {
    width: 66; height: auto; max-height: 90%;
    background: $surface; padding: 1 2;
    border: round $primary; border-title-color: $primary; border-title-style: bold;
}
.tall { height: 80%; }
.box > Label { width: 100%; }
.box .field { color: $text-muted; margin-top: 1; }
.box Input { height: 1; border: none; padding: 0 1; background: $panel; }
.box Input:focus { border: none; background: $primary 30%; }
.box OptionList { height: 1fr; margin-top: 1; border: none; padding: 0; background: transparent; }
.box .buttons { height: auto; align-horizontal: right; margin-top: 1; }
.box Button { min-width: 14; height: 1; border: none; margin-left: 2; }
.box Button:focus { text-style: bold reverse; }
"""
