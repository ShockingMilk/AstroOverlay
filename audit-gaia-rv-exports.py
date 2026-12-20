#!/usr/bin/env python3
"""Audit Gaia DR4 regional radial-velocity CSV exports before SQLite import."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

EXPECTED = {
    "source_id",
    "ref_epoch",
    "ra",
    "dec",
    "pmra",
    "pmdec",
    "parallax",
    "radial_velocity",
    "rv_used_in_astrometry",
    "phot_g_mean_mag",
    "phot_bp_mean_mag",
    "phot_rp_mean_mag",
    "ruwe",
    "astrometric_gof_al",
    "astrometric_params",
    "unreliable_astrometry",
}
REGIONS = ("galactic-center", "galactic-anticenter", "north-pole", "south-pole")
MAGNITUDES = ("g14", "g16", "g18")


def audit(path: Path) -> dict:
    digest = hashlib.sha256()
    with path.open("rb") as raw:
        for block in iter(lambda: raw.read(1024 * 1024), b""):
            digest.update(block)

    counts = {
        "rows": 0,
        "missing_radial_velocity": 0,
        "missing_rv_used_in_astrometry": 0,
        "both_radial_velocities_present": 0,
        "missing_pmra": 0,
        "missing_pmdec": 0,
        "missing_parallax": 0,
    }
    seen: set[str] = set()
    duplicates = 0
    min_g = float("inf")
    max_g = float("-inf")
    min_epoch = float("inf")
    max_epoch = float("-inf")
    min_ra = float("inf")
    max_ra = float("-inf")
    min_dec = float("inf")
    max_dec = float("-inf")

    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = set(reader.fieldnames or [])
        missing_columns = sorted(EXPECTED - fields)
        if missing_columns:
            raise ValueError(f"{path}: missing columns {missing_columns}")
        for line, row in enumerate(reader, start=2):
            counts["rows"] += 1
            source_id = (row.get("source_id") or "").strip()
            if not source_id:
                raise ValueError(f"{path}:{line}: empty source_id")
            if source_id in seen:
                duplicates += 1
            seen.add(source_id)

            for field, key in (
                ("radial_velocity", "missing_radial_velocity"),
                ("rv_used_in_astrometry", "missing_rv_used_in_astrometry"),
                ("pmra", "missing_pmra"),
                ("pmdec", "missing_pmdec"),
                ("parallax", "missing_parallax"),
            ):
                if not (row.get(field) or "").strip():
                    counts[key] += 1
            if (row.get("radial_velocity") or "").strip() and (
                row.get("rv_used_in_astrometry") or ""
            ).strip():
                counts["both_radial_velocities_present"] += 1

            try:
                ra = float(row["ra"])
                dec = float(row["dec"])
                epoch = float(row["ref_epoch"])
                g = float(row["phot_g_mean_mag"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path}:{line}: invalid required numeric value") from exc

            if not (0.0 <= ra < 360.0 and -90.0 <= dec <= 90.0):
                raise ValueError(f"{path}:{line}: coordinates out of range: {ra}, {dec}")
            if g > float(path.parent.name[1:]):
                raise ValueError(f"{path}:{line}: G magnitude {g} exceeds dataset limit")
            min_g, max_g = min(min_g, g), max(max_g, g)
            min_epoch, max_epoch = min(min_epoch, epoch), max(max_epoch, epoch)
            min_ra, max_ra = min(min_ra, ra), max(max_ra, ra)
            min_dec, max_dec = min(min_dec, dec), max(max_dec, dec)

    if duplicates:
        raise ValueError(f"{path}: {duplicates} duplicate source_id values")
    return {
        "file": str(path),
        **counts,
        "duplicate_source_ids": duplicates,
        "sha256": digest.hexdigest(),
        "g_magnitude_min": min_g if counts["rows"] else None,
        "g_magnitude_max": max_g if counts["rows"] else None,
        "ref_epoch_min": min_epoch if counts["rows"] else None,
        "ref_epoch_max": max_epoch if counts["rows"] else None,
        "ra_min": min_ra if counts["rows"] else None,
        "ra_max": max_ra if counts["rows"] else None,
        "dec_min": min_dec if counts["rows"] else None,
        "dec_max": max_dec if counts["rows"] else None,
    }


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "gaia-dr4-regional-rv")
    results = []
    for magnitude in MAGNITUDES:
        for region in REGIONS:
            path = root / magnitude / f"{region}.csv"
            if not path.is_file():
                raise FileNotFoundError(path)
            result = audit(path)
            results.append(result)
            print(
                f"{magnitude}/{region}: {result['rows']:,} rows; "
                f"RV={result['rows'] - result['missing_radial_velocity']:,}; "
                f"RV-used-in-astrometry="
                f"{result['rows'] - result['missing_rv_used_in_astrometry']:,}; "
                f"both={result['both_radial_velocities_present']:,}; "
                f"SHA256={result['sha256']}"
            )

    center_parts = sorted((root / "g18" / "galactic-center-parts").glob("*.csv"))
    if len(center_parts) != 4:
        raise ValueError(f"Expected four G18 Galactic-center parts; found {len(center_parts)}")
    part_ids: set[str] = set()
    for part in center_parts:
        with part.open("r", encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                sid = row["source_id"]
                if sid in part_ids:
                    raise ValueError(f"Duplicate G18 Galactic-center source_id across parts: {sid}")
                part_ids.add(sid)
    combined = root / "g18" / "galactic-center.csv"
    with combined.open("r", encoding="utf-8-sig", newline="") as stream:
        combined_ids = {row["source_id"] for row in csv.DictReader(stream)}
    if part_ids != combined_ids:
        raise ValueError(
            "G18 Galactic-center combined file differs from partition source IDs: "
            f"parts={len(part_ids)} combined={len(combined_ids)}"
        )
    print(f"G18 Galactic-center partitions: {len(part_ids):,} unique IDs match combined CSV.")

    output = root / "audit-report.json"
    output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"\nAudit report: {output}")
    print(f"Total rows: {sum(item['rows'] for item in results):,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
