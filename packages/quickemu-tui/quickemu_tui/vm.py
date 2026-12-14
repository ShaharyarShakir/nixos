"""VMs on disk: their .conf files, state files and host resources."""
import os, re, shutil, socket
from pathlib import Path

VM_DIR = Path(os.environ.get("QUICKEMU_VMS", Path.home() / "VMs"))
GIB = 2**30


def read_conf(path: Path) -> dict:
    out = {}
    for line in path.read_text(errors="replace").splitlines():
        m = re.match(r'\s*([A-Za-z_]\w*)=(.*)', line)
        if m:
            out[m[1]] = m[2].strip().strip('"\'')
    return out


def _replace(path: Path, key: str, new_line: str) -> None:
    lines = [l for l in path.read_text().splitlines() if not re.match(rf'\s*{key}=', l)]
    if new_line:
        lines.append(new_line)
    path.write_text("\n".join(lines) + "\n")


def set_conf(path: Path, key: str, value: str) -> None:
    """Set key="value", or remove the key when value is empty.

    quickemu sources the .conf as shell code, so only plain values are allowed.
    """
    if not re.fullmatch(r"[\w./:-]*", value):
        raise ValueError(f"unsafe value for {key}: {value!r}")
    _replace(path, key, f'{key}="{value}"' if value else "")


def parse_forwards(text: str) -> list[tuple[int, int]]:
    """'8080:80, 9090' -> [(8080, 80), (9090, 9090)] as (host, VM) pairs."""
    pairs = []
    for item in re.split(r"[,\s]+", text.strip()):
        if not item:
            continue
        m = re.fullmatch(r"(\d+)(?::(\d+))?", item)
        if not m:
            raise ValueError(f"Not a port or host:vm pair: {item}")
        host, guest = int(m[1]), int(m[2] or m[1])
        if not (1024 <= host <= 65535 and 1 <= guest <= 65535):
            raise ValueError(f"{item}: host port must be 1024-65535, VM port 1-65535")
        if host in (h for h, _ in pairs):
            raise ValueError(f"Host port {host} is listed twice")
        pairs.append((host, guest))
    return pairs


def busy_ports(ports) -> list[int]:
    """The ports something on this machine is already listening on."""
    taken = []
    for port in ports:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
            except OSError:
                taken.append(port)
    return taken


def check_free(ports) -> None:
    if taken := busy_ports(ports):
        raise ValueError("Port already in use on this computer: " + ", ".join(map(str, taken)))


def read_forwards(path: Path) -> list[str]:
    m = re.search(r'^\s*port_forwards=\(([^)]*)\)', path.read_text(errors="replace"), re.M)
    return re.findall(r"\d+:\d+", m[1]) if m else []


def set_forwards(path: Path, pairs: list[tuple[int, int]]) -> None:
    items = " ".join(f'"{h}:{g}"' for h, g in pairs)
    _replace(path, "port_forwards", f"port_forwards=({items})" if pairs else "")


def size_bytes(text: str) -> int | None:
    m = re.fullmatch(r"(\d+)([MG])", text)
    return int(m[1]) * (2**20 if m[2] == "M" else GIB) if m else None


def mem_available() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    return 0


def disk_free(path: Path) -> int:
    return shutil.disk_usage(path).free


def ssh_answers(port: str) -> bool:
    """QEMU accepts the connection at once; the banner only comes from the guest."""
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.2) as s:
            s.settimeout(0.2)
            return s.recv(4) == b"SSH-"
    except (OSError, ValueError):
        return False


class VM:
    def __init__(self, conf: Path, root: Path = VM_DIR):
        self.conf, self.name, self.root = conf, conf.stem, root
        self.settings = read_conf(conf)
        disk = self.settings.get("disk_img")
        self.disk = conf.parent / disk if disk else None
        self.dir = self.disk.parent if self.disk else conf.parent / self.name

    @property
    def running(self) -> bool:
        try:
            pid = int((self.dir / f"{self.name}.pid").read_text().split()[0])
            os.kill(pid, 0)
            return True
        except (OSError, ValueError, IndexError):
            return False

    @property
    def ssh_port(self) -> str:
        return self.port("ssh")

    @property
    def spice_port(self) -> str:
        return self.port("spice")

    def port(self, service: str) -> str:
        """A port quickemu recorded for this VM when it last started."""
        try:
            for line in (self.dir / f"{self.name}.ports").read_text().splitlines():
                if line.startswith(f"{service},"):
                    return line.split(",")[1]
        except OSError:
            pass
        return ""

    @property
    def disk_used(self) -> str:
        if not self.disk or not self.disk.exists():
            return "not created"
        return f"{self.disk.stat().st_blocks * 512 / GIB:.1f} GiB"

    @property
    def safe_to_delete(self) -> bool:
        """quickemu runs rm -rf on the disk's folder, so it must be a subfolder of the VM folder."""
        root, folder = self.root.resolve(), self.dir.resolve()
        return root in folder.parents and folder != root / ".images"


def list_vms(root: Path = VM_DIR) -> dict[str, VM]:
    vms = {}
    for conf in sorted(root.glob("*.conf")):
        try:
            vm = VM(conf, root)
        except OSError:
            continue
        if vm.disk:
            vms[vm.name] = vm
    return vms
