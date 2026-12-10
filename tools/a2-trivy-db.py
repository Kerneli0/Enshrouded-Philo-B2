"""Validate Trivy DB freshness at the beginning of an A2 scan run."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def validate(raw, now):
    metadata = json.loads(raw)
    if metadata["Version"] != 2:
        raise ValueError("expected Trivy DB schema 2")
    updated = datetime.fromisoformat(metadata["UpdatedAt"])
    next_update = datetime.fromisoformat(metadata["NextUpdate"])
    if not updated.tzinfo or not next_update.tzinfo or not updated <= now < next_update:
        raise ValueError(
            f"scan time {now.isoformat()} is outside {updated.isoformat()} to {next_update.isoformat()}"
        )
    return {"checked_at": now.isoformat(), "updated_at": updated.isoformat(),
            "next_update": next_update.isoformat(), "schema": metadata["Version"]}


if __name__ == "__main__":
    try:
        record = validate(Path(sys.argv[1]).read_bytes(), datetime.now(timezone.utc))
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise SystemExit(f"A2_TRIVY_DB_INVALID: {error}. Refresh the supplied DB or unset TRIVY_CACHE_DIR.") from None
    print(json.dumps(record, sort_keys=True))
