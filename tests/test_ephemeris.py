"""Tests for explicit, offline DE440s preparation and validation."""

import json
from pathlib import Path

import pytest

from astro_overlay.ephemeris import (
    DE440S_FILENAME,
    DE440S_URL,
    MANIFEST_FILENAME,
    REQUIRED_TARGET_IDS,
    EphemerisIntegrityError,
    EphemerisNotPreparedError,
    prepare_de440s,
    sha256_file,
    validate_prepared_ephemeris,
)


class FakeKernel:
    def __getitem__(self, target_id: int) -> int:
        if target_id not in REQUIRED_TARGET_IDS:
            raise KeyError(target_id)
        return target_id


def _fake_download(_url: str, destination: Path) -> None:
    destination.write_bytes(b"fake-de440s-kernel")


def test_missing_ephemeris_fails_without_network(tmp_path: Path) -> None:
    with pytest.raises(EphemerisNotPreparedError, match="not prepared"):
        validate_prepared_ephemeris(tmp_path, file_loader=lambda _path: FakeKernel())


def test_prepare_writes_manifest_and_validates_targets(tmp_path: Path) -> None:
    manifest = prepare_de440s(
        tmp_path,
        downloader=_fake_download,
        file_loader=lambda _path: FakeKernel(),
    )
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert manifest.name == MANIFEST_FILENAME
    assert payload["file"]["filename"] == DE440S_FILENAME
    assert payload["file"]["source_url"] == DE440S_URL
    assert payload["file"]["sha256"] == sha256_file(tmp_path / DE440S_FILENAME)
    assert payload["target_semantics"]["mars"] == 4
    assert payload["target_semantics"]["jupiter"] == 5
    assert payload["target_semantics"]["saturn"] == 6
    path, kernel = validate_prepared_ephemeris(tmp_path, file_loader=lambda _path: FakeKernel())
    assert path.name == DE440S_FILENAME
    assert isinstance(kernel, FakeKernel)


def test_local_source_file_can_seed_production_cache_without_downloading(
    tmp_path: Path,
) -> None:
    source = tmp_path / "evaluation" / DE440S_FILENAME
    source.parent.mkdir()
    source.write_bytes(b"existing-de440s-kernel")

    def unexpected_download(_url: str, _destination: Path) -> None:
        pytest.fail("local source file must not trigger a download")

    production_cache = tmp_path / "production"
    prepare_de440s(
        production_cache,
        source_file=source,
        downloader=unexpected_download,
        file_loader=lambda _path: FakeKernel(),
    )
    assert (production_cache / DE440S_FILENAME).read_bytes() == source.read_bytes()
    validate_prepared_ephemeris(production_cache, file_loader=lambda _path: FakeKernel())


def test_existing_valid_ephemeris_is_not_downloaded_again(tmp_path: Path) -> None:
    prepare_de440s(
        tmp_path,
        downloader=_fake_download,
        file_loader=lambda _path: FakeKernel(),
    )

    def unexpected_download(_url: str, _destination: Path) -> None:
        pytest.fail("existing valid data should not be downloaded")

    prepare_de440s(
        tmp_path,
        downloader=unexpected_download,
        file_loader=lambda _path: FakeKernel(),
    )


def test_checksum_mismatch_is_rejected(tmp_path: Path) -> None:
    prepare_de440s(
        tmp_path,
        downloader=_fake_download,
        file_loader=lambda _path: FakeKernel(),
    )
    (tmp_path / DE440S_FILENAME).write_bytes(b"x" * len(b"fake-de440s-kernel"))
    with pytest.raises(EphemerisIntegrityError, match="SHA-256"):
        validate_prepared_ephemeris(tmp_path, file_loader=lambda _path: FakeKernel())


def test_missing_target_is_rejected(tmp_path: Path) -> None:
    prepare_de440s(
        tmp_path,
        downloader=_fake_download,
        file_loader=lambda _path: FakeKernel(),
    )

    class IncompleteKernel:
        def __getitem__(self, target_id: int) -> int:
            if target_id == 6:
                raise KeyError(target_id)
            return target_id

    with pytest.raises(EphemerisIntegrityError, match="6"):
        validate_prepared_ephemeris(tmp_path, file_loader=lambda _path: IncompleteKernel())


def test_preparation_uses_bsp_extension_for_staged_file(tmp_path: Path) -> None:
    loaded_paths: list[Path] = []

    def recording_loader(path: Path) -> FakeKernel:
        loaded_paths.append(path)
        return FakeKernel()

    prepare_de440s(
        tmp_path,
        downloader=_fake_download,
        file_loader=recording_loader,
    )

    assert loaded_paths
    assert all(path.suffix == ".bsp" for path in loaded_paths)
