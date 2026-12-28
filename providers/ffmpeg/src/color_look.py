"""Color and lighting look measurements, and the 3D LUTs that carry a look.

Pure Python. Pixels arrive as raw rgb24 bytes sampled from evenly spaced frames.
All levels are kept on a 0 to 1 scale.
"""

import math

PERCENTILES = (0, 1, 5, 10, 25, 50, 75, 90, 95, 99, 100)
CURVE_POINTS = (0, 5, 25, 50, 75, 95, 100)
NEUTRAL_SATURATION = 0.25


def luma(r, g, b):
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _percentile(sorted_values, percent):
    if not sorted_values:
        raise ValueError("No pixels were sampled")
    position = (len(sorted_values) - 1) * percent / 100
    low = math.floor(position)
    high = min(low + 1, len(sorted_values) - 1)
    fraction = position - low
    return sorted_values[low] * (1 - fraction) + sorted_values[high] * fraction


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(v * 255))):02x}" for v in rgb)


def measure(pixels, frames):
    """Describe the look of sampled rgb24 pixels."""
    count = len(pixels) // 3
    if not count:
        raise ValueError("No video frames could be sampled")
    reds = pixels[0::3]
    greens = pixels[1::3]
    blues = pixels[2::3]
    lumas = []
    sums = [0.0, 0.0, 0.0]
    saturation_sum = 0.0
    zones = {"shadows": [0.0, 0.0, 0.0, 0], "midtones": [0.0, 0.0, 0.0, 0], "highlights": [0.0, 0.0, 0.0, 0]}
    casts = {name: [0.0, 0.0, 0.0, 0.0] for name in zones}
    palette = {}
    for r8, g8, b8 in zip(reds, greens, blues):
        r, g, b = r8 / 255, g8 / 255, b8 / 255
        y = luma(r, g, b)
        lumas.append(y)
        sums[0] += r
        sums[1] += g
        sums[2] += b
        saturation_sum += max(r, g, b) - min(r, g, b)
        zone = "shadows" if y < 1 / 3 else "highlights" if y > 2 / 3 else "midtones"
        bucket = zones[zone]
        bucket[0] += r
        bucket[1] += g
        bucket[2] += b
        bucket[3] += 1
        # Near-neutral pixels carry the grade; saturated content colors would hide it.
        weight = math.exp(-(max(r, g, b) - min(r, g, b)) / 0.2)
        cast = casts[zone]
        for channel, value in enumerate((r, g, b)):
            cast[channel] += weight * (value - y)
        cast[3] += weight
        key = (r8 // 32, g8 // 32, b8 // 32)
        entry = palette.get(key)
        if entry is None:
            palette[key] = [r, g, b, 1]
        else:
            entry[0] += r
            entry[1] += g
            entry[2] += b
            entry[3] += 1
    ordered = sorted(lumas)
    pct = {p: _percentile(ordered, p) for p in PERCENTILES}
    mean = [s / count for s in sums]
    mean_luma = sum(lumas) / count
    spread = math.sqrt(max(0.0, sum((y - mean_luma) ** 2 for y in lumas) / count))

    zone_report = {}
    for name, (sr, sg, sb, n) in zones.items():
        if n:
            rgb = [sr / n, sg / n, sb / n]
        else:
            rgb = list(mean)
        y = luma(*rgb)
        cast = casts[name]
        if cast[3] > 1e-6:
            grade_cast = [cast[i] / cast[3] for i in range(3)]
        else:
            grade_cast = [v - y for v in rgb]
        zone_report[name] = {
            "share": round(n / count, 6),
            "mean_rgb": [round(v, 6) for v in rgb],
            "luma": round(y, 6),
            "cast_rgb": [round(v, 6) for v in grade_cast],
            "content_cast_rgb": [round(v - y, 6) for v in rgb],
        }

    black, white, mid = pct[5], pct[95], pct[50]
    span = max(white - black, 1e-4)
    mid_position = min(max((mid - black) / span, 1e-3), 1 - 1e-3)
    gamma = math.log(mid_position) / math.log(0.5)

    top = sorted(palette.values(), key=lambda e: (-e[3], e[0], e[1], e[2]))[:6]
    key_palette = []
    for sr, sg, sb, n in top:
        rgb = [sr / n, sg / n, sb / n]
        key_palette.append({"hex": _hex(rgb), "rgb": [round(v, 6) for v in rgb], "share": round(n / count, 6)})

    mean_r, mean_g, mean_b = mean
    return {
        "frames_sampled": frames,
        "pixels_sampled": count,
        "mean_rgb": [round(v, 6) for v in mean],
        "luma": {
            "mean": round(mean_luma, 6),
            "contrast": round(spread, 6),
            "percentiles": {str(p): round(pct[p], 6) for p in PERCENTILES},
        },
        "tone": {
            "black_point": round(black, 6),
            "white_point": round(white, 6),
            "midtone": round(mid, 6),
            "contrast_range": round(white - black, 6),
            "gamma": round(gamma, 6),
        },
        "zones": zone_report,
        "saturation": round(saturation_sum / count, 6),
        "temperature": round(mean_r - mean_b, 6),
        "tint": round(mean_g - (mean_r + mean_b) / 2, 6),
        "key_palette": key_palette,
        "_percentiles": pct,
    }


def public(profile):
    return {k: v for k, v in profile.items() if not k.startswith("_")}


def _monotone(points):
    """Sort by input and keep the outputs non-decreasing."""
    points = sorted(points)
    cleaned = []
    for x, y in points:
        if cleaned and abs(x - cleaned[-1][0]) < 1e-9:
            continue
        if cleaned:
            y = max(y, cleaned[-1][1])
        cleaned.append((x, y))
    return cleaned


def _interp(points, x):
    if x <= points[0][0]:
        x0, y0 = points[0]
        if len(points) > 1 and x < x0:
            x1, y1 = points[1]
            slope = (y1 - y0) / (x1 - x0) if x1 > x0 else 1.0
            return y0 + (x - x0) * slope
        return y0
    if x >= points[-1][0]:
        x1, y1 = points[-1]
        if len(points) > 1 and x > x1:
            x0, y0 = points[-2]
            slope = (y1 - y0) / (x1 - x0) if x1 > x0 else 1.0
            return y1 + (x - x1) * slope
        return y1
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 > x0 else y0
    return x


def look_transform(reference, source=None, strength=1.0):
    """Build the color transform that carries the reference look.

    Without a source, the look is read against a neutral baseline: an even tonal
    spread, neutral greys and a moderate saturation. With a source, the transform
    moves the source's own tones and colors onto the reference.
    """
    ref_pct = reference["_percentiles"]
    if source is None:
        curve = [(p / 100, ref_pct[p]) for p in CURVE_POINTS]
        curve = [(0.0, min(ref_pct[0], ref_pct[5]))] + curve[1:-1] + [(1.0, max(ref_pct[100], ref_pct[95]))]
        source_saturation = NEUTRAL_SATURATION
        source_zones = {name: [0.0, 0.0, 0.0] for name in ("shadows", "midtones", "highlights")}
        # Without the ungraded original, zone casts mostly describe the scene's own colors,
        # so the look uses the reference's overall color cast in every tonal zone.
        mean = reference["mean_rgb"]
        mean_luma = luma(*mean)
        overall = [v - mean_luma for v in mean]
        reference_zones = {name: overall for name in source_zones}
    else:
        src_pct = source["_percentiles"]
        curve = [(src_pct[p], ref_pct[p]) for p in CURVE_POINTS]
        source_saturation = max(source["saturation"], 1e-3)
        source_zones = {name: source["zones"][name]["content_cast_rgb"] for name in source["zones"]}
        reference_zones = {name: reference["zones"][name]["content_cast_rgb"] for name in source_zones}
    curve = _monotone(curve)
    if len(curve) < 2:
        curve = [(0.0, 0.0), (1.0, 1.0)]
    if source is None:
        # Content saturation is not the grade, so only lean part of the way.
        saturation = 1 + 0.5 * (reference["saturation"] / NEUTRAL_SATURATION - 1)
        saturation = min(max(saturation, 0.6), 1.4)
    else:
        saturation = reference["saturation"] / source_saturation
        saturation = min(max(saturation, 0.25), 3.0)
    casts = {}
    for name in ("shadows", "midtones", "highlights"):
        ref_cast = reference_zones[name]
        casts[name] = [ref_cast[i] - source_zones[name][i] for i in range(3)]
    return {"curve": curve, "saturation": saturation, "casts": casts, "strength": strength}


def apply_transform(transform, r, g, b):
    curve = transform["curve"]
    y = luma(r, g, b)
    y2 = min(max(_interp(curve, y), 0.0), 1.0)
    sat = transform["saturation"]
    chroma = [(c - y) * sat for c in (r, g, b)]
    casts = transform["casts"]
    if y2 <= 1 / 3:
        w_shadow = 1 - y2 / (1 / 3) * 0.5
        weights = (w_shadow, 1 - w_shadow, 0.0)
    elif y2 >= 2 / 3:
        w_high = 0.5 + (y2 - 2 / 3) / (1 / 3) * 0.5
        weights = (0.0, 1 - w_high, w_high)
    else:
        t = (y2 - 1 / 3) / (1 / 3)
        weights = (0.5 * (1 - t), 0.5 + 0.0 * t, 0.5 * t)
    out = []
    for i, c in enumerate(chroma):
        shift = sum(weights[z] * casts[name][i] for z, name in enumerate(("shadows", "midtones", "highlights")))
        value = y2 + c + shift
        out.append(min(max(value, 0.0), 1.0))
    strength = transform["strength"]
    if strength < 1:
        out = [o * strength + i * (1 - strength) for o, i in zip(out, (r, g, b))]
    return out


def write_cube(path, transform, size, title):
    lines = [f'TITLE "{title}"', f"LUT_3D_SIZE {size}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    last = size - 1
    for bi in range(size):
        for gi in range(size):
            for ri in range(size):
                out = apply_transform(transform, ri / last, gi / last, bi / last)
                lines.append("{:.6f} {:.6f} {:.6f}".format(*out))
    with open(path, "w", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines) + "\n")


def curve_report(transform):
    return [{"input": round(x, 6), "output": round(y, 6)} for x, y in transform["curve"]]
