"""Take a model apart into the pieces that do not touch each other."""
import json
import os
import tempfile
import zipfile

import numpy as np
from trimesh import graph

MOST = 500
STAMP = (2020, 1, 1, 0, 0, 0)


def _inside(point, triangles):
    """Whether a point lies within a closed surface: a line from it crosses the surface an odd number of times."""
    way = np.array([0.5773, 0.2113, 0.7887])        # along no axis, so it does not run inside a wall
    one, two = triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    side = np.cross(way, two)
    size = np.einsum("ij,ij->i", one, side)
    with np.errstate(divide="ignore", invalid="ignore"):
        away = point - triangles[:, 0]
        u = np.einsum("ij,ij->i", away, side) / size
        turned = np.cross(away, one)
        v = turned @ way / size
        far = np.einsum("ij,ij->i", two, turned) / size
        hits = (u >= 0) & (v >= 0) & (u + v <= 1) & (far > 0)
    return int(hits.sum()) % 2 == 1


def find(shape):
    """The pieces as lists of faces. A cavity is a loose surface as well, but belongs to the piece around it."""
    # Welded vertices join faces across texture seams, even at a single shared corner.
    labels = np.empty(len(shape.vertices), dtype=int)
    for number, vertices in enumerate(graph.connected_components(shape.edges_unique)):
        labels[vertices] = number
    groups = labels[shape.faces[:, 0]]
    order = np.argsort(groups, kind="stable")
    pieces = np.split(order, np.flatnonzero(np.diff(groups[order])) + 1)
    if len(pieces) == 1:
        return pieces

    # Only closed, consistently oriented surfaces can enclose a void. Compute
    # signed volumes relative to a local origin for models far from the origin.
    triangles = shape.triangles
    edges = shape.edges.reshape(-1, 3, 2)
    volume = np.zeros(len(pieces))
    bounds = np.empty((len(pieces), 2, 3))
    for n, faces in enumerate(pieces):
        points = triangles[faces]
        bounds[n] = points.min(axis=(0, 1)), points.max(axis=(0, 1))
        if len(faces) >= 4 and all(graph.is_watertight(edges[faces].reshape(-1, 2))):
            a, b, c = (points - points[0, 0]).transpose(1, 0, 2)
            volume[n] = np.einsum("ij,ij->", a, np.cross(b, c)) / 6

    # Work from the outside in. Winding is relative to the nearest enclosing
    # shell, so an unrelated, inverted part cannot change which surfaces join.
    whole = {}
    different = np.any(volume > 0) and np.any(volume < 0)
    for n in np.argsort(-np.abs(volume), kind="stable"):
        parent = None
        if different and volume[n]:
            inside = ((np.abs(volume) > abs(volume[n]))
                      & (bounds[:, 0] < bounds[n, 0]).all(axis=1)
                      & (bounds[:, 1] > bounds[n, 1]).all(axis=1))
            point = triangles[pieces[n][0]].mean(axis=0)
            candidates = sorted(np.flatnonzero(inside), key=lambda m: abs(volume[m]))
            parent = next((m for m in candidates if _inside(point, triangles[pieces[m]])), None)
        if parent in whole and volume[parent] * volume[n] < 0:
            whole[parent].append(pieces[n])
        else:
            whole[n] = [pieces[n]]
    return [np.sort(np.concatenate(faces)) for faces in whole.values()]


def write(mesh, shape, s, out, export):
    fmt, smallest, place = str(s.get("format", "stl")), float(s.get("smallest", 1)), str(s.get("place", "keep"))
    if fmt not in ("stl", "3mf", "glb", "obj", "ply"):
        raise ValueError("format must be stl, 3mf, glb, obj or ply")
    if place not in ("keep", "ground"):
        raise ValueError("place must be keep or ground")
    if not 0 <= smallest <= 100:
        raise ValueError("smallest must be a percentage from 0 to 100")
    pieces = find(shape)
    sizes = np.array([np.linalg.norm(np.ptp(shape.triangles[faces].reshape(-1, 3), axis=0)) for faces in pieces])
    order = sorted(range(len(pieces)), key=lambda n: (-sizes[n], pieces[n][0]))
    cutoff = sizes.max() * (smallest / 100)
    kept = [n for n in order if sizes[n] >= cutoff]
    if len(kept) > MOST:
        raise ValueError(f"the model falls into {len(kept)} pieces, and {MOST} is the most. Raise smallest to leave out "
                         "the crumbs, or run 3d.mesh.repair first if its triangles are not joined")
    up, rows = 2 if fmt in ("stl", "3mf", "ply") else 1, []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive, tempfile.TemporaryDirectory() as work:
        for number, n in enumerate(kept, 1):
            part = mesh.submesh([pieces[n]], append=True, repair=False)
            low, high = part.bounds
            if place == "ground":        # centred, and standing on the floor
                move = -(low + high) / 2
                move[up] = -low[up]
                part.apply_translation(move)
            made = export(part, work, fmt, stable_plate=True)["mesh"]
            name = f"part-{number:02d}.{fmt}"
            with open(made["path"], "rb") as f:
                archive.writestr(zipfile.ZipInfo(name, date_time=STAMP), f.read(), zipfile.ZIP_DEFLATED)
            os.remove(made["path"])
            rows.append({"file": name, "faces": len(pieces[n]), "size": [round(float(x), 4) for x in high - low],
                         "center": [round(float(x), 4) for x in (low + high) / 2], "closed": made["props"]["watertight"]})
        report = json.dumps({"parts": rows, "left_out": len(pieces) - len(kept)}, indent=2)
        archive.writestr(zipfile.ZipInfo("manifest.json", date_time=STAMP), report, zipfile.ZIP_DEFLATED)
    return {"count": len(kept), "left_out": len(pieces) - len(kept), "bytes": os.path.getsize(out)}
