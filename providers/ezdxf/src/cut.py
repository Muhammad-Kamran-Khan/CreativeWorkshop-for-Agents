"""Turn the shapes of a drawing into cuts: one line per edge, moved for the width of the beam, inner cuts first."""
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon

from artwork import area_of, join, polygons

MEET = 0.05             # millimetres between line ends that count as touching
WHITE = (255, 255, 255)
STURDY = 12             # times the length of its neighbour: a straight edge beside the short pieces of a curve


class Cut:
    def __init__(self, points, closed, layer):
        self.points, self.closed, self.layer = points, closed, layer     # a closed cut repeats its first point


def _layer(shape, color, mode):
    if mode == "single":
        return "cut"
    if mode == "group":
        return shape.names[0] if shape.names else "drawing"
    return "#{:02x}{:02x}{:02x}".format(*color)


def along_lines(shapes, mode, tolerance):
    """(cuts, {layer: colour}, how many dots were left out). A dot has no line that a machine could follow."""
    cuts, colors, dots = [], {}, 0
    for shape in shapes:
        layer = _layer(shape, shape.color, mode)
        for points, closed in shape.lines(tolerance):
            if len(points) < 2:
                dots += shape.element.get("stroke-linecap", "butt") != "butt"
                continue
            colors.setdefault(layer, shape.color)
            cuts.append(Cut(points, closed, layer))
    return cuts, colors, dots


def _clean(area, tolerance):
    """Without the slivers and pinholes that are left where two edges nearly meet."""
    def sturdy(ring):
        return not shapely.buffer(Polygon(ring), -tolerance / 2, quad_segs=1).is_empty
    return [Polygon(part.exterior, [hole for hole in part.interiors if sturdy(hole)])
            for part in polygons(area) if sturdy(part.exterior)]


def around_shapes(shapes, mode, tolerance):
    """(cuts, {layer: colour}, whether faint shapes were left out)

    Each layer gets the area where its colour can be seen. White shows the empty sheet, unless all of it is white.
    """
    painted = [(area, _layer(shape, color, mode), color, alpha) for shape in shapes
               for area, color, alpha in shape.areas(tolerance)]
    solid = [entry for entry in painted if entry[3] >= 0.5] or painted
    faint = len(solid) < len(painted)
    if any(color != WHITE for _, _, color, _ in solid):
        solid = [(area, None if color == WHITE else layer, color, alpha) for area, layer, color, alpha in solid]
    tree = shapely.STRtree([area for area, *_ in solid])
    layers, colors = {}, {}
    for index, (area, layer, color, _) in enumerate(solid):
        if layer is None:
            continue
        above = [solid[k][0] for k in sorted(tree.query(area, predicate="intersects")) if k > index and solid[k][1] != layer]
        colors.setdefault(layer, color)
        layers.setdefault(layer, []).append(area_of(area - join(above)) if above else area)
    cuts = []
    for layer, areas in layers.items():
        area = areas[0]
        if len(areas) > 1:              # shapes that share an edge can be a hair apart
            area = join([shapely.buffer(a, tolerance / 4, join_style="mitre") for a in areas])
            area = area_of(shapely.buffer(area, -tolerance / 4, join_style="mitre"))
        cuts += [Cut(np.array(ring.coords), True, layer) for part in _clean(area, tolerance)
                 for ring in (part.exterior, *part.interiors)]
    return cuts, colors, faint


def _length(points):
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def connect(cuts):
    """Join lines whose ends meet, so that four lines around a square become one closed cut."""
    done, loose = [], {}
    for cut in cuts:
        cut.points = _tidy(cut.points, cut.closed)
        if cut.closed and len(cut.points) == 3:         # there and back again is a plain line
            cut.points, cut.closed = cut.points[:2], False
        if len(cut.points) < 2:
            continue
        if not cut.closed and np.linalg.norm(cut.points[0] - cut.points[-1]) <= MEET < _length(cut.points) / 3:
            cut.points[-1] = cut.points[0]
            cut.closed = True
        if cut.closed:
            done.append(cut)
        else:
            loose.setdefault(cut.layer, []).append(cut)
    for layer, group in loose.items():
        ends = np.array([p for cut in group for p in (cut.points[0], cut.points[-1])])
        spots = shapely.points(ends)
        near = shapely.STRtree(spots).query(spots, predicate="dwithin", distance=MEET)
        place = np.arange(len(ends))
        np.minimum.at(place, near[0], near[1])
        place = place[place]
        used, lines = np.bincount(place), []
        for index, cut in enumerate(group):
            first, last = place[2 * index:2 * index + 2]
            if first == last:               # a dot, or a scrap in the gap between two other lines
                if used[first] == 2:
                    done.append(cut)
                continue
            cut.points[0], cut.points[-1] = ends[first], ends[last]
            lines.append(LineString(cut.points))
        for line in shapely.get_parts(shapely.line_merge(shapely.multilinestrings(lines))) if lines else []:
            done.append(Cut(np.array(line.coords), line.is_closed, layer))
    return done


def drop_repeats(cuts, tolerance):
    """(cuts without second copies, how many there were). Cutting a line twice burns its edge."""
    if not cuts:
        return cuts, 0
    lines = [LineString(cut.points) for cut in cuts]
    boxes = shapely.bounds(lines)
    centers = shapely.points((boxes[:, :2] + boxes[:, 2:]) / 2)
    first, second = shapely.STRtree(centers).query(centers, predicate="dwithin", distance=tolerance)
    gone = set()
    for a, b in sorted(zip(first.tolist(), second.tolist())):
        if (a < b and a not in gone and b not in gone and cuts[a].layer == cuts[b].layer
                and cuts[a].closed == cuts[b].closed and np.abs(boxes[a] - boxes[b]).max() <= tolerance
                and shapely.hausdorff_distance(lines[a], lines[b], densify=0.25) <= tolerance):
            gone.add(b)
    return [cut for index, cut in enumerate(cuts) if index not in gone], len(gone)


def _depths(cuts):
    """How many closed cuts lie around each cut."""
    rings = [index for index, cut in enumerate(cuts) if cut.closed]
    depth = np.zeros(len(cuts), dtype=int)
    if rings:
        outer = [shapely.make_valid(Polygon(cuts[index].points)) for index in rings]
        size = shapely.area(outer)
        inner = [LineString(cut.points) for cut in cuts]
        own = {index: size[place] for place, index in enumerate(rings)}
        for place, index in zip(*shapely.STRtree(inner).query(outer, predicate="covers")):
            if index != rings[place] and own.get(index, 0) < size[place] * (1 - 1e-9):
                depth[index] += 1
    return depth


def widen(cuts, kerf):
    """(moved cuts, names of what could not be moved). A cut inside another one is the edge of a hole."""
    moved, lost, crossed = [], 0, 0
    radius = kerf / 2
    for cut, depth in zip(cuts, _depths(cuts)):
        ring = Polygon(cut.points) if cut.closed else None
        if ring is None:
            moved.append(cut)
        elif not ring.is_valid:
            crossed += 1
            moved.append(cut)
        else:
            grown = shapely.buffer(ring, radius if depth % 2 == 0 else -radius, join_style="mitre", mitre_limit=2)
            parts = polygons(grown)
            lost += not parts
            moved += [Cut(np.array(part.exterior.coords), True, cut.layer) for part in parts]
    notes = []
    if lost:
        notes.append(f"{lost} {'hole is' if lost == 1 else 'holes are'} narrower than the kerf and left out")
    if crossed:
        notes.append(f"{crossed} {'line that crosses itself was' if crossed == 1 else 'lines that cross themselves were'}"
                     " not moved for the kerf")
    return moved, notes


def ordered(cuts):
    """Inside before outside: once its outline is cut, a part can shift."""
    depth = _depths(cuts)
    return [cuts[index] for index in np.argsort(-depth, kind="stable")]


# Fitting arcs

def _circle(a, b, c):
    """(centre, radius) through three points, or None when they are in line."""
    p, q = b - a, c - a
    cross = 2 * (p[0] * q[1] - p[1] * q[0])
    if abs(cross) < 1e-12 * max(p @ p, q @ q):
        return None
    pp, qq = p @ p, q @ q
    center = np.array([q[1] * pp - p[1] * qq, p[0] * qq - q[0] * pp]) / cross
    return a + center, math.hypot(*center)


def _line_fits(points, tolerance):
    chord = points[-1] - points[0]
    length = math.hypot(*chord)
    if length == 0:
        return False
    chord = chord / length
    offset = points - points[0]
    along = offset @ chord
    return (np.abs(offset[:, 0] * chord[1] - offset[:, 1] * chord[0]).max() <= tolerance
            and np.diff(along).min() >= -tolerance)


def _arc(points, tolerance):
    """The bulge of an arc that follows the points and the straight pieces between them, or None."""
    circle = _circle(points[0], points[len(points) // 2], points[-1])
    if circle is None:
        return None
    center, radius = circle
    spokes = points - center
    middles = (spokes[1:] + spokes[:-1]) / 2
    if (np.abs(np.hypot(*spokes.T) - radius).max() > tolerance
            or np.abs(np.hypot(*middles.T) - radius).max() > tolerance):
        return None
    turns = np.arctan2(spokes[:-1, 0] * spokes[1:, 1] - spokes[:-1, 1] * spokes[1:, 0],
                       (spokes[:-1] * spokes[1:]).sum(axis=1))
    sweep = turns.sum()
    if abs(sweep) > math.pi * 1.001 or (turns * np.sign(sweep)).min() < -tolerance / radius:
        return None
    return math.tan(sweep / 4)


def _reach(points, start, fits):
    """The farthest point that one piece from start can end at, found by doubling and halving the stride."""
    last = len(points) - 1
    good, stride = start + 1, 2
    while start + stride <= last and fits(points[start:start + stride + 1]):
        good, stride = start + stride, stride * 2
    bad = min(start + stride, last + 1)
    while bad - good > 1:
        middle = (good + bad) // 2
        if fits(points[start:middle + 1]):
            good = middle
        else:
            bad = middle
    return good


def _corners(points, closed):
    """Where a piece has to end: at sharp corners and where a curve runs into a straight edge."""
    legs = np.diff(points, axis=0)
    size = np.hypot(*legs.T)
    if closed:
        legs, size = np.vstack([legs[-1:], legs]), np.append(size[-1], size)
    a, b = legs[:-1], legs[1:]
    turn = np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1)))
    ratio = np.maximum(size[:-1], size[1:]) / np.minimum(size[:-1], size[1:])
    sharp = (turn > 0.5) | (ratio > STURDY)
    return np.flatnonzero(sharp) if closed else np.flatnonzero(sharp) + 1


def _tidy(points, closed):
    """Without repeated points and points in the middle of a straight edge."""
    points = points[np.append(True, np.hypot(*np.diff(points, axis=0).T) > 1e-7)]
    if len(points) < 3:
        return points
    if closed:
        points = points[:-1] if np.hypot(*(points[0] - points[-1])) <= 1e-7 else points
        before, after = points - np.roll(points, 1, axis=0), np.roll(points, -1, axis=0) - points
    else:
        before, after = np.diff(points, axis=0)[:-1], np.diff(points, axis=0)[1:]
    bends = np.abs(np.arctan2(before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0], (before * after).sum(axis=1))) > 1e-5
    if closed:
        points = points[bends]
        return np.vstack([points, points[:1]])
    return points[np.concatenate([[True], bends, [True]])]


def fit(points, closed, tolerance, arcs=True):
    """The cut in as few pieces as the tolerance allows: ("circle", centre, radius) or ("line", [(x, y, bulge)])."""
    points = _tidy(points, closed)
    if len(points) < (4 if closed else 2):
        return None
    if arcs and closed and len(points) > 8:
        ring = points[:-1]
        system = np.column_stack([2 * ring, np.ones(len(ring))])
        x, y, rest = np.linalg.lstsq(system, (ring ** 2).sum(axis=1), rcond=None)[0]
        center, radius = np.array([x, y]), math.sqrt(max(rest + x * x + y * y, 0))
        around = np.vstack([ring, (points[1:] + points[:-1]) / 2]) - center
        turns = np.arctan2(*(np.roll(ring - center, -1, axis=0).T[::-1])) - np.arctan2(*((ring - center).T[::-1]))
        once = abs(abs(((turns + math.pi) % (2 * math.pi) - math.pi).sum()) - 2 * math.pi) < 0.01
        if once and np.abs(np.hypot(*around.T) - radius).max() <= tolerance:
            return "circle", center, radius
    corners = _corners(points, closed)
    if closed:
        if len(corners):                # start at a corner, or a piece would have to end in the middle of a curve
            start = corners[0]
            points = np.vstack([points[start:-1], points[:start + 1]])
            corners = corners - start
    stops = sorted({0, *(int(c) for c in corners), len(points) - 1})
    vertices = []
    for first, last in zip(stops, stops[1:]):
        at, run = 0, points[first:last + 1]
        while at < len(run) - 1:
            line = _reach(run, at, lambda part: _line_fits(part, tolerance))
            arc = _reach(run, at, lambda part: _arc(part, tolerance) is not None) if arcs else at
            bulge = _arc(run[at:arc + 1], tolerance) if arc > line else None
            vertices.append((*run[at], bulge or 0.0))
            at = arc if bulge else line
    if not closed:
        vertices.append((*points[-1], 0.0))
    return "line", vertices
