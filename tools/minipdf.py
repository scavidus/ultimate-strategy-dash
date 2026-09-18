"""A small PDF writer, and just enough of a PNG reader to feed it.

The app is stdlib-only and so is the manual that documents it, which rules
out every PDF library there is. What is actually needed here is narrow:
flowed text in three weights, headings, bullets, and screenshots placed
inline. That is a couple of hundred lines rather than a dependency.

Only the base-14 fonts are used, so nothing has to be embedded - but their
widths do have to be known, or wrapping is guesswork. The tables below are
Adobe's, in 1/1000 em.
"""
from __future__ import annotations

import zlib

# Helvetica and Helvetica-Bold advance widths for ASCII 32-126.
_HELV = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)
_HELV_BOLD = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
)
WIDTHS = {"F1": _HELV, "F2": _HELV_BOLD, "F3": _HELV}   # F3 = oblique, same set
FONTS = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Helvetica-Oblique"}


def text_width(s: str, font: str, size: float) -> float:
    table = WIDTHS[font]
    total = 0
    for ch in s:
        i = ord(ch) - 32
        total += table[i] if 0 <= i < len(table) else 556
    return total * size / 1000.0


def wrap(s: str, font: str, size: float, width: float) -> list[str]:
    """Greedy wrap on spaces, measured in the font the text is set in."""
    lines: list[str] = []
    for para in s.split("\n"):
        words, line = para.split(), ""
        for word in words:
            trial = f"{line} {word}".strip()
            if line and text_width(trial, font, size) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
    return lines


def _esc(s: str) -> bytes:
    out = s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    return out.encode("latin-1", "replace")


def read_png(path: str) -> tuple[int, int, bytes]:
    """(width, height, RGB bytes) for an 8-bit non-interlaced PNG.

    Enough for the screenshots this repo makes, and it says so loudly rather
    than quietly mangling anything else.
    """
    import struct
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG")
    pos, idat = 8, bytearray()
    w = h = depth = colour = 0
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            w, h, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or colour not in (2, 6) or interlace:
                raise ValueError(
                    f"{path}: only 8-bit RGB/RGBA, non-interlaced PNGs are read "
                    f"(got depth {depth}, colour type {colour})")
        elif tag == b"IDAT":
            idat += body
        elif tag == b"IEND":
            break

    chan = 3 if colour == 2 else 4
    raw = zlib.decompress(bytes(idat))
    stride = w * chan
    out = bytearray(h * w * 3)
    prev = bytearray(stride)
    at = 0
    for y in range(h):
        filt = raw[at]
        line = bytearray(raw[at + 1:at + 1 + stride])
        at += 1 + stride
        for i in range(stride):
            a = line[i - chan] if i >= chan else 0
            b = prev[i]
            c = prev[i - chan] if i >= chan else 0
            if filt == 1:
                line[i] = (line[i] + a) & 0xFF
            elif filt == 2:
                line[i] = (line[i] + b) & 0xFF
            elif filt == 3:
                line[i] = (line[i] + (a + b) // 2) & 0xFF
            elif filt == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        for x in range(w):
            src, dst = x * chan, (y * w + x) * 3
            out[dst:dst + 3] = line[src:src + 3]
        prev = line
    return w, h, bytes(out)


class Pdf:
    """Flowed text and images down A4 pages, with automatic page breaks."""

    def __init__(self, width: float = 595.28, height: float = 841.89,
                 margin: float = 56.0) -> None:
        self.w, self.h, self.margin = width, height, margin
        self.pages: list[list[str]] = []
        self.images: dict[str, tuple[int, int, bytes]] = {}
        self._page_images: list[set[str]] = []
        self.y = 0.0
        self._new_page()

    # -- page handling -----------------------------------------------------

    @property
    def text_width(self) -> float:
        return self.w - 2 * self.margin

    def _new_page(self) -> None:
        self.pages.append([])
        self._page_images.append(set())
        self.y = self.h - self.margin

    def space(self, amount: float) -> None:
        self.y -= amount

    def need(self, amount: float) -> None:
        """Start a new page unless `amount` of vertical room is left."""
        if self.y - amount < self.margin:
            self._new_page()

    def page_break(self) -> None:
        if self.pages[-1]:
            self._new_page()

    # -- content -----------------------------------------------------------

    def line(self, s: str, font: str = "F1", size: float = 10.0,
             colour: tuple = (0, 0, 0), indent: float = 0.0,
             leading: float = 1.45) -> None:
        self.need(size * leading)
        self.y -= size * leading
        r, g, b = colour
        self.pages[-1].append(
            f"BT /{font} {size:.2f} Tf {r:.3f} {g:.3f} {b:.3f} rg "
            f"{self.margin + indent:.2f} {self.y:.2f} Td "
            f"({_esc(s).decode('latin-1')}) Tj ET")

    def para(self, s: str, font: str = "F1", size: float = 10.0,
             colour: tuple = (0, 0, 0), indent: float = 0.0,
             after: float = 7.0) -> None:
        for ln in wrap(s, font, size, self.text_width - indent):
            self.line(ln, font, size, colour, indent)
        self.space(after)

    def heading(self, s: str, size: float = 15.0, top: float = 16.0) -> None:
        self.need(size * 3)
        self.space(top)
        self.line(s, "F2", size, (0.05, 0.09, 0.16))
        self.space(5.0)

    def subheading(self, s: str, size: float = 11.0) -> None:
        self.need(size * 4)
        self.space(9.0)
        self.line(s, "F2", size, (0.12, 0.22, 0.34))
        self.space(3.0)

    def bullet(self, s: str, marker: str = "-", size: float = 10.0,
               indent: float = 12.0) -> None:
        lines = wrap(s, "F1", size, self.text_width - indent - 12)
        for i, ln in enumerate(lines):
            if i == 0:
                self.need(size * 1.45)
                self.y -= size * 1.45
                self.pages[-1].append(
                    f"BT /F1 {size:.2f} Tf 0 0 0 rg "
                    f"{self.margin + indent:.2f} {self.y:.2f} Td "
                    f"({_esc(marker).decode('latin-1')}) Tj ET")
                self.pages[-1].append(
                    f"BT /F1 {size:.2f} Tf 0 0 0 rg "
                    f"{self.margin + indent + 12:.2f} {self.y:.2f} Td "
                    f"({_esc(ln).decode('latin-1')}) Tj ET")
            else:
                self.line(ln, "F1", size, indent=indent + 12)
        self.space(3.0)

    def rule(self, colour: tuple = (0.8, 0.82, 0.85)) -> None:
        self.need(10)
        self.y -= 6
        r, g, b = colour
        self.pages[-1].append(
            f"{r:.3f} {g:.3f} {b:.3f} RG 0.7 w {self.margin:.2f} {self.y:.2f} m "
            f"{self.w - self.margin:.2f} {self.y:.2f} l S")
        self.space(4)

    def image(self, path: str, caption: str = "", max_width: float = 0.0) -> None:
        if path not in self.images:
            self.images[path] = read_png(path)
        w, h, _ = self.images[path]
        draw_w = min(max_width or self.text_width, self.text_width)
        draw_h = draw_w * h / w
        self.need(draw_h + (16 if caption else 6))
        self.y -= draw_h
        name = f"Im{list(self.images).index(path)}"
        self._page_images[-1].add(path)
        x = self.margin + (self.text_width - draw_w) / 2
        self.pages[-1].append(
            f"q {draw_w:.2f} 0 0 {draw_h:.2f} {x:.2f} {self.y:.2f} cm /{name} Do Q")
        self.space(4)
        if caption:
            self.line(caption, "F3", 8.5, (0.35, 0.37, 0.4))
            self.space(8)

    def number_pages(self, skip_first: bool = True, size: float = 8.5) -> None:
        """Stamp a page number on each page. Call once, after the content.

        Appended rather than woven in: PDF content is absolutely positioned,
        so order does not matter, and this way nothing has to know the page
        count while it is still being written.
        """
        total = len(self.pages)
        for i, ops in enumerate(self.pages, start=1):
            if skip_first and i == 1:
                continue
            label = f"{i} of {total}"
            x = (self.w - text_width(label, "F1", size)) / 2
            ops.append(
                f"BT /F1 {size:.2f} Tf 0.55 0.57 0.60 rg "
                f"{x:.2f} {self.margin / 2:.2f} Td "
                f"({_esc(label).decode('latin-1')}) Tj ET")

    # -- output ------------------------------------------------------------

    def save(self, path: str) -> str:
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)          # 1-based object number

        font_ids = {key: add(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /" + name.encode()
            + b" /Encoding /WinAnsiEncoding >>") for key, name in FONTS.items()}
        image_ids = {}
        for path_, (w, h, rgb) in self.images.items():
            image_ids[path_] = add(
                b"<< /Type /XObject /Subtype /Image /Width " + str(w).encode()
                + b" /Height " + str(h).encode()
                + b" /ColorSpace /DeviceRGB /BitsPerComponent 8"
                + b" /Filter /FlateDecode /Length "
                + str(len(zlib.compress(rgb, 9))).encode() + b" >>\nstream\n"
                + zlib.compress(rgb, 9) + b"\nendstream")

        pages_id = len(objects) + 1 + 2 * len(self.pages)   # after page objs
        page_ids = []
        for ops, used in zip(self.pages, self._page_images):
            stream = zlib.compress("\n".join(ops).encode("latin-1"), 9)
            content = add(b"<< /Filter /FlateDecode /Length "
                          + str(len(stream)).encode() + b" >>\nstream\n"
                          + stream + b"\nendstream")
            xobj = b"".join(
                b"/Im" + str(list(self.images).index(p)).encode() + b" "
                + str(image_ids[p]).encode() + b" 0 R " for p in sorted(used))
            page_ids.append(add(
                b"<< /Type /Page /Parent " + str(pages_id).encode() + b" 0 R"
                + b" /MediaBox [0 0 " + f"{self.w:.2f} {self.h:.2f}".encode() + b"]"
                + b" /Resources << /Font << "
                + b"".join(b"/" + k.encode() + b" " + str(v).encode() + b" 0 R "
                            for k, v in font_ids.items())
                + b">>" + (b" /XObject << " + xobj + b">>" if xobj else b"")
                + b" >> /Contents " + str(content).encode() + b" 0 R >>"))

        pages = add(b"<< /Type /Pages /Count " + str(len(page_ids)).encode()
                    + b" /Kids [" + b" ".join(str(i).encode() + b" 0 R"
                                              for i in page_ids) + b"] >>")
        assert pages == pages_id, (pages, pages_id)
        catalog = add(b"<< /Type /Catalog /Pages " + str(pages).encode() + b" 0 R >>")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for i, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += str(i).encode() + b" 0 obj\n" + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 " + str(len(objects) + 1).encode() + b"\n"
        out += b"0000000000 65535 f \n"
        for off in offsets[1:]:
            out += f"{off:010d} 00000 n \n".encode()
        out += (b"trailer\n<< /Size " + str(len(objects) + 1).encode()
                + b" /Root " + str(catalog).encode() + b" 0 R >>\nstartxref\n"
                + str(xref).encode() + b"\n%%EOF\n")
        with open(path, "wb") as fh:
            fh.write(out)
        return path
