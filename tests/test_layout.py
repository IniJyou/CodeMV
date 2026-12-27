"""Exercise the subtitle pipeline without touching local assets or generated cues."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


FINAL = Path(__file__).resolve().parents[1] / "CodeMV_Final"


class LayoutTests(unittest.TestCase):
    def test_public_score_and_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            for name in ("extras", "score", "lyrics", "pack", "ink", "marks"):
                shutil.copyfile(FINAL / "src" / (name + ".py"), src / (name + ".py"))

            def run(*args):
                return subprocess.check_output(
                    [sys.executable, "-B", *args], cwd=src, text=True, encoding="utf-8"
                )

            dest = root / "subs" / "cues.json"
            run(FINAL / "subs" / "cues.py", "--placeholder", "-o", dest)
            run("extras.py")
            result = run("-c", """
from score import SCORE, SLOT, W, H
from lyrics import layout
assert set(SCORE) == set(SLOT) - {None}
for shot in SCORE:
    box = layout(shot)
    assert 0 <= box.left < box.right <= W, shot.cue
    assert 0 <= box.top < box.bottom <= H, shot.cue
print(len(SCORE), len(SLOT), sum(len(layout(s).chars) for s in SCORE))
""")
            self.assertEqual(result.strip(), "76 5908 705")
            script = (root / "timeline.js").read_text(encoding="utf-8")
            rows = json.loads(script.removeprefix("const lyrics = ").strip().removesuffix(";"))
            self.assertEqual(len(rows), 63)
            self.assertEqual(sum(len(row[4]) for row in rows), 139)
            srt = (root / "subs" / "日本語.srt").read_text(encoding="utf-8-sig")
            self.assertEqual(srt.count(" --> "), 63)
            self.assertEqual(srt.splitlines()[2::4], [r[2] for r in rows])


if __name__ == "__main__":
    unittest.main()
