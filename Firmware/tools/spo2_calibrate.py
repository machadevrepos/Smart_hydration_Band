#!/usr/bin/env python3
"""Fit the band's SpO2 calibration to a fingertip oximeter.

The band turns R (the ratio of ratios) into SpO2 with a line in
include/app_config.h: SpO2 = APP_SPO2_CAL_B * R + APP_SPO2_CAL_C (A = 0). The
one there is interim, set without a reference. With the band in its enclosure
on the wrist and a fingertip oximeter on the same arm, sitting still:

1. Run SpO2 checks from the app (Measure SpO2), one at a time, and for each
   note the oximeter's SpO2 while the band measures (30-55 s).
2. Save the RTT log. Each check prints "SpO2 summary: ... R 0.xxx ...".
3. Put the oximeter readings, in the order of the checks, in a text file, one
   per line (a check the band did not finish still has a summary line: write
   "-" for it to skip it).
4. python spo2_calibrate.py band_rtt.log oximeter.txt

With fewer than six pairs, or readings that barely vary (as at rest), only the
offset C is fitted and the slope stays -15: a resting healthy wearer spans
95-99%, too little to fit a slope from. With six or more pairs covering 4% or
more (e.g. a supervised breath hold), the slope is fitted too. Plain Python 3.
"""

import re
import statistics
import sys

SLOPE_DEFAULT = -15.0
SUMMARY = re.compile(r"SpO2 summary:.*?\bR (\d+\.\d+)")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    log, refs_path = sys.argv[1], sys.argv[2]

    with open(log, encoding="utf-8", errors="replace") as f:
        ratios = [float(m.group(1)) for line in f if (m := SUMMARY.search(line))]
    with open(refs_path, encoding="utf-8") as f:
        refs = [line.strip() for line in f if line.strip()]

    if len(refs) != len(ratios):
        sys.exit(f"{len(ratios)} SpO2 checks in the log but {len(refs)} oximeter readings: "
                 "one line per check, '-' to skip one.")

    pairs = [(r, float(s)) for r, s in zip(ratios, refs) if s != "-" and r > 0]
    if len(pairs) < 3:
        sys.exit("Need at least 3 checks with an oximeter reading.")

    print("   R      oximeter")
    for r, s in pairs:
        print(f"  {r:.3f}   {s:.0f}%")

    rs = [p[0] for p in pairs]
    ss = [p[1] for p in pairs]
    span = max(ss) - min(ss)

    if len(pairs) >= 6 and span >= 4:
        mr, ms = statistics.mean(rs), statistics.mean(ss)
        sxx = sum((r - mr) ** 2 for r in rs)
        b = sum((r - mr) * (s - ms) for r, s in pairs) / sxx
        c = ms - b * mr
        kind = "line fitted (slope and offset)"
    else:
        b = SLOPE_DEFAULT
        c = statistics.mean(s - b * r for r, s in pairs)
        kind = (f"offset only, slope kept at {SLOPE_DEFAULT:g} "
                f"({len(pairs)} pairs, oximeter range {span:.0f}%)")

    residuals = [s - (b * r + c) for r, s in pairs]
    rms = (sum(e * e for e in residuals) / len(residuals)) ** 0.5
    print(f"\n{kind}: SpO2 = {b:.2f} R + {c:.2f}")
    print(f"error against the oximeter: RMS {rms:.1f}%, largest {max(abs(e) for e in residuals):.1f}%")
    if rms > 2.0:
        print("  More than 2%: the band's R is not steady enough here to calibrate well;"
              " check the fit in the enclosure first.")
    if b >= 0:
        print("  The slope came out zero or positive: SpO2 must fall as R rises. Do not use it;"
              " collect more checks over a wider range.")
    print("\nIn include/app_config.h:")
    print("#define APP_SPO2_CAL_A 0.0f")
    print(f"#define APP_SPO2_CAL_B ({b:.2f}f)")
    print(f"#define APP_SPO2_CAL_C {c:.2f}f")


if __name__ == "__main__":
    main()
