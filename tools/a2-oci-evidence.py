"""Verify an OCI export and bind its actual manifest to the loaded image."""

import hashlib
import json
import re
import sys
import tarfile
from pathlib import Path

MANIFEST = "application/vnd.oci.image.manifest.v1+json"
CONFIG = "application/vnd.oci.image.config.v1+json"


def collect(archive, loaded, prefix):
    with tarfile.open(archive, "r:") as tar:
        entries = {}
        for member in tar:
            name = member.name.removeprefix("./")
            if name in entries:
                raise ValueError(f"Duplicate OCI member: {name}")
            entries[name] = member

        def read_small(name):
            member = entries[name]
            if not member.isreg() or member.size > 8 * 1024**2:
                raise ValueError(f"Invalid OCI metadata member: {name}")
            return tar.extractfile(member).read()

        def blob(desc, *, metadata=False):
            digest = desc["digest"]
            if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
                raise ValueError(f"Invalid OCI digest: {digest}")
            name = "blobs/sha256/" + digest.split(":")[1]
            member = entries[name]
            if not member.isreg() or member.size != desc["size"]:
                raise ValueError(f"Invalid OCI blob size or type: {name}")
            if metadata:
                raw = read_small(name)
                actual = hashlib.sha256(raw).hexdigest()
            else:
                raw = None
                with tar.extractfile(member) as stream:
                    actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != "sha256:" + actual:
                raise ValueError(f"OCI blob digest mismatch: {name}")
            return raw

        index_raw = read_small("index.json")
        index = json.loads(index_raw)
        manifests = index["manifests"]
        if index["schemaVersion"] != 2 or len(manifests) != 1 or manifests[0]["mediaType"] != MANIFEST:
            raise ValueError("Expected a single image manifest in the OCI index")
        descriptor = manifests[0]
        manifest_raw = blob(descriptor, metadata=True)
        manifest = json.loads(manifest_raw)
        if manifest["schemaVersion"] != 2 or manifest.get("mediaType", MANIFEST) != MANIFEST:
            raise ValueError("Invalid OCI image manifest")
        if manifest["config"]["mediaType"] != CONFIG:
            raise ValueError("Invalid OCI image config media type")
        config_raw = blob(manifest["config"], metadata=True)
        config = json.loads(config_raw)
        if (config["os"], config["architecture"]) != ("linux", "amd64"):
            raise ValueError("Unexpected OCI image platform")
        config_digest = manifest["config"]["digest"]
        if (loaded["Id"] != config_digest or
                loaded["RootFS"]["Layers"] != config["rootfs"]["diff_ids"] or
                len(manifest["layers"]) != len(config["rootfs"]["diff_ids"])):
            raise ValueError("OCI config or diff IDs differ from the loaded Docker image")
        for layer in manifest["layers"]:
            blob(layer)

    # Preserve the exact JSON bytes rather than reserializing the manifest.
    for suffix, data in (("index.json", index_raw), ("manifest.json", manifest_raw),
                         ("config.json", config_raw)):
        prefix.with_suffix("." + suffix).write_bytes(data)
    summary = {"manifest_digest": descriptor["digest"], "config_digest": config_digest,
               "image_id": loaded["Id"], "layer_count": len(manifest["layers"])}
    prefix.with_suffix(".identity.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    summary = collect(sys.argv[1], json.load(sys.stdin)[0], Path(sys.argv[2]))
    print(f"PHILO_A2_OCI_DIGEST_PASS manifest={summary['manifest_digest']} config={summary['config_digest']}")
