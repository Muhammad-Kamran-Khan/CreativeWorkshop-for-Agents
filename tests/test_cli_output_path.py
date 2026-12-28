import importlib.util
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "interface_cli_machine", ROOT / "interfaces/interface-cli/src/machine.py"
)
CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLI)


class CliOutputPathTest(unittest.TestCase):
    def test_symlinked_directory_followed_by_dotdot(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            real_sub = base / "real" / "sub"
            real_sub.mkdir(parents=True)
            work = base / "work"
            work.mkdir()
            try:
                os.symlink(real_sub, work / "link", target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            source = base / "source.png"
            source.write_bytes(b"png")
            output = str(work / "link" / ".." / "new" / "out.png")
            written = object.__new__(CLI.CLI)._write({"path": str(source), "format": "png"}, str(source), "target", output, 1)
            self.assertEqual(written, output)
            # Windows collapses link/.. before following the link. POSIX follows it first.
            expected, other = (work, real_sub.parent) if os.name == "nt" else (real_sub.parent, work)
            self.assertEqual((expected / "new" / "out.png").read_bytes(), b"png")
            self.assertFalse((other / "new").exists())

    def run_block(self, output, made, settings=None, choices=None, kind="Image", folder=""):
        """Run a block that makes a `made` file with -o `output`; what it was asked for, and what was written."""
        types = {"png": "Image", "jpg": "Image", "jpeg": "Image", "webp": "Image", "tif": "Image", "json": "Data",
                 "mp3": "Audio", "ogg": "Audio", "opus": "Audio", "palette": "Palette", "txt": "Text", "zip": "Archive"}
        block = {"settings": {"format": {"enum": choices}} if choices else {}, "inputs": {}}
        registry = mock.Mock()
        registry.block.return_value = block
        registry.type_for_file.side_effect = lambda path, expected=None: types.get(path.rpartition(".")[2].lower())
        pipeline = mock.Mock()
        pipeline.plan.return_value = {"outputs": {"file": kind}}
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            source.write_bytes(b"new")
            target = Path(tmp) / folder / output
            target.parent.mkdir(exist_ok=True)
            if not output.endswith("/"):
                target.write_bytes(b"old")

            def run(target, files, settings, on_step, constraints):
                ref = {"path": str(source), "type": kind, "format": (settings or {}).get("format", made)}
                return [{"input": files[0], "output": ref, "outputs": {"file": ref}}]

            pipeline.run.side_effect = run
            where = str(target) + ("/" if output.endswith("/") else "")
            with redirect_stdout(StringIO()):
                try:
                    CLI.CLI(pipeline, registry, None).cmd_run(["a.block", "photo.png"], {"output": where, "settings": settings or {}})
                finally:
                    written = target.read_bytes() if target.is_file() else None
                    self.assertEqual(pipeline.run.call_count, 1)
                    asked = pipeline.run.call_args.args[2]
                    self.last = asked, written
        return asked, written

    def test_the_ending_picks_the_format(self):
        choices = ["png", "jpeg", "webp", "tiff"]
        for output, format in (("a.webp", "webp"), ("a.JPG", "jpeg"), ("a.tif", "tiff"), ("a.png", "png")):
            with self.subTest(output):
                self.assertEqual(self.run_block(output, "png", choices=choices), ({"format": format}, b"new"))
        self.assertEqual(self.run_block("a.opus", "mp3", choices=["mp3", "ogg", "opus"], kind="Audio")[0], {"format": "opus"})

    def test_plan_and_run_pick_the_same_format(self):
        registry, pipeline = mock.Mock(), mock.Mock()
        registry.block.return_value = {"settings": {"to": {"enum": ["csv", "md"]}}}
        pipeline.plan.return_value = {"recipe": "a.block", "input": "Document", "output": "Document",
                                      "files": 1, "steps": []}
        with redirect_stdout(StringIO()):
            CLI.CLI(pipeline, registry, None).cmd_plan(["a.block", "book.docx"], {"output": "notes.markdown"})
        self.assertEqual(pipeline.plan.call_args.args[2], {"to": "md"})

    def test_audio_extension_only_promises_opus_when_available(self):
        with self.assertRaises(RuntimeError) as caught:
            self.run_block("a.opus", "ogg", choices=["wav", "ogg"], kind="Audio")
        self.assertEqual(caught.exception.error["code"], "output.wrong-format")
        self.assertEqual(self.last, ({}, b"old"))

    def test_a_name_without_a_known_format_changes_nothing(self):
        for output in ("result", "a.backup", "folder/"):
            with self.subTest(output):
                self.assertEqual(self.run_block(output, "png", choices=["png", "webp"])[0], {})

    def test_a_wrong_ending_is_refused_and_the_old_file_stays(self):
        for output, made, options in (("a.txt", "png", {}), ("a.jpg", "png", {}), ("a.png", "svg", {}), ("a.mp3", "wav", {}), ("a.png", "zip", {}),
                                      ("a.png", "png", {"settings": {"format": "webp"}, "choices": ["png", "webp"]})):
            with self.subTest(output, made=made), self.assertRaises(RuntimeError) as caught:
                self.run_block(output, made, **options)
            self.assertEqual(caught.exception.error["code"], "output.wrong-format")
            self.assertEqual(self.last[1], b"old")

    def test_other_names_for_the_same_format_are_fine(self):
        for output, made, kind in (("a.jpg", "jpeg", "Image"), ("a.ogg", "opus", "Audio"), ("a.palette", "json", "Palette"),
                                   ("a.txt", "json", "Data"), ("a.unknown", "png", "Image")):
            with self.subTest(output, made=made):
                self.assertEqual(self.run_block(output, made, kind=kind)[1], b"new")

    def test_a_reader_that_leaves_early_gets_no_traceback(self):
        proc = subprocess.Popen([sys.executable, str(ROOT / "assembly/compose.py"), "search"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        proc.stdout.close()
        errors = proc.stderr.read()
        proc.stderr.close()
        proc.wait()
        self.assertEqual(errors, b"")


if __name__ == "__main__":
    unittest.main()
