{ pkgs, inputs, ... }:

{
  environment.systemPackages = [
    inputs.self.packages.${pkgs.system}.ios-lite
  ];
}
