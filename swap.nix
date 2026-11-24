{ ... }:

{
  swapDevices = [
    {
      device = "/var/lib/swapfile";
      size = 6 * 1024; # shrunk from 12 GiB to make room for the 20 GiB media disk
    }
  ];

  boot.kernel.sysctl = {
    "vm.swappiness" = 10;
  };
}
