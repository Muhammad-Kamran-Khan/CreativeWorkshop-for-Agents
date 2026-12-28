"""Directed camera moves over a video or a still picture.

The camera is described per output frame by four numbers: zoom (1 = the whole picture),
the point it looks at (x, y as shares of the picture), and rotation in degrees clockwise.
Presets turn those numbers into expressions of the output frame time, which FFmpeg evaluates
for every frame while it scales, crops and rotates the picture.
"""
import json
import math

PRESETS = (
    "crash-zoom-in", "crash-zoom-out", "dolly-in", "dolly-out", "punch-in",
    "whip-pan-left", "whip-pan-right", "pan-left", "pan-right", "tilt-up", "tilt-down",
    "handheld", "dutch-angle", "fisheye", "custom-path",
)
DEFAULT_EASING = {
    "crash-zoom-in": "expo-in",
    "crash-zoom-out": "expo-out",
    "whip-pan-left": "ease-in-out",
    "whip-pan-right": "ease-in-out",
    "punch-in": "ease-out",
}
MAX_ZOOM = 8.0
MAX_ROTATION = 45.0
MAX_KEYFRAMES = 64
WORK_EDGE = 3840          # the enlarged picture never gets a side longer than this
FISHEYE_K1 = 0.6
FISHEYE_K2 = 0.2


def _num(value):
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def ease_expr(name, p):
    """Ease the FFmpeg progress expression p, clamped to 0..1."""
    if name == "linear":
        return f"({p})"
    if name == "ease-in":
        return f"({p})*({p})"
    if name == "ease-out":
        return f"(1-(1-({p}))*(1-({p})))"
    if name == "ease-in-out":
        return f"({p})*({p})*(3-2*({p}))"
    if name == "expo-in":
        return f"if(lte({p},0),0,pow(2,10*(({p})-1)))"
    if name == "expo-out":
        return f"if(gte({p},1),1,1-pow(2,-10*({p})))"
    raise ValueError(f"unknown easing {name!r}")


def _progress(start, end):
    """Progress from 0 at start seconds to 1 at end seconds, clamped outside."""
    if end <= start:
        return "1"
    return f"clip((t-{_num(start)})/{_num(end - start)},0,1)"


def _lerp(a, b, e):
    if a == b:
        return _num(a)
    return f"({_num(a)}+{_num(b - a)}*({e}))"


class Move:
    """Expressions for zoom, look-at point and rotation, plus extras such as blur or fisheye."""

    def __init__(self, zoom="1", x="0.5", y="0.5", rotation="0", blur=False, fisheye=None):
        self.zoom, self.x, self.y, self.rotation = zoom, x, y, rotation
        self.blur = blur
        self.fisheye = fisheye      # expression for the fisheye amount, 0..1


def build(preset, strength, easing, duration, keyframes=None):
    """Return the Move for a preset. duration is the output length in seconds."""
    s = float(strength)
    d = float(duration)
    chosen = easing or DEFAULT_EASING.get(preset, "ease-in-out")
    whole = ease_expr(chosen, _progress(0, d))

    if preset in ("crash-zoom-in", "dolly-in", "crash-zoom-out", "dolly-out"):
        amount = {"crash-zoom-in": 1.2, "crash-zoom-out": 1.2, "dolly-in": 0.5, "dolly-out": 0.5}[preset]
        top = 1 + amount * s
        if preset in ("crash-zoom-in", "dolly-in"):
            return Move(zoom=_lerp(1, top, whole))
        return Move(zoom=_lerp(top, 1, whole))

    if preset == "punch-in":
        top = 1 + 0.6 * s
        quick = ease_expr(chosen, _progress(0, d * 0.2))
        return Move(zoom=_lerp(1, top, quick))

    if preset in ("whip-pan-left", "whip-pan-right", "pan-left", "pan-right", "tilt-up", "tilt-down"):
        whip = preset.startswith("whip")
        zoom = 1 + (0.35 if whip else 0.25) * s
        travel = 0.5 * (1 - 1 / zoom)
        if whip:
            # mostly still, then a fast sweep through the middle of the clip
            e = ease_expr(chosen, _progress(d * 0.35, d * 0.65))
        else:
            e = whole
        left_to_right = preset in ("whip-pan-right", "pan-right")
        if preset in ("whip-pan-left", "whip-pan-right", "pan-left", "pan-right"):
            a, b = (0.5 - travel, 0.5 + travel) if left_to_right else (0.5 + travel, 0.5 - travel)
            return Move(zoom=_num(zoom), x=_lerp(a, b, e), blur=whip)
        a, b = (0.5 + travel, 0.5 - travel) if preset == "tilt-up" else (0.5 - travel, 0.5 + travel)
        return Move(zoom=_num(zoom), y=_lerp(a, b, e))

    if preset == "handheld":
        zoom = 1 + 0.12 * s
        amp = 0.025 * s
        x = f"(0.5+{_num(amp)}*(0.6*sin(2*PI*0.7*t)+0.3*sin(2*PI*1.9*t+1.3)+0.1*sin(2*PI*4.3*t+0.4)))"
        y = f"(0.5+{_num(amp)}*(0.6*sin(2*PI*0.9*t+2.1)+0.3*sin(2*PI*2.3*t+0.2)+0.1*sin(2*PI*3.7*t+1.1)))"
        rot = f"({_num(1.2 * s)}*(0.7*sin(2*PI*0.5*t+0.8)+0.3*sin(2*PI*1.7*t)))"
        return Move(zoom=_num(zoom), x=x, y=y, rotation=rot)

    if preset == "dutch-angle":
        angle = 15 * s
        return Move(rotation=_lerp(0, angle, whole))

    if preset == "fisheye":
        return Move(fisheye=_lerp(0, s, whole) if s else "0")

    if preset == "custom-path":
        return _custom(keyframes or [], chosen)

    raise ValueError(f"unknown preset {preset!r}")


def read_keyframes(value):
    """Check custom-path keyframes and return them as dicts with every field filled."""
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip() else []
        except json.JSONDecodeError:
            raise ValueError("keyframes must be a JSON list of camera positions")
    if isinstance(value, dict) and "keyframes" in value:
        value = value["keyframes"]
    if not isinstance(value, list):
        raise ValueError("keyframes must be a list of camera positions")
    if len(value) < 2:
        raise ValueError("custom-path needs at least two keyframes")
    if len(value) > MAX_KEYFRAMES:
        raise ValueError(f"custom-path takes at most {MAX_KEYFRAMES} keyframes")
    frames = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"keyframe {index + 1} must be an object with t, x, y, zoom and rotation")
        unknown = sorted(set(item) - {"t", "x", "y", "zoom", "rotation"})
        if unknown:
            raise ValueError(f"keyframe {index + 1} has unknown fields: {', '.join(unknown)}")
        if "t" not in item:
            raise ValueError(f"keyframe {index + 1} needs a time t in seconds")
        frame = {}
        for key, default, low, high in (("t", 0, 0, 86400), ("x", 0.5, 0, 1), ("y", 0.5, 0, 1),
                                        ("zoom", 1, 1, MAX_ZOOM), ("rotation", 0, -MAX_ROTATION, MAX_ROTATION)):
            raw = item.get(key, default)
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
                raise ValueError(f"keyframe {index + 1}: {key} must be a number")
            if not low <= raw <= high:
                raise ValueError(f"keyframe {index + 1}: {key} must be from {low:g} to {high:g}")
            frame[key] = float(raw)
        if frames and frame["t"] <= frames[-1]["t"]:
            raise ValueError("keyframe times must increase from one keyframe to the next")
        frames.append(frame)
    return frames


def _piecewise(frames, key, easing):
    """Expression that holds the first value, eases between keyframes, and holds the last."""
    expr = _num(frames[-1][key])
    for a, b in reversed(list(zip(frames, frames[1:]))):
        local = _progress(a["t"], b["t"])
        segment = _lerp(a[key], b[key], ease_expr(easing, local))
        expr = f"if(lt(t,{_num(b['t'])}),{segment},{expr})"
    if frames[0]["t"] > 0:
        expr = f"if(lt(t,{_num(frames[0]['t'])}),{_num(frames[0][key])},{expr})"
    return expr


def _custom(frames, easing):
    return Move(
        zoom=_piecewise(frames, "zoom", easing),
        x=_piecewise(frames, "x", easing),
        y=_piecewise(frames, "y", easing),
        rotation=_piecewise(frames, "rotation", easing),
    )


def cover_zoom(rotation_degrees, width, height):
    """The smallest zoom that keeps rotated corners outside the output picture."""
    a = math.radians(abs(rotation_degrees))
    if a == 0:
        return 1.0
    c, s = math.cos(a), math.sin(a)
    return max(c + s * height / width, c + s * width / height)


def fisheye_cover(amount):
    """Zoom that hides the empty corners a barrel fisheye leaves."""
    if amount <= 0:
        return 1.0
    k1, k2 = FISHEYE_K1 * amount, FISHEYE_K2 * amount
    # Radius is measured in half-diagonals. Keep the crop corners inside the
    # largest radius that lenscorrection maps inside the original canvas.
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if mid * (1 + k1 * mid * mid + k2 * mid ** 4) < 1:
            lo = mid
        else:
            hi = mid
    return 1 / max(lo, 1e-3) * 1.01
