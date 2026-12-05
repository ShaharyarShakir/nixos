{ pkgs, inputs, ... }:

let
  phone = inputs.self.packages.${pkgs.system}.phone;
in
{
  environment.systemPackages = [
    phone
    pkgs.scrcpy
  ];

  # Reconnect to the phone over Tailscale when the link drops
  systemd.user.services.phone-reconnect = {
    description = "Reconnect adb to the phone";
    unitConfig.ConditionUser = "shaharyar";
    path = [ "/run/current-system/sw" ];
    serviceConfig = {
      Type = "oneshot";
      ExecStart = "${phone}/bin/phone reconnect";
      # Leave the adb server running after this unit finishes
      KillMode = "process";
    };
  };
  systemd.user.timers.phone-reconnect = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnStartupSec = "1min";
      OnUnitActiveSec = "1min";
    };
  };
}
