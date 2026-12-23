from datetime import UTC, datetime, timedelta

import pytest

from astro_overlay.coordinates import EquatorialCoordinate
from astro_overlay.stellar_catalog import StellarObject, utc_to_tcb_jyear
from astro_overlay.visible_stars import VisibleStarCache, angular_separation_degrees


class FakeCatalog:
    def __init__(self, stars):
        self.stars = list(stars)
        self.calls = []

    def query_cone(
        self,
        center,
        radius_degrees,
        *,
        observed_at=None,
        max_magnitude=None,
        limit=None,
    ):
        self.calls.append(
            {
                "center": center,
                "radius_degrees": radius_degrees,
                "observed_at": observed_at,
                "max_magnitude": max_magnitude,
                "limit": limit,
            }
        )
        matches = []
        for star in self.stars:
            if max_magnitude is not None and (
                star.g_magnitude is None or star.g_magnitude > max_magnitude
            ):
                continue
            position = star.coordinates_at(observed_at) if observed_at else star.catalog_coordinates
            if angular_separation_degrees(center, position) <= radius_degrees:
                matches.append(star)
        matches.sort(
            key=lambda star: (
                angular_separation_degrees(
                    center,
                    (star.coordinates_at(observed_at) if observed_at else star.catalog_coordinates),
                ),
                star.source_id,
            )
        )
        return matches if limit is None else matches[:limit]


def make_star(source_id, ra_degrees, dec_degrees=0.0, magnitude=8.0, **kwargs):
    return StellarObject(
        source_id=source_id,
        right_ascension_degrees=ra_degrees,
        declination_degrees=dec_degrees,
        g_magnitude=magnitude,
        **kwargs,
    )


def center(ra_degrees=0.0, dec_degrees=0.0):
    return EquatorialCoordinate(ra_degrees / 15.0, dec_degrees)


T0 = datetime(2026, 12, 17, 0, 0, tzinfo=UTC)


def test_initial_update_queries_margin_and_returns_only_visible_stars():
    catalog = FakeCatalog(
        [
            make_star(1, 0.02),
            make_star(2, 0.20),
            make_star(3, 0.40),
        ]
    )
    cache = VisibleStarCache(catalog, margin_degrees=0.25)

    result = cache.update(center(), 0.10, T0)

    assert result.refreshed is True
    assert [item.star.source_id for item in result.stars] == [1]
    assert result.candidate_count == 2
    assert result.strategy == VisibleStarCache.CACHED_STRATEGY
    assert catalog.calls[0]["radius_degrees"] == pytest.approx(0.35)
    assert catalog.calls[0]["limit"] is None
    assert cache.refresh_count == 1


def test_small_pointing_change_reuses_candidates_and_recomputes_separation():
    catalog = FakeCatalog([make_star(1, 0.02), make_star(2, 0.20)])
    cache = VisibleStarCache(catalog, margin_degrees=0.20)
    first = cache.update(center(), 0.10, T0)
    second = cache.update(center(0.05), 0.10, T0 + timedelta(seconds=1))

    assert first.refreshed is True
    assert second.refreshed is False
    assert len(catalog.calls) == 1
    assert second.stars[0].separation_degrees == pytest.approx(0.03)


def test_pointing_shift_beyond_hysteresis_refreshes_catalog():
    catalog = FakeCatalog([make_star(1, 0.02), make_star(2, 0.20)])
    cache = VisibleStarCache(catalog, margin_degrees=0.20)
    cache.update(center(), 0.10, T0)
    result = cache.update(center(0.11), 0.10, T0 + timedelta(seconds=1))

    assert result.refreshed is True
    assert len(catalog.calls) == 2


def test_cache_age_expiry_refreshes_catalog():
    catalog = FakeCatalog([make_star(1, 0.02)])
    cache = VisibleStarCache(catalog, max_cache_age_seconds=5.0)
    cache.update(center(), 0.10, T0)
    result = cache.update(center(), 0.10, T0 + timedelta(seconds=6))

    assert result.refreshed is True
    assert len(catalog.calls) == 2


def test_backward_observation_time_refreshes_catalog():
    catalog = FakeCatalog([make_star(1, 0.02)])
    cache = VisibleStarCache(catalog)
    cache.update(center(), 0.10, T0 + timedelta(seconds=10))
    result = cache.update(center(), 0.10, T0)

    assert result.refreshed is True
    assert len(catalog.calls) == 2


@pytest.mark.parametrize(
    "kwargs",
    [
        {"radius_degrees": 0.11},
        {"max_magnitude": 9.0},
    ],
)
def test_field_or_magnitude_change_refreshes_catalog(kwargs):
    catalog = FakeCatalog([make_star(1, 0.02)])
    cache = VisibleStarCache(catalog)
    cache.update(center(), 0.10, T0, max_magnitude=10.0)
    result = cache.update(
        center(),
        kwargs.get("radius_degrees", 0.10),
        T0 + timedelta(seconds=1),
        max_magnitude=kwargs.get("max_magnitude", 10.0),
    )

    assert result.refreshed is True
    assert len(catalog.calls) == 2


def test_limit_is_applied_after_visibility_and_does_not_truncate_cache():
    catalog = FakeCatalog([make_star(3, 0.03), make_star(1, 0.01), make_star(2, 0.02)])
    cache = VisibleStarCache(catalog)
    first = cache.update(center(), 0.10, T0, limit=1)
    second = cache.update(center(), 0.10, T0 + timedelta(seconds=1), limit=2)

    assert [item.star.source_id for item in first.stars] == [1]
    assert [item.star.source_id for item in second.stars] == [1, 2]
    assert second.refreshed is False
    assert cache.candidate_count == 3
    assert len(catalog.calls) == 1


def test_magnitude_filter_is_applied_during_candidate_query():
    catalog = FakeCatalog([make_star(1, 0.01, magnitude=7), make_star(2, 0.02, magnitude=12)])
    cache = VisibleStarCache(catalog)
    result = cache.update(center(), 0.10, T0, max_magnitude=10)

    assert [item.star.source_id for item in result.stars] == [1]
    assert result.candidate_count == 1


def test_explicit_invalidation_forces_next_query():
    catalog = FakeCatalog([make_star(1, 0.01)])
    cache = VisibleStarCache(catalog)
    cache.update(center(), 0.10, T0)
    cache.invalidate()
    result = cache.update(center(), 0.10, T0 + timedelta(seconds=1))

    assert result.refreshed is True
    assert len(catalog.calls) == 2


def test_cached_results_match_fresh_catalog_query_for_static_field():
    catalog = FakeCatalog(
        [
            make_star(1, 0.01),
            make_star(2, 0.04),
            make_star(3, 0.09),
            make_star(4, 0.20),
        ]
    )
    cache = VisibleStarCache(catalog, margin_degrees=0.30)
    cached = cache.update(center(), 0.10, T0)
    fresh = catalog.query_cone(center(), 0.10, observed_at=T0)

    assert [item.star.source_id for item in cached.stars] == [item.source_id for item in fresh]


def test_cached_positions_are_recomputed_at_each_observation_time():
    motion_epoch = datetime(2026, 1, 1, tzinfo=UTC)

    moving = make_star(
        1,
        0.1001,
        proper_motion_ra_mas_per_year=-20_000_000_000.0,
        proper_motion_dec_mas_per_year=0.0,
        reference_epoch_jyear=utc_to_tcb_jyear(motion_epoch),
    )
    catalog = FakeCatalog([moving])
    cache = VisibleStarCache(
        catalog,
        margin_degrees=0.25,
        max_cache_age_seconds=30.0,
    )

    first = cache.update(center(), 0.10, motion_epoch)
    second = cache.update(
        center(),
        0.10,
        motion_epoch + timedelta(seconds=1),
    )

    assert first.refreshed is True
    assert first.stars == ()

    assert second.refreshed is False
    assert [item.star.source_id for item in second.stars] == [1]
    assert second.stars[0].separation_degrees < 0.10
    assert len(catalog.calls) == 1


@pytest.mark.parametrize(
    "margin,age,fraction",
    [
        (-0.1, 30.0, 0.5),
        (0.1, -1.0, 0.5),
        (0.1, 30.0, 0.0),
        (0.1, 30.0, 1.1),
    ],
)
def test_invalid_cache_configuration_is_rejected(margin, age, fraction):
    with pytest.raises(ValueError):
        VisibleStarCache(
            FakeCatalog([]),
            margin_degrees=margin,
            max_cache_age_seconds=age,
            pointing_shift_fraction=fraction,
        )


@pytest.mark.parametrize("threshold", [-1, 1.5, True, "100"])
def test_invalid_candidate_threshold_is_rejected(threshold):
    with pytest.raises(ValueError, match="max_cached_candidates"):
        VisibleStarCache(FakeCatalog([]), max_cached_candidates=threshold)


@pytest.mark.parametrize(
    "radius,observed_at,max_magnitude,limit",
    [
        (0.0, T0, None, None),
        (181.0, T0, None, None),
        (0.1, datetime(2026, 12, 17), None, None),
        (0.1, T0, float("nan"), None),
        (0.1, T0, None, 0),
    ],
)
def test_invalid_update_request_is_rejected(radius, observed_at, max_magnitude, limit):
    cache = VisibleStarCache(FakeCatalog([]))
    with pytest.raises(ValueError):
        cache.update(
            center(),
            radius,
            observed_at,
            max_magnitude=max_magnitude,
            limit=limit,
        )


def test_failed_refresh_does_not_discard_last_good_candidates():
    class FailingCatalog(FakeCatalog):
        fail = False

        def query_cone(self, *args, **kwargs):
            if self.fail:
                raise RuntimeError("simulated catalog failure")
            return super().query_cone(*args, **kwargs)

    catalog = FailingCatalog([make_star(1, 0.01)])
    cache = VisibleStarCache(catalog)
    first = cache.update(center(), 0.10, T0)
    catalog.fail = True

    with pytest.raises(RuntimeError, match="simulated catalog failure"):
        cache.update(center(0.2), 0.10, T0 + timedelta(seconds=1))

    assert cache.candidate_count == first.candidate_count
    assert cache.strategy == VisibleStarCache.CACHED_STRATEGY
    assert cache.refresh_count == 1


def test_preconverted_epoch_matches_datetime_propagation():
    star = make_star(
        99,
        12.0,
        -4.0,
        proper_motion_ra_mas_per_year=125.0,
        proper_motion_dec_mas_per_year=-80.0,
        parallax_mas=12.0,
        radial_velocity_km_per_s=24.0,
    )

    epoch = utc_to_tcb_jyear(T0)

    direct = star.coordinates_at(T0)
    preconverted = star.coordinates_at_tcb_jyear(epoch)

    assert preconverted.right_ascension_hours == pytest.approx(
        direct.right_ascension_hours,
        abs=1e-12,
    )
    assert preconverted.declination_degrees == pytest.approx(
        direct.declination_degrees,
        abs=1e-12,
    )


def test_cached_update_converts_observation_epoch_once_for_candidates(monkeypatch):
    import astro_overlay.visible_stars as visible_module

    catalog = FakeCatalog([make_star(index, index / 1000) for index in range(1, 101)])
    cache = VisibleStarCache(catalog)

    original = visible_module.utc_to_tcb_jyear
    calls = []

    def counted_conversion(observed_at):
        calls.append(observed_at)
        return original(observed_at)

    monkeypatch.setattr(visible_module, "utc_to_tcb_jyear", counted_conversion)
    snapshot = cache.update(center(), 0.20, T0)

    assert snapshot.candidate_count == 100
    assert len(calls) == 1


def test_dense_field_uses_direct_queries_without_retaining_candidates():
    catalog = FakeCatalog([make_star(index, index / 1000) for index in range(1, 11)])
    cache = VisibleStarCache(catalog, max_cached_candidates=5)

    first = cache.update(center(), 0.20, T0)
    second = cache.update(center(0.01), 0.20, T0 + timedelta(seconds=1))

    assert first.strategy == VisibleStarCache.DIRECT_STRATEGY
    assert second.strategy == VisibleStarCache.DIRECT_STRATEGY
    assert first.candidate_count == 10
    assert cache.candidate_count == 10
    assert cache._candidates == ()
    assert first.refreshed is True
    assert second.refreshed is False
    assert len(catalog.calls) == 3
    assert catalog.calls[0]["radius_degrees"] == pytest.approx(0.45)
    assert catalog.calls[1]["radius_degrees"] == pytest.approx(0.20)
    assert catalog.calls[2]["radius_degrees"] == pytest.approx(0.20)


def test_direct_query_matches_cached_result_order_and_limit():
    stars = [
        make_star(3, 0.03),
        make_star(1, 0.01),
        make_star(2, 0.02),
        make_star(4, 0.20),
    ]
    catalog = FakeCatalog(stars)
    cache = VisibleStarCache(catalog, max_cached_candidates=2)

    result = cache.update(center(), 0.10, T0, limit=2)
    fresh = catalog.query_cone(center(), 0.10, observed_at=T0, limit=2)

    assert result.strategy == VisibleStarCache.DIRECT_STRATEGY
    assert [item.star.source_id for item in result.stars] == [item.source_id for item in fresh]
    assert [item.star.source_id for item in result.stars] == [1, 2]
    assert catalog.calls[1]["limit"] is None


def test_strategy_is_reconsidered_after_pointing_refresh():
    catalog = FakeCatalog([make_star(index, index / 1000) for index in range(1, 11)])
    cache = VisibleStarCache(
        catalog,
        margin_degrees=0.25,
        max_cached_candidates=5,
    )
    cache.update(center(), 0.20, T0)
    # Replace the fake catalog population to represent a much sparser field.
    catalog.stars = [make_star(100, 1.0)]
    result = cache.update(center(1.0), 0.20, T0 + timedelta(seconds=1))

    assert result.refreshed is True
    assert result.strategy == VisibleStarCache.CACHED_STRATEGY
    assert result.candidate_count == 1
    assert cache.candidate_count == 1


def test_failed_direct_query_does_not_commit_new_strategy_selection():
    class FailingOnSecondQuery(FakeCatalog):
        query_count = 0

        def query_cone(self, *args, **kwargs):
            self.query_count += 1
            if self.query_count == 3:
                raise RuntimeError("simulated exact-query failure")
            return super().query_cone(*args, **kwargs)

    catalog = FailingOnSecondQuery([make_star(1, 0.01)])
    cache = VisibleStarCache(catalog, max_cached_candidates=5)
    first = cache.update(center(), 0.10, T0)

    catalog.stars = [make_star(index, 1.0 + index / 1000) for index in range(1, 10)]
    with pytest.raises(RuntimeError, match="simulated exact-query failure"):
        cache.update(center(1.0), 0.10, T0 + timedelta(seconds=1))

    assert first.strategy == VisibleStarCache.CACHED_STRATEGY
    assert cache.strategy == VisibleStarCache.CACHED_STRATEGY
    assert cache.candidate_count == 1
    assert cache.refresh_count == 1
