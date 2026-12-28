"""Plan the stitches that fill an area with thread. Millimetres, y down.

A slim area is sewn as satin: the needle swings from edge to edge along the middle line of the shape. A wide one is
filled with rows of short stitches. Both lie on a few loose stitches, the underlay, that hold the fabric still.
"""
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from artwork import polygons

THREAD = 0.4                # width of common embroidery thread
WIDEST_SATIN = 7.0          # longer loose threads catch on things
THINNEST_SATIN = 0.8
LONGEST = 8.0
ROW_STITCH = 4.0
RUN_STITCH = 2.0
STAGGER = (0.0, 0.5, 0.25, 0.75)        # so that needle holes of neighbouring rows make no visible line
FINEST = 0.05               # sampling of middle lines


def _length(points):
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def _along(points, spots):
    """The places at the given distances along a line."""
    at = np.append(0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1)))
    return np.column_stack([np.interp(spots, at, points[:, k]) for k in (0, 1)])


def _evenly(points, step):
    length = _length(points)
    return _along(points, np.linspace(0, length, max(math.ceil(length / step), 1) + 1))


def _smooth(points, reach):
    """Round off a line sampled every FINEST. The ends stay where they are."""
    n = min(int(reach / FINEST), (len(points) - 1) // 2)
    if n < 1:
        return points
    weights = np.hanning(2 * n + 3)[1:-1]
    before, after = 2 * points[0] - points[n:0:-1], 2 * points[-1] - points[-2:-n - 2:-1]
    padded = np.vstack([before, points, after])
    return np.column_stack([np.convolve(padded[:, k], weights / weights.sum(), "valid") for k in (0, 1)])


# the middle line of a shape

def _skeleton(area, radius):
    """{node: {neighbour nodes}} and the place of each node: every point that is equally far from two edges."""
    edge = shapely.segmentize(area.boundary, min(max(radius / 4, 0.08), 0.4))
    lines = shapely.get_parts(shapely.voronoi_polygons(edge, only_edges=True))
    pairs = np.concatenate([np.stack([c[:-1], c[1:]], axis=1) for c in map(shapely.get_coordinates, lines)])
    pairs = pairs[shapely.contains_properly(area, shapely.linestrings(pairs))]
    places, ids = np.unique(np.round(pairs.reshape(-1, 2), 4), axis=0, return_inverse=True)
    graph = {}
    for a, b in ids.reshape(-1, 2).tolist():
        if a != b:
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set()).add(a)
    return graph, places


def _branches(graph):
    """Paths of nodes between tips and forks. A ring without any fork is cut open at one node."""
    ends = [n for n, near in graph.items() if len(near) != 2]
    found, used = [], set()
    seen = set()

    def follow(start, step):
        path = [start, step]
        while len(graph[path[-1]]) == 2 and path[-1] != start:
            a, b = graph[path[-1]]
            path.append(b if a == path[-2] else a)
        return path

    for node in ends:
        for step in sorted(graph[node]):
            if (node, step) not in used:
                path = follow(node, step)
                used |= {(path[0], path[1]), (path[-1], path[-2])}
                seen.update(path)
                found.append(path)
    for node in sorted(graph):
        if node not in seen and graph[node]:
            path = follow(node, min(graph[node]))
            seen.update(path)
            found.append(path)
    return found


def _prune(graph, places, room):
    """Take off the little branches that run into the corners of a shape. Its real arms stay."""
    while True:
        branches = _branches(graph)
        if len(branches) < 2:
            return branches
        spurs = []
        for path in branches:
            if (len(graph[path[0]]) == 1) != (len(graph[path[-1]]) == 1):
                tip, fork = (path[0], path[-1]) if len(graph[path[0]]) == 1 else (path[-1], path[0])
                beyond = _length(places[path]) + room[tip] - room[fork]
                if beyond < 0.6 * room[fork]:
                    spurs.append((beyond / room[fork], path if path[0] == tip else path[::-1]))
        if not spurs:
            return branches
        done = set()
        for _, path in sorted(spurs):
            if path[-1] in done:            # its fork has changed: look again
                continue
            done.add(path[-1])
            for a, b in zip(path, path[1:]):
                graph[a].discard(b)
                graph[b].discard(a)
            for node in path[:-1]:
                graph.pop(node, None)


def _lengthen(points, area, reach):
    """Carry the start of a middle line on to the edge of the shape."""
    back = _along(points, [min(reach, _length(points))])[0]
    way = points[0] - back
    size = np.linalg.norm(way)
    if size < 1e-6:
        return points
    ray = LineString([points[0], points[0] + way / size * 3 * reach]) & area
    part = next((p for p in shapely.get_parts(ray) if p.distance(Point(points[0])) < 1e-6 and p.length > FINEST), None)
    if part is None:
        return points
    tip = max(np.array(part.coords), key=lambda p: np.linalg.norm(p - points[0]))
    return np.vstack([tip + (points[0] - tip) * min(0.1 / part.length, 1), points])


def _swings(line, area, spacing):
    """Needle places from edge to edge along a middle line, and how wide the shape is there."""
    line = _evenly(line, FINEST)
    room = shapely.distance(area.boundary, shapely.points(line))
    typical = float(np.median(room))
    line = _evenly(_smooth(line, 0.7 * typical), FINEST)
    room = np.maximum(shapely.distance(area.boundary, shapely.points(line)), 0.05)
    way = np.gradient(line, axis=0)
    way = _smooth(way, 0.7 * typical) if len(way) > 2 else way
    way /= np.maximum(np.linalg.norm(way, axis=1), 1e-9)[:, None]
    side = np.column_stack([-way[:, 1], way[:, 0]])
    reach = np.minimum(1.6 * np.maximum(room, 0.6 * typical), WIDEST_SATIN)[:, None]
    edges = []
    for sign in (1, -1):
        rays = shapely.linestrings(np.stack([line, line + sign * side * reach], axis=1))
        hits = shapely.intersection(rays, area.boundary)
        gone = shapely.distance(hits, shapely.points(line))         # the first edge that the ray meets
        far = np.where(np.isnan(gone), reach[:, 0], gone)
        edges.append(line + sign * side * np.maximum(far, THINNEST_SATIN / 2)[:, None])
    left, right = edges
    # step along so that the thread lies closely on the outer side of a bend
    steps = np.maximum(np.linalg.norm(np.diff(left, axis=0), axis=1), np.linalg.norm(np.diff(right, axis=0), axis=1))
    steps = np.minimum(steps, 4 * FINEST)
    at = np.append(0, np.cumsum(steps))
    spots = np.linspace(0, at[-1], max(math.ceil(at[-1] / (spacing / 2)), 1) + 1)
    where = np.interp(spots, at, np.arange(len(line)))
    left, right, middle = (np.column_stack([np.interp(where, np.arange(len(line)), p[:, k]) for k in (0, 1)])
                           for p in (left, right, line))
    return left, right, middle


def _satin(left, right, middle):
    """The needle path. On the inner side of a tight bend every other stitch stops short, or the thread piles up."""
    points = np.where((np.arange(len(left)) % 2 == 0)[:, None], left, right)
    for first, rail in ((0, left), (1, right)):
        own = rail[first::2]
        gaps = np.linalg.norm(np.diff(own, axis=0), axis=1)
        tight = np.append(False, gaps < 0.15) & (np.arange(len(own)) % 2 == 1)
        points[first::2][tight] += (middle[first::2] - own)[tight] * 0.35
    return points


def satin(area, spacing, underlay=True):
    """One needle path that covers a slim shape without a break, or None if it has no useful middle line.

    It walks out along each arm of the shape with loose stitches and comes back over them with satin.
    """
    radius = float(shapely.maximum_inscribed_circle(area, tolerance=0.05).length)
    if radius > WIDEST_SATIN / 2:
        return None
    graph, places = _skeleton(area, radius)
    if not graph:
        return None
    room = dict(zip(graph, shapely.distance(area.boundary, shapely.points(places[list(graph)]))))
    branches = _prune(graph, places, room)
    if not branches or sum(_length(places[b]) for b in branches) < 1.2 * radius:
        return None
    arms, joints = [], {}
    for path in branches:
        line = places[path]
        for flip in (False, True):
            line, node, near = (line[::-1], path[-1], path[-2]) if flip else (line, path[0], path[1])
            degree = len(graph[node])
            if degree == 1:
                line = _lengthen(line, area, radius)
            elif degree > 2 and path[0] != path[-1]:
                straight = _opposite(graph, places, node, near, room[node])
                if not straight:            # a side arm starts where the main one has covered the fabric
                    length = _length(line)
                    start = min(0.6 * room[node], 0.4 * length)
                    line = _along(line, np.linspace(start, length, max(int(length / FINEST), 2)))
            if flip:
                line = line[::-1]
        swings = _swings(line, area, spacing)
        joints.setdefault(path[0], []).append((len(arms), False))
        joints.setdefault(path[-1], []).append((len(arms), True))
        arms.append((path, swings))
    tips = [n for n in joints if len(joints[n]) == 1] or list(joints)
    start = min(tips, key=lambda n: tuple(places[n]))
    sewn, points = set(), [places[start][None]]
    todo = [(start, iter(joints[start]), None)]
    while todo:                             # depth first, without recursion
        node, arms_here, cover = todo[-1]
        for index, flip in arms_here:
            if index in sewn:
                continue
            sewn.add(index)
            path, swings = arms[index]
            left, right, middle = (s[::-1] for s in swings) if flip else swings
            half = float(np.median(np.linalg.norm(left - right, axis=1))) / 2
            hair = half <= THINNEST_SATIN / 2 + 1e-6
            points.append(_way_out(left, right, middle, half) if underlay and not hair else _evenly(middle, RUN_STITCH))
            back = _evenly(middle, RUN_STITCH)[::-1] if hair else _satin(left[::-1], right[::-1], middle[::-1])
            far = path[0] if flip else path[-1]
            if far == node:                 # a ring
                points.append(back)
                continue
            todo.append((far, iter(joints[far]), back))
            break
        else:
            todo.pop()
            if cover is not None:
                points.append(cover)
    return np.vstack(points)


def _opposite(graph, places, node, near, reach):
    """Whether an arm runs straight on through a fork."""
    def way(step):
        path = [node, step]
        while len(graph[path[-1]]) == 2 and _length(places[path]) < reach:
            a, b = graph[path[-1]]
            path.append(b if a == path[-2] else a)
        d = places[path[-1]] - places[node]
        return d / max(np.linalg.norm(d), 1e-9)
    ways = {step: way(step) for step in sorted(graph[node])}
    pairs = [(float(ways[a] @ ways[b]), a, b) for a in ways for b in ways if a < b]
    return near in min(pairs)[1:]


def _way_out(left, right, middle, half):
    """The underlay of an arm: a plain line, or a loose zigzag below a wide satin."""
    if half < 1.2:
        return _evenly(middle, RUN_STITCH)
    count = max(int(_length(middle) / 1.2), 2)
    pick = np.linspace(0, len(middle) - 1, count).astype(int)
    edge = np.where((np.arange(count) % 2 == 0)[:, None], left[pick], right[pick])
    return middle[pick] + (edge - middle[pick]) * 0.6


# rows

def _turn(points, angle):
    c, s = math.cos(angle), math.sin(angle)
    return points @ np.array([[c, s], [-s, c]])


def _sections(area, spacing):
    """[[(row, left, right)]]: blocks of rows that can be sewn to and fro without a gap."""
    low_x, low_y, high_x, high_y = area.bounds
    rows = np.arange(math.ceil(low_y / spacing), math.floor(high_y / spacing) + 1)
    if not len(rows):
        rows = np.array([(low_y + high_y) / 2 / spacing])
    lines = shapely.linestrings([[(low_x - 1, r * spacing), (high_x + 1, r * spacing)] for r in rows])
    roomy = shapely.buffer(area, 0.3)
    shapely.prepare(roomy)

    def near(a, b):
        """Whether the thread can turn round at both ends of two rows without crossing open fabric."""
        return all(abs(a[k] - b[k]) < 2 or roomy.covers(LineString([(a[k], a[0] * spacing), (b[k], b[0] * spacing)]))
                   for k in (1, 2))

    open_blocks, blocks = [], []
    for row, found in zip(rows, shapely.intersection(lines, area)):
        spans = sorted((p.bounds[0], p.bounds[2]) for p in shapely.get_parts(found)
                       if p.geom_type == "LineString" and p.length > 0.2)
        meets = [[k for k, block in enumerate(open_blocks) if block[-1][1] < right and block[-1][2] > left]
                 for left, right in spans]
        shared = [k for m in meets for k in m]
        now = []
        for (left, right), m in zip(spans, meets):
            block = open_blocks[m[0]] if len(m) == 1 and shared.count(m[0]) == 1 else None
            if block is None or not near(block[-1], (row, left, right)):
                block = []
                blocks.append(block)
            block.append((row, left, right))
            now.append(block)
        open_blocks = now
    return blocks


def _sew_block(block, spacing, longest, upward, leftward):
    points = []
    for row, left, right in reversed(block) if upward else block:
        shift = STAGGER[int(row) % 4] * longest
        inner = np.arange(math.ceil((left + 0.8 - shift) / longest), math.floor((right - 0.8 - shift) / longest) + 1)
        xs = [left, *(inner * longest + shift), right]
        line = [(x, row * spacing) for x in (reversed(xs) if leftward else xs)]
        if points and math.dist(points[-1], line[0]) > RUN_STITCH:          # turning round along a flat edge
            points += _evenly(np.array([points[-1], line[0]]), RUN_STITCH)[1:-1].tolist()
        points += line
        leftward = not leftward
    return np.array(points)


def rows(area, spacing, angle, longest=ROW_STITCH, start=None, hidden=False):
    """Needle paths that cover an area with parallel rows, and where they begin.

    Between two blocks the thread runs on inside the area where later rows will cover it. Elsewhere it is cut.
    hidden is for underlay, which is covered anyway.
    """
    area = shapely.transform(area, lambda p: _turn(p, -angle))
    blocks = _sections(area, spacing)
    shapely.prepare(area)
    shapes = [shapely.convex_hull(shapely.multipoints([(x, r * spacing) for r, a, b in block for x in (a, b)]))
              for block in blocks]
    here = _turn(np.asarray(start, dtype=float)[None], -angle)[0] if start is not None else np.array(area.bounds[:2])
    paths, left = [], set(range(len(blocks)))
    sewn = []
    while left:
        best = None
        for k in left:
            for upward in (False, True):
                row, a, b = blocks[k][-1 if upward else 0]
                for leftward, x in ((False, a), (True, b)):
                    gap = math.hypot(x - here[0], row * spacing - here[1])
                    if best is None or gap < best[0] - 1e-9:
                        best = gap, k, upward, leftward, (x, row * spacing)
        gap, k, upward, leftward, first = best
        points = _sew_block(blocks[k], spacing, longest, upward, leftward)
        way = LineString([here, first])
        inside = paths and area.covers(way)
        if inside and (hidden or gap < 2 or not any(shape.intersection(way).length > 1 for shape in sewn)):
            paths[-1] = np.vstack([paths[-1], _evenly(np.array([here, first]), RUN_STITCH)[1:-1], points])
        else:
            paths.append(points)
        here = points[-1]
        sewn.append(shapes[k])
        left.discard(k)
    return [_turn(p, angle) for p in paths]


# choosing

def covered(paths, width=THREAD):
    """The fabric that lies under the thread."""
    threads = [LineString(p) for p in paths if len(p) > 1]
    return shapely.union_all(shapely.buffer(np.array(threads), width / 2, quad_segs=2)) if threads else Point()


def tidy(points):
    """Without stitches so short that the thread would knot. The needle moves in steps of 0.1 mm."""
    points = np.round(points, 1)
    kept = [points[0]]
    for point in points[1:-1]:
        if np.linalg.norm(point - kept[-1]) >= 0.35:
            kept.append(point)
    if len(points) > 1:
        if len(kept) > 1 and np.linalg.norm(points[-1] - kept[-1]) < 0.35:
            kept.pop()
        kept.append(points[-1])
    whole = [kept[0]]
    for point in kept[1:]:                  # a thread longer than this would hang loose
        whole += list(_evenly(np.array([whole[-1], point]), LONGEST)[1:])
    return np.array(whole)


def _grain(area):
    """The angle across the longer side of a shape."""
    box = np.array(shapely.minimum_rotated_rectangle(area).exterior.coords)
    a, b = box[1] - box[0], box[2] - box[1]
    short = a if np.linalg.norm(a) < np.linalg.norm(b) else b
    return math.atan2(short[1], short[0])


def sew(area, spacing, angle, start=None, underlay=True):
    """Needle paths that cover one polygon, in order. Cut the thread between them."""
    slim = shapely.buffer(area, -WIDEST_SATIN / 2).is_empty
    if slim:
        path = satin(area, spacing, underlay)
        if path is not None:
            thread = covered([path])
            bare = area - thread
            if bare.area < 0.06 * area.area + 0.1 and (thread - shapely.buffer(area, 0.35)).area < 0.05 * area.area:
                paths = []                  # where three arms meet a spot can stay bare: a few rows go below it
                for spot in polygons(shapely.buffer(bare, -0.12)):
                    patch = shapely.convex_hull(shapely.buffer(spot, 0.6)) & area
                    for part in polygons(patch):
                        for row in rows(part, spacing, angle, start=start):
                            _go_on(paths, row, area, hidden=True)
                _go_on(paths, path, area, hidden=True)
                return [tidy(p) for p in paths if len(p) > 1]
        angle = _grain(area)
    paths = []
    for ring in _rings(shapely.buffer(area, -THREAD / 2), start):       # a line under the row ends keeps the edge even
        _go_on(paths, ring, area, hidden=True)
    inner = shapely.buffer(area, -0.5)
    if underlay and inner.area > 8:
        for part in polygons(inner):
            for path in rows(part, 2.5, angle + math.pi / 2, RUN_STITCH * 1.5, paths[-1][-1] if paths else start, hidden=True):
                _go_on(paths, path, area, hidden=True)
    for k, path in enumerate(rows(area, spacing, angle, WIDEST_SATIN if slim else ROW_STITCH,
                                  paths[-1][-1] if paths else start)):
        _go_on(paths, path, area, hidden=k == 0)
    return [tidy(p) for p in paths if len(p) > 1]


def _rings(area, start):
    """The edges of an area as running stitches, each from the place nearest to where the last one ended."""
    left = [np.array(r.coords) for part in polygons(area) for r in (part.exterior, *part.interiors) if r.length > 2]
    here = np.asarray(start, dtype=float) if start is not None else None
    found = []
    while left:
        if here is None:
            here = left[0][0]
        k = min(range(len(left)), key=lambda k: float(np.linalg.norm(left[k] - here, axis=1).min()))
        ring = left.pop(k)[:-1]
        ring = np.roll(ring, -int(np.linalg.norm(ring - here, axis=1).argmin()), axis=0)
        found.append(_evenly(np.vstack([ring, ring[:1]]), 1.2))
        here = found[-1][-1]
    return found


def _go_on(paths, path, area, hidden):
    """Add a needle path. The thread runs on to it where later stitches will hide that."""
    if hidden and paths and area.covers(LineString([paths[-1][-1], path[0]])):
        way = _evenly(np.array([paths[-1][-1], path[0]]), RUN_STITCH)[1:-1]
        paths[-1] = np.vstack([paths[-1], way, path])
    else:
        paths.append(path)
