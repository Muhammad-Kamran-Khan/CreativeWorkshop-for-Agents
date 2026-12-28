"""Provider tests for pdfcpu adapter, run inside its isolated environment."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

import pikepdf

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ADAPTER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "adapter.py")
SAMPLE_PDF = os.path.join(ROOT, "conformance", "fixtures", "document", "sample.pdf")


class PdfcpuTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def call(self, *requests):
        bin_dir = os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "bin")
        env = {**os.environ, "CW_BIN_DIR": bin_dir}
        lines = "".join(json.dumps({"jsonrpc": "2.0", "id": i, **r}) + "\n" for i, r in enumerate(requests))
        out = subprocess.run([sys.executable, "-I", "-X", "utf8", ADAPTER], input=lines, capture_output=True, text=True,
                             encoding="utf-8", env=env).stdout
        return [json.loads(line) for line in out.splitlines()]

    def invoke(self, cap, pdf_path=SAMPLE_PDF, settings=None):
        out_dir = tempfile.mkdtemp(dir=self.tmp)
        return self.call({"method": "invoke", "params": {
            "capability": cap, "settings": settings or {},
            "inputs": {"document": {"path": pdf_path, "format": "pdf"}},
            "output_dir": out_dir,
        }})[0]

    def test_describe(self):
        res = self.call({"method": "describe"})[0]["result"]
        self.assertEqual(res["provider"], "pdfcpu")
        self.assertEqual(len(res["bindings"]), 11)

    def test_edits_keep_dates_and_repeat_byte_for_byte(self):
        cases = (("delete-pages", {"pages": "2"}), ("extract-pages", {"pages": "1"}),
                 ("rotate", {"degrees": 90}), ("watermark", {"text": "Review"}), ("page-numbers", {}),
                 ("split", {"span": 1}), ("merge", {"extra_pdfs": SAMPLE_PDF}), ("resize-pages", {"size": "a5"}))

        def run(cap, settings):
            reply = self.invoke(f"document.pdf.{cap}@1", settings=settings)
            self.assertIn("result", reply, reply)
            output, = reply["result"]["outputs"].values()
            with open(output["path"], "rb") as stream:
                data = stream.read()
            self.assertEqual(output["props"]["bytes"], len(data))
            return data

        first = {cap: run(cap, settings) for cap, settings in cases}
        time.sleep(1.05)
        with pikepdf.open(SAMPLE_PDF) as source:
            dates = {key: str(source.docinfo.get(key, "")) for key in ("/CreationDate", "/ModDate")}
        for cap, settings in cases:
            with self.subTest(cap=cap):
                second = run(cap, settings)
                self.assertTrue(first[cap] == second, f"{cap} changed between identical runs")
                if cap == "split":
                    with zipfile.ZipFile(io.BytesIO(second)) as bundle:
                        pages = [bundle.read(name) for name in bundle.namelist() if name.endswith(".pdf")]
                    self.assertEqual(len(pages), 2)
                else:
                    pages = [second]
                for data in pages:
                    with pikepdf.open(io.BytesIO(data)) as pdf:
                        self.assertEqual({key: str(pdf.docinfo.get(key, "")) for key in dates}, dates)

    def test_editing_an_undated_pdf_keeps_it_undated(self):
        path = self.pdf(2)
        reply = self.invoke("document.pdf.rotate@1", path, {"degrees": 90})
        with pikepdf.open(reply["result"]["outputs"]["document"]["path"]) as pdf:
            self.assertNotIn("/CreationDate", pdf.docinfo)
            self.assertNotIn("/ModDate", pdf.docinfo)

    def test_extract_and_delete_pages(self):
        ext = self.invoke("document.pdf.extract-pages@1", settings={"pages": "1"})["result"]["outputs"]["document"]
        self.assertEqual(ext["props"]["pages"], 1)

        dele = self.invoke("document.pdf.delete-pages@1", settings={"pages": "2"})["result"]["outputs"]["document"]
        self.assertEqual(dele["props"]["pages"], 1)

    def test_delete_pages_outside_document_fails(self):
        res = self.invoke("document.pdf.delete-pages@1", settings={"pages": "99"})
        self.assertIn("matches no page", res.get("error", {}).get("message", ""), res)
        mixed = self.invoke("document.pdf.delete-pages@1", settings={"pages": "2,99"})
        self.assertEqual(mixed["result"]["outputs"]["document"]["props"]["pages"], 1)

    def test_extract_pages_outside_document_fails(self):
        for pages in ("3", "0", "2-1"):
            res = self.invoke("document.pdf.extract-pages@1", settings={"pages": pages})
            self.assertIn("matches no page", res.get("error", {}).get("message", ""), pages)

    def test_encrypt(self):
        enc = self.invoke("document.pdf.encrypt@1", settings={"user_password": "pw1", "owner_password": "pw2"})
        self.assertTrue(enc["result"]["outputs"]["document"]["props"]["encrypted"])

    def test_encryption_example_inside_a_comment_is_still_a_plain_pdf(self):
        path = os.path.join(self.tmp, "example.pdf")
        with open(SAMPLE_PDF, "rb") as f:
            data = f.read().replace(b"startxref", b"% A PDF can contain /Encrypt << ... >>\nstartxref")
        with open(path, "wb") as out:
            out.write(data)
        res = self.invoke("document.pdf.rotate@1", pdf_path=path, settings={"degrees": 90})
        self.assertEqual(res["result"]["outputs"]["document"]["props"]["pages"], 2)

    def test_a_lock_in_the_trailer_is_not_mistaken_for_a_plain_pdf(self):
        locked = os.path.join(self.tmp, "locked.pdf")
        with open(SAMPLE_PDF, "rb") as f:
            head, trailer, tail = f.read().rpartition(b"trailer")
        lock = b"/Encrypt<</Filter/Standard/V 1/R 2/P -4/O<" + b"00" * 32 + b">/U<" + b"00" * 32 + b">>>"
        with open(locked, "wb") as f:
            f.write(head + trailer + tail.replace(b"<<", b"<<" + lock, 1))
        for cap in ("rotate", "extract-pages", "merge", "watermark", "encrypt"):
            res = self.invoke(f"document.pdf.{cap}@1", pdf_path=locked)
            self.assertIn("document.pdf.decrypt", res.get("error", {}).get("message", ""), cap)
        res = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": locked})
        self.assertIn("document.pdf.decrypt", res.get("error", {}).get("message", ""))

    def test_rotate_watermark_page_numbers_and_read_form(self):
        for cap, s in (
            ("document.pdf.rotate@1", {"degrees": 90, "pages": ""}),
            ("document.pdf.watermark@1", {"text": "CONFIDENTIAL", "opacity": 0.25, "on_top": True}),
            ("document.pdf.page-numbers@1", {"format": "Page %p of %P", "position": "bc"}),
        ):
            res = self.invoke(cap, settings=s)
            self.assertIn("result", res, (cap, res))
            self.assertEqual(res["result"]["outputs"]["document"]["props"]["pages"], 2)

        frm = self.invoke("document.pdf.read-form@1")
        self.assertEqual(frm["result"]["outputs"]["fields"]["props"]["field_count"], 0)

    def test_text_the_font_cannot_draw_is_rejected(self):
        for cap, key in (("document.pdf.watermark@1", "text"), ("document.pdf.page-numbers@1", "format")):
            res = self.invoke(cap, settings={key: "Secret 机密"})
            self.assertIn("机密", res.get("error", {}).get("message", ""), (cap, res))
            self.assertIn("result", self.invoke(cap, settings={key: "Café “50 €”"}), cap)

    def pdf(self, pages):
        path = os.path.join(self.tmp, "pages.pdf")
        with pikepdf.new() as pdf:
            for _ in range(pages):
                pdf.add_blank_page()
            pdf.save(path)
        return path

    def stamped(self, path):
        """The text of every stamp. pdfcpu writes it as one plain string per line."""
        with pikepdf.open(path) as pdf:
            return [b"".join(bytes(operands[0]) for form in page.obj.Resources.XObject.values()
                             for operands, operator in pikepdf.parse_content_stream(form)
                             if str(operator) == "Tj").decode("cp1252") for page in pdf.pages]

    def stamp_boxes(self, cap, settings, *sizes):
        """The corners of the stamp on each page, as (left, bottom, right, top)."""
        path = os.path.join(self.tmp, "sized.pdf")
        with pikepdf.new() as pdf:
            for size in sizes:
                pdf.add_blank_page(page_size=size)
            pdf.save(path)
        res = self.invoke(f"document.pdf.{cap}@1", path, settings)
        boxes = []
        with pikepdf.open(res["result"]["outputs"]["document"]["path"]) as pdf:
            for page in pdf.pages:
                a, b, c, d, e, f = next([float(n) for n in operands] for operands, operator in pikepdf.parse_content_stream(page)
                                        if str(operator) == "cm")
                x0, y0, x1, y1 = (float(n) for n in next(iter(page.obj.Resources.XObject.values())).BBox)
                corners = [(a * x + c * y + e, b * x + d * y + f) for x in (x0, x1) for y in (y0, y1)]
                boxes.append((min(x for x, _ in corners), min(y for _, y in corners),
                              max(x for x, _ in corners), max(y for _, y in corners)))
        return boxes

    def assertOnPage(self, box, size):
        self.assertGreaterEqual(min(box[:2]), -1, (box, size))
        self.assertLessEqual(box[2], size[0] + 1, (box, size))
        self.assertLessEqual(box[3], size[1] + 1, (box, size))

    def test_page_numbers_have_a_normal_size(self):
        # The box has a margin of 12 points on every side.
        for fmt in ("%p", "Page %p of %P", "Quarterly report, page %p of %P"):
            for position in ("bc", "tr"):
                with self.subTest(fmt=fmt, position=position):
                    size = (595, 842)
                    box = self.stamp_boxes("page-numbers", {"format": fmt, "position": position}, size)[0]
                    self.assertOnPage(box, size)
                    self.assertLess(box[3] - box[1], 45)
                    self.assertGreater(box[3] - box[1], 30)
                    self.assertTrue(box[1] < 1 if position == "bc" else box[3] > 841, box)
        slide = self.stamp_boxes("page-numbers", {}, (1920, 1080))[0]
        self.assertGreater(slide[3] - slide[1], 40)      # larger on a large page, but still small beside it
        self.assertLess(slide[3] - slide[1], 70)

    def test_mixed_pages_keep_numbers_small_enough_for_a4(self):
        first, second = self.stamp_boxes("page-numbers", {}, (595, 842), (1920, 1080))
        self.assertLess(first[3] - first[1], 40)
        self.assertOnPage(first, (595, 842))
        self.assertOnPage(second, (1920, 1080))

    def test_long_page_number_text_stays_on_the_page(self):
        size = (300, 400)
        self.assertOnPage(self.stamp_boxes("page-numbers", {"format": "A very long title of a report " * 4 + "%p of %P"}, size)[0], size)

    def test_watermark_stays_on_the_page_whatever_its_shape(self):
        sizes = (595, 842), (842, 595), (1920, 1080), (400, 400)
        for text in ("A", "No", "TOP\nSECRET", "TOP\\nSECRET", "a\nb\nc\nd", "DRAFT", "Do not copy this document"):
            for size in sizes:
                with self.subTest(text=text, size=size):
                    self.assertOnPage(self.stamp_boxes("watermark", {"text": text}, size)[0], size)
        for box, size in zip(self.stamp_boxes("watermark", {"text": "A"}, *sizes), sizes):
            self.assertOnPage(box, size)
        # An ordinary word keeps the size it had.
        box = self.stamp_boxes("watermark", {}, (595, 842))[0]
        self.assertGreater(box[2] - box[0], 380)

    def test_page_selection_that_cannot_be_read_is_explained(self):
        for cap in ("extract-pages", "delete-pages", "rotate"):
            for pages in ("1;2", "all", "last"):
                with self.subTest(cap=cap, pages=pages):
                    message = self.invoke(f"document.pdf.{cap}@1", settings={"pages": pages})["error"]["message"]
                    self.assertIn(f"cannot read the page selection '{pages}'", message)
                    self.assertIn("such as 1,3-5", message)
        for cap in ("extract-pages", "delete-pages"):
            self.assertIn("no page is chosen", self.invoke(f"document.pdf.{cap}@1", settings={"pages": " "})["error"]["message"])
        self.assertIn("result", self.invoke("document.pdf.rotate@1", settings={"pages": " "}))      # all pages
        self.assertIn("result", self.invoke("document.pdf.extract-pages@1", settings={"pages": "l"}))

    def test_deleting_every_page_is_explained(self):
        message = self.invoke("document.pdf.delete-pages@1", settings={"pages": "1-2"})["error"]["message"]
        self.assertIn("needs at least one page", message)

    def test_percent_signs_are_printed(self):
        for cap, key, text, expected in (
            ("watermark", "text", "50% off", ["50% off"] * 2),
            ("watermark", "text", "100%", ["100%"] * 2),
            ("watermark", "text", "5%% x", ["5%% x"] * 2),
            ("page-numbers", "format", "%p of %P, 100% done", ["1 of 2, 100% done", "2 of 2, 100% done"]),
        ):
            with self.subTest(text=text):
                res = self.invoke(f"document.pdf.{cap}@1", self.pdf(2), {key: text})
                self.assertEqual(self.stamped(res["result"]["outputs"]["document"]["path"]), expected)
        res = self.invoke("document.pdf.watermark@1", settings={"text": "50%pure"})
        self.assertIn("space between", res.get("error", {}).get("message", ""), res)

    def test_page_selections_may_have_spaces(self):
        source = self.pdf(6)
        for cap, pages, left in (("extract-pages", "2, 4", 2), ("extract-pages", "1 - 3 , 5", 4),
                                 ("delete-pages", "2, 4", 4), ("rotate", "2, 4", 6)):
            res = self.invoke(f"document.pdf.{cap}@1", source, {"pages": pages})
            self.assertEqual(res.get("result", {}).get("outputs", {}).get("document", {}).get("props", {}).get("pages"),
                             left, (cap, pages, res))
        res = self.invoke("document.pdf.extract-pages@1", source, {"pages": "1 2"})
        self.assertIn("error", res)     # never read as page 12

    def test_split_pages_are_listed_in_page_order(self):
        for span, expected in ((1, [str(n) for n in range(1, 13)]), (5, ["1-5", "6-10", "11-12"])):
            res = self.invoke("document.pdf.split@1", self.pdf(12), {"span": span})
            with zipfile.ZipFile(res["result"]["outputs"]["archive"]["path"]) as archive:
                names = [f"pages_{part}.pdf" for part in expected]
                self.assertEqual(archive.namelist(), names + ["manifest.json"])
                self.assertEqual(json.loads(archive.read("manifest.json"))["files"], names)

    def test_merge_includes_only_requested_files(self):
        for extras, count in (("", 1), (SAMPLE_PDF, 2)):
            merged = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": extras})
            props = merged["result"]["outputs"]["document"]["props"]
            self.assertEqual(props["pages"], 2 * count)
            self.assertEqual(props["merged_files"], count)

    def test_merge_titles_keep_each_files_bookmarks_and_destinations(self):
        paths = [shutil.copy(SAMPLE_PDF, os.path.join(self.tmp, name)) for name in ("Café au lait.pdf", "Q1, Q2.pdf")]
        for divider in (False, True):
            with self.subTest(divider=divider):
                res = self.invoke("document.pdf.merge@1", paths[0], {"extra_pdfs": paths[1], "divider": divider})
                with pikepdf.open(res["result"]["outputs"]["document"]["path"]) as doc:
                    destinations = pikepdf.NameTree(doc.Root.Names.Dests)
                    with doc.open_outline() as outline:
                        self.assertEqual([item.title for item in outline.root], ["Café au lait", "Q1, Q2"])
                        for page, item in zip((0, 2 + int(divider)), outline.root):
                            self.assertEqual([child.title for child in item.children], ["CreativeWorkshop", "Page Two"])
                            self.assertEqual(destinations[str(item.destination)][0].objgen, doc.pages[page].objgen)

    def test_merge_uses_original_titles_when_paths_are_snapshots(self):
        settings = {"extra_pdfs": SAMPLE_PDF, "_bookmark_titles": ["Résumé", "Appendix A"]}
        res = self.invoke("document.pdf.merge@1", settings=settings)
        with pikepdf.open(res["result"]["outputs"]["document"]["path"]) as doc:
            self.assertEqual(str(doc.Root.Outlines.First.Title), "Résumé")
            self.assertEqual(str(doc.Root.Outlines.Last.Title), "Appendix A")
        res = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": SAMPLE_PDF, "bookmarks": False})
        self.assertEqual(res["result"]["outputs"]["document"]["props"]["pages"], 4)

    def test_duplicate_titles_do_not_take_another_files_name(self):
        settings = {"extra_pdfs": f"{SAMPLE_PDF},{SAMPLE_PDF}", "_bookmark_titles": ["A", "A", "A (2)"]}
        res = self.invoke("document.pdf.merge@1", settings=settings)
        with pikepdf.open(res["result"]["outputs"]["document"]["path"]) as doc:
            with doc.open_outline() as outline:
                self.assertEqual([item.title for item in outline.root], ["A", "A (3)", "A (2)"])

    def test_merge_accepts_commas_in_file_and_folder_names(self):
        folder = os.path.join(self.tmp, "Smith, Jones, Ltd")
        os.mkdir(folder)
        paths = [shutil.copy(SAMPLE_PDF, os.path.join(folder, name)) for name in ("plain.pdf", "a, b.pdf")]
        merged = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": ", ".join(paths)})
        self.assertEqual(merged["result"]["outputs"]["document"]["props"]["merged_files"], 3)
        gone = os.path.join(self.tmp, "gone.pdf")
        res = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": f"{gone},{paths[0]}"})
        self.assertTrue(res["error"]["message"].endswith("gone.pdf"), res)
        res = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": f"{gone},{gone[:-4]}2.pdf"})
        self.assertTrue(res["error"]["message"].endswith("gone.pdf"), res)
        both = shutil.copy(SAMPLE_PDF, paths[0] + ", b.pdf")     # "plain.pdf" exists as well, "b.pdf" does not
        merged = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": both})
        self.assertEqual(merged["result"]["outputs"]["document"]["props"]["merged_files"], 2)

    def test_missing_pdf_in_folder_with_a_dot_and_a_comma(self):
        folder = os.path.join(self.tmp, "Smith.Ltd, Jones, Inc")
        os.mkdir(folder)
        gone = os.path.join(folder, "gone.pdf")
        res = self.invoke("document.pdf.merge@1", settings={"extra_pdfs": f"{gone},{SAMPLE_PDF}"})
        self.assertTrue(res["error"]["message"].endswith(gone), res)

    def test_rotate_outside_document_fails(self):
        res = self.invoke("document.pdf.rotate@1", settings={"pages": "5"})
        self.assertIn("matches no page", res.get("error", {}).get("message", ""), res)
        out = self.invoke("document.pdf.rotate@1", settings={"pages": "2,5"})["result"]["outputs"]["document"]
        self.assertEqual(out["props"]["pages"], 2)
        self.assertEqual(os.listdir(os.path.dirname(out["path"])).count("selection.pdf"), 0)

    def test_extract_images_outside_document_fails(self):
        res = self.invoke("document.extract.images@1", settings={"pages": "9"})
        self.assertIn("matches no page", res["error"]["message"])
        self.assertIn("result", self.invoke("document.extract.images@1", settings={"pages": "1"}))

    def test_read_form_does_not_hide_pdf_errors(self):
        malformed = os.path.join(self.tmp, "broken.pdf")
        with open(malformed, "wb") as f:
            f.write(b"bad PDF")
        response = self.invoke("document.pdf.read-form@1", pdf_path=malformed)
        self.assertEqual(response["error"]["data"]["code"], "provider.failed")

    def mixed(self):
        """A tall Letter page, a wide one, a small one and a tall one that is shown turned; each has a mark and a link."""
        path = os.path.join(self.tmp, "mixed.pdf")
        with pikepdf.new() as pdf:
            for wide, high, turned in ((612, 792, 0), (792, 612, 0), (300, 400, 0), (612, 792, 90)):
                page = pdf.add_blank_page(page_size=(wide, high))
                page.Contents = pdf.make_stream(b"1 0 0 rg 0 0 %d %d re f" % (wide, high))
                page.Annots = pdf.make_indirect([pikepdf.Dictionary(
                    Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=[0, 0, wide, high], Border=[0, 0, 0],
                    A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String("https://example.com")))])
                page.Rotate = turned
            pdf.save(path)
        return path

    def sizes(self, reply):
        """The pages in millimetres as they are shown, with the share of the paper that the link covers."""
        shown = []
        with pikepdf.open(reply["result"]["outputs"]["document"]["path"]) as pdf:
            for page in pdf.pages:
                left, bottom, right, top = (float(n) for n in page.mediabox)
                wide, high = right - left, top - bottom
                x0, y0, x1, y1 = (float(n) for n in page.Annots[0].Rect)
                share = abs((x1 - x0) * (y1 - y0)) / (wide * high)
                if int(page.get("/Rotate", 0)) % 180:
                    wide, high = high, wide
                shown.append((round(wide * 25.4 / 72), round(high * 25.4 / 72), round(share, 1)))
        return shown

    def resize(self, **settings):
        return self.invoke("document.pdf.resize-pages@1", self.mixed(), settings)

    def test_resize_gives_every_page_one_paper_size(self):
        reply = self.resize(size="a4")
        self.assertEqual([size[:2] for size in self.sizes(reply)], [(210, 297), (297, 210), (210, 297), (297, 210)])
        self.assertTrue(all(share >= 0.9 for *_, share in self.sizes(reply)), self.sizes(reply))    # links move along
        self.assertEqual(reply["result"]["outputs"]["document"]["props"]["changed_pages"], 4)

    def test_resize_orientation_and_turning(self):
        flat = self.sizes(self.resize(size="a4", orientation="portrait"))
        self.assertEqual({size[:2] for size in flat}, {(210, 297)})
        self.assertLess(flat[1][2], 0.7)            # the wide page is smaller, and still the right way up
        turned = self.sizes(self.resize(size="a4", orientation="portrait", turn=True))
        self.assertEqual({size[:2] for size in turned}, {(210, 297)})
        self.assertGreaterEqual(turned[1][2], 0.9)
        self.assertEqual({size[:2] for size in self.sizes(self.resize(size="a5", orientation="landscape"))}, {(210, 148)})

    def test_resize_only_some_pages(self):
        for pages in ("3", " 3 - 3 "):
            reply = self.resize(size="a5", pages=pages)
            self.assertEqual([size[:2] for size in self.sizes(reply)], [(216, 279), (279, 216), (148, 210), (279, 216)])
            self.assertEqual(reply["result"]["outputs"]["document"]["props"]["changed_pages"], 1)
        self.assertIn("matches no page", self.resize(size="a5", pages="9")["error"]["message"])

    def test_resize_uses_page_selection_syntax(self):
        for selection in ("2,l", "even", "2, 4-"):
            with self.subTest(selection=selection):
                reply = self.resize(size="a5", pages=selection)
                self.assertEqual([size[:2] for size in self.sizes(reply)],
                                 [(216, 279), (210, 148), (106, 141), (210, 148)])
        self.assertIn("cannot read the page selection", self.resize(pages="oops")["error"]["message"])

    def test_resize_to_a_custom_size(self):
        sizes = self.sizes(self.resize(size="custom", width=200, height=100))
        self.assertEqual({size[:2] for size in sizes}, {(200, 100)})
        self.assertIn("needs both width and height", self.resize(size="custom", width=200)["error"]["message"])


if __name__ == "__main__":
    unittest.main()
