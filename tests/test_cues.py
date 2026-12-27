"""Standard-library tests for the public timing template, with no media or lyrics."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "CodeMV_Final" / "subs" / "cues.py"
spec = importlib.util.spec_from_file_location("public_cues", SCRIPT)
cues = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cues)


def table(rows):
    """Make the indented Markdown table format used by the local importer."""
    out = []
    last = None
    for section, text in rows:
        if section != last:
            out.extend([f"- ### 段落 {section}", "  | 日文 | Notes |", "  | :----: | --- |"])
            last = section
        out.append(f"  | {text} \t | ignored |")
    return "\n".join(out)


class CueTests(unittest.TestCase):
    def test_placeholder_timing_and_layout(self):
        result = cues.build(placeholder=True)
        self.assertEqual([r["id"] for r in result], list(range(1, 64)))
        self.assertEqual([sum(r["section"] == s for r in result) for s in range(1, 6)],
                         [6, 17, 18, 15, 7])
        self.assertEqual(sum(len(r["parts"]) for r in result), 139)
        text = "".join(r["text"] for r in result)
        self.assertLessEqual(set(text), set("●◆■\u3000"))
        self.assertEqual((len(text), text.count("\u3000")), (709, 4))
        self.assertEqual(result[0]["start"], 2.55)
        self.assertEqual(result[-1]["end"], 243.29)
        self.assertEqual([p["start"] for p in result[12]["parts"]],
                         [47.91, 49.84, 53.35, 54.13, 54.86])
        self.assertEqual([len(p["text"]) for p in result[12]["parts"]], [2, 2, 2, 2, 4])
        end = 0
        for row in result:
            self.assertLessEqual(end, row["start"])
            self.assertEqual(row["parts"][0]["start"], row["start"])
            self.assertEqual("".join(p["text"] for p in row["parts"]), row["text"])
            starts = [p["start"] for p in row["parts"]] + [row["end"]]
            self.assertTrue(all(a < b for a, b in zip(starts, starts[1:])))
            end = row["end"]

    def test_markdown_and_offsets(self):
        rows = list(cues.placeholders())
        # A non-BMP character occupies a single Python code point.
        rows[0] = (1, "\U0001f7e0ABCD123456")
        rows[1] = (1, "abcd!efghi")
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.md"
            source.write_text(table(rows), encoding="utf-8-sig")
            result = cues.build(source)
        self.assertEqual([p["text"] for p in result[0]["parts"]], ["\U0001f7e0ABCD", "123456"])
        self.assertEqual([p["text"] for p in result[1]["parts"]], ["abcd!", "efghi"])
        self.assertEqual([(r["section"], r["text"]) for r in result], rows)
        self.assertTrue(result[5]["parts"][0]["text"].endswith("\u3000"))

    def test_reject_invalid_table_without_printing_input(self):
        rows = list(cues.placeholders())
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.md"
            source.write_text(table(rows[:-1]), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "sections"):
                cues.build(source)
            rows[0] = (1, "private")
            source.write_text(table(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Cue 1") as exc:
                cues.build(source)
            self.assertNotIn("private", str(exc.exception))

    def test_cli_placeholder_and_legacy_arguments(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as log:
            folder = Path(tmp)
            source = folder / "source.md"
            preview = folder / "preview" / "cues.json"
            actual = folder / "actual.json"
            cues.main(["--placeholder", "-o", str(preview)])
            source.write_text(table(cues.placeholders()), encoding="utf-8")
            cues.main([str(source), str(actual)])
            self.assertEqual(preview.read_bytes(), actual.read_bytes())
            self.assertEqual(json.loads(preview.read_text("utf-8")), cues.build(placeholder=True))
            self.assertIn("63 lines, 139 phrases", log.getvalue())
            self.assertNotIn("●", log.getvalue())

    def test_placeholder_cannot_overwrite_markdown(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            source = Path(tmp) / "source.md"
            source.write_text("keep", encoding="utf-8")
            with self.assertRaises(SystemExit):
                cues.main(["--placeholder", str(source)])
            self.assertEqual(source.read_text("utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
