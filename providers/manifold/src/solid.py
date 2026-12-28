"""Extrude flat areas into closed solids, and write them with their colours."""
import json
import os
import struct
import zipfile

import numpy as np
from manifold3d import CrossSection, JoinType, Manifold, OpType

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"


def closed(shape, gap):
    """Close hairline cracks between areas that were cut from each other."""
    return shape.offset(gap, JoinType.Miter).offset(-gap, JoinType.Miter)


def outer(shape):
    """The shape without its holes."""
    return CrossSection.non_zero([edge for edge in shape.to_polygons() if _turn(edge) > 0])


def _turn(edge):
    """Positive for an outer edge, negative for the edge of a hole."""
    x, y = np.asarray(edge).T
    return float(x @ np.roll(y, -1) - y @ np.roll(x, -1))


def plate(shape, kind, margin, fine):
    """A base in one piece. A contour base closes the gaps between letters, no wider than it has to."""
    x0, y0, x1, y1 = shape.bounds()
    if kind == "rectangle":
        return CrossSection([[[x0 - margin, y0 - margin], [x1 + margin, y0 - margin],
                              [x1 + margin, y1 + margin], [x0 - margin, y1 + margin]]])
    segments = 128
    grown = outer(shape.offset(margin, JoinType.Round, 2.0, segments) if margin else shape)
    reach = max(x1 - x0, y1 - y0)
    grown = clean(grown, fine)
    if len(grown.decompose()) == 1:
        return grown

    def bridged(gap):
        wide = grown.offset(gap, JoinType.Round, 2.0, segments)
        return clean(outer(wide.offset(-gap, JoinType.Round, 2.0, segments)), fine)

    low, high = 0.0, reach
    if len(bridged(high).decompose()) > 1:
        return grown.hull()
    while high - low > reach / 200:
        middle = (low + high) / 2
        low, high = (low, middle) if len(bridged(middle).decompose()) == 1 else (middle, high)
    # A bridge that only just holds would snap, so close a little more.
    joined = bridged(min(high * 1.25, reach))
    return joined if len(joined.decompose()) == 1 else grown.hull()


def clean(shape, fine):
    """The shape without specks, and without points so close that a mesh file would write them as one.

    Corners that only touch are pulled apart: the two solids would share an edge, which cannot be printed.
    """
    for shrink in (0, 1, 2, 4):
        if shrink:
            shape = shape.offset(-fine * shrink / 8, JoinType.Miter)
        shape = shape.simplify(fine / 8)
        parts = [part for part in shape.decompose() if not part.offset(-fine, JoinType.Miter).is_empty()]
        shape = CrossSection.batch_boolean(parts, OpType.Add) if parts else CrossSection()
        if shape.is_empty() or not _crowded(shape, fine / 50):
            break
    return shape


def _crowded(shape, distance):
    points = np.concatenate(shape.to_polygons())
    for shift in (0, distance / 2):         # two grids, so that a pair split by one shares a cell of the other
        cells = np.floor((points + shift) / distance)
        if len(np.unique(cells, axis=0)) < len(points):
            return True
    return False


def extrude(shape, bottom, top):
    return Manifold.extrude(shape, top - bottom).translate((0, 0, bottom))


def triangles(solid):
    """(corners, faces) of a solid."""
    mesh = solid.to_mesh64()
    return np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts)


def _linear(color):
    """glTF stores plain colours as light, not as screen values."""
    c = np.array(color) / 255
    return [*(round(float(v), 6) for v in np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)), 1.0]


def _write_glb(path, parts):
    """glTF 2.0 in one file. Without normals a viewer shades every face flat, which keeps the edges crisp."""
    data, views, accessors, meshes, materials = b"", [], [], [], []
    for index, (name, color, (corners, faces)) in enumerate(parts):
        corners = (corners / 1000).astype("<f4")  # GLB uses metres. The print settings use millimetres.
        for array, target, kind, shape in ((corners, 34962, 5126, "VEC3"), (faces.astype("<u4"), 34963, 5125, "SCALAR")):
            views.append({"buffer": 0, "byteOffset": len(data), "byteLength": array.nbytes, "target": target})
            accessors.append({"bufferView": len(views) - 1, "componentType": kind, "type": shape,
                              "count": len(array) if shape == "VEC3" else array.size})
            data += array.tobytes()
        accessors[-2].update(min=corners.min(axis=0).tolist(), max=corners.max(axis=0).tolist())
        meshes.append({"name": name, "primitives": [
            {"attributes": {"POSITION": 2 * index}, "indices": 2 * index + 1, "material": index}]})
        materials.append({"name": name, "pbrMetallicRoughness": {
            "baseColorFactor": _linear(color), "metallicFactor": 0.0, "roughnessFactor": 0.6}})
    tree = {"asset": {"version": "2.0", "generator": "CreativeWorkshop"}, "scene": 0,
            "scenes": [{"nodes": list(range(len(parts)))}],
            "nodes": [{"name": mesh["name"], "mesh": index} for index, mesh in enumerate(meshes)],
            "meshes": meshes, "materials": materials, "accessors": accessors, "bufferViews": views,
            "buffers": [{"byteLength": len(data)}]}
    text = json.dumps(tree, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(data)))
        f.write(struct.pack("<I4s", len(text), b"JSON") + text)
        f.write(struct.pack("<I4s", len(data), b"BIN\0") + data)


def _write_stl(path, corners, faces):
    records = np.zeros(len(faces), dtype=[("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("unused", "<u2")])
    records["corners"] = spots = corners[faces]
    normals = np.cross(spots[:, 1] - spots[:, 0], spots[:, 2] - spots[:, 0])
    records["normal"] = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-30)
    with open(path, "wb") as f:
        f.write(b"CreativeWorkshop, millimetres".ljust(80) + struct.pack("<I", len(faces)) + records.tobytes())


def _write_3mf(path, parts):
    """One object per colour, so a slicer can give each its own filament."""
    lines = [f'<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="{CORE}">',
             '<resources><basematerials id="1">']
    lines += [f'<base name="{name}" displaycolor="#{r:02X}{g:02X}{b:02X}"/>' for name, (r, g, b), _ in parts]
    lines.append("</basematerials>")
    for index, (name, _, (corners, faces)) in enumerate(parts):
        lines.append(f'<object id="{index + 2}" name="{name}" type="model" pid="1" pindex="{index}"><mesh><vertices>')
        lines += [f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in corners]
        lines.append("</vertices><triangles>")
        lines += [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces]
        lines.append("</triangles></mesh></object>")
    whole = len(parts) + 2                  # grouped, so the colours stay in place when the model is moved
    lines.append(f'<object id="{whole}" name="artwork" type="model"><components>')
    lines += [f'<component objectid="{index + 2}"/>' for index in range(len(parts))]
    lines.append(f'</components></object></resources><build><item objectid="{whole}"/></build></model>')
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/'
        'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
        'relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-'
        '3dmodel+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft'
        '.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
        "3D/3dmodel.model": "\n".join(lines),
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), text, zipfile.ZIP_DEFLATED)


def write(folder, fmt, parts):
    """parts is [(name, colour, (corners, faces))]. STL holds one solid and no colour."""
    path = os.path.join(folder, f"model.{fmt}")
    if fmt == "glb":
        _write_glb(path, parts)
    elif fmt == "3mf":
        _write_3mf(path, parts)
    else:
        _write_stl(path, *parts[0][2])
    return path
