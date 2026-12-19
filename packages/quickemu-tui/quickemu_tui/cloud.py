"""Ready-made cloud images plus a cloud-init seed: a VM with no installer."""
import hashlib, json, re, shutil, subprocess, time, urllib.request
from dataclasses import dataclass
from pathlib import Path

from .vm import busy_ports, check_free, parse_forwards, set_forwards, size_bytes


@dataclass
class Image:
    url: str
    sums: str = ""    # URL of a checksum file
    sha256: str = ""  # or the checksum itself


_UBUNTU = "https://cloud-images.ubuntu.com/noble/current/"
_DEBIAN = "https://cloud.debian.org/images/cloud/trixie/latest/"
_ARCH = "https://geo.mirror.pkgbuild.com/images/latest/Arch-Linux-x86_64-cloudimg.qcow2"
DISTROS = {"ubuntu": "Ubuntu 24.04 LTS", "debian": "Debian 13", "arch": "Arch Linux", "fedora": "Fedora (latest)"}


def resolve(distro: str) -> Image:
    if distro == "ubuntu":
        return Image(_UBUNTU + "noble-server-cloudimg-amd64.img", _UBUNTU + "SHA256SUMS")
    if distro == "debian":
        return Image(_DEBIAN + "debian-13-genericcloud-amd64.qcow2", _DEBIAN + "SHA512SUMS")
    if distro == "arch":
        return Image(_ARCH, _ARCH + ".SHA256")
    with urllib.request.urlopen("https://fedoraproject.org/releases.json", timeout=30) as r:
        releases = [x for x in json.load(r)
                    if x["arch"] == "x86_64" and x["variant"] == "Cloud" and x["version"].isdigit()
                    and "Cloud-Base-Generic" in x["link"] and x["link"].endswith(".qcow2")]
    best = max(releases, key=lambda x: int(x["version"]))
    return Image(best["link"], sha256=best["sha256"])


def expected_digest(image: Image) -> str:
    if image.sha256:
        return image.sha256
    name = image.url.rsplit("/", 1)[1]
    with urllib.request.urlopen(image.sums, timeout=30) as r:
        for line in r.read().decode().splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip("*") == name:
                return parts[0]
    raise RuntimeError(f"No checksum for {name} in {image.sums}")


def fetch(distro: str, cache: Path) -> Path:
    """Download the base image once, verify it, and keep it in the cache."""
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f"{distro}.qcow2"
    if target.exists():
        print(f"Using the cached image {target} (delete it to download a newer one).")
        return target
    image = resolve(distro)
    part = target.with_suffix(".part")
    print(f"Downloading {image.url}")
    try:
        subprocess.run(["curl", "-fL", "--progress-bar", "-o", str(part), image.url], check=True)
        want = expected_digest(image)
        with part.open("rb") as f:
            got = hashlib.file_digest(f, "sha512" if len(want) == 128 else "sha256").hexdigest()
        if got != want:
            raise RuntimeError("Checksum mismatch; the download was removed. Try again.")
    except BaseException:  # failed or cancelled: keep nothing half-downloaded
        part.unlink(missing_ok=True)
        raise
    part.rename(target)
    return target


def public_key() -> str:
    for name in ("id_ed25519.pub", "id_ecdsa.pub", "id_rsa.pub"):
        path = Path.home() / ".ssh" / name
        if path.exists():
            return path.read_text().strip()
    raise RuntimeError("No SSH key found. Create one with: ssh-keygen -t ed25519")


def free_port(taken: set[int], start: int = 2200) -> int:
    for port in range(start, start + 200):
        if port not in taken and not busy_ports([port]):
            return port
    raise RuntimeError("No free port for SSH")


def used_ports(root: Path) -> set[int]:
    """Ports reserved by any VM's config, running or not."""
    taken = set()
    for conf in root.glob("*.conf"):
        text = conf.read_text(errors="replace")
        taken.update(int(p) for p in re.findall(r'^\s*ssh_port="?(\d+)', text, re.M))
        taken.update(int(p) for p in re.findall(r'"(\d+):\d+"', text))
    return taken


def check_request(root: Path, v: dict) -> None:
    """Validate the form before anything is downloaded."""
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,40}[a-z0-9])?", v["name"]):
        raise ValueError("Name: lowercase letters, digits and hyphens only")
    if (root / f"{v['name']}.conf").exists() or (root / v["name"]).exists():
        raise ValueError(f"{v['name']} already exists")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", v["user"]) or v["user"] == "root":
        raise ValueError("User name: lowercase, not root")
    for key in ("ram", "disk_size"):
        if not size_bytes(v[key]):
            raise ValueError(f"{key}: use a number with M or G, e.g. 2G")
    if not re.fullmatch(r"[1-9]\d?", v["cpu_cores"]):
        raise ValueError("CPU cores must be a number")
    check_free(h for h, _ in parse_forwards(v["forwards"]))
    public_key()


def user_data(name: str, user: str, key: str, password_hash: str = "") -> str:
    account = {"name": user, "groups": ["wheel", "sudo"], "shell": "/bin/bash",
               "sudo": "ALL=(ALL) NOPASSWD:ALL", "ssh_authorized_keys": [key],
               "lock_passwd": not password_hash}
    if password_hash:
        account["hashed_passwd"] = password_hash
    # JSON is valid YAML, and it takes care of the quoting.
    config = {"hostname": name, "users": [account], "ssh_pwauth": False,
              # Mounts the shared folder when there is one; nofail covers when there is none.
              "mounts": [["host", "/mnt/host", "virtiofs", "defaults,nofail", "0", "0"]]}
    return "#cloud-config\n" + json.dumps(config, indent=2) + "\n"


def create(root: Path, distro: str, v: dict, base: Path | None = None) -> Path:
    """Create <root>/<name>.conf and <root>/<name>/ and return the .conf path."""
    check_request(root, v)
    name = v["name"]
    base = base or fetch(distro, root / ".images")
    password_hash = ""
    if v.get("password"):
        password_hash = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=v["password"], text=True,
                                       capture_output=True, check=True).stdout.strip()
    folder, conf = root / name, root / f"{name}.conf"
    folder.mkdir(parents=True)
    try:
        print("Creating the disk…")
        disk = folder / "disk.qcow2"
        # A full copy, not an overlay: quickemu treats a tiny disk as blank.
        subprocess.run(["qemu-img", "convert", "-p", "-O", "qcow2", str(base), str(disk)], check=True)
        subprocess.run(["qemu-img", "resize", str(disk), v["disk_size"]], check=True)
        (folder / "user-data").write_text(user_data(name, v["user"], public_key(), password_hash))
        (folder / "user-data").chmod(0o600)
        (folder / "meta-data").write_text(f"instance-id: {name}-{int(time.time())}\nlocal-hostname: {name}\n")
        subprocess.run(["xorriso", "-as", "genisoimage", "-quiet", "-output", str(folder / "seed.iso"),
                        "-volid", "cidata", "-joliet", "-rock",
                        str(folder / "user-data"), str(folder / "meta-data")], check=True)
        forwards = parse_forwards(v["forwards"])
        port = free_port(used_ports(root) | {h for h, _ in forwards})
        conf.write_text(f'guest_os="linux"\ndisk_img="{name}/disk.qcow2"\nfixed_iso="{name}/seed.iso"\n'
                        f'ram="{v["ram"]}"\ncpu_cores="{v["cpu_cores"]}"\ndisk_size="{v["disk_size"]}"\n'
                        f'ssh_port="{port}"\ntui_user="{v["user"]}"\n')
        set_forwards(conf, forwards)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)  # we made it above, so nothing else is in it
        conf.unlink(missing_ok=True)
        raise
    return conf
