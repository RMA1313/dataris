# /// script
# requires-python = ">=3.11"
# dependencies = ["pyarrow==23.0.1", "pint==0.25.2", "pyproj==3.7.2"]
# ///
"""Reproducible optional experiments; these libraries are not production requirements."""

from decimal import Decimal
from pathlib import Path
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq
import pint
from pyproj import Transformer

checks = 0
units = pint.UnitRegistry()
assert (1 * units.kilometer).to(units.meter).magnitude == 1000
checks += 1
try:
    (1 * units.meter).to(units.second)
except pint.DimensionalityError:
    checks += 1
else:
    raise AssertionError("Incompatible dimensions were converted")
assert units.Quantity(0, "degC").to("kelvin").magnitude == 273.15
assert units.Quantity(0, "degC").to("kelvin").magnitude == 273.15
checks += 2
# Context-dependent volume-to-mass needs explicit density and conditions.
water_density = units.Quantity(1000, "kilogram / meter**3")
assert abs((units.Quantity(1, "liter") * water_density).to("kilogram").magnitude - 1) < 1e-12
checks += 1

xy = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
x, y = xy.transform(2, 49)
assert abs(x - 222638.98) < 1 and abs(y - 6274861.39) < 1
authority_order = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=False)
ax, ay = authority_order.transform(49, 2)
assert abs(ax - x) < 1 and abs(ay - y) < 1
checks += 2

with tempfile.TemporaryDirectory() as scratch:
    path = Path(scratch) / "decimal.parquet"
    decimal_type = pa.decimal128(20, 2)
    value = Decimal("123456789012345678.90")
    pq.write_table(pa.table({"amount": pa.array([value], type=decimal_type)}), path)
    observed = pq.read_table(path)
    assert observed.schema.field("amount").type == decimal_type
    assert observed.column("amount")[0].as_py() == value
    checks += 2

print({"actual_library_behavior_checks": checks, "pyarrow": pa.__version__, "pint": pint.__version__})
