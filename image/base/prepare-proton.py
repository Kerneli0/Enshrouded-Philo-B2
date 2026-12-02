"""Keep the dedicated-server Steam bridge enabled in GE-Proton's UMU mode."""

import ast
import sys
from pathlib import Path

# Compatibility adjustment traced to OuiHeberg/yolks (MIT), e98d047.
DISABLE_BRIDGE = 'append_to_env_str(self.env, "WINEDLLOVERRIDES", "lsteamclient=d", ";")'


def patch_proton(path):
    original = path.read_text(encoding="utf-8")
    if original.count(DISABLE_BRIDGE) != 1 or original.count("lsteamclient=d") != 1:
        raise ValueError("Review the GE-Proton lsteamclient compatibility adjustment")
    patched = original.replace(DISABLE_BRIDGE, "pass")
    ast.parse(patched, filename=str(path))
    path.write_text(patched, encoding="utf-8")


if __name__ == "__main__":
    patch_proton(Path(sys.argv[1]))
