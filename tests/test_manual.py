"""Tests for the hand-rolled PDF writer the manual is built with.

There is no library behind it, so the things a library would guarantee have
to be checked here: that the cross-reference table points at the objects it
claims to, that nothing is written off the page, and that a PNG survives the
round trip into an image stream.
"""
import os
import re
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

from minipdf import Pdf, read_png, text_width, wrap      # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def a_png(path, w=8, h=4):
    """A small RGB PNG, written the way tools/shots.py writes them."""
    rgb = bytearray()
    for y in range(h):
        for x in range(w):
            rgb += bytes(((x * 31) % 256, (y * 61) % 256, (x * y) % 256))
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += rgb[y * w * 3:(y + 1) * w * 3]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n"
                 + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                 + chunk(b"IEND", b""))
    return bytes(rgb)


class TestTextMetrics(unittest.TestCase):
    def test_widths_are_per_character_not_a_guess(self):
        # An i is narrower than an m in Helvetica; a monospace assumption
        # would wrap every paragraph in the manual at the wrong place.
        self.assertLess(text_width("iiii", "F1", 10),
                        text_width("mmmm", "F1", 10))

    def test_bold_is_wider_than_regular(self):
        self.assertGreater(text_width("handling", "F2", 10),
                           text_width("handling", "F1", 10))

    def test_wrapping_respects_the_measured_width(self):
        words = "the quick brown fox jumps over the lazy dog " * 4
        for limit in (120.0, 240.0, 400.0):
            with self.subTest(limit=limit):
                for line in wrap(words, "F1", 10, limit):
                    self.assertLessEqual(text_width(line, "F1", 10), limit)

    def test_newlines_start_new_lines(self):
        self.assertEqual(len(wrap("one\ntwo\nthree", "F1", 10, 500)), 3)

    def test_a_word_longer_than_the_line_still_comes_out(self):
        out = wrap("short " + "x" * 200, "F1", 10, 100.0)
        self.assertIn("x" * 200, out)


class TestPngReading(unittest.TestCase):
    def test_a_png_survives_the_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.png")
            expected = a_png(path, 8, 4)
            w, h, rgb = read_png(path)
            self.assertEqual((w, h), (8, 4))
            self.assertEqual(rgb, bytes(expected))

    def test_the_repo_screenshots_read(self):
        docs = os.path.join(ROOT, "docs")
        shots = [f for f in os.listdir(docs) if f.endswith(".png")]
        self.assertTrue(shots, "no screenshots in docs/")
        for name in shots:
            with self.subTest(shot=name):
                w, h, rgb = read_png(os.path.join(docs, name))
                self.assertEqual(len(rgb), w * h * 3)

    def test_it_refuses_what_it_cannot_read(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "nope.png")
            with open(path, "wb") as fh:
                fh.write(b"not a png at all")
            with self.assertRaises(ValueError):
                read_png(path)


class TestPdfStructure(unittest.TestCase):
    """A reader has to be able to find every object from the xref table."""

    def build(self, directory):
        img = os.path.join(directory, "t.png")
        a_png(img, 20, 10)
        pdf = Pdf()
        pdf.heading("A heading")
        pdf.para("Body text. " * 40)
        pdf.bullet("A bullet that is long enough to need wrapping " * 3)
        pdf.image(img, "a caption")
        pdf.page_break()
        pdf.para("On the second page.")
        pdf.number_pages()
        out = os.path.join(directory, "t.pdf")
        pdf.save(out)
        with open(out, "rb") as fh:
            return pdf, fh.read()

    def test_every_xref_offset_lands_on_its_object(self):
        with tempfile.TemporaryDirectory() as d:
            _, data = self.build(d)
            start = int(data[data.rindex(b"startxref"):].split()[1])
            lines = data[start:].split(b"\n")
            count = int(lines[1].split()[1])
            for i, ln in enumerate(lines[2:2 + count]):
                off, _, kind = ln.split()
                if kind == b"n":
                    self.assertTrue(
                        data[int(off):].startswith(f"{i} 0 obj".encode()),
                        f"object {i} is not at offset {int(off)}")

    def test_nothing_refers_to_an_object_that_is_not_there(self):
        with tempfile.TemporaryDirectory() as d:
            _, data = self.build(d)
            defined = {int(m.group(1))
                       for m in re.finditer(rb"(?m)^(\d+) 0 obj", data)}
            used = {int(m.group(1)) for m in re.finditer(rb"(\d+) 0 R", data)}
            self.assertEqual(used - defined, set())

    def test_the_page_count_matches_the_pages(self):
        with tempfile.TemporaryDirectory() as d:
            pdf, data = self.build(d)
            m = re.search(rb"/Type /Pages /Count (\d+) /Kids \[(.*?)\]", data)
            kids = re.findall(rb"(\d+) 0 R", m.group(2))
            self.assertEqual(int(m.group(1)), len(kids))
            self.assertEqual(len(kids), len(pdf.pages))

    def test_the_image_stream_is_the_size_it_says(self):
        with tempfile.TemporaryDirectory() as d:
            _, data = self.build(d)
            m = re.search(rb"(?ms)^\d+ 0 obj\n(<<[^>]*?/Subtype /Image.*?>>)"
                          rb"\nstream\n", data)
            self.assertIsNotNone(m, "no image stream in the document")
            head = m.group(1)
            n = int(re.search(rb"/Length (\d+)", head).group(1))
            w = int(re.search(rb"/Width (\d+)", head).group(1))
            h = int(re.search(rb"/Height (\d+)", head).group(1))
            self.assertEqual(len(zlib.decompress(data[m.end():m.end() + n])),
                             w * h * 3)

    def test_nothing_is_written_off_the_page(self):
        with tempfile.TemporaryDirectory() as d:
            pdf, data = self.build(d)
            for m in re.finditer(rb"(?ms)^\d+ 0 obj\n(<<.*?>>)\nstream\n", data):
                head = m.group(1)
                if b"/Subtype /Image" in head:
                    continue
                n = int(re.search(rb"/Length (\d+)", head).group(1))
                ops = zlib.decompress(data[m.end():m.end() + n]).decode("latin-1")
                for x, y in re.findall(r"([\d.]+) ([\d.]+) Td", ops):
                    self.assertTrue(0 <= float(x) <= pdf.w, x)
                    self.assertTrue(0 <= float(y) <= pdf.h, y)

    def test_page_numbers_are_stamped_on_all_but_the_first(self):
        with tempfile.TemporaryDirectory() as d:
            pdf, _ = self.build(d)
            self.assertFalse(any("of 2)" in op for op in pdf.pages[0]))
            self.assertTrue(any("(2 of 2)" in op for op in pdf.pages[1]))


class TestTheManualItself(unittest.TestCase):
    """The built manual is committed, so it can be checked as it stands."""

    PDF = os.path.join(ROOT, "docs", "Ultimate-Strategy-Dash-Manual.pdf")

    def setUp(self):
        if not os.path.exists(self.PDF):
            self.skipTest("docs/Ultimate-Strategy-Dash-Manual.pdf has not been built")
        with open(self.PDF, "rb") as fh:
            self.data = fh.read()

    def words(self):
        out = []
        for m in re.finditer(rb"(?ms)^\d+ 0 obj\n(<<.*?>>)\nstream\n", self.data):
            head = m.group(1)
            if b"/Subtype /Image" in head:
                continue
            n = int(re.search(rb"/Length (\d+)", head).group(1))
            ops = zlib.decompress(self.data[m.end():m.end() + n]).decode("latin-1")
            out += re.findall(r"\((.*?)\) Tj", ops)
        return " ".join(out)

    def test_it_is_a_pdf(self):
        self.assertTrue(self.data.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", self.data[-32:])

    def test_it_carries_the_install_steps(self):
        text = self.words()
        for probe in ("Add python.exe to PATH", "discover.bat",
                      "practice.bat", "run.bat",
                      "rFactor2SharedMemoryMapPlugin64.dll"):
            with self.subTest(probe=probe):
                self.assertIn(probe, text)

    def test_it_explains_the_choices_and_the_assumptions(self):
        text = self.words()
        for probe in ("virtual energy", "fill TO", "Monte Carlo",
                      "pit lane", "median", "knife edge",
                      "The choices behind the numbers",
                      "The assumptions, and where they can be wrong"):
            with self.subTest(probe=probe):
                self.assertIn(probe, text)

    def test_it_shows_the_overlay(self):
        images = len(re.findall(rb"/Subtype /Image", self.data))
        self.assertGreaterEqual(images, 4)


if __name__ == "__main__":
    unittest.main()


class TestTheChangelog(unittest.TestCase):
    """docs/CHANGELOG.md is the one source; the PDF is built from it."""

    MD = os.path.join(ROOT, "docs", "CHANGELOG.md")
    PDF = os.path.join(ROOT, "docs", "Ultimate-Strategy-Dash-Changelog.pdf")

    def versions(self):
        with open(self.MD, encoding="utf-8") as fh:
            return re.findall(r"(?m)^## (\d+\.\d+\.\d+) \S+ (\d{4}-\d{2}-\d{2})$",
                              fh.read())

    def test_the_app_is_the_newest_version_in_the_changelog(self):
        # The rule: every change that reaches the app bumps __version__ and
        # adds its entry in the same commit. This is what catches one half.
        sys.path.insert(0, ROOT)
        from lmufuel import __version__
        self.assertEqual(self.versions()[0][0], __version__)

    def test_versions_run_newest_first_without_repeats(self):
        nums = [tuple(map(int, v.split("."))) for v, _ in self.versions()]
        self.assertEqual(nums, sorted(nums, reverse=True))
        self.assertEqual(len(nums), len(set(nums)))
        self.assertEqual(nums[-1], (1, 0, 0))

    def test_the_pdf_is_built_from_it_and_says_the_same(self):
        import changelog
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "c.pdf")
            changelog.build(self.MD, out)
            with open(out, "rb") as fh:
                data = fh.read()
        self.assertTrue(data.startswith(b"%PDF-"))
        text = ""
        for m in re.finditer(rb"(?ms)^\d+ 0 obj\n(<<.*?>>)\nstream\n", data):
            n = int(re.search(rb"/Length (\d+)", m.group(1)).group(1))
            ops = zlib.decompress(data[m.end():m.end() + n]).decode("latin-1")
            text += " ".join(re.findall(r"\((.*?)\) Tj", ops)) + " "
        for version, _ in self.versions():
            self.assertIn(version, text)
        # Nothing outside Latin-1 reached the page as a "?".
        self.assertNotIn("?", text.replace("?)", ""))

    def test_markdown_marks_do_not_reach_the_page(self):
        import changelog
        self.assertEqual(changelog.plain("**Bold** and `code` \u2014 x \u2192 y"),
                         "Bold and code - x -> y")
