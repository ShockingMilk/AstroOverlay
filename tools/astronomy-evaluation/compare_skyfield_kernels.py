"""Compare full-center Skyfield kernels with DE440s-only system barycenters.

Development-only tool. It imports the existing solar_system.py evaluator and
uses its frozen Horizons references, case loader, position comparison, and
benchmark implementation. It does not modify the evaluator, kernel cache,
case files, reference files, production code, or dependencies.

The full configuration loads DE440s plus the three verified planetary-center
excerpts. The lean configuration loads only DE440s and resolves Mars, Jupiter,
and Saturn through their system barycenters (SPK targets 4, 5, and 6).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
EVALUATOR_PATH = ROOT / "tools" / "astronomy-evaluation" / "solar_system.py"
DEFAULT_CACHE = Path.home() / ".cache" / "astrooverlay" / "astronomy-evaluation"
DEFAULT_CASES = ROOT / "tools" / "astronomy-evaluation" / "solar-system-boundary-cases.json"
DEFAULT_REFERENCES = DEFAULT_CACHE / "solar-system-boundary-references.json"
DEFAULT_OUTPUT = Path.home() / "astrooverlay-skyfield-kernel-comparison.json"

EXPECTED_CASE_COUNT = 56
BARYCENTER_TARGET_IDS = {
    "mars": 4,
    "jupiter": 5,
    "saturn": 6,
}


class KernelComparisonError(RuntimeError):
    """Raised when comparison inputs or kernel files are invalid."""


def load_evaluator(path: Path) -> Any:
    """Load the existing evaluator as a module without requiring a package."""
    spec = importlib.util.spec_from_file_location("astrooverlay_solar_system_eval", path)
    if spec is None or spec.loader is None:
        raise KernelComparisonError(f"Could not load evaluator: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def target_id_for_case(body: str, evaluator: Any) -> int:
    """Return the DE440s target for a body, using barycenters for outer planets."""
    normalized = body.strip().lower()
    if normalized in BARYCENTER_TARGET_IDS:
        return BARYCENTER_TARGET_IDS[normalized]
    try:
        return int(evaluator.BODY_IDS[normalized])
    except (KeyError, AttributeError, TypeError, ValueError) as exc:
        raise KernelComparisonError(f"Unsupported solar-system body: {body!r}") from exc


def verify_de440s_file(cache_dir: Path, evaluator: Any) -> Path:
    """Validate DE440s against its existing manifest record without loading excerpts."""
    manifest_path = cache_dir / evaluator.SKYFIELD_MANIFEST
    kernel_path = cache_dir / evaluator.SKYFIELD_EPHEMERIS
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise KernelComparisonError(
            f"Could not read existing Skyfield manifest: {manifest_path}: {exc}"
        ) from exc

    if manifest.get("schema_version") != 1:
        raise KernelComparisonError("Unsupported Skyfield manifest schema.")

    record = manifest.get("files", {}).get(kernel_path.name)
    if not isinstance(record, dict):
        raise KernelComparisonError(
            f"Existing manifest has no checksum record for {kernel_path.name}."
        )
    if not kernel_path.is_file():
        raise KernelComparisonError(f"Missing local DE440s kernel: {kernel_path}")

    expected = record.get("sha256")
    actual = evaluator.sha256_file(kernel_path)
    if not isinstance(expected, str) or actual != expected:
        raise KernelComparisonError(
            "DE440s SHA-256 does not match the existing manifest; "
            "the comparison will not proceed."
        )
    return kernel_path


class De440sBarycenterAdapter:
    """Skyfield using only DE440s and system barycenters for outer planets."""

    name = "Skyfield — DE440s barycenters"

    def __init__(self, cache_dir: Path, evaluator: Any) -> None:
        try:
            from skyfield.api import load, load_file, wgs84
        except ImportError as exc:
            raise KernelComparisonError("Skyfield is not installed.") from exc

        kernel_path = verify_de440s_file(cache_dir, evaluator)
        try:
            self._ephemeris = load_file(str(kernel_path))
        except Exception as exc:
            raise KernelComparisonError(f"Could not load DE440s: {exc}") from exc
        self._evaluator = evaluator

        self._timescale = load.timescale(builtin=True)
        self._wgs84 = wgs84
        self._earth = self._ephemeris["earth"]

        required_targets = {
            target_id_for_case(body, evaluator)
            for body in evaluator.BODY_IDS
        }
        missing = []
        for target_id in sorted(required_targets):
            try:
                self._ephemeris[target_id]
            except KeyError:
                missing.append(target_id)
        if missing:
            raise KernelComparisonError(
                "DE440s does not contain required body/barycenter target IDs: "
                + ", ".join(str(value) for value in missing)
            )

        self.version = evaluator.importlib.metadata.version("skyfield")
        self.kernel_filename = kernel_path.name
        self.kernel_sha256 = evaluator.sha256_file(kernel_path)

    def calculate(self, case: Any) -> Any:
        observer = self._wgs84.latlon(
            latitude_degrees=case.latitude_degrees,
            longitude_degrees=case.longitude_degrees,
            elevation_m=case.elevation_meters,
        )
        moment = self._timescale.from_datetime(case.observed_at_utc)
        target_id = target_id_for_case(case.body, self._evaluator)
        target = self._ephemeris[target_id]
        apparent = (self._earth + observer).at(moment).observe(target).apparent()
        altitude, azimuth, _ = apparent.altaz(pressure_mbar=0.0)
        local_apparent_sidereal = (
            moment.gast + case.longitude_degrees / 15.0
        ) % 24.0

        return self._evaluator.SolarPosition(
            altitude_degrees=float(altitude.degrees),
            azimuth_degrees=float(azimuth.degrees) % 360.0,
            local_apparent_sidereal_hours=local_apparent_sidereal,
        )


def run_comparison(
    *,
    evaluator: Any,
    cases_path: Path,
    references_path: Path,
    cache_dir: Path,
    iterations: int,
) -> dict[str, Any]:
    """Run both configurations over exactly the same frozen boundary matrix."""
    cases, tolerance, sidereal_tolerance, horizon_threshold = evaluator.load_cases(
        cases_path
    )
    if len(cases) != EXPECTED_CASE_COUNT:
        raise KernelComparisonError(
            f"Expected the established {EXPECTED_CASE_COUNT}-case boundary matrix; "
            f"found {len(cases)} cases in {cases_path}."
        )
    references = evaluator.load_references(references_path, cases)

    # The full adapter validates and loads all four files. The lean adapter
    # independently validates and opens only DE440s.
    full_adapter = evaluator.SkyfieldAdapter(cache_dir)
    full_adapter.name = "Skyfield — full planetary centers"
    lean_adapter = De440sBarycenterAdapter(cache_dir, evaluator)

    adapters = {
        full_adapter.name: full_adapter,
        lean_adapter.name: lean_adapter,
    }
    report = evaluator.build_report(
        cases=cases,
        references=references,
        adapters=adapters,
        unavailable={},
        tolerance_arcseconds=tolerance,
        sidereal_tolerance_seconds=sidereal_tolerance,
        horizon_threshold_degrees=horizon_threshold,
        iterations=iterations,
    )

    report["evaluation"].update(
        {
            "comparison": (
                "Full-center four-kernel Skyfield versus DE440s-only Skyfield "
                "using system barycenters for Mars, Jupiter, and Saturn."
            ),
            "astropy_planetary_center_validation": "Not applicable; this comparison runs Skyfield only.",
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "case_file": str(cases_path),
            "case_file_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
            "reference_file": str(references_path),
            "reference_file_sha256": hashlib.sha256(
                references_path.read_bytes()
            ).hexdigest(),
            "full_configuration": {
                "kernel_files": [
                    evaluator.SKYFIELD_EPHEMERIS,
                    *(item["filename"] for item in evaluator.SKYFIELD_KERNEL_SPECS),
                ],
                "outer_planet_targets": {
                    "mars": 499,
                    "jupiter": 599,
                    "saturn": 699,
                },
            },
            "lean_configuration": {
                "kernel_files": [lean_adapter.kernel_filename],
                "kernel_sha256": lean_adapter.kernel_sha256,
                "outer_planet_targets": {
                    "mars": 4,
                    "jupiter": 5,
                    "saturn": 6,
                },
                "supplemental_kernels_loaded": False,
            },
            "comparison_notes": [
                "Both configurations use the same Skyfield version, cases, "
                "frozen Horizons references, observer geometry, and benchmark routine.",
                "The lean adapter opens only DE440s; it does not read or load "
                "the supplemental planetary-center files.",
                "All evaluation is offline and uses builtin Skyfield timescale data.",
                "The 180-arcsecond position and 10-second sidereal limits are "
                "screening tolerances, not final product accuracy guarantees.",
                "Python-traced allocation is not total process RSS.",
            ],
        }
    )

    # Explicitly report whether the two configurations agree on geometric
    # horizon classification for every case and whether both passed references.
    classification_mismatches = []
    for case in report["cases"]:
        full = case["engines"].get(full_adapter.name, {})
        lean = case["engines"].get(lean_adapter.name, {})
        if (
            full.get("horizon_classification")
            != lean.get("horizon_classification")
        ):
            classification_mismatches.append(
                {
                    "case_id": case["id"],
                    "full": full.get("horizon_classification"),
                    "lean": lean.get("horizon_classification"),
                }
            )

    report["comparison_result"] = {
        "all_cases_passed_full": report["engines"][full_adapter.name][
            "passed_reference"
        ],
        "all_cases_passed_lean": report["engines"][lean_adapter.name][
            "passed_reference"
        ],
        "horizon_classification_mismatches": classification_mismatches,
        "horizon_classifications_match": not classification_mismatches,
    }
    return evaluator.normalize_json_value(report)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare full-center and DE440s-only Skyfield kernel configurations."
    )
    parser.add_argument("--evaluator", type=Path, default=EVALUATOR_PATH)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--references", type=Path, default=DEFAULT_REFERENCES)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if args.iterations < 1:
        parser.error("--iterations must be at least one.")

    try:
        evaluator = load_evaluator(args.evaluator)
        report = run_comparison(
            evaluator=evaluator,
            cases_path=args.cases,
            references_path=args.references,
            cache_dir=args.cache_dir,
            iterations=args.iterations,
        )
    except Exception as exc:
        print(f"Kernel comparison failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(args.output)

    print(f"Comparison report written to: {args.output}")
    print(f"Cases: {len(report['cases'])}")
    print(f"Iterations per case and configuration: {args.iterations}")
    for name, summary in report["engines"].items():
        print(
            f"{name}: passed={summary['passed_reference']}, "
            f"max_position_error={summary['maximum_position_error_arcseconds']:.6f}\" "
            f"max_sidereal_error={summary['maximum_sidereal_error_seconds']:.6f}s "
            f"mean={summary['mean_calculation_microseconds']:.3f}us"
        )
    result = report["comparison_result"]
    print(
        "Horizon classifications match: "
        f"{result['horizon_classifications_match']} "
        f"(mismatches={len(result['horizon_classification_mismatches'])})"
    )
    print("No network requests were made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
