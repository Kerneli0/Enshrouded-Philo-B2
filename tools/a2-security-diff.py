"""Compare High/Critical findings from full Debian image scans."""

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

SEVERITIES = {"CRITICAL", "HIGH"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def provenance(path):
    directory = path.parent
    db_sha = (directory / "trivy-db.sha256").read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}", db_sha):
        raise ValueError("Invalid Trivy DB SHA-256")
    fields = ("trivy-version.txt", "trivy-db-metadata.json", "trivy-db-freshness.json",
              "trivy-scan-profile.txt")
    return {
        "trivy_db_sha256": db_sha,
        "report_sha256": digest(path),
        "inputs_sha256": {name: digest(directory / name) for name in fields},
    }


def provenance_file(path):
    return path.with_suffix(".provenance.json")


def check_sbom(path):
    prefix = path.name.removesuffix(".cdx.json")
    image_id = path.with_name(prefix + ".image-id").read_text().strip()
    layers = json.loads(path.with_name(prefix + ".diffids.json").read_bytes())
    document = json.loads(path.read_bytes())
    component = document.get("metadata", {}).get("component", {})
    properties = component.get("properties") or []
    ids = [prop["value"] for prop in properties if prop["name"] == "aquasecurity:trivy:ImageID"]
    diffs = [prop["value"] for prop in properties if prop["name"] == "aquasecurity:trivy:DiffID"]
    if (document.get("bomFormat") != "CycloneDX" or component.get("type") != "container"
            or not document.get("components") or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id)
            or ids != [image_id] or not layers or sorted(diffs) != sorted(layers)):
        raise ValueError(f"SBOM does not match image config and layers: {path}")


def parse(path):
    recorded = json.loads(provenance_file(path).read_bytes())
    if recorded != provenance(path):
        raise ValueError(f"Scan provenance differs from this A2 run: {path}")
    report = json.loads(path.read_bytes())
    metadata = report.get("Metadata", {})
    if metadata.get("OS", {}).get("Family") != "debian":
        raise ValueError(f"Missing Debian image metadata: {path}")
    identity = path.with_name(path.name.removesuffix(".vuln.json") + ".image-id")
    if metadata.get("ImageID") != identity.read_text().strip():
        raise ValueError(f"Scan result does not match image config: {path}")
    packages = set()
    findings = {}
    for result in report["Results"]:
        scope = "debian" if result["Class"] == "os-pkgs" else result["Target"]
        kind = result["Type"]
        for package in result.get("Packages") or []:
            packages.add((scope, kind, package["Name"], package.get("Arch", "")))
        for finding in result.get("Vulnerabilities") or []:
            if finding["Severity"] not in SEVERITIES:
                continue
            purl = (finding.get("PkgIdentifier") or {}).get("PURL", "")
            arch = purl.partition("arch=")[2].split("&", 1)[0]
            key = (scope, kind, finding["PkgName"], arch, finding["VulnerabilityID"])
            if key in findings and findings[key] != finding:
                raise ValueError(f"Ambiguous finding {key} in {path}")
            findings[key] = finding
    if not any(scope == "debian" for scope, *_ in packages):
        raise ValueError(f"Debian package inventory is empty: {path}")
    return packages, findings


def main(directory, group="candidate"):
    reports = {
        role: (
            parse(directory / f"baseline-{role}.vuln.json"),
            parse(directory / f"{group}-{role}.vuln.json"),
        )
        for role in ("runtime", "installer")
    }
    filename = "security-diff.tsv" if group == "candidate" else f"security-diff-{group}.tsv"
    with (directory / filename).open("w", newline="", encoding="utf-8") as stream:
        rows = csv.writer(stream, delimiter="\t", lineterminator="\n")
        rows.writerow(("image", "target", "type", "package", "arch", "cve", "status",
                       "baseline_severity", "baseline_version", "severity", "installed", "fixed_version"))
        for role, ((_, baseline), (packages, candidate)) in reports.items():
            names = {key[:3] for key in packages}
            for key in sorted(baseline.keys() | candidate.keys()):
                old, new = baseline.get(key, {}), candidate.get(key, {})
                if new:
                    status = "still_reported" if old else "newly_reported"
                else:
                    status = "not_in_high_critical_report" if key[:3] in names else "package_not_in_inventory"
                rows.writerow((role, *key, status, old.get("Severity", ""), old.get("InstalledVersion", ""),
                               new.get("Severity", ""), new.get("InstalledVersion", ""), new.get("FixedVersion", "")))
            fixable = sum(bool(item.get("FixedVersion")) for item in candidate.values())
            print(f"{role}: baseline={len(baseline)} {group}={len(candidate)} with_fixed_version={fixable}")
    print("PHILO_A2_SECURITY_DIFF_READY")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--stamp":
        report = Path(sys.argv[2])
        with provenance_file(report).open("x", encoding="utf-8") as output:
            json.dump(provenance(report), output, indent=2, sort_keys=True)
            output.write("\n")
    elif len(sys.argv) == 3 and sys.argv[1] == "--check-sbom":
        check_sbom(Path(sys.argv[2]))
        print(f"PHILO_A2_SBOM_IDENTITY_PASS {Path(sys.argv[2]).name}")
    elif len(sys.argv) == 2:
        main(Path(sys.argv[1]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--no-winbind":
        main(Path(sys.argv[2]), "no-winbind")
    else:
        raise SystemExit("Usage: a2-security-diff.py [--no-winbind] EVIDENCE_DIRECTORY | --stamp REPORT | --check-sbom SBOM")
