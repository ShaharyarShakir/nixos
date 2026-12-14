# Terminal UI for quickemu. The source lives in this folder; see README.md.
{ lib, writeShellApplication, runCommand, python3, quickemu, qemu-utils, xorriso, openssl, openssh, curl
, virtiofsd, spice-gtk }:

let
  python = python3.withPackages (p: [ p.textual ]);
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.fileFilter (f: f.hasExt "py") ./.;
  };
  tests = runCommand "quickemu-tui-tests"
    { nativeBuildInputs = [ python qemu-utils xorriso openssl ]; }
    "cd ${src} && HOME=$TMPDIR python -B -m unittest discover -s tests -t . && touch $out";
in
writeShellApplication {
  name = "quickemu-tui";
  runtimeInputs = [ quickemu qemu-utils xorriso openssl openssh curl virtiofsd spice-gtk ];
  # -P keeps the current directory off Python's import path.
  text = ''PYTHONPATH=${src} exec ${python}/bin/python -P -m quickemu_tui "$@"'';
  derivationArgs.testsPassed = tests; # building the package runs the tests
}
