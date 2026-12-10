"""Record selected components bundled by Proton outside Debian's dpkg database."""

import json
from pathlib import Path

root = Path("/opt/proton")
versions = {
    "GE-Proton": "version",
    "DXVK": "files/lib/wine/dxvk/version",
    "D7VK": "files/lib/wine/d7vk/version",
    "DXVK-NVAPI": "files/lib/wine/nvapi/version",
    "VKD3D-Proton": "files/lib/wine/vkd3d-proton/version",
    "VKD3D": "files/lib/vkd3d/version",
}
components = [
    {"name": name, "source_path": path, "reported_version": (root / path).read_text().strip()}
    for name, path in versions.items() if (root / path).is_file()
]
for name, pattern in (
    ("Wine Mono", "files/share/wine/mono/wine-mono-*"),
    ("Wine Gecko", "files/share/wine/gecko/wine-gecko-*"),
):
    components += [
        {"name": name, "source_path": p.relative_to(root).as_posix(), "distribution_name": p.name}
        for p in sorted(root.glob(pattern)) if p.is_dir()
    ]
print(json.dumps({"prefix": str(root), "components": components}, indent=2))
