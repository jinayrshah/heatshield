import pytest

from heatshield.wbgt import outdoor_wbgt

# Reference values from thermofeel 2.x `calculate_wbgt_liljegren` (ECMWF's
# implementation of Liljegren 2008, as used operationally by KNMI), fed the same
# 2 m wind. Columns: air C, RH %, pressure hPa, 2 m wind m/s, solar W/m2,
# direct fraction, cos zenith, expected WBGT C.
REFERENCE = [
    (30, 80, 1008, 2.01, 0, 0.0, 0.0, 27.86),
    (34, 60, 1006, 1.57, 900, 0.8, 0.95, 33.96),
    (38, 40, 1000, 0.79, 1000, 0.85, 0.9, 36.60),
    (32, 75, 1007, 3.34, 600, 0.6, 0.6, 32.25),
    (28, 95, 1009, 0.79, 200, 0.2, 0.3, 29.75),
    (42, 25, 995, 3.14, 950, 0.9, 0.98, 33.23),
    (31, 70, 1008, 0.38, 0, 0.0, 0.0, 27.65),
]


@pytest.mark.parametrize("ta,rh,p,u2,s,fdir,cz,expected", REFERENCE)
def test_matches_reference_implementation(ta, rh, p, u2, s, fdir, cz, expected):
    r = outdoor_wbgt(ta, rh, u2, s, cz, fdir, p)
    assert r.wbgt_c == pytest.approx(expected, abs=0.1)


def test_no_sun_globe_close_to_air():
    r = outdoor_wbgt(30, 60, 2.0)
    assert abs(r.globe_c - 30) < 1.0


def test_sun_heats_the_globe():
    shade = outdoor_wbgt(33, 60, 1.5)
    sun = outdoor_wbgt(33, 60, 1.5, solar_wm2=900, cos_zenith=0.95, direct_fraction=0.8)
    assert sun.globe_c > shade.globe_c + 10
    assert sun.wbgt_c > shade.wbgt_c


def test_humidity_raises_wbgt():
    assert outdoor_wbgt(33, 85, 1.5).wbgt_c > outdoor_wbgt(33, 40, 1.5).wbgt_c


def test_wind_lowers_wbgt_in_sun():
    calm = outdoor_wbgt(35, 50, 0.3, 900, 0.9, 0.8)
    windy = outdoor_wbgt(35, 50, 5.0, 900, 0.9, 0.8)
    assert windy.wbgt_c < calm.wbgt_c


def test_wet_bulb_below_air_when_unsaturated():
    r = outdoor_wbgt(35, 50, 2.0)
    assert r.natural_wet_bulb_c < 35


def test_solar_ignored_when_sun_below_horizon():
    night = outdoor_wbgt(30, 70, 2.0)
    bogus = outdoor_wbgt(30, 70, 2.0, solar_wm2=500, cos_zenith=-0.2, direct_fraction=0.8)
    assert bogus.wbgt_c == night.wbgt_c


@pytest.mark.parametrize("rh", [-1, 101])
def test_rejects_bad_humidity(rh):
    with pytest.raises(ValueError):
        outdoor_wbgt(30, rh, 2.0)


def test_rejects_negative_solar():
    with pytest.raises(ValueError):
        outdoor_wbgt(30, 50, 2.0, solar_wm2=-5)


# --- Low wind and the 10 m -> 2 m conversion (work package A1) ---------------
from pathlib import Path  # noqa: E402

from heatshield.wbgt import MIN_WIND, stability_class, wind_10m_to_2m  # noqa: E402

REF_DIR = Path(__file__).parent / "reference"


def _liljegren_cases():
    """Inputs and outputs of Liljegren's own C code (see tests/reference/README.md)."""
    inputs = (REF_DIR / "cases.txt").read_text().split("\n")
    outputs = (REF_DIR / "liljegren_expected.txt").read_text().split("\n")
    rows = []
    for i, o in zip(inputs, outputs):
        if i.strip():
            ta, rh, p, u2, s, fdir, cz = map(float, i.split())
            tg, tnwb, wbgt = map(float, o.split())
            rows.append((ta, rh, p, u2, s, fdir, cz, tg, tnwb, wbgt))
    return rows


@pytest.mark.parametrize("ta,rh,p,u2,s,fdir,cz,tg,tnwb,wbgt", _liljegren_cases())
def test_matches_liljegren_c_code_including_calm(ta, rh, p, u2, s, fdir, cz, tg, tnwb, wbgt):
    r = outdoor_wbgt(ta, rh, u2, s, cz, fdir, p)
    assert r.wbgt_c == pytest.approx(wbgt, abs=0.1)
    assert r.globe_c == pytest.approx(tg, abs=0.1)
    assert r.natural_wet_bulb_c == pytest.approx(tnwb, abs=0.1)


def test_reference_table_covers_calm_daytime():
    calm_day = [c for c in _liljegren_cases() if c[3] <= 0.3 and c[4] > 0]
    assert len(calm_day) >= 5


A1_CASE = dict(air_c=33.6, rh_pct=29, solar_wm2=759, cos_zenith=0.85, direct_fraction=0.75, pressure_hpa=1012)


def test_wbgt_falls_steadily_as_wind_rises():
    """No jumps or reversals: WBGT falls as wind rises, and each 0.1 m/s step
    is smaller than the one before (the curve flattens). This is the shape of
    Liljegren's model (convection grows with the square root of wind speed);
    the steepest part is near the 0.13 m/s floor, as in the C code."""
    winds = [round(0.1 * k, 1) for k in range(2, 41)]
    values = [outdoor_wbgt(wind_ms=w, **A1_CASE).wbgt_c for w in winds]
    steps = [a - b for a, b in zip(values, values[1:])]
    assert all(step > 0 for step in steps)
    for earlier, later in zip(steps, steps[1:]):
        assert later <= earlier + 0.02  # allow for rounding to 0.01 C


def test_wind_below_floor_is_treated_as_floor():
    at_floor = outdoor_wbgt(wind_ms=MIN_WIND, **A1_CASE).wbgt_c
    assert outdoor_wbgt(wind_ms=0.0, **A1_CASE).wbgt_c == at_floor


# 10 m wind, solar W/m2, cos zenith -> 2 m wind from thermofeel 2.3.0
# liljegren.wind_speed_2m (ECMWF), which implements Liljegren's est_wind_speed.
THERMOFEEL_WIND = [
    (0.1, 900, 0.9, 0.13),
    (0.5, 950, 0.9, 0.3928),
    (1.5, 759, 0.85, 1.1783),
    (2.5, 700, 0.85, 1.9638),
    (4, 500, 0.6, 2.8991),
    (5.5, 800, 0.7, 3.9863),
    (7, 950, 0.9, 5.0735),
    (1.0, 100, 0.1, 0.6687),
    (1.0, 0, -0.2, 0.617),
    (2.2, 0, -0.2, 1.3575),
    (3.0, 0, -0.2, 2.0062),
    (0.0, 0, -0.2, 0.13),
]


@pytest.mark.parametrize("u10,solar,cz,expected", THERMOFEEL_WIND)
def test_wind_10m_to_2m_matches_thermofeel(u10, solar, cz, expected):
    assert wind_10m_to_2m(u10, solar, cz) == pytest.approx(expected, abs=1e-3)


@pytest.mark.parametrize(
    "u10,solar,cz,cls",
    [
        (1.0, 950, 0.9, 1),  # strong sun, light wind: A
        (2.5, 700, 0.8, 2),  # B
        (4.0, 500, 0.6, 3),  # C
        (7.0, 100, 0.2, 4),  # D
        (1.0, 0, -0.1, 5),  # night, light wind: E
        (3.0, 0, -0.1, 4),  # night, windy: D
    ],
)
def test_stability_class(u10, solar, cz, cls):
    assert stability_class(u10, solar, cz) == cls


def test_negative_wind_is_floored():
    assert wind_10m_to_2m(-1.0, 900, 0.9) == MIN_WIND
