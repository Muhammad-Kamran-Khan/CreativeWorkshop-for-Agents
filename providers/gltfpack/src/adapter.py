"""gltfpack provider: optimise and compress 3D models with the prebuilt gltfpack binary."""
import json
import os
import struct
import subprocess
import sys

PROVIDER = "gltfpack"


class Unsupported(LookupError):
    """The requested operation is not registered here."""


def _binary():
    name = "gltfpack.exe" if os.name == "nt" else "gltfpack"
    bin_dir = os.environ.get("CW_BIN_DIR") or os.path.join(sys.prefix, "bin")
    found = os.path.join(bin_dir, name)
    if not os.path.isfile(found):
        raise ValueError("the verified 3D converter is missing. Prepare the tool again")
    return found


def _glb_document(path):
    with open(path, "rb") as f:
        header = f.read(20)
        if len(header) == 20:
            magic, version, size, length, kind = struct.unpack("<4sIII4s", header)
            if (magic == b"glTF" and version == 2 and size == os.path.getsize(path)
                    and kind == b"JSON" and length <= size - 20):
                return json.loads(f.read(length))
    raise ValueError("expected a complete GLB 2.0 file")


def _check_embedded(path):
    # Only the input file travels through storage. Do not silently discard linked materials.
    if path.lower().endswith(".obj"):
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            external = any(line.split(None, 1)[:1] == ["mtllib"] for line in f)
    else:
        if path.lower().endswith(".glb"):
            model = _glb_document(path)
        else:
            with open(path, encoding="utf-8-sig") as f:
                model = json.load(f)
        external = any("uri" in part and not part["uri"].lower().startswith("data:")
                       for key in ("buffers", "images") for part in model.get(key, []))
    if external:
        raise ValueError("this model links to other files. Export a self-contained GLB with embedded textures first")


def _run(inputs, out_dir, extra):
    source = inputs["mesh"]["path"]
    if not source.lower().endswith((".glb", ".gltf", ".obj")):
        raise ValueError("gltfpack reads GLB, glTF or OBJ: convert with 3d.format.convert first")
    _check_embedded(source)
    out = os.path.join(out_dir, "mesh.glb")
    # -kn and -km keep node and material names, which game and web code look up
    done = subprocess.run([_binary(), "-i", source, "-o", out, "-kn", "-km", *extra],
                          capture_output=True, encoding="utf-8", errors="replace", timeout=600)
    if done.returncode or not os.path.isfile(out):
        raise ValueError((done.stderr or done.stdout).strip() or "gltfpack failed")
    if not _glb_document(out).get("meshes"):
        raise ValueError("the result contains no mesh geometry")
    return {"mesh": {"path": out, "format": "glb",
                     "props": {"bytes": os.path.getsize(out), "source_bytes": os.path.getsize(source)}}}


def optimize(inputs, s, out_dir):
    return _run(inputs, out_dir, ["-noq"])


def compress(inputs, s, out_dir):
    return _run(inputs, out_dir, ["-cc" if s.get("level") == "high" else "-c"])


HANDLERS = {
    "3d.format.optimize": optimize,
    "3d.format.compress": compress,
}


def invoke(params):
    cap = params["capability"].split("@")[0]
    if cap not in HANDLERS:
        raise Unsupported(cap)
    return {"outputs": HANDLERS[cap](params["inputs"], params.get("settings") or {}, params["output_dir"])}


def describe(_params):
    return {"provider": PROVIDER, "upstream_version": "1.3",
            "bindings": [f"{k}@1" for k in HANDLERS]}


METHODS = {"describe": describe, "invoke": invoke}


def _error(request_id, code, message, fix):
    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32000, "message": message,
                      "data": {"code": code, "message": message, "fix": fix}}}


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        rid = None
        try:
            req = json.loads(line)
            if not isinstance(req, dict):
                raise ValueError("expected a request object")
            rid = req.get("id")
            method = METHODS.get(req.get("method"))
            if method is None:
                resp = _error(rid, "protocol.unknown-method", "unknown method", "use describe or invoke")
            else:
                resp = {"jsonrpc": "2.0", "id": rid, "result": method(req.get("params") or {})}
        except Unsupported as exc:
            resp = _error(rid, "provider.unsupported", f"gltfpack does not implement {exc}", "check machine.yaml bindings")
        except Exception as exc:
            resp = _error(rid, "provider.failed", f"{type(exc).__name__}: {exc}", "check that the input is a valid 3D model")
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
