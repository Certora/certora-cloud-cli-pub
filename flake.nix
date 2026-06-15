{
  description = "Certora Cloud CLI";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs";
    flake-utils.url = "github:numtide/flake-utils";
    flake-compat = {
      url = "github:edolstra/flake-compat";
      flake = false;
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
      flake-compat,
      ...
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        pkgs = import nixpkgs {
          inherit system;
          overlays = [ ];
        };

        devShell =
          with pkgs;
          mkShellNoCC {
            name = "certora-cloud-cli";
            buildInputs = [ python3.pkgs.venvShellHook ];
            packages = [
              python313
              awscli2
            ]
            ++ lib.optionals (!stdenv.isDarwin) [ autoPatchelfHook ];

            nativeBuildInputs = [
              # set SOURCE_DATE_EPOCH so that we can use python wheels
              ensureNewerSourcesForZipFilesHook
            ];
            venvDir = ".venv";

            postVenvCreation = ''
              set -e

              # Unssetting PYTHONPATH
              unset PYTHONPATH
              pip install -U uv
              make install

              set +e
            '';
            postShellHook = ''
              unset PYTHONPATH
            ''
            + (
              if !pkgs.stdenv.isDarwin then
                ''
                  export LD_LIBRARY_PATH=${pkgs.lib.makeLibraryPath [ pkgs.stdenv.cc.cc ]}:$LD_LIBRARY_PATH
                  # autoPatchelf .venv
                ''
              else
                ""
            );
          };
      in
      {
        devShell = devShell;
      }
    );
}
