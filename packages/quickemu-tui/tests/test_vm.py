import os, shutil, socket, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock

from quickemu_tui import cloud, integrate
from quickemu_tui.vm import VM, check_free, parse_forwards, read_conf, read_forwards, set_conf, set_forwards


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def conf(self, text, name="a"):
        path = self.root / f"{name}.conf"
        path.write_text(text)
        return path


class Config(Base):
    def test_set_and_remove_keeps_other_lines(self):
        path = self.conf('#!/usr/bin/env quickemu\nguest_os="linux"\nram="1G"\n')
        set_conf(path, "ram", "2G")
        self.assertEqual(read_conf(path)["ram"], "2G")
        set_conf(path, "ram", "")
        self.assertEqual(path.read_text(), '#!/usr/bin/env quickemu\nguest_os="linux"\n')

    def test_shell_code_is_refused(self):
        path = self.conf("")
        for value in ('$(rm -rf /)', '1G"; reboot; "', "`id`"):
            with self.assertRaises(ValueError):
                set_conf(path, "ram", value)

    def test_forwards(self):
        self.assertEqual(parse_forwards("8080:80, 9090"), [(8080, 80), (9090, 9090)])
        for bad in ("80:80", "8080:99999", "x", "8080 8080", '8080:80")'):
            with self.assertRaises(ValueError):
                parse_forwards(bad)
        path = self.conf('ram="1G"\n')
        set_forwards(path, [(8080, 80)])
        self.assertEqual(read_forwards(path), ["8080:80"])
        set_forwards(path, [])
        self.assertEqual(path.read_text(), 'ram="1G"\n')


class Ports(unittest.TestCase):
    def test_busy_port_is_reported(self):
        with socket.socket() as s:
            s.bind(("0.0.0.0", 0))
            s.listen()
            with self.assertRaises(ValueError):
                check_free([s.getsockname()[1]])


class DeleteSafety(Base):
    def vm(self, disk):
        return VM(self.conf(f'disk_img="{disk}"\n'), self.root)

    def test_only_subfolders(self):
        self.assertTrue(self.vm("a/disk.qcow2").safe_to_delete)
        for disk in ("disk.qcow2", "../x/disk.qcow2", "/etc/disk.qcow2", ".images/disk.qcow2"):
            self.assertFalse(self.vm(disk).safe_to_delete, disk)

    def test_symlink_out_of_the_folder(self):
        os.symlink("/tmp", self.root / "link")
        self.assertFalse(self.vm("link/disk.qcow2").safe_to_delete)


class Integrate(Base):
    def test_share_protects_ssh_keys(self):
        with mock.patch.object(Path, "home", return_value=self.root):
            (self.root / ".ssh").mkdir()
            (self.root / "code").mkdir()
            self.assertEqual(integrate.check_share(str(self.root / "code")), str((self.root / "code").resolve()))
            self.assertEqual(integrate.check_share(""), "")
            for bad in (str(self.root), str(self.root / ".ssh"), "/", "relative", str(self.root / "nope")):
                with self.assertRaises(ValueError, msg=bad):
                    integrate.check_share(bad)

    def test_ssh_include_goes_first_and_once(self):
        config, ours = self.root / "config", self.root / "hosts"
        config.write_text("Host old\n    User me\n")
        self.assertFalse(integrate.included(config, ours))
        integrate.add_include(config, ours)
        self.assertTrue(integrate.included(config, ours))
        text = config.read_text()
        self.assertLess(text.index("Include"), text.index("Host old"))
        self.assertTrue(text.endswith("Host old\n    User me\n"))

    def test_hosts_file(self):
        conf = self.conf('disk_img="a/disk.qcow2"\nssh_port="2201"\ntui_user="dev"\n')
        integrate.write_ssh_hosts(self.root / "hosts", {"a": VM(conf, self.root)})
        self.assertIn("Host qvm-a\n    HostName 127.0.0.1\n    Port 2201\n    User dev",
                      (self.root / "hosts").read_text())


@unittest.skipUnless(shutil.which("xorriso") and shutil.which("qemu-img"), "needs xorriso and qemu-img")
class Cloud(Base):
    VALUES = dict(name="web-1", user="dev", password="s3cret", ram="1G", cpu_cores="1",
                  disk_size="1G", forwards="8080:80")

    def test_create(self):
        base = self.root / "base.qcow2"
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(base), "64M"], check=True)
        with mock.patch.object(cloud, "public_key", return_value="ssh-ed25519 AAAA test"):
            conf = cloud.create(self.root, "debian", self.VALUES, base=base)
            with self.assertRaises(ValueError):
                cloud.create(self.root, "debian", self.VALUES, base=base)
        settings = read_conf(conf)
        self.assertEqual((settings["tui_user"], settings["fixed_iso"]), ("dev", "web-1/seed.iso"))
        self.assertEqual(read_forwards(conf), ["8080:80"])
        self.assertTrue((self.root / "web-1/seed.iso").exists())
        self.assertNotIn("s3cret", (self.root / "web-1/user-data").read_text())

    def test_failure_leaves_nothing(self):
        with mock.patch.object(cloud, "public_key", return_value="k"), \
             self.assertRaises(subprocess.CalledProcessError):
            cloud.create(self.root, "debian", self.VALUES, base=self.root / "missing.qcow2")
        self.assertFalse((self.root / "web-1").exists())
        self.assertFalse((self.root / "web-1.conf").exists())


if __name__ == "__main__":
    unittest.main()
