# Reference outputs for the WBGT model

`heatshield/wbgt.py` is our own Python version of Liljegren et al. (2008). These
files let anyone check it against Liljegren's own C code, which we did not write.

| File | What it is |
|------|------------|
| `cases.txt` | Inputs, one case per line: air °C, RH %, pressure hPa, 2 m wind m/s, solar W/m², direct fraction, cos zenith. Night cases use a negative cos zenith. |
| `liljegren_harness.c` | Our 15-line driver. It reads `cases.txt` and calls Liljegren's `Tglobe` and `Twb` directly, so the solar geometry is the same as ours. |
| `liljegren_expected.txt` | What the compiled C code printed: globe °C, natural wet bulb °C, WBGT °C. |

`tests/test_wbgt.py::test_matches_liljegren_c_code_including_calm` checks our
globe, wet bulb and WBGT against `liljegren_expected.txt` within 0.1 °C. On
1 Dec 2026 the largest difference was 0.02 °C, including four sunny cases at the
0.13 m/s wind floor.

## Where the C code comes from

- Source: <https://github.com/mdljts/wbgt>, files `src/wbgt.c` and `src/wbgt.h`,
  commit `cd672a886880b67f3f27bdbf75038d8f7ff0bac2` (R package "wbgt" 1.2 by Max
  Lieblich and June Spector, University of Washington). It is Liljegren's
  Argonne code (WBGT Version 1.1, 2008) with `main` removed and floats changed to
  doubles; the unchanged original is in the same folder as `wbgt.c.original`.
- SHA-256 of the files we compiled:
  - `wbgt.c`  `c1dc9636931a0fded5ff2c9562ca28c974ef25fde195b7c77556c11697c1f6f3`
  - `wbgt.h`  `56538d410acebdae884fb00686a51dbdb68f7967f34171a92d51ca9183c8eb71`
- Licences: the original is "Copyright © 2008, UChicago Argonne, LLC", released
  under Argonne's open source licence (a BSD-style licence with an
  acknowledgement clause); the R wrapper changes are MIT. Both texts are at the
  top of `wbgt.c`. We do **not** copy the C code into this repository; download
  it to run the check.

## Re-running the check

From the repository root:

```bash
REF=https://raw.githubusercontent.com/mdljts/wbgt/cd672a886880b67f3f27bdbf75038d8f7ff0bac2/src
mkdir -p /tmp/lj
curl -sS -o /tmp/lj/wbgt.c $REF/wbgt.c
curl -sS -o /tmp/lj/wbgt.h $REF/wbgt.h
sha256sum /tmp/lj/wbgt.c /tmp/lj/wbgt.h      # compare with the values above
gcc -O2 -w -I /tmp/lj -o /tmp/lj/liljegren tests/reference/liljegren_harness.c /tmp/lj/wbgt.c -lm
/tmp/lj/liljegren < tests/reference/cases.txt | diff - tests/reference/liljegren_expected.txt && echo same
```

## Second check: ECMWF thermofeel

The 10 m to 2 m wind step was also compared with ECMWF's `thermofeel` 2.3.0
(`thermofeel.liljegren.wind_speed_2m`, Apache-2.0), which implements the same
stability-class method. The values in `THERMOFEEL_WIND` in `tests/test_wbgt.py`
come from it. Running the whole recorded Mumbai sample
(`backend/data/sample_forecast_mumbai.json`, 6 grid points, 1008 hours) through
`thermofeel` from the 10 m wind gave the same 2 m wind in every hour and WBGT
within 0.021 °C of ours. `thermofeel` is not a dependency; install it only to
repeat this check (`pip install thermofeel==2.3.0`).
