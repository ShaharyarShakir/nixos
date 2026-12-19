# quickemu-tui

    quickemu-tui                         # once the NixOS config is applied
    nix run /etc/nixos#quickemu-tui      # without applying it

VMs live in `~/VMs` (override with `QUICKEMU_VMS`).

| Key | Action |
|---|---|
| `n` | New VM from an installer (quickget) |
| `i` | New cloud VM: Ubuntu, Debian, Arch or Fedora, ready to SSH into |
| `s` / `h` | Start with a window / headless |
| `x` / `k` | Shut down / force off |
| `c` | SSH |
| `z` | Cancel a running download |
| `?` | All keys |
| `o` | Open the VM in VS Code (Remote-SSH extension, `code` on PATH) |
| `g` | Window of the VM |
| `m` | Share a host folder, seen at `/mnt/host` in the VM |
| `r` / `f` | RAM, CPU, disk / port forwards |
| `p` | Snapshots |
| `e` / `d` | Edit the config / delete |
| `q` | Quit |

Base images are cached in `~/VMs/.images`; delete one to download a newer release.
Forwarded ports listen on all interfaces, so the host firewall is what keeps them private.

quickemu would share your home folder with every VM; the TUI turns that off and shares only
the folder you pick. VMs started with plain `quickemu` still get the default.

The tests run when the package is built.
