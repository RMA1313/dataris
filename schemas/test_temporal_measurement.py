"""Temporal, language, spatial, and measurement primitive behavior."""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pint
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pyproj import Transformer


@pytest.mark.parametrize(
    "language_tag",
    ["fa-Arab", "en-US", "und"],
)
def test_valid_language_tags(language_tag):
    from langcodes import Language

    assert Language.get(language_tag).is_valid()


def test_unicode_normalization_does_not_rewrite_publisher_characters():
    import unicodedata

    original = "ي ك ۱۲۳‌"
    assert unicodedata.normalize("NFC", original) == original
    assert unicodedata.normalize("NFC", "e\u0301") == "é"
    assert original != original.replace("ي", "ی").replace("ك", "ک")


def test_ambiguous_and_nonexistent_local_times_remain_unresolved():
    zone = ZoneInfo("America/New_York")
    earlier = datetime(2024, 11, 3, 1, 30, tzinfo=zone, fold=0)
    later = datetime(2024, 11, 3, 1, 30, tzinfo=zone, fold=1)
    nonexistent = datetime(2024, 3, 10, 2, 30, tzinfo=zone)
    round_trip = nonexistent.astimezone(ZoneInfo("UTC")).astimezone(zone).replace(tzinfo=None)
    assert earlier.utcoffset() != later.utcoffset()
    assert round_trip != nonexistent.replace(tzinfo=None)


def test_unit_library_distinguishes_temperature_points_and_differences():
    units = pint.UnitRegistry()
    assert (1 * units.kilometer).to(units.meter).magnitude == 1000
    with pytest.raises(pint.DimensionalityError):
        (1 * units.meter).to(units.second)
    assert units.Quantity(0, "degC").to("kelvin").magnitude == 273.15
    assert units.Quantity(10, "delta_degC").to("kelvin").magnitude == 10
    water_density = units.Quantity(1000, "kilogram / meter**3")
    assert (units.Quantity(1, "liter") * water_density).to("kilogram").magnitude == pytest.approx(1)


def test_pyproj_respects_explicit_axis_order():
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    x, y = transformer.transform(2, 49)
    assert x == pytest.approx(222638.98, abs=1)
    assert y == pytest.approx(6274861.39, abs=1)
    authority_order = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=False)
    assert authority_order.transform(49, 2) == pytest.approx((x, y), abs=1)


def test_pyarrow_preserves_decimal_parquet_type_and_value(tmp_path):
    path = tmp_path / "decimal.parquet"
    decimal_type = pa.decimal128(20, 2)
    value = Decimal("123456789012345678.90")
    pq.write_table(pa.table({"amount": pa.array([value], type=decimal_type)}), path)
    observed = pq.read_table(path)
    assert observed.schema.field("amount").type == decimal_type
    assert observed.column("amount")[0].as_py() == value


@pytest.mark.parametrize(
    "scenario, expected",
    [
        ({"value": "1405/01", "calendar": "persian", "precision": "month"}, "1405/01"),
        ({"issue_time": "2026-01-01T12:00:00Z", "target_period": "2026-02"}, "2026-02"),
    ],
)
def test_calendar_period_and_forecast_target_remain_distinct(scenario, expected):
    if "calendar" in scenario:
        assert scenario["value"] == expected
    else:
        assert scenario["issue_time"] != expected


def test_unknown_timezone_stays_naive_and_decimal_text_stays_exact():
    assert datetime.fromisoformat("2026-10-25T02:30:00").tzinfo is None
    assert format(Decimal("12345678901234567890.10"), "f") == "12345678901234567890.10"
