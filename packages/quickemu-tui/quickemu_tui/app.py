"""A terminal UI for quickemu."""
import asyncio, csv, io, json, os, re, shlex, subprocess, sys, tempfile
from pathlib import Path

from rich.text import Text

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Input, Label, OptionList, RichLog, Static
from textual.widgets.option_list import Option
from textual.worker import WorkerCancelled, WorkerFailed

from . import cloud, integrate, view
from .jobs import Job
from .vm import (GIB, VM, VM_DIR, check_free, disk_free, list_vms, mem_available, parse_forwards, read_forwards,
                 set_conf, set_forwards, size_bytes, ssh_answers)

COLUMNS = ("VM", "Status", "RAM", "CPUs", "Disk", "SSH")

EMPTY = """[b]No virtual machines yet[/b]

[reverse] i [/]  ready-to-use cloud VM

[reverse] n [/]  install from an ISO   """


class Confirm(ModalScreen[bool]):
    BINDINGS = [("escape", "dismiss(False)", "Cancel")]

    def __init__(self, question: str):
        super().__init__()
        self.question = question

    def compose(self) -> ComposeResult:
        with Vertical(classes="box") as box:
            box.border_title = "Are you sure?"
            yield Label(self.question, markup=False)
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="no")
                yield Button("Yes, do it", id="yes", variant="error")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")


class Ask(ModalScreen):
    """A small form: returns a dict of field values, or None."""
    BINDINGS = [("escape", "dismiss(None)", "Cancel")]
    AUTO_FOCUS = "Input"  # not the scroll container around the fields

    def __init__(self, title: str, fields: list[tuple[str, str, str]], check=None):
        super().__init__()
        self.title_text, self.fields, self.check = title, fields, check

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="box") as box:
            box.border_title = self.title_text
            for key, label, value in self.fields:
                yield Label(label, classes="field", markup=False)
                yield Input(value, id=key, password=key == "password")
            with Horizontal(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button("OK  ⏎", variant="primary")

    def submit(self) -> None:
        values = {i.id: i.value.strip() for i in self.query(Input)}
        if self.check:
            try:
                self.check(values)
            except (ValueError, RuntimeError) as err:  # stay open so nothing typed is lost
                self.notify(str(err), severity="error")
                return
        self.dismiss(values)

    def on_input_submitted(self) -> None:
        self.submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        else:
            self.submit()


class Picker(ModalScreen):
    """Type to filter a list; returns the chosen value."""
    BINDINGS = [("escape", "dismiss(None)", "Back"), ("down", "move(1)", "Down"), ("up", "move(-1)", "Up"),
                ("pagedown", "page(1)", "Page down"), ("pageup", "page(-1)", "Page up")]

    def __init__(self, title: str, choices: list[tuple[str, object]]):
        super().__init__()
        self.title_text, self.choices = title, choices

    def compose(self) -> ComposeResult:
        with Vertical(classes="box tall") as box:
            box.border_title = self.title_text
            yield Input(placeholder="type to filter")
            yield OptionList()

    def on_mount(self) -> None:
        self.fill("")

    def fill(self, needle: str) -> None:
        lst = self.query_one(OptionList)
        lst.clear_options()
        words = needle.lower().split()
        found = [(i, label) for i, (label, _) in enumerate(self.choices) if all(w in label.lower() for w in words)]
        # Names that start with what was typed come first: "ubuntu" before "Edubuntu".
        found.sort(key=lambda item: not item[1].lower().startswith(words[0] if words else ""))
        lst.add_options(Option(label, id=str(i)) for i, label in found)
        if lst.option_count:
            lst.highlighted = 0

    def on_input_changed(self, event: Input.Changed) -> None:
        self.fill(event.value)

    def action_move(self, step: int) -> None:
        lst = self.query_one(OptionList)
        lst.action_cursor_down() if step > 0 else lst.action_cursor_up()

    def action_page(self, step: int) -> None:
        lst = self.query_one(OptionList)
        lst.action_page_down() if step > 0 else lst.action_page_up()

    def on_input_submitted(self) -> None:
        lst = self.query_one(OptionList)
        if lst.highlighted is not None:
            self.pick(lst.get_option_at_index(lst.highlighted))

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.pick(event.option)

    def pick(self, option: Option) -> None:
        self.dismiss(self.choices[int(option.id)][1])


class Help(ModalScreen):
    BINDINGS = [("escape,q,question_mark", "dismiss", "Close")]

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="box") as box:
            box.border_title = "Keys"
            yield Static(HELP, markup=False)


HELP = """n  new VM from an installer        i  new ready-to-use cloud VM
s  start with a window             h  start headless
x  shut down                       k  force off
c  SSH                             o  open in VS Code
g  window of the VM                m  share a folder
r  RAM, CPU, disk size             f  port forwards
p  snapshots                       e  edit the config
d  delete                          z  cancel a download
q  quit

Arrows, PageUp/PageDown and the mouse wheel scroll lists. Esc closes a popup."""


class QuickemuTUI(App):
    TITLE = "quickemu"
    ENABLE_COMMAND_PALETTE = False  # the keys cover everything, and the bar needs the room
    CSS = view.CSS
    BINDINGS = [
        Binding("n", "new", "New"),
        Binding("i", "cloud", "Cloud"),
        Binding("s", "start('default')", "Start"),
        Binding("h", "start('none')", "Headless"),
        Binding("x", "shutdown", "Stop"),
        Binding("k", "kill", "Kill", show=False),
        Binding("c", "ssh", "SSH"),
        Binding("o", "vscode", "Code"),
        Binding("g", "window", "GUI"),
        Binding("m", "share", "Share"),
        Binding("r", "resources", "RAM/CPU", show=False),
        Binding("f", "forwards", "Ports", show=False),
        Binding("p", "snapshot", "Snapshot", show=False),
        Binding("e", "edit", "Edit conf", show=False),
        Binding("d", "delete", "Delete", show=False),
        Binding("z", "cancel_job", "Cancel download", show=False),
        Binding("question_mark", "help", "Keys", key_display="?"),
        Binding("q", "quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Static(id="banner")
        with Horizontal(id="main"):
            with Vertical(id="machines"):
                yield DataTable(cursor_type="row", cell_padding=2)
                yield Static(EMPTY, id="empty")
            with VerticalScroll(id="side"):
                yield Static(id="details")
        yield Vertical(id="jobs")
        with Vertical(id="activity"):
            yield RichLog(wrap=True, markup=False, min_width=20)
        yield Footer(compact=True)

    def on_mount(self) -> None:
        VM_DIR.mkdir(parents=True, exist_ok=True)
        self.theme = view.THEME
        for selector, title in (("#machines", "Machines"), ("#side", "Details"), ("#jobs", "Downloads"),
                                ("#activity", "Activity")):
            self.query_one(selector).border_title = title
        self.query_one("#jobs").display = False
        self.catalog: list[dict] = []
        self.vms: dict[str, VM] = {}
        self.busy: dict[str, str] = {}
        self.jobs: dict[str, Job] = {}
        table = self.query_one(DataTable)
        for name in COLUMNS:
            table.add_column(name, key=name)
        self.catalog_task = self.run_worker(self.load_catalog(), group="catalog", exit_on_error=False)
        self.refresh_vms()
        self.set_interval(3, self.refresh_vms)
        self.log_line(f"VMs are kept in {VM_DIR}. Press ? to see every key.")

    def on_resize(self, event) -> None:
        # On a narrow terminal the list needs the whole width.
        self.screen_stack[0].query_one("#side").display = event.size.width >= 100

    def log_line(self, text: str) -> None:
        text = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text).rstrip()
        if text:
            style = "bold" if text.startswith("$ ") else "red" if "ERROR" in text or text.startswith("Failed") else ""
            self.screen_stack[0].query_one(RichLog).write(Text(text, style=style))

    def state(self, vm: VM) -> str:
        if vm.name in self.busy:
            return self.busy[vm.name]
        if not vm.running:
            return "stopped"
        return "ssh ready" if vm.ssh_port and ssh_answers(vm.ssh_port) else "running"

    def refresh_vms(self) -> None:
        main = self.screen_stack[0]
        table = main.query_one(DataTable)
        self.vms = list_vms(VM_DIR)
        for key in [k for k in table.rows if k.value not in self.vms]:
            table.remove_row(key)
        running = 0
        for vm in self.vms.values():
            state = self.state(vm)
            running += state in ("running", "ssh ready")
            cells = (Text(vm.name), view.status(state), Text(vm.settings.get("ram", "auto")),
                     Text(vm.settings.get("cpu_cores", "auto")),
                     Text(vm.disk_used.replace("not created", "—")),
                     Text(vm.ssh_port if vm.running else "—"))
            if vm.name not in table.rows:
                table.add_row(*cells, key=vm.name)
                continue
            for column, value in zip(COLUMNS, cells):
                if table.get_cell(vm.name, column) != value:
                    table.update_cell(vm.name, column, value, update_width=True)
        table.display = bool(self.vms)
        main.query_one("#empty").display = not self.vms
        main.query_one("#banner", Static).update(
            view.banner(len(self.vms), running, mem_available(), disk_free(VM_DIR)))
        self.show_details()

    def current(self) -> VM | None:
        table = self.screen_stack[0].query_one(DataTable)
        if not table.row_count:
            return None
        return self.vms.get(table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value)

    def show_details(self) -> None:
        panel = self.screen_stack[0].query_one("#details", Static)
        if not (vm := self.current()):
            panel.update(Text("Nothing selected.", style="dim"))
            return
        try:
            panel.update(view.details(vm, self.state(vm), VM_DIR))
        except OSError:  # deleted while we were reading it
            pass

    def on_data_table_row_highlighted(self) -> None:
        self.show_details()

    def selected(self) -> VM | None:
        vm = self.current()
        if not vm:
            self.notify("No VM yet. Press n or i to create one.", severity="warning")
        elif vm.name in self.busy:
            self.notify(f"{vm.name} is {self.busy[vm.name]}, wait a moment.")
            return None
        return vm

    @work(thread=True, group="cmd")
    def run_logged(self, cmd: list[str], name: str = "") -> None:
        """Run a command in the background and show its output in the log."""
        self.call_from_thread(self.log_line, "$ " + shlex.join(cmd))
        # A file, not a pipe: QEMU and the viewer outlive quickemu and would hold a pipe open.
        try:
            with tempfile.TemporaryFile("w+", errors="replace") as out:
                code = subprocess.run(cmd, cwd=VM_DIR, stdin=subprocess.DEVNULL, stdout=out,
                                      stderr=subprocess.STDOUT, start_new_session=True).returncode
                out.seek(0)
                self.call_from_thread(self.log_line, out.read())
            if code:
                self.call_from_thread(self.notify, f"Failed (exit {code}), see the log below.", severity="error")
        except OSError as err:
            self.call_from_thread(self.notify, str(err), severity="error")
        finally:
            self.busy.pop(name, None)
        self.call_from_thread(self.refresh_vms)

    def quickemu(self, vm: VM, *args: str, doing: str = "busy") -> None:
        self.busy[vm.name] = doing
        self.run_logged(["quickemu", "--vm", vm.conf.name, *args], vm.name)
        self.refresh_vms()

    def start_job(self, key: str, title: str, cmd: list[str], stdin: str = "", done=None) -> None:
        """Run a long command inside the TUI. done() is called only if it succeeds."""
        if key in self.jobs:
            self.notify(f"{title} is already running.", severity="warning")
            return
        job = self.jobs[key] = Job(key, title)
        box = self.screen_stack[0].query_one("#jobs")
        box.display = True
        box.mount(job)
        self.log_line(f"{title} started. You can keep using the TUI; z cancels.")
        self.run_job(job, cmd, stdin, done)

    @work(group="jobs")
    async def run_job(self, job: Job, cmd: list[str], stdin: str, done) -> None:
        code = None
        try:
            code = await job.run(cmd, VM_DIR, stdin, self.log_line)
        except OSError as err:
            self.log_line(str(err))
        finally:
            if job.proc and job.proc.returncode is None:  # we are leaving early
                job.stop()
        await job.remove()
        # No await from here on: whoever sees the job gone also sees its result.
        self.jobs.pop(job.key, None)
        self.screen_stack[0].query_one("#jobs").display = bool(self.jobs)
        if job.cancelled:
            self.notify(f"Cancelled: {job.title}")
        elif code:
            self.notify(f"Failed: {job.title}. See the log below.", severity="error", timeout=15)
        elif code == 0:
            self.notify(f"Done: {job.title}")
            self.refresh_vms()
            if done:
                done()

    def select(self, name: str) -> None:
        table = self.screen_stack[0].query_one(DataTable)
        if name in table.rows:
            table.move_cursor(row=table.get_row_index(name))

    def action_cancel_job(self) -> None:
        if not self.jobs:
            self.notify("Nothing is downloading.")
            return

        def chosen(key):
            if job := self.jobs.get(key):
                job.stop()

        self.push_screen(Picker("Cancel which one?", [(j.title, k) for k, j in self.jobs.items()]), chosen)

    def action_help(self) -> None:
        self.push_screen(Help())

    async def action_quit(self) -> None:
        if not self.jobs:
            self.exit()
            return

        def answer(ok):
            if ok:
                for job in list(self.jobs.values()):
                    job.stop()
                self.set_timer(0.5, self.exit)

        self.push_screen(Confirm("Quitting stops the downloads that are running. Quit anyway?"), answer)

    def in_terminal(self, cmd: list[str], pause: bool = True) -> None:
        """Hand the whole terminal to a command (downloads, ssh, editor)."""
        with self.suspend():
            try:
                subprocess.run(cmd, cwd=VM_DIR)
            except KeyboardInterrupt:
                pass
            except OSError as err:
                print(err)
            if pause:
                input("\nPress Enter to return to the list. ")
        self.refresh_vms()

    def action_start(self, display: str) -> None:
        if not (vm := self.selected()):
            return
        if vm.running:
            self.notify(f"{vm.name} is already running.")
            return

        ports = [int(p.split(":")[0]) for p in read_forwards(vm.conf)]
        if vm.settings.get("ssh_port", "").isdigit():
            ports.append(int(vm.settings["ssh_port"]))
        try:
            check_free(ports)
        except ValueError as err:
            self.notify(f"{err}. Press f to change the forwards.", severity="error")
            return

        def start(ok=True):
            if ok:
                vm.dir.mkdir(parents=True, exist_ok=True)  # quickemu needs it to exist
                try:
                    share = integrate.start_share(vm)
                except (OSError, ValueError, RuntimeError) as err:
                    self.notify(str(err), severity="error")
                    return
                shown = [] if display == "default" else ["--display", display]
                self.quickemu(vm, *shown, "--public-dir", "none", *share, doing="starting")

        need, free = size_bytes(vm.settings.get("ram", "")), mem_available()
        if need and need > free:
            self.push_screen(Confirm(f"{vm.name} wants {need / GIB:.1f} GiB RAM but only {free / GIB:.1f} GiB "
                                     "is available. Start anyway?"), start)
        else:
            start()

    def action_shutdown(self) -> None:
        if (vm := self.selected()) and vm.running:
            self.quickemu(vm, "--monitor-cmd", "system_powerdown")

    def action_kill(self) -> None:
        if (vm := self.selected()) and vm.running:
            self.push_screen(Confirm(f"Force off {vm.name}? Unsaved work in the VM is lost."),
                             lambda ok: ok and self.quickemu(vm, "--kill"))

    def action_delete(self) -> None:
        if not (vm := self.selected()):
            return
        if vm.running:
            self.notify("Shut the VM down first.", severity="warning")
        elif not vm.safe_to_delete:
            self.notify(f"Not deleting: its disk is not in a subfolder of {VM_DIR}.", severity="error")
        else:
            self.push_screen(Confirm(f"Permanently delete {vm.conf.name} and everything in {vm.dir}?"),
                             lambda ok: ok and self.quickemu(vm, "--delete-vm"))

    def action_edit(self) -> None:
        if vm := self.selected():
            editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "nano"
            self.in_terminal([*shlex.split(editor), str(vm.conf)], pause=False)

    def action_resources(self) -> None:
        if not (vm := self.selected()):
            return
        fields = [("ram", "RAM, e.g. 2G (blank = auto)", vm.settings.get("ram", "")),
                  ("cpu_cores", "CPU cores (blank = auto)", vm.settings.get("cpu_cores", "")),
                  ("disk_size", "Disk size, e.g. 32G (used when the disk is first created)", vm.settings.get("disk_size", ""))]

        def check(values):
            for key, value in values.items():
                if value and not re.fullmatch(r"\d+" if key == "cpu_cores" else r"\d+[MG]", value):
                    raise ValueError(f"Invalid {key}: {value}")

        def save(values):
            if values is None:
                return
            for key, value in values.items():
                set_conf(vm.conf, key, value)
            self.refresh_vms()
            self.notify("Saved. Takes effect on the next start.")

        self.push_screen(Ask(f"Resources for {vm.name}", fields, check), save)

    def action_snapshot(self) -> None:
        if not (vm := self.selected()):
            return
        if vm.running:
            self.notify("Shut the VM down before using snapshots.", severity="warning")
            return
        choices = [("Show snapshots", "info"), ("Create a snapshot", "create"),
                   ("Restore a snapshot", "apply"), ("Delete a snapshot", "delete")]

        def chosen(action):
            if action == "info":
                self.quickemu(vm, "--snapshot", "info")
            elif action:
                verb = {"create": "Create", "apply": "Restore", "delete": "Delete"}[action]

                def go(values):
                    if values and values["tag"]:
                        run = lambda ok=True: ok and self.quickemu(vm, "--snapshot", action, values["tag"])
                        if action == "create":
                            run()
                        else:
                            self.push_screen(Confirm(f"{verb} snapshot '{values['tag']}' on {vm.name}?"), run)
                self.push_screen(Ask(f"{verb} snapshot", [("tag", "Snapshot name", "")]), go)

        self.push_screen(Picker(f"Snapshots: {vm.name}", choices), chosen)

    def action_ssh(self) -> None:
        if not (vm := self.selected()):
            return
        if not (vm.running and vm.ssh_port):
            self.notify("The VM must be running with an SSH port.", severity="warning")
            return
        port = vm.ssh_port

        def connect(user):
            self.in_terminal(["ssh", "-p", port, "-o", "StrictHostKeyChecking=no",
                              "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", f"{user}@localhost"])

        if user := vm.settings.get("tui_user"):
            connect(user)
            return

        def go(values):
            if values and values["user"]:
                connect(values["user"])

        self.push_screen(Ask("SSH (the guest needs an SSH server)", [("user", "User name in the VM", "")]), go)

    def action_share(self) -> None:
        if not (vm := self.selected()):
            return

        def save(values):
            if values is None:
                return
            integrate.set_share(vm, integrate.check_share(values["folder"]))
            self.refresh_vms()
            self.notify("Saved. Takes effect on the next start." if values["folder"] else "Sharing is off.")

        self.push_screen(Ask(f"Share a folder with {vm.name}",
                             [("folder", f"Folder on this computer, seen at {integrate.GUEST_MOUNT} (blank = none)",
                               vm.settings.get("tui_share", ""))],
                             lambda v: integrate.check_share(v["folder"])), save)

    def action_window(self) -> None:
        if not (vm := self.selected()):
            return
        if not vm.running:
            self.action_start("default")
        elif not vm.spice_port:
            self.notify("Its window was opened when it started. To attach one later, start it with h.")
        else:
            try:
                subprocess.Popen(["spicy", "--title", vm.name, "--port", vm.spice_port], start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as err:
                self.notify(str(err), severity="error")

    def action_vscode(self) -> None:
        if not (vm := self.selected()):
            return
        if not (vm.running and vm.ssh_port):
            self.notify("Start the VM first and wait for 'ssh ready'.", severity="warning")
            return
        ssh_config, ours = Path.home() / ".ssh" / "config", VM_DIR.resolve() / ".ssh_config"

        def open_code():
            integrate.write_ssh_hosts(ours, self.vms | {vm.name: vm})
            self.run_logged(integrate.vscode_command(vm))

        def include(ok):
            if ok:
                try:
                    integrate.add_include(ssh_config, ours)
                except OSError as err:
                    self.notify(f"Could not edit {ssh_config}: {err}", severity="error")
                    return
                open_code()

        def with_user(values=None):
            if values:
                set_conf(vm.conf, "tui_user", values["user"])
                vm.settings["tui_user"] = values["user"]
            if integrate.included(ssh_config, ours):
                open_code()
            else:
                self.push_screen(Confirm(f"VS Code needs an SSH entry for the VM. Add 'Include {ours}' "
                                         f"to the top of {ssh_config}?"), include)

        if vm.settings.get("tui_user"):
            with_user()
            return

        def check(values):
            if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", values["user"]):
                raise ValueError("Enter the user name inside the VM")

        self.push_screen(Ask("VS Code (the VM needs an SSH server)", [("user", "User name in the VM", "")], check),
                         lambda v: v and with_user(v))

    def action_forwards(self) -> None:
        if not (vm := self.selected()):
            return
        current = ", ".join(read_forwards(vm.conf))

        def check(values):
            pairs = parse_forwards(values["ports"])
            if not vm.running:  # a running VM holds its own ports
                check_free(h for h, _ in pairs)

        def save(values):
            if values is None:
                return
            set_forwards(vm.conf, parse_forwards(values["ports"]))
            self.refresh_vms()
            self.notify("Saved. Takes effect on the next start.")

        self.push_screen(Ask(f"Port forwards for {vm.name}",
                             [("ports", "host:vm pairs, e.g. 8080:80, 9090 (blank = none)", current)],
                             check), save)

    def low_disk(self, then, needed: int = 10) -> None:
        free = disk_free(VM_DIR)
        if free < needed * GIB:
            self.push_screen(Confirm(f"Only {free / GIB:.1f} GiB of disk is free. Continue?"),
                             lambda ok: ok and then())
        else:
            then()

    def action_cloud(self) -> None:
        def chosen(distro):
            if not distro:
                return
            fields = [("name", "VM name", f"{distro}-1"), ("user", "User name", "dev"),
                      ("password", "Password (blank = SSH key only)", ""), ("ram", "RAM", "2G"),
                      ("cpu_cores", "CPU cores", "2"), ("disk_size", "Disk size", "20G"),
                      ("forwards", "Extra ports, host:vm (blank = only SSH)", "")]

            def submit(values):
                if values is None:
                    return
                self.low_disk(lambda: self.build_cloud(distro, values))

            self.push_screen(Ask(f"New {cloud.DISTROS[distro]} VM", fields,
                                 lambda v: cloud.check_request(VM_DIR, v)), submit)

        self.push_screen(Picker("Cloud VM: choose a system",
                                [(label, key) for key, label in cloud.DISTROS.items()]), chosen)

    def build_cloud(self, distro: str, values: dict) -> None:
        name = values["name"]

        def created():
            self.select(name)
            self.log_line(f"Created {name}. Starting it; SSH is ready after first boot, then press c.")
            if (vm := self.current()) and vm.name == name:
                self.action_start("none")

        # The values go over stdin so a password never shows in the process list.
        self.start_job(f"cloud:{name}", f"Creating {name} ({cloud.DISTROS[distro]})",
                       [sys.executable, "-u", "-P", "-m", "quickemu_tui.build", distro], json.dumps(values), created)

    async def load_catalog(self) -> None:
        """quickget takes several seconds to list everything, so this starts with the app."""
        proc = await asyncio.create_subprocess_exec(
            "quickget", "--list-csv", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            out, _ = await proc.communicate()
        finally:
            if proc.returncode is None:
                proc.kill()
        self.catalog = list(csv.DictReader(io.StringIO(out.decode(errors="replace"))))

    @work(exclusive=True, group="new")
    async def action_new(self) -> None:
        if not self.catalog:
            self.notify("Loading the list of systems…")
            try:
                # Shielded: pressing n again cancels this wait, and must not cancel the loading itself.
                await asyncio.shield(self.catalog_task.wait())
            except (WorkerCancelled, WorkerFailed):
                pass  # the app is closing, or loading failed: handled below
        if not self.catalog:
            self.notify("Could not get the system list from quickget.", severity="error")
            self.catalog_task = self.run_worker(self.load_catalog(), group="catalog", exit_on_error=False)
            return
        names = {r["OS"]: r["Display Name"] for r in self.catalog}

        def chosen_os(system):
            if not system:
                return
            rows = [r for r in self.catalog if r["OS"] == system]
            choices = list({f"{r['Release']} {r['Option']}".strip(): r for r in rows}.items())
            # quickget lists releases oldest first for most systems
            choices.reverse()

            def chosen_release(row):
                if row:
                    cmd = ["quickget", row["OS"], row["Release"]] + ([row["Option"]] if row["Option"] else [])
                    title = "Downloading " + " ".join(cmd[1:])
                    self.low_disk(lambda: self.start_job("quickget:" + " ".join(cmd[1:]), title, cmd))

            self.push_screen(Picker(f"{names[system]}: release and edition", choices), chosen_release)

        self.push_screen(Picker("New VM: choose a system",
                                [(f"{name} ({key})", key) for key, name in names.items()]), chosen_os)


def main() -> None:
    QuickemuTUI().run()


if __name__ == "__main__":
    main()
