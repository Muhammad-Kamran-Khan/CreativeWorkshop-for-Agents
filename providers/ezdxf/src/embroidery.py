"""Turn a drawing into files for an embroidery machine: colours in sewing order, their stitches, and a preview."""
import csv
import io
import math
import os
import zipfile

import numpy as np
import pystitch
import shapely
from shapely.geometry import LineString

import artwork
import stitch
from artwork import area_of, join, polygons

FORMATS = ("dst", "pes", "jef", "exp", "vp3")
SMALLEST = 0.4              # square millimetres; less is a dot of thread
SLIT = 1.2                  # the pull does not close gaps up to this wide, or small letters would run together
UNDER = 1.0                 # how far a colour runs on below the one on top of it
PREVIEW = 0.45              # thread spreads a little on fabric
NEAR = 1.5                  # millimetres between two shapes that need no cut of the thread
MOST_STITCHES = 200000
NOTHING = "this SVG shows no shapes that are large enough to sew"


def _apart(a, b):
    """How different two colours look (the 'redmean' distance, 0 to about 765)."""
    (r, g, b1), (r2, g2, b2) = a, b
    mean, dr, dg, db = (r + r2) / 2, r - r2, g - g2, b1 - b2
    return math.sqrt((2 + mean / 256) * dr * dr + 4 * dg * dg + (2 + (255 - mean) / 256) * db * db)


def _threads(painted, most):
    """{colour: thread colour}. The closest two are joined, smaller into larger, until few enough are left."""
    sizes = {}
    for area, color in painted:
        sizes[color] = sizes.get(color, 0) + area.area
    # a drawing with thousands of shades would take very long pair by pair
    for step in (8, 16, 32, 64):
        if len(sizes) <= 200:
            break
        painted_as = {}
        for color, size in sizes.items():
            painted_as.setdefault(tuple(c // step for c in color), []).append((size, color))
        sizes = {max(group)[1]: sum(size for size, _ in group) for group in painted_as.values()}
    while len(sizes) > 1:
        colors = sorted(sizes)
        gap, a, b = min((_apart(a, b), a, b) for i, a in enumerate(colors) for b in colors[i + 1:])
        if len(sizes) <= most and gap > 20:
            break
        small, large = sorted((a, b), key=lambda c: (sizes[c], c))
        sizes[large] += sizes.pop(small)
    return {color: min(sizes, key=lambda c: (_apart(c, color), c)) for _, color in painted}


def _blocks(shapes, page, settings, fine):
    """[(colour, area)] in sewing order, and what to tell the person. Each area is what can be seen of a colour."""
    painted, notes, faint = [], [], False
    for shape in shapes:
        for area, color, alpha in shape.areas(fine):
            if alpha < 0.5:
                faint = True
            else:
                painted.append((area, color))
    if faint:
        notes.append("Shapes that are mostly see-through were left out")
    if settings.get("background", "skip") == "skip" and len(painted) > 1:
        sheet = shapely.box(0, 0, *page)
        while len(painted) > 1 and painted[0][0].area > 0 and (sheet - painted[0][0]).area < 0.005 * sheet.area:
            painted.pop(0)
            notes.append("The plain background was left out. Set background to sew to keep it")
    if not painted:
        return [], notes
    # Choose threads by visible area. A hidden shape must not add a border or displace a visible colour.
    tree = shapely.STRtree([area for area, _ in painted])
    visible, layers = [], []
    for i, (area, color) in enumerate(painted):
        above = [painted[j][0] for j in tree.query(area, predicate="intersects") if j > i]
        exposed = area_of(area - join(above)) if above else area
        if not exposed.is_empty and exposed.area > 0:
            visible.append((exposed, color))
            layers.append((area, color))
    if not visible:
        return [], notes
    names = _threads(visible, int(settings.get("max_colors", 12)))
    if len(set(names.values())) < len({color for _, color in layers}):
        notes.append(f"Similar colours were joined: {len({c for _, c in layers})} became {len(set(names.values()))}")
    painted = [(area, names[color]) for area, color in layers]
    # take away what later colours hide, but let a little run on below them so that no fabric shows between
    tree = shapely.STRtree([area for area, _ in painted])
    below = [shapely.buffer(area, -UNDER) for area, _ in painted]
    blocks = []
    for index, (area, color) in enumerate(painted):
        above = [below[k] for k in sorted(tree.query(area, predicate="intersects"))
                 if k > index and painted[k][1] != color and not below[k].is_empty]
        area = area_of(area - join(above)) if above else area
        if area.is_empty:
            continue
        for back in range(len(blocks) - 1, -1, -1):     # sew one colour in one go where nothing lies in between
            if blocks[back][0] == color:
                blocks[back][1].append(area)
                break
            if any(area.intersects(other) for other in blocks[back][1]):
                blocks.append((color, [area]))
                break
        else:
            blocks.append((color, [area]))
    return [(color, join([shapely.buffer(a, fine) for a in areas])) for color, areas in blocks], notes


def _closed(area, reach):
    return shapely.buffer(shapely.buffer(area, reach), -reach - 0.02)


def _sew_block(area, here, spacing, angle, pull, underlay):
    """(needle paths, how many details are too small)"""
    area = shapely.simplify(area, 0.02)
    # Judge hairlines before compensating for pull. They need a running stitch down the middle.
    if shapely.buffer(area, -stitch.THREAD / 2).is_empty:
        pull = 0
    slits = [s for s in polygons(_closed(area, SLIT / 2) - area) if s.area > 0.4]
    area = area_of(shapely.buffer(area, pull, join_style="mitre", mitre_limit=2) - join([shapely.buffer(s, 0.2) for s in slits]))
    parts = polygons(area)
    large = [p for p in parts if p.area >= SMALLEST + pull * p.length / 2]
    left, paths = dict(enumerate(large)), []
    while left:
        spot = shapely.Point(here)
        k = min(left, key=lambda k: (round(left[k].distance(spot), 3), k))
        part = left.pop(k)
        for path in stitch.sew(part, spacing, angle, here, underlay):
            # Only join paths when the new stitch is entirely inside the same shape.
            if paths and np.linalg.norm(here - path[0]) <= NEAR and part.covers(LineString([here, path[0]])):
                paths[-1] = np.vstack([paths[-1], path])
            else:
                paths.append(path)
            here = path[-1]
    return paths, len(parts) - len(large)


def _knot(first, second):
    """Three short stitches on the spot that keep a thread end from coming loose."""
    way = second - first
    size = np.linalg.norm(way)
    way = way / size * min(size, 0.7) if size > 0 else np.array([0.7, 0])
    return [first, first + way, first, first + way]


def _pattern(sewn, name):
    """The needle paths as machine commands, with the middle of the design at zero."""
    pattern = pystitch.EmbPattern()
    pattern.metadata("name", name)
    points = np.vstack([p for _, paths in sewn for p in paths])
    middle = (points.min(axis=0) + points.max(axis=0)) / 2
    rounded = []
    count = 0
    for index, (color, paths) in enumerate(sewn):
        pattern.add_thread(pystitch.EmbThread("#{:02x}{:02x}{:02x}".format(*color)))
        if index:
            pattern.trim()
            pattern.color_change()
        stitches = []
        for k, path in enumerate(paths):
            if k:
                pattern.trim()
            needle = np.vstack([_knot(path[0], path[1]), path[1:], _knot(path[-1], path[-2])[1:]])
            count += len(needle)
            if count > MOST_STITCHES:
                raise ValueError("this design needs more than 200,000 stitches. Make it smaller or increase row spacing")
            commands = np.rint((needle - middle) * 10).astype(int)
            pattern.move_abs(*map(int, commands[0]))
            for x, y in commands:
                pattern.stitch_abs(int(x), int(y))
            stitches.append(commands / 10)
        rounded.append((color, stitches))
    pattern.end()
    return pattern, rounded


def _preview(sewn):
    """The stitches as an SVG. Threads look lighter or darker by the way they lie, as they do in light."""
    points = np.vstack([p for _, paths in sewn for p in paths])
    low, size = points.min(axis=0) - 3, np.ptp(points, axis=0) + 6
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size[0]:.1f}mm" height="{size[1]:.1f}mm" '
           f'viewBox="{low[0]:.1f} {low[1]:.1f} {size[0]:.1f} {size[1]:.1f}">',
           f'<rect x="{low[0]:.1f}" y="{low[1]:.1f}" width="{size[0]:.1f}" height="{size[1]:.1f}" fill="#e9e6df"/>',
           f'<g fill="none" stroke-width="{PREVIEW}" stroke-linecap="round" stroke-linejoin="round">']
    for color, paths in sewn:
        for path in paths:
            ways = np.diff(path, axis=0)
            shine = np.round(np.abs(np.sin(np.arctan2(ways[:, 1], ways[:, 0]) - math.pi / 4)) * 4).astype(int)
            shine = shine * 2 + np.arange(len(shine)) % 2       # neighbours differ, so single threads can be seen
            starts = np.append(0, np.flatnonzero(np.diff(shine)) + 1)
            for a, b in zip(starts, np.append(starts[1:], len(ways))):
                light = 0.8 + 0.028 * shine[a]
                shade = [int(min(c * light, 255)) for c in color]
                line = " ".join(f"{x:.1f},{y:.1f}" for x, y in path[a:b + 1])
                out.append('<polyline stroke="#{:02x}{:02x}{:02x}" points="{}"/>'.format(*shade, line))
    return "\n".join([*out, "</g></svg>"])


def _thread_list(sewn):
    rows, text = [], io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["order", "color", "stitches", "thread_m"])
    for index, (color, paths) in enumerate(sewn, 1):
        length = sum(stitch._length(p) for p in paths)
        row = {"color": "#{:02x}{:02x}{:02x}".format(*color), "stitches": sum(len(p) for p in paths),
               "thread_m": round(length * 1.3 / 1000, 1)}       # the thread also goes through the fabric
        rows.append(row)
        writer.writerow([index, *row.values()])
    return rows, text.getvalue()


def convert(inp, s, out_dir):
    root, wanted = artwork.simplify(inp, out_dir), float(s.get("width", 0))
    fine, scale = 0.02, artwork.MM
    for _ in range(3):
        drawing = artwork.Drawing(root, {}, scale, fine)
        blocks, notes = _blocks(drawing.shapes, drawing.page, s, fine)
        if not blocks:
            raise ValueError(NOTHING + "".join(f". {n}" for n in drawing.notes + notes))
        low_x, low_y, high_x, high_y = shapely.union_all([shapely.box(*area.bounds) for _, area in blocks]).bounds
        if not wanted or abs(wanted / (high_x - low_x) - 1) < 1e-3:
            break
        scale *= wanted / (high_x - low_x)
    notes = drawing.notes + notes
    if max(high_x - low_x, high_y - low_y) > 1000:
        raise ValueError(f"this design is {high_x - low_x:.0f} x {high_y - low_y:.0f} mm, too large for a machine. Set a smaller width")
    spacing, pull = float(s.get("density", 0.4)), float(s.get("pull", 0.2))
    if sum(area.area for _, area in blocks) / spacing / 2 > MOST_STITCHES:
        raise ValueError("this design needs more than 200,000 stitches. Make it smaller or raise density")
    here, sewn, small = (low_x, low_y), [], 0
    for color, area in blocks:
        paths, lost = _sew_block(area, here, spacing, -math.radians(float(s.get("angle", 45))), pull, s.get("underlay", True))
        small += lost
        if paths:
            here = paths[-1][-1]
            sewn.append((color, paths))
    if not sewn:
        raise ValueError(NOTHING + ". Set a larger width")
    if small:
        notes.append(f"{small} {'detail is' if small == 1 else 'details are'} too small to sew at this size and left out")

    if s.get("format", "all") in ("all", "vp3") and len(sewn) > 255:
        raise ValueError("VP3 supports up to 255 colour blocks. Simplify the drawing or choose another format")
    pattern, sewn = _pattern(sewn, "design")
    points = np.vstack([p for _, paths in sewn for p in paths])
    size = np.ptp(points, axis=0)
    if max(size) > 100:
        notes.append("Larger than the common 100 x 100 mm hoop. Check that it fits your machine")
    threads, listing = _thread_list(sewn)
    chosen = FORMATS if s.get("format", "all") == "all" else (s["format"],)
    path = os.path.join(out_dir, "embroidery.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        def add(name, data):
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, data)
        for kind in chosen:
            made = os.path.join(out_dir, f"design.{kind}")
            options = {"date": "20000101000000"}  # the same drawing gives the same file
            if kind == "jef":
                options["trims"] = True
            pystitch.write(pattern, made, options)
            with open(made, "rb") as f:
                add(f"design.{kind}", f.read())
            os.remove(made)
        add("preview.svg", _preview(sewn))
        add("threads.csv", listing)
    props = {"width_mm": round(float(size[0]), 1), "height_mm": round(float(size[1]), 1),
             "stitches": pattern.count_stitch_commands(pystitch.STITCH),
             "trims": pattern.count_stitch_commands(pystitch.TRIM),
             "colors": threads, "files": [f"design.{k}" for k in chosen],
             "format": "zip", "bytes": os.path.getsize(path)}
    if notes:
        props["warnings"] = notes
    return {"archive": {"path": path, "format": "zip", "props": props}}
