"""Sharing a host folder, attaching a window, and opening a VM in VS Code."""
import os, subprocess, threading, time
from pathlib import Path

from .vm import VM, set_conf, size_bytes

GUEST_MOUNT = "/mnt/host"
MOUNT_COMMAND = f"sudo mkdir -p {GUEST_MOUNT} && sudo mount -t virtiofs host {GUEST_MOUNT}"
DEFAULT_RAM = "2G"


def check_share(text: str) -> str:
    """Return the folder's full path, or raise. Empty means no share."""
    if not text:
        return ""
    path = Path(text).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise ValueError(f"Not a folder (use a full path or ~/...): {text}")
    path = path.resolve()
    ssh = (Path.home() / ".ssh").resolve()
    if path == ssh or path in ssh.parents or ssh in path.parents:
        raise ValueError("That folder would give the VM your SSH keys. Pick a project folder.")
    if any(c.isspace() for c in str(path)):
        raise ValueError("Folders with spaces in the path are not supported")
    return str(path)


def set_share(vm: VM, folder: str) -> None:
    set_conf(vm.conf, "tui_share", folder)
    # The share needs guest memory of a known size.
    if folder and not size_bytes(vm.settings.get("ram", "")):
        set_conf(vm.conf, "ram", DEFAULT_RAM)


def start_share(vm: VM) -> list[str]:
    """Start virtiofsd for the VM's shared folder and return the extra quickemu arguments."""
    folder = vm.settings.get("tui_share", "")
    if not folder:
        return []
    folder = check_share(folder)
    ram = vm.settings.get("ram", "")
    if not size_bytes(ram):
        raise ValueError("Set the RAM (r) to share a folder")
    vm.dir.mkdir(parents=True, exist_ok=True)
    sock = vm.dir.resolve() / "share.sock"
    if any(c.isspace() for c in str(sock)) or len(str(sock)) > 100:
        raise ValueError(f"The VM folder path is too long or has spaces: {sock}")
    sock.unlink(missing_ok=True)
    log = vm.dir / "virtiofsd.log"
    with log.open("w") as out:
        # It exits by itself when the VM disconnects.
        # Whoever writes in the VM, the files on this computer belong to you.
        ids = [f"--translate-uid=squash-guest:0:{os.getuid()}:4294967295",
               f"--translate-gid=squash-guest:0:{os.getgid()}:4294967295"]
        proc = subprocess.Popen(["virtiofsd", "--socket-path", str(sock), "--shared-dir", folder, *ids],
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(50):
        if sock.exists():
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    if not sock.exists():
        proc.kill()
        raise RuntimeError(f"virtiofsd did not start: {log.read_text().strip()[-300:]}")
    threading.Thread(target=proc.wait, daemon=True).start()  # collect it when it exits
    return ["--extra_args",
            f"-object memory-backend-memfd,id=mem,size={ram},share=on -machine memory-backend=mem "
            f"-chardev socket,id=share,path={sock} -device vhost-user-fs-pci,chardev=share,tag=host"]


def ssh_alias(name: str) -> str:
    return f"qvm-{name}"


def ssh_block(name: str, port: str, user: str) -> str:
    # These only ever point at this machine, and recreated VMs get new host keys.
    return (f"Host {ssh_alias(name)}\n    HostName 127.0.0.1\n    Port {port}\n    User {user}\n"
            "    StrictHostKeyChecking no\n    UserKnownHostsFile /dev/null\n    LogLevel ERROR\n")


def included(ssh_config: Path, ours: Path) -> bool:
    return ssh_config.exists() and f"Include {ours}" in ssh_config.read_text().splitlines()


def add_include(ssh_config: Path, ours: Path) -> None:
    """Put our Include first: after a Host line it would only apply to that host."""
    ssh_config.parent.mkdir(mode=0o700, exist_ok=True)
    old = ssh_config.read_text() if ssh_config.exists() else ""
    ssh_config.touch(mode=0o600)
    ssh_config.write_text(f"# quickemu-tui: hosts for your VMs\nInclude {ours}\n\n{old}")


def write_ssh_hosts(ours: Path, vms: dict[str, VM]) -> None:
    """One Host entry for every VM with a known user and SSH port."""
    blocks = []
    for vm in vms.values():
        port = (vm.ssh_port if vm.running else "") or vm.settings.get("ssh_port", "")
        if port.isdigit() and vm.settings.get("tui_user"):
            blocks.append(ssh_block(vm.name, port, vm.settings["tui_user"]))
    ours.write_text("# Written by quickemu-tui. Changes are overwritten.\n" + "\n".join(blocks))
    ours.chmod(0o600)


def vscode_command(vm: VM) -> list[str]:
    folder = GUEST_MOUNT if vm.settings.get("tui_share") else f"/home/{vm.settings['tui_user']}"
    return ["code", "--remote", f"ssh-remote+{ssh_alias(vm.name)}", folder]
