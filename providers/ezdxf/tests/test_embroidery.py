"""Tests of the embroidery files, run inside the provider's own isolated environment.

    .cw/envs/ezdxf/bin/python -I providers/ezdxf/tests/test_embroidery.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pystitch
import shapely
from shapely.geometry import LineString, Point, box

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")
MARK = os.path.join(ROOT, "conformance", "fixtures", "vector", "mark.svg")


class Sewn:
    """An embroidery file as a machine would sew it, in millimetres, with y down and the middle at zero."""

    def __init__(self, path):
        pattern = pystitch.read(path)
        self.colors = [(t.get_red(), t.get_green(), t.get_blue()) for t in pattern.threadlist]
        self.paths, self.blocks, path = [], [[]], []
        for x, y, command in pattern.stitches:
            command &= pystitch.COMMAND_MASK
            if command == pystitch.STITCH:
                path.append((x / 10, y / 10))
                continue
            if len(path) > 1:
                self.paths.append(np.array(path))
                self.blocks[-1].append(self.paths[-1])
            path = []
            if command == pystitch.COLOR_CHANGE:
                self.blocks.append([])
        points = np.vstack(self.paths)
        self.low, self.high = points.min(axis=0), points.max(axis=0)
        self.size = self.high - self.low
        self.stitches = np.concatenate([np.diff(p, axis=0) for p in self.paths])
        self.lengths = np.linalg.norm(self.stitches, axis=1)

    def thread(self, block=None):
        """The fabric that is covered, by one colour or by all."""
        paths = self.paths if block is None else self.blocks[block]
        return shapely.union_all(shapely.buffer([LineString(p) for p in paths], 0.21, quad_segs=2))


class EmbroideryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ask(self, drawing, **settings):
        """drawing is the inside of a 100 x 100 mm SVG, or the path of a whole one."""
        path = drawing
        if not os.path.isabs(drawing):
            path = os.path.join(self.tmp, "drawing.svg")
            with open(path, "w", encoding="utf-8") as f:
                f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">{drawing}</svg>')
        request = {"jsonrpc": "2.0", "id": 1, "method": "invoke", "params": {
            "capability": "vector.convert.embroidery", "settings": settings,
            "inputs": {"vector": {"path": path, "format": "svg"}}, "output_dir": tempfile.mkdtemp(dir=self.tmp)}}
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=json.dumps(request) + "\n",
                             capture_output=True, text=True, encoding="utf-8").stdout
        return json.loads(out)

    def files(self, drawing, **settings):
        """(folder with the files, props)"""
        reply = self.ask(drawing, **settings)
        self.assertIn("result", reply, reply)
        out = reply["result"]["outputs"]["archive"]
        folder = tempfile.mkdtemp(dir=self.tmp)
        with zipfile.ZipFile(out["path"]) as archive:
            archive.extractall(folder)
        return folder, out["props"]

    def sew(self, drawing, **settings):
        settings.setdefault("format", "dst")
        folder, self.props = self.files(drawing, **settings)
        return Sewn(os.path.join(folder, f"design.{settings['format']}"))

    def assertCovers(self, thread, area, share=0.96):
        self.assertGreater((thread & area).area / area.area, share)

    def warnings(self):
        return " ".join(self.props.get("warnings", []))

    # files

    def test_every_format_holds_the_same_stitches(self):
        folder, props = self.files(MARK, width=40)
        self.assertEqual(props["files"], [f"design.{k}" for k in ("dst", "pes", "jef", "exp", "vp3")])
        found = [Sewn(os.path.join(folder, name)) for name in props["files"]]
        for one in found:
            np.testing.assert_allclose(one.size, found[0].size, atol=0.11)
            self.assertEqual(len(one.blocks), 3)
            self.assertAlmostEqual(one.lengths.sum() / found[0].lengths.sum(), 1, delta=0.02)
            self.assertLess(one.thread().symmetric_difference(found[0].thread()).area, 0.04 * found[0].thread().area)

    def test_one_format_gives_one_machine_file(self):
        folder, _ = self.files(MARK, format="pes")
        self.assertEqual(sorted(os.listdir(folder)), ["design.pes", "preview.svg", "threads.csv"])

    def test_the_thread_list_and_the_preview_follow_the_sewing_order(self):
        folder, props = self.files('<rect width="30" height="30" fill="#f00"/><circle cx="70" cy="70" r="9" fill="#00f"/>')
        with open(os.path.join(folder, "threads.csv"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[0], "order,color,stitches,thread_m")
        self.assertEqual([line.split(",")[:2] for line in lines[1:]], [["1", "#ff0000"], ["2", "#0000ff"]])
        self.assertEqual([c["color"] for c in props["colors"]], ["#ff0000", "#0000ff"])
        self.assertGreater(len(ET.parse(os.path.join(folder, "preview.svg")).findall(".//{*}polyline")), 50)

    def test_thread_totals_count_needle_stitches_including_knots(self):
        drawing = '<rect width="12" height="8" fill="#f00"/><circle cx="20" cy="20" r="3" fill="#00f"/>'
        folder, props = self.files(drawing)
        with open(os.path.join(folder, "threads.csv"), encoding="utf-8") as f:
            counts = [int(line.split(",")[2]) for line in f.read().splitlines()[1:]]
        pattern = pystitch.read(os.path.join(folder, "design.exp"))
        observed = [0]
        for _, _, command in pattern.stitches:
            if command & pystitch.COMMAND_MASK == pystitch.COLOR_CHANGE:
                observed.append(0)
            elif command & pystitch.COMMAND_MASK == pystitch.STITCH:
                observed[-1] += 1
        self.assertEqual(counts, observed)
        self.assertEqual(props["stitches"], sum(observed))
        self.assertGreaterEqual(props["trims"], 1)

    def test_the_same_drawing_gives_the_same_file(self):
        made = []
        for _ in range(2):
            with open(self.ask(MARK, width=30)["result"]["outputs"]["archive"]["path"], "rb") as f:
                made.append(f.read())
        self.assertEqual(*made)

    # size and place

    def test_width_sets_the_size_and_pull_widens_every_edge(self):
        for pull in (0, 0.4):
            sewn = self.sew('<rect x="5" y="5" width="40" height="20"/>', width=60, pull=pull)
            np.testing.assert_allclose(sewn.size, [60 + 2 * pull, 30 + 2 * pull], atol=0.7)

    def test_the_design_is_centred_and_neither_mirrored_nor_upside_down(self):
        sewn = self.sew('<path d="M0 0H10V40H50V50H0Z"/>')       # an L
        np.testing.assert_allclose(sewn.low, -sewn.high, atol=0.11)
        self.assertCovers(sewn.thread(), box(-24, -24, -16, 24))
        self.assertCovers(sewn.thread(), box(-24, 16, 24, 24))
        self.assertLess((sewn.thread() & box(-14, -25, 25, 14)).area, 1)

    # stitches

    def test_a_wide_shape_is_covered_with_short_stitches(self):
        sewn = self.sew('<circle cx="50" cy="50" r="20"/>')
        self.assertCovers(sewn.thread(), Point(0, 0).buffer(20), 0.97)
        self.assertLess((sewn.thread() - Point(0, 0).buffer(20.9)).area, 0.5)
        self.assertLess(sewn.lengths.max(), 6)

    def test_a_slim_bar_is_sewn_across_with_satin(self):
        sewn = self.sew('<rect width="50" height="4"/>', pull=0)
        self.assertEqual(len(sewn.paths), 1)
        across = np.abs(sewn.stitches[:, 1]) > 3.5
        self.assertGreater(across.sum(), 200)
        self.assertCovers(sewn.thread(), box(-25, -2, 25, 2), 0.97)

    def test_satin_follows_a_ring_without_cutting_the_thread(self):
        sewn = self.sew('<circle cx="50" cy="50" r="15" fill="none" stroke="#000" stroke-width="3"/>')
        self.assertEqual((len(sewn.paths), self.props["trims"]), (1, 0))
        ring = Point(0, 0).buffer(16.5, 64) - Point(0, 0).buffer(13.5, 64)
        self.assertCovers(sewn.thread(), ring, 0.97)
        self.assertLess((sewn.thread() & Point(0, 0).buffer(12.8)).area, 0.1)

    def test_a_shape_with_many_arms_needs_no_cut_between_them(self):
        sewn = self.sew('<path d="M20 10V60M20 35H50M50 10V60M50 35L75 10M50 35L75 60" fill="none" stroke="#000" stroke-width="3"/>')
        self.assertLessEqual(self.props["trims"], 1)            # after the few stitches below the forks
        lines = shapely.MultiLineString([[(20, 10), (20, 60)], [(20, 35), (50, 35)], [(50, 10), (50, 60)],
                                         [(75, 10), (50, 35), (75, 60)]])
        drawn = shapely.transform(lines.buffer(1.4, cap_style="flat"), lambda p: p - (np.array(lines.bounds[:2]) + lines.bounds[2:]) / 2)
        shift = sewn.thread().envelope.centroid.x - drawn.envelope.centroid.x
        self.assertCovers(sewn.thread(), shapely.transform(drawn, lambda p: p + (shift, 0)), 0.95)

    def test_a_hair_line_is_a_running_stitch(self):
        sewn = self.sew('<path d="M10 10H60" stroke="#000" stroke-width="0.2"/>', pull=0)
        self.assertLess(sewn.size[1], 0.3)
        self.assertLess(self.props["stitches"], 80)

    def test_default_pull_keeps_a_hairline_thin(self):
        sewn = self.sew('<path d="M10 10H60" stroke="#000" stroke-width="0.3"/>')
        self.assertLess(sewn.size[1], 0.3)
        self.assertLess(self.props["stitches"], 80)

    def test_hidden_colours_do_not_spend_a_thread(self):
        self.sew('<rect width="10" height="10" fill="red"/><rect width="10" height="10" fill="blue"/>')
        self.assertEqual([c["color"] for c in self.props["colors"]], ["#0000ff"])

    def test_jef_cuts_between_close_but_separate_shapes(self):
        pair = '<rect width="10" height="10"/><rect x="10.5" width="10" height="10"/>'
        folder, props = self.files(pair, angle=0, format="jef")
        pattern = pystitch.read(os.path.join(folder, "design.jef"), {"trim_distance": None})
        self.assertGreaterEqual(props["trims"], 1)
        self.assertGreaterEqual(pattern.count_stitch_commands(pystitch.TRIM), 1)

    def test_no_stitch_is_long_enough_to_hang_loose(self):
        sewn = self.sew('<path d="M10 10H90L50 80Z"/><path d="M5 90H95" stroke="#f00" stroke-width="6.8"/>'
                        '<path d="M95 5V80" stroke="#00f" stroke-width="7.4"/>')
        self.assertLessEqual(sewn.lengths.max(), 8.2)

    def test_a_narrow_gap_stays_open(self):
        sewn = self.sew('<rect width="20" height="40"/><rect x="20.4" width="20" height="40"/>')
        self.assertLess((sewn.thread() & box(-0.1, -15, 0.1, 15)).area, 0.6)

    def test_density_angle_and_underlay(self):
        square = '<rect width="40" height="40"/>'
        normal, loose = (self.sew(square, density=d).lengths.sum() for d in (0.4, 0.8))
        self.assertLess(loose, 0.65 * normal)
        self.assertLess(self.sew(square, underlay=False).lengths.sum(), normal)
        flat = self.sew(square, angle=0, underlay=False).stitches
        self.assertGreater((np.abs(flat[:, 1]) < 0.15).mean(), 0.7)
        rising = self.sew(square, angle=30, underlay=False).stitches         # up to the right
        rising = rising[np.linalg.norm(rising, axis=1) > 3]
        self.assertAlmostEqual(float(np.median(-rising[:, 1] / rising[:, 0])), 0.577, delta=0.05)

    # colours

    def test_the_colour_below_ends_just_under_the_one_on_top(self):
        sewn = self.sew('<rect width="50" height="50" fill="#f00"/><circle cx="25" cy="25" r="15" fill="#00f"/>')
        self.assertLess((sewn.thread(0) & Point(0, 0).buffer(13)).area, 1)
        self.assertCovers(sewn.thread(), box(-25, -25, 25, 25), 0.98)

    def test_thin_lettering_on_a_colour_leaves_the_colour_whole(self):
        sewn = self.sew('<rect width="50" height="50" fill="#f00"/><path d="M10 25H40" stroke="#fff" stroke-width="1.5"/>')
        self.assertCovers(sewn.thread(0), box(-14, -0.6, 14, 0.6), 0.9)

    def test_one_colour_is_sewn_in_one_go_unless_it_lies_on_top_again(self):
        apart = self.sew('<rect width="20" height="20" fill="#f00"/><rect x="40" width="20" height="20" fill="#00f"/>'
                         '<rect x="80" width="20" height="20" fill="#f00"/>', background="sew")
        self.assertEqual(len(apart.blocks), 2)
        piled = self.sew('<rect width="60" height="60" fill="#f00"/><rect x="10" y="10" width="40" height="40" fill="#00f"/>'
                         '<rect x="20" y="20" width="20" height="20" fill="#f00"/>')
        self.assertEqual(len(piled.blocks), 3)

    def test_close_colours_are_joined(self):
        drawing = "".join(f'<rect x="{k * 12}" width="10" height="10" fill="{c}"/>'
                          for k, c in enumerate(("#ff0000", "#fd0202", "#0000ff", "#00cc00", "#0030ff")))
        self.assertEqual(len(self.sew(drawing).blocks), 4)
        self.assertIn("5 became 4", self.warnings())
        self.assertEqual(len(self.sew(drawing, max_colors=3).blocks), 3)
        self.assertEqual(len(self.sew(drawing, max_colors=1).blocks), 1)

    def test_a_plain_background_is_left_out_unless_wanted(self):
        drawing = '<rect width="100" height="100" fill="#fff"/><rect x="40" y="40" width="20" height="20"/>'
        self.assertLess(self.sew(drawing).size[0], 22)
        self.assertIn("background", self.warnings())
        self.assertGreater(self.sew(drawing, background="sew").size[0], 99)

    # reports

    def test_what_is_lost_or_does_not_fit_is_reported(self):
        self.sew('<rect width="30" height="30"/><circle cx="50" cy="50" r="0.05"/>', width=180)
        self.assertIn("1 detail is too small", self.warnings())
        self.assertIn("hoop", self.warnings())

    def test_what_cannot_be_sewn_is_refused(self):
        for drawing, settings, reason in (('<rect width="9" height="9" fill="none"/>', {}, "no shapes"),
                                          ('<circle r="0.1" cx="5" cy="5"/>', {}, "width"),
                                          ('<rect width="100" height="99"/>', {"width": 990}, "200,000 stitches"),
                                          ('<text x="5" y="50" font-family="No Such Font">Hi</text>', {}, "outlines")):
            self.assertIn(reason, self.ask(drawing, **settings)["error"]["message"])


if __name__ == "__main__":
    unittest.main()
