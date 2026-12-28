import base64
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, name, data=None):
        path = os.path.join(self.tmp, name)
        if data is not None:
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
        return path

    def invoke(self, cap, inputs, settings=None):
        request = {"jsonrpc": "2.0", "id": 1, "method": "invoke", "params": {
            "capability": cap + "@1", "settings": settings or {}, "output_dir": tempfile.mkdtemp(dir=self.tmp),
            "inputs": {name: {"path": path} for name, path in inputs.items()}}}
        out = subprocess.run([sys.executable, "-I", ADAPTER], input=json.dumps(request) + "\n",
                             capture_output=True, text=True, env=os.environ).stdout
        return json.loads(out.splitlines()[-1])


class GltfpackTests(Base):
    def grid(self, size=60):
        lines = [f"v {x} {y} {(x * y) % 3}" for y in range(size) for x in range(size)]
        for y in range(size - 1):
            for x in range(size - 1):
                a = y * size + x + 1
                lines += [f"f {a} {a + 1} {a + size}", f"f {a + 1} {a + size + 1} {a + size}"]
        return self.path("grid.obj", "\n".join(lines) + "\n")

    def size(self, cap, source, settings=None):
        response = self.invoke(cap, {"mesh": source}, settings)
        out = response["result"]["outputs"]["mesh"]["path"]
        with open(out, "rb") as f:
            self.assertEqual(f.read(4), b"glTF")
        return os.path.getsize(out)

    def test_compression_is_smaller_than_optimizing(self):
        source = self.grid()
        plain = self.size("3d.format.optimize", source)
        self.assertLess(self.size("3d.format.compress", source), plain)
        self.assertLess(self.size("3d.format.compress", source, {"level": "high"}), plain)

    def test_embedded_gltf_and_glb_keep_names_and_geometry(self):
        data = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        uri = "data:application/octet-stream;base64," + base64.b64encode(data).decode("ascii")
        doc = {
            "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [{"name": "Button", "mesh": 0}], "materials": [{"name": "Brass"}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
                           "min": [0, 0, 0], "max": [1, 1, 0]}],
            "bufferViews": [{"buffer": 0, "byteLength": len(data)}],
            "buffers": [{"uri": uri, "byteLength": len(data)}],
        }
        source = self.path("brass button.gltf", json.dumps(doc))
        for level in (None, "normal", "high"):
            with self.subTest(level=level):
                cap = "3d.format.compress" if level else "3d.format.optimize"
                reply = self.invoke(cap, {"mesh": source}, {"level": level} if level else {})
                self.assertIn("result", reply, reply)
                out = reply["result"]["outputs"]["mesh"]["path"]
                with open(out, "rb") as f:
                    magic, version, size, length, kind = struct.unpack("<4sIII4s", f.read(20))
                    model = json.loads(f.read(length))
                self.assertEqual((magic, version, size, kind), (b"glTF", 2, os.path.getsize(out), b"JSON"))
                self.assertIn("Button", [node.get("name") for node in model["nodes"]])
                self.assertEqual(model["materials"][0]["name"], "Brass")
                primitive = model["meshes"][0]["primitives"][0]
                self.assertEqual(model["accessors"][primitive["attributes"]["POSITION"]]["count"], 3)
                self.assertEqual("EXT_meshopt_compression" in model.get("extensionsRequired", []), bool(level))
                if not level:
                    source = out

    def test_external_files_are_not_silently_dropped(self):
        for name, data in [("part.gltf", '{"asset":{"version":"2.0"},"buffers":[{"uri":"part.bin"}]}'),
                           ("part.obj", "mtllib part.mtl\nv 0 0 0\n")]:
            reply = self.invoke("3d.format.optimize", {"mesh": self.path(name, data)})
            self.assertIn("self-contained", reply["error"]["message"])

    def test_bad_requests_do_not_end_the_session(self):
        requests = ['[]', '{', '{"method":"invoke","params":{"capability":"3d.format.optimize","inputs":{}}}',
                    '{"method":"describe","id":4}']
        proc = subprocess.run([sys.executable, "-I", ADAPTER], input="\n".join(requests)+"\n",
                              capture_output=True, text=True, check=True)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(replies), len(requests))
        self.assertEqual(replies[2]["error"]["data"]["code"], "provider.failed")
        self.assertEqual(replies[-1]["result"]["provider"], "gltfpack")

    def test_other_formats_get_a_hint(self):
        response = self.invoke("3d.format.compress", {"mesh": self.path("a.ply", "ply")})
        self.assertIn("3d.format.convert", response["error"]["message"])

    def test_broken_model_errors(self):
        response = self.invoke("3d.format.optimize", {"mesh": self.path("bad.glb", "not a model")})
        self.assertIn("error", response)


if __name__ == "__main__":
    unittest.main()
