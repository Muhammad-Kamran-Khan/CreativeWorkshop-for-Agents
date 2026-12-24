import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "assembly"))
from compose import compose  # noqa: E402

FIXTURE = str(ROOT / "conformance" / "fixtures" / "image" / "landscape.png")


class BatchOutputPathTest(unittest.TestCase):
    def test_named_output_file_is_rejected_for_multiple_inputs(self):
        cli = compose(str(ROOT / "assembly" / "default.yaml"))["interface"]
        with tempfile.TemporaryDirectory() as folder:
            a, b = os.path.join(folder, "a.png"), os.path.join(folder, "b.png")
            shutil.copyfile(FIXTURE, a)
            shutil.copyfile(FIXTURE, b)
            named = os.path.join(folder, "out.png")
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(cli.main(["run", "image.adjust.invert", a, b, "-o", named]), 1)
            self.assertIn("output.needs-folder", err.getvalue())
            self.assertFalse(os.path.exists(named))

            folder_out = os.path.join(folder, "out")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["run", "image.adjust.invert", a, b, "-o", folder_out]), 0)
            self.assertEqual(sorted(os.listdir(folder_out)), ["a.invert.png", "b.invert.png"])


if __name__ == "__main__":
    unittest.main()
