{ pkgs, inputs, ... }:

let
  t3-code = inputs.self.packages.${pkgs.system}.t3-code;
  user = "shaharyar";
  port = 3774;
in
{
  environment.systemPackages = [ t3-code ];

  # Start the server at boot, without waiting for a login
  users.users.${user}.linger = true;

  # Always-on server for phone and browser access. Do not also enable T3 Code's
  # own background service: both would claim ~/.t3
  systemd.user.services.t3code-server = {
    description = "T3 Code server";
    wantedBy = [ "default.target" ];
    unitConfig.ConditionUser = user;
    environment = {
      ELECTRON_RUN_AS_NODE = "1";
      T3CODE_HOME = "%h/.t3";
      T3CODE_PORT = toString port;
      T3CODE_LAN = "true";
      # Agents need the same tools as a login shell
      PATH = pkgs.lib.mkForce "%h/.local/bin:/etc/profiles/per-user/%u/bin:/run/wrappers/bin:/run/current-system/sw/bin";
    };
    serviceConfig = {
      WorkingDirectory = "%h";
      ExecStart = "${t3-code.extracted}/t3code ${t3-code.extracted}/resources/app.asar/apps/server/dist/bin.mjs serve";
      Restart = "always";
      RestartSec = 5;
      KillMode = "mixed";
      OOMPolicy = "continue";
    };
  };
}
