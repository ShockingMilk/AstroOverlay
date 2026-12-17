"""Tests for the production Skyfield provider using a deterministic fake API."""

import sys
from datetime import UTC, datetime
from types import ModuleType, SimpleNamespace

from astro_overlay.astronomy import PositionReference, SolarSystemBody
from astro_overlay.observing import ObservationContext, ObserverLocation


class FakeAngle:
    def __init__(self, *, hours: float = 0.0, degrees: float = 0.0) -> None:
        self.hours = hours
        self.degrees = degrees


class FakeDistance:
    au = 1.25


class FakeApparent:
    def radec(self, epoch: str) -> tuple[FakeAngle, FakeAngle, FakeDistance]:
        assert epoch == "date"
        return FakeAngle(hours=7.5), FakeAngle(degrees=-22.0), FakeDistance()

    def altaz(self, pressure_mbar: float) -> tuple[FakeAngle, FakeAngle, object]:
        assert pressure_mbar == 0.0
        return FakeAngle(degrees=31.0), FakeAngle(degrees=271.0), object()


class FakeAstrometric:
    def apparent(self) -> FakeApparent:
        return FakeApparent()


class FakeObservation:
    def observe(self, _target: object) -> FakeAstrometric:
        return FakeAstrometric()


class FakeObserver:
    def at(self, _moment: object) -> FakeObservation:
        return FakeObservation()


class FakeEarth:
    def __add__(self, _location: object) -> FakeObserver:
        return FakeObserver()


class FakeKernel:
    def __getitem__(self, _target_id: int) -> FakeEarth:
        return FakeEarth()


class FakeTimeScale:
    def from_datetime(self, moment: datetime) -> datetime:
        return moment


def test_provider_returns_topocentric_apparent_position(monkeypatch, tmp_path) -> None:
    api = ModuleType("skyfield.api")
    api.load = SimpleNamespace(timescale=lambda builtin: FakeTimeScale())
    api.wgs84 = SimpleNamespace(latlon=lambda **kwargs: kwargs)
    monkeypatch.setitem(sys.modules, "skyfield", ModuleType("skyfield"))
    monkeypatch.setitem(sys.modules, "skyfield.api", api)

    import astro_overlay.skyfield_provider as provider_module

    monkeypatch.setattr(
        provider_module,
        "validate_prepared_ephemeris",
        lambda _cache_dir: (tmp_path / "de440s.bsp", FakeKernel()),
    )
    monkeypatch.setattr(provider_module.importlib.metadata, "version", lambda _name: "1.55")

    provider = provider_module.SkyfieldAstronomyProvider(tmp_path)
    context = ObservationContext(
        observer=ObserverLocation(39.0, -77.0, 90.0, "America/New_York"),
        observed_at=datetime(2026, 12, 17, 12, tzinfo=UTC),
    )
    result = provider.calculate(SolarSystemBody.MARS, context)

    assert result.body is SolarSystemBody.MARS
    assert result.reference_point is PositionReference.SYSTEM_BARYCENTER
    assert result.equatorial.right_ascension_hours == 7.5
    assert result.equatorial.declination_degrees == -22.0
    assert result.azimuth_degrees == 271.0
    assert result.altitude_degrees == 31.0
    assert result.distance_au == 1.25
    assert provider.version == "1.55"


def test_body_mapping_uses_de440s_system_barycenters() -> None:
    from astro_overlay.skyfield_provider import _BODY_TARGET_IDS

    assert _BODY_TARGET_IDS[SolarSystemBody.MARS] == 4
    assert _BODY_TARGET_IDS[SolarSystemBody.JUPITER] == 5
    assert _BODY_TARGET_IDS[SolarSystemBody.SATURN] == 6
