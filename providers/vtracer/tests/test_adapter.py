"""Provider tests: run inside the provider's own environment, against the protocol only.

    .cw/envs/vtracer/bin/python -I providers/vtracer/tests/test_adapter.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

from PIL import ExifTags, Image, ImageDraw, ImageOps

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADAPTER = os.path.join(HERE, "src", "adapter.py")
FIXTURE = os.path.join(HERE, "..", "..", "conformance", "fixtures", "image", "landscape.png")


class Adapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def invoke(self, capability, settings, output_dir, path=FIXTURE):
        request = {"jsonrpc": "2.0", "id": 1, "method": "invoke", "params": {
            "capability": capability, "settings": settings,
            "inputs": {"image": {"path": os.path.abspath(path), "format": "png"}}, "output_dir": output_dir}}
        env = {**os.environ, "PYTHONUTF8": "1"}
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=json.dumps(request) + "\n",
                             capture_output=True, text=True, encoding="utf-8", env=env).stdout
        return json.loads(out)

    def test_traces_to_svg_with_the_same_size(self):
        settings = {"palette": "color", "curves": "smooth", "ignore_specks": 4, "color_detail": 6}
        out = self.invoke("image.vectorize.trace@1", settings, self.tmp)["result"]["outputs"]["vector"]
        with open(out["path"], encoding="utf-8") as f:
            svg = f.read()
        self.assertTrue(svg.lstrip().startswith("<?xml") or "<svg" in svg)
        self.assertEqual((out["props"]["width"], out["props"]["height"]), (480, 320))
        self.assertGreater(out["props"]["paths"], 0)

    def test_black_and_white_ignores_colours_under_transparent_pixels(self):
        settings = {"palette": "black-and-white", "curves": "polygon", "ignore_specks": 4, "color_detail": 6}
        path, traced = os.path.join(self.tmp, "logo.png"), {}
        for ink in ("black", "red", "white", (255, 255, 255, 80)):
            for hidden in ("black", "white"):
                logo = Image.new("RGBA", (80, 80), hidden)
                logo.putalpha(0)
                logo.paste(ink, (20, 30, 50, 60))
                logo.save(path)
                vector = self.invoke("image.vectorize.trace@1", settings, tempfile.mkdtemp(dir=self.tmp), path)["result"]["outputs"]["vector"]
                with open(vector["path"], encoding="utf-8") as f:
                    traced[ink, hidden] = f.read()
        solid = Image.new("RGB", (80, 80), "white")
        solid.paste("black", (20, 30, 50, 60))
        solid.save(path)
        vector = self.invoke("image.vectorize.trace@1", settings, tempfile.mkdtemp(dir=self.tmp), path)["result"]["outputs"]["vector"]
        with open(vector["path"], encoding="utf-8") as f:
            expected = f.read()
        self.assertIn("<path", expected)
        for case, svg in traced.items():
            self.assertEqual(svg, expected, case)

    def trace_color(self, picture):
        path = os.path.join(self.tmp, "picture.png")
        picture.save(path)
        settings = {"palette": "color", "curves": "polygon", "ignore_specks": 4, "color_detail": 6}
        vector = self.invoke("image.vectorize.trace@1", settings, self.tmp, path)["result"]["outputs"]["vector"]
        with open(vector["path"], encoding="utf-8") as f:
            return f.read(), vector["props"]

    def test_see_through_areas_keep_their_opacity(self):
        picture = Image.new("RGBA", (90, 60))
        picture.paste((200, 0, 0, 128), (10, 10, 50, 50))
        picture.paste((0, 0, 200, 255), (40, 20, 80, 40))
        svg, props = self.trace_color(picture)
        glass, solid = re.fullmatch(r'.*<g opacity="0.502">(.*)</g>(.*)</svg>\s*', svg, re.S).groups()
        self.assertIn('fill="#C80000"', glass)
        self.assertNotIn("#0000C8", glass)
        self.assertIn('fill="#0000C8"', solid)
        self.assertNotIn("#C80000", solid)
        self.assertEqual((props["width"], props["height"]), (90, 60))
        self.assertEqual(props["paths"], svg.count("<path"))
        ElementTree.fromstring(svg)

    def test_isolated_translucent_strokes_keep_their_opacity(self):
        for height in (1, 2):
            for solid in (False, True):
                with self.subTest(height=height, solid=solid):
                    picture = Image.new("RGBA", (100, 100))
                    picture.paste((200, 0, 0, 128), (10, 20, 90, 20 + height))
                    if solid:
                        picture.paste((0, 0, 200, 255), (30, 40, 80, 80))
                    svg, _ = self.trace_color(picture)
                    self.assertRegex(svg, r'<g opacity="0\.502">\s*<path [^>]*fill="#C80000"')
                    if solid:
                        self.assertIn('fill="#0000C8"', svg.split("</g>")[-1])

    def test_a_fade_becomes_steps_that_add_up(self):
        picture = Image.new("RGBA", (256, 40), (0, 120, 0, 255))
        picture.putalpha(Image.linear_gradient("L").rotate(90).resize((256, 40)))
        svg, _ = self.trace_color(picture)
        steps = [float(step) for step in re.findall(r'<g opacity="([^"]+)">', svg)]
        self.assertGreater(len(steps), 5)
        self.assertLess(len(steps), 20)
        through = 1
        for step in steps:
            self.assertTrue(0 < step < 1)
            through *= 1 - step
        self.assertLess(through, 0.1)
        self.assertEqual(set(re.findall(r'fill="([^"]+)"', svg)), {"#007800"})

    def test_soft_edges_of_solid_artwork_stay_solid(self):
        big = Image.new("RGBA", (400, 400))
        ImageDraw.Draw(big).ellipse((40, 40, 360, 360), fill=(200, 0, 0, 255))
        picture = big.resize((100, 100), Image.Resampling.LANCZOS)
        self.assertGreater(len(set(picture.getchannel("A").tobytes())), 20)
        self.assertNotIn("opacity", self.trace_color(picture)[0])

    def test_thin_lines_next_to_a_see_through_area_are_kept(self):
        picture = Image.new("RGBA", (200, 100))
        picture.paste((0, 0, 200, 128), (140, 40, 190, 90))
        for y in (10, 30, 50):
            picture.paste((200, 0, 0, 200), (10, y, 120, y + 2))
        svg, _ = self.trace_color(picture)
        self.assertEqual(sum(path.count("M") for path in re.findall(r'<path d="([^"]*)" fill="#C80000"', svg.rpartition("<g ")[2])), 3)

    def test_nearly_solid_artwork_is_solid(self):
        solid = Image.new("RGBA", (90, 60), (240, 240, 240, 255))
        solid.paste((200, 0, 0, 255), (10, 10, 50, 50))
        noisy = solid.copy()
        noisy.putalpha(Image.effect_noise(solid.size, 9).point(lambda a: 250 + a % 6))
        self.assertGreater(len(set(noisy.getchannel("A").tobytes())), 3)
        self.assertEqual(self.trace_color(noisy)[0], self.trace_color(solid)[0])

    def test_an_empty_picture_gives_an_empty_drawing(self):
        svg, props = self.trace_color(Image.new("RGBA", (30, 20)))
        self.assertEqual((props["paths"], props["width"], props["height"]), (0, 30, 20))
        ElementTree.fromstring(svg)

    def test_tagged_photos_are_traced_upright(self):
        settings = {"palette": "color", "curves": "polygon", "ignore_specks": 4, "color_detail": 6}
        tagged, upright = os.path.join(self.tmp, "tagged.png"), os.path.join(self.tmp, "plain.png")
        exif = Image.Exif()
        exif[ExifTags.Base.Orientation] = 6
        with Image.open(FIXTURE) as im:
            im.save(tagged, exif=exif)
        with Image.open(tagged) as im:
            ImageOps.exif_transpose(im).save(upright)
        traced = []
        for path in (tagged, upright):
            out = self.invoke("image.vectorize.trace@1", settings, tempfile.mkdtemp(dir=self.tmp), path)
            vector = out["result"]["outputs"]["vector"]
            self.assertEqual((vector["props"]["width"], vector["props"]["height"]), (320, 480))
            with open(vector["path"], encoding="utf-8") as f:
                traced.append(f.read())
        self.assertEqual(*traced)

    def test_pictures_with_the_wrong_extension_are_traced(self):
        settings = {"palette": "color", "curves": "polygon", "ignore_specks": 4, "color_detail": 6}
        picture = Image.new("RGB", (60, 40), "white")
        picture.paste((200, 0, 0), (10, 10, 40, 30))
        for name, fmt in (("a.png", "PNG"), ("webp.png", "WEBP"), ("png.jpg", "PNG"), ("gif.png", "GIF"), ("bmp.webp", "BMP")):
            with self.subTest(name=name):
                path = os.path.join(self.tmp, name)
                picture.save(path, fmt, **({"lossless": True} if fmt == "WEBP" else {}))
                out = self.invoke("image.vectorize.trace@1", settings, self.tmp, path)["result"]["outputs"]["vector"]
                self.assertEqual((out["props"]["width"], out["props"]["height"]), (60, 40))
                with open(out["path"], encoding="utf-8") as f:
                    self.assertIn('fill="#C80000"', f.read())

    def test_unsupported_capability_is_an_error_not_a_crash(self):
        self.assertEqual(self.invoke("image.adjust.invert@1", {}, self.tmp)["error"]["data"]["code"], "provider.unsupported")


if __name__ == "__main__":
    unittest.main()
