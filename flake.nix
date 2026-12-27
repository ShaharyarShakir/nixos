{
  description = "Shaharyar's NixOS configuration";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";

    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixos-unstable";

    nixpkgs-25-05.url = "github:NixOS/nixpkgs/nixos-25.05";

    home-manager = {
      url = "github:nix-community/home-manager/release-26.05";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    voom = {
      url = "github:mjrusso/voom";
    };

    lazyvim = {
      url = "github:pfassina/lazyvim-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    cubic-src = {
      url = "github:cubic-vm/cubic";
      flake = false;
    };

    # Private repo, so built from the local checkout's main branch.
    # Update with: nix flake update dockyard
    dockyard.url = "git+file:///home/shaharyar/01__git_repos/products/dockyard?ref=main";
  };

  outputs =
    {
      self,
      nixpkgs,
      nixpkgs-25-05,
      nixpkgs-unstable,
      home-manager,
      cubic-src,
      ...
    }@inputs:
    {
      # =========================================================================
      # PACKAGES
      # =========================================================================
      packages.x86_64-linux.multipass = nixpkgs-25-05.legacyPackages.x86_64-linux.multipass;
      packages.x86_64-linux.quickemu-tui = nixpkgs.legacyPackages.x86_64-linux.callPackage ./packages/quickemu-tui { };
      packages.x86_64-linux.cubic =
        let
          pkgs = import nixpkgs {
            system = "x86_64-linux";
          };
        in
        pkgs.callPackage ./packages/cubic.nix {
          src = cubic-src;
          qemu = pkgs.qemu_kvm;
          OVMF = pkgs.OVMF.fd;
        };
      packages.x86_64-linux.nvidia-sync =
        let
          pkgs = import nixpkgs {
            system = "x86_64-linux";
            config.allowUnfree = true;
          };
        in
        pkgs.callPackage ./packages/nvidia-sync.nix { };
      packages.x86_64-linux.phone =
        nixpkgs.legacyPackages.x86_64-linux.callPackage ./packages/phone.nix { };
      packages.x86_64-linux.ios-lite =
        nixpkgs.legacyPackages.x86_64-linux.callPackage ./packages/ios-lite.nix { };
      packages.x86_64-linux.t3-code =
        let
          pkgs = import nixpkgs {
            system = "x86_64-linux";
          };
        in
        pkgs.callPackage ./packages/t3-code.nix {
          tailscale = pkgs.callPackage ./packages/tailscale.nix { };
        };

      # =========================================================================
      # MODULE REFS
      # =========================================================================
      nixosModules.nvidia-sync = import ./modules/nvidia-sync.nix;
      nixosModules.cubic = import ./modules/cubic.nix;
      nixosModules.t3-code = import ./modules/t3-code.nix;
      nixosModules.phone = import ./modules/phone.nix;
      nixosModules.ios-lite = import ./modules/ios-lite.nix;
      nixosModules.dev-vms = import ./modules/lima.nix;
      nixosModules.multipass = import ./modules/multipass.nix;
      nixosModules.media-server = import ./modules/media-server.nix;

      # =========================================================================
      # SYSTEM CONFIGURATION
      # =========================================================================
      nixosConfigurations.nixos = nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";

        specialArgs = { inherit inputs; };

        modules = [
          ./configuration.nix
          (
            { pkgs, ... }:
            let
              unstable = import nixpkgs-unstable {
                system = "x86_64-linux";
                config.allowUnfree = true;
              };
            in
            {
              # AI / dev CLIs tracked from nixpkgs-unstable for latest versions
              environment.systemPackages = [
                unstable.claude-code
                # unstable.antigravity  # ARCHIVED 2026-12-27: uncomment to restore
                unstable.codex
                unstable.gh
                unstable.glab
                unstable.opencode
                # unstable.code-cursor  # ARCHIVED 2026-12-27: uncomment to restore
                inputs.dockyard.packages.x86_64-linux.default
              ];
            }
          )
          ./modules/cubic.nix
          ./modules/t3-code.nix
          ./modules/phone.nix
          ./modules/ios-lite.nix
          ./modules/lima.nix
          # ./modules/nvidia-sync.nix  # ARCHIVED 2026-12-27: uncomment to restore
          ./modules/multipass.nix
          ./modules/media-server.nix

          home-manager.nixosModules.home-manager

          {
            home-manager.useGlobalPkgs = true;
            home-manager.useUserPackages = true;
            home-manager.extraSpecialArgs = { inherit inputs; };

            home-manager.users.shaharyar = import ./home/home.nix;
          }
        ];
      };
    };
}

