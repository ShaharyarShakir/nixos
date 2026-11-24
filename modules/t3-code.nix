{ pkgs, inputs, ... }:

{
  environment.systemPackages = [
    inputs.self.packages.${pkgs.system}.t3-code
  ];
}
