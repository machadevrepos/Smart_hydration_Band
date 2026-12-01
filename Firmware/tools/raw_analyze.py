#!/usr/bin/env python3
"""Analyse a raw recording from the band (APP_RAW_STREAM build).

Reads a saved RTT log, picks out the "R,<number>,<ir>,<red>,<ax>,<ay>,<az>"
sample lines (100 a second) and reports, for every 8 s window:

  ir_dc, ir_ppm    infrared level and pulse size (band-passed RMS / level, ppm)
  quality, bpm     how clearly IR repeats at a heart rate (0-100, the band's own
                   measure: >= 65 is what heart rate and SpO2 need) and that rate
  move_mg          largest swing of any accelerometer axis in the window
  move_bpm         the strongest rhythm in the movement (arm swing, steps), if any
  red_ppm, R, corr red pulse size, SpO2 ratio of ratios and red/IR correlation,
                   only while the red LED is lit (SpO2 checks, or bench mode)
  spec_bpm, snr    the band's 16 s fallback (src/heart_rate.c): the strongest
                   spectral line over the 16 s ending with the window and its
                   height over the local floor; spec_bpm only at 20 or more,
                   the level that starts a reading (the band also wants 5 in a
                   row, or 12 near a rate it already has)
  lock_R, lock_n   SpO2 R at the heart rate (src/spo2.c pulse-locked windows),
                   pooled over the 4 s halves of the window that pass (lock_n)

then a summary. Plain Python 3, no packages to install.

    python raw_analyze.py recording.log
    python raw_analyze.py recording.log --csv windows.csv
"""

import argparse
import csv
import math
import re
import statistics
import sys

FS = 100.0
WINDOW_S = 8
STEP_S = 4
SETTLE_S = 2
ACCEL_PER_G = 4096
QUALITY_NEEDED = 65
RED_LIT_DC = 5000

# The band's band-pass (src/heart_rate.c): 2x high-pass 0.9 Hz, low-pass 3 Hz, at 100 Hz.
HP = (9.608026442e-01, -1.921605288e+00, 9.608026442e-01, -1.920068265e+00, 9.231423118e-01)
LP = (7.820208033e-03, 1.564041607e-02, 7.820208033e-03, -1.734725769e+00, 7.660066009e-01)
SECTIONS = (HP, HP, LP)

SAMPLE = re.compile(r"R,(\d+),(-?\d+),(-?\d+),(-?\d*),(-?\d*),(-?\d*)")


def read_segments(path):
    """Lists of (ir, red, accel or None), split wherever the stream broke."""
    segments, current, last_number = [], [], None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if "R,GAP" in line:
                if current:
                    segments.append(current)
                current, last_number = [], None
                continue
            m = SAMPLE.search(line)
            if not m:
                continue
            number = int(m.group(1))
            if last_number is not None and number != last_number + 1:
                # RTT dropped lines: samples on either side are not evenly spaced.
                if current:
                    segments.append(current)
                current = []
            last_number = number
            accel = None
            if m.group(4) and m.group(5) and m.group(6):
                accel = (int(m.group(4)), int(m.group(5)), int(m.group(6)))
            current.append((int(m.group(2)), int(m.group(3)), accel))
    if current:
        segments.append(current)
    return segments


def band_pass(x):
    y = [v - x[0] for v in x]
    for b0, b1, b2, a1, a2 in SECTIONS:
        z1 = z2 = 0.0
        out = []
        for v in y:
            o = b0 * v + z1
            z1 = b1 * v - a1 * o + z2
            z2 = b2 * v - a2 * o
            out.append(o)
        y = out
    return y


def autocorr_peak(x, fs, min_bpm=40, max_bpm=200):
    """(height 0-1, bpm): the highest normalized autocorrelation peak, and the rate
    of the shortest-lag peak within 90% of it, as the band picks (PICK_FRAC): a
    peak two periods out can be as high as the first."""
    n = len(x)
    mean = sum(x) / n
    x = [v - mean for v in x]
    lag_min = int(fs * 60 / max_bpm)
    lag_max = int(fs * 60 / min_bpm) + 1
    if lag_max + 2 >= n:
        return 0.0, 0
    acf = {}
    for k in range(lag_min - 1, lag_max + 2):
        head = x[: n - k]
        tail = x[k:]
        num = sum(a * b for a, b in zip(head, tail))
        den = math.sqrt(sum(a * a for a in head) * sum(b * b for b in tail))
        acf[k] = num / den if den > 0 else 0.0
    peaks = [k for k in range(lag_min, lag_max + 1) if acf[k] > acf[k - 1] and acf[k] >= acf[k + 1]]
    if not peaks:
        return 0.0, 0
    best = max(acf[k] for k in peaks)
    pick = next(k for k in peaks if acf[k] >= 0.9 * best)
    return best, round(fs * 60 / pick)


# The band's 16 s fallback (src/heart_rate.c), at 25 Hz.
LONG_FS = 25.0
LONG_N = 400
SPEC_LO, SPEC_HI, SPEC_PER_HZ = 26, 96, 32
SPEC_EXCL, SPEC_REF, SPEC_REF_MIN = 4, 10, 8
SPEC_ACQ_SNR = 20

# Pulse-locked SpO2 windows (src/spo2.c).
NB_MIN_SNR, NB_MIN_COH, NB_MIN_PI, NB_REF_HZ = 4.0, 0.8, 40e-6, 0.5
NB_LO_HZ, NB_HI_HZ = 0.75, 3.2


def spectral_line(x25):
    """(bpm, snr) of the band's 16 s spectral estimate, finding a new rate."""
    n = len(x25)
    mean = sum(x25) / n
    w = [(x25[i] - mean) * (0.5 - 0.5 * math.cos(2 * math.pi * i / (n - 1))) for i in range(n)]
    power = []
    for b in range(SPEC_LO, SPEC_HI + 1):
        c = 2 * math.cos(2 * math.pi * (b / SPEC_PER_HZ) / LONG_FS)
        s1 = s2 = 0.0
        for v in w:
            s1, s2 = v + c * s1 - s2, s1
        power.append(s1 * s1 + s2 * s2 - c * s1 * s2)

    def line_snr(i):
        if i < 1 or i >= len(power) - 1 or power[i] <= power[i - 1] or power[i] < power[i + 1]:
            return 0.0
        ref = [power[j] for j in range(len(power)) if SPEC_EXCL < abs(j - i) <= SPEC_EXCL + SPEC_REF]
        if len(ref) < SPEC_REF_MIN:
            return 0.0
        floor = sorted(ref)[len(ref) // 2]  # as median_small() in heart_rate.c
        return power[i] / floor if floor > 0 else 0.0

    best, best_snr = -1, 0.0
    for i in range(1, len(power) - 1):
        r = line_snr(i)
        if r > best_snr:
            best, best_snr = i, r
    if best < 0:
        return 0, 0.0
    for i in range(1, len(power) - 1):
        if abs(2 * (SPEC_LO + i) - (SPEC_LO + best)) <= 4 and power[i] >= 0.35 * power[best] and line_snr(i) > 0:
            best = i
            break
    off = 0.0
    if 0 < best < len(power) - 1 and power[best - 1] > 0 and power[best + 1] > 0:
        a, c, e = (math.log(power[best + d]) for d in (-1, 0, 1))
        den = a - 2 * c + e
        off = 0.5 * (a - e) / den if den < 0 else 0.0
    return round((SPEC_LO + best + off) / SPEC_PER_HZ * 60), best_snr


def pulse_locked(red, ir, red_f, ir_f, bpm):
    """(R, windows) of the band's pulse-locked SpO2 over the 4 s halves of a window."""
    hz = bpm / 60.0
    sxy = sxx = 0.0
    used = 0
    for h in range(0, len(ir_f) - 399, 400):
        rf, xf = red_f[h:h + 400], ir_f[h:h + 400]
        dc_r, dc_i = sum(red[h:h + 400]) / 400, sum(ir[h:h + 400]) / 400

        def dft(x, fr):
            re = sum(v * math.cos(2 * math.pi * fr * i / FS) for i, v in enumerate(x))
            im = -sum(v * math.sin(2 * math.pi * fr * i / FS) for i, v in enumerate(x))
            return complex(re, im)

        xr, xi = dft(rf, hz), dft(xf, hz)
        refs = [abs(dft(xf, hz + d)) ** 2 for d in (-NB_REF_HZ, NB_REF_HZ) if NB_LO_HZ <= hz + d <= NB_HI_HZ]
        if not refs or abs(xi) == 0 or abs(xr) == 0 or dc_r <= 0 or dc_i <= 0:
            continue
        cross = (xr * xi.conjugate()).real
        snr = abs(xi) ** 2 / (sum(refs) / len(refs))
        coh = cross / (abs(xr) * abs(xi))
        pi = math.sqrt(2) * abs(xi) / (400 * dc_i)
        ratio = cross / abs(xi) ** 2 * dc_i / dc_r
        if snr >= NB_MIN_SNR and coh >= NB_MIN_COH and pi >= NB_MIN_PI and 0.02 <= ratio <= 1.84:
            sxy += cross / (dc_r * dc_i)
            sxx += abs(xi) ** 2 / (dc_i * dc_i)
            used += 1
    return (round(sxy / sxx, 3) if sxx > 0 else ""), used


def rms(x):
    return math.sqrt(sum(v * v for v in x) / len(x)) if x else 0.0


def analyse_window(ir, red, accel, ir_f, red_f, long_f=None):
    ir_dc = sum(ir) / len(ir)
    out = {"ir_dc": round(ir_dc), "ir_ppm": round(rms(ir_f) / ir_dc * 1e6) if ir_dc > 0 else 0}

    # Decimated to 50 Hz, as on the band.
    q, bpm = autocorr_peak(ir_f[::2], FS / 2)
    out["quality"] = round(q * 100)
    out["bpm"] = bpm if q >= 0.5 else ""

    have_accel = [a for a in accel if a is not None]
    if len(have_accel) > len(accel) // 2:
        swings = [max(a[i] for a in have_accel) - min(a[i] for a in have_accel) for i in range(3)]
        axis = swings.index(max(swings))
        out["move_mg"] = round(swings[axis] * 1000 / ACCEL_PER_G)
        # The axis that moves most: the magnitude of all three would double the
        # rhythm of a swing around gravity.
        mq, mbpm = autocorr_peak(band_pass([a[axis] for a in have_accel]), FS)
        out["move_bpm"] = mbpm if mq >= 0.5 and out["move_mg"] > 30 else ""
    else:
        out["move_mg"], out["move_bpm"] = "", ""

    out["spec_bpm"], out["snr"] = "", ""
    if long_f is not None:
        sb, snr = spectral_line(long_f[::4])
        out["snr"] = round(snr)
        out["spec_bpm"] = sb if snr >= SPEC_ACQ_SNR else ""

    red_dc = sum(red) / len(red)
    out["lock_R"], out["lock_n"] = "", ""
    lock_bpm = out["bpm"] or out["spec_bpm"]
    if lock_bpm and red_dc > RED_LIT_DC and min(red) > RED_LIT_DC:
        out["lock_R"], out["lock_n"] = pulse_locked(red, ir, red_f, ir_f, lock_bpm)
    if red_dc > RED_LIT_DC and min(red) > RED_LIT_DC:
        sxy = sum(a * b for a, b in zip(red_f, ir_f))
        sxx = sum(b * b for b in ir_f)
        syy = sum(a * a for a in red_f)
        out["red_ppm"] = round(rms(red_f) / red_dc * 1e6)
        out["R"] = round(sxy / sxx * ir_dc / red_dc, 3) if sxx > 0 else ""
        out["corr"] = round(sxy / math.sqrt(sxx * syy) * 100) if sxx > 0 and syy > 0 else ""
    else:
        out["red_ppm"], out["R"], out["corr"] = "", "", ""
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", help="RTT log saved from an APP_RAW_STREAM build")
    parser.add_argument("--csv", help="also write the per-window table to this CSV file")
    args = parser.parse_args()

    segments = read_segments(args.log)
    total = sum(len(s) for s in segments)
    if total == 0:
        sys.exit("No R, sample lines found: was the band built with -DAPP_RAW_STREAM=1?")

    rows = []
    offset = 0
    for seg in segments:
        ir = [s[0] for s in seg]
        red = [s[1] for s in seg]
        accel = [s[2] for s in seg]
        ir_f = band_pass(ir)
        red_f = band_pass(red)
        win, step, settle = int(WINDOW_S * FS), int(STEP_S * FS), int(SETTLE_S * FS)
        for start in range(settle, len(seg) - win + 1, step):
            end = start + win
            row = {"t_s": round((offset + start) / FS)}
            long_f = ir_f[end - 1600:end] if end - 1600 >= settle else None
            row.update(analyse_window(ir[start:end], red[start:end], accel[start:end],
                                      ir_f[start:end], red_f[start:end], long_f))
            rows.append(row)
        offset += len(seg)

    cols = ["t_s", "ir_dc", "ir_ppm", "quality", "bpm", "spec_bpm", "snr", "move_mg", "move_bpm",
            "red_ppm", "R", "corr", "lock_R", "lock_n"]
    print(f"{total} samples ({total / FS:.0f} s) in {len(segments)} unbroken stretch(es), "
          f"{len(rows)} windows of {WINDOW_S} s\n")
    print("  ".join(f"{c:>8}" for c in cols))
    for r in rows:
        print("  ".join(f"{r[c]!s:>8}" for c in cols))

    if not rows:
        print("\nNo stretch is long enough for a window (10 s without a break).")
        return

    def med(key, subset=rows, digits=0):
        vals = [r[key] for r in subset if r[key] != ""]
        if not vals:
            return None
        m = statistics.median(vals)
        return round(m, digits) if digits else round(m)

    def on_motion(r):
        # The rate found is the movement's rhythm (or twice it): motion, not pulse.
        return r["bpm"] != "" and r["move_bpm"] != "" and (
            abs(r["bpm"] - r["move_bpm"]) <= 8 or abs(r["bpm"] - 2 * r["move_bpm"]) <= 8)

    collide = [r for r in rows if on_motion(r)]
    good = [r for r in rows if r["quality"] >= QUALITY_NEEDED and not on_motion(r)]
    still = [r for r in rows if r["move_mg"] != "" and r["move_mg"] <= 100]
    still_good = [r for r in still if r in good]
    print("\nSummary")
    print(f"  IR level (median)        {med('ir_dc')}")
    print(f"  IR pulse (median)        {med('ir_ppm')} ppm   (bare board on the wrist: 150-280)")
    print(f"  Pulse quality (median)   {med('quality')}       (heart rate and SpO2 need {QUALITY_NEEDED})")
    print(f"  Windows usable           {len(good)} of {len(rows)} ({100 * len(good) // len(rows)}%), "
          f"quality {QUALITY_NEEDED}+ and not on a movement rhythm")
    if still:
        print(f"  ...with the wrist still  {len(still_good)} of {len(still)}")
    if collide:
        print(f"  Heart rate on a movement rhythm: {len(collide)} window(s), likely motion, not pulse")
    spec = [r for r in rows if r["bpm"] == "" and r["spec_bpm"] != ""]
    no_8s = [r for r in rows if r["bpm"] == "" and r["snr"] != ""]
    if no_8s:
        print(f"  16 s fallback            a rate in {len(spec)} of the {len(no_8s)} windows the 8 s "
              f"estimate missed (snr median {med('snr', no_8s)}, 20 starts a reading)")
    locked = [r for r in rows if r["lock_R"] != ""]
    if locked:
        print(f"  SpO2 at the heart rate   R {med('lock_R', locked, 3)} from {len(locked)} window(s)")
    lit = [r for r in rows if r["R"] != ""]
    if lit:
        print(f"  Red lit in {len(lit)} window(s): red pulse {med('red_ppm', lit)} ppm, "
              f"R {med('R', lit, 3)}, red/IR correlation {med('corr', lit)}%")

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        print(f"\n  Per-window table written to {args.csv}")


if __name__ == "__main__":
    main()
