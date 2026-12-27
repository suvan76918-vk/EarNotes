"""Writes a recording's notes as one PDF that can be corrected in an ordinary PDF reader: each text is a form box to type in.

The boxes use Helvetica, which every reader has, so nothing is embedded and the files stay small. It covers English and
western European letters; Telugu and Hindi will need a font inside the file.
"""

import re
import unicodedata
import zlib
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

WIDTH, HEIGHT, EDGE = 595, 842, 56  # A4, in points
TOP, BOTTOM = HEIGHT - 60, 64
SIZE, LEADING, PAD = 10.5, 14.5, 2
SPARE = 2          # empty lines at the end of a box, so corrections have room
WHOLE = 12         # a paragraph up to this many lines is not split over two pages
INK, MUTED, CORAL = "0.08 0.03 0.12", "0.37 0.32 0.43", "0.72 0.16 0.12"  # dark enough to read on white
SWAP = str.maketrans({"₹": "Rs ", "\t": "    ", "\u2011": "-", "\u2212": "-", "\u202f": " ", "\u2009": " ", "\u200b": "", "\ufeff": ""})


def plain(text):
    """The text in letters Helvetica has: accents Windows' western set lacks are dropped, anything else becomes '?'."""
    out = []
    for c in text.replace("\r\n", "\n").replace("\r", "\n").translate(SWAP):
        for part in (c, "".join(p for p in unicodedata.normalize("NFKD", c) if not unicodedata.combining(p))):
            try:
                part.encode("cp1252")
                break
            except UnicodeEncodeError:
                part = "?"
        out.append(part if part == "\n" or part >= " " else "")
    return "".join(out)


def fits(text):
    """False when some letters, such as Telugu, cannot be shown."""
    return plain(text).count("?") == text.count("?")


@lru_cache(maxsize=None)
def _font(bold):
    return ImageFont.truetype("arialbd.ttf" if bold else "arial.ttf", 1000)  # Arial has Helvetica's widths


@lru_cache(maxsize=None)
def _letter(c, bold):
    return _font(bold).getlength(c) / 1000


def wide(text, size=SIZE, bold=False):
    return sum(_letter(c, bold) for c in text) * size


def wrap(paragraph, room, size=SIZE, bold=False):
    lines, line = [], ""
    for word in paragraph.split(" "):
        longer = f"{line} {word}" if line else word
        if wide(longer, size, bold) <= room:
            line = longer
            continue
        if line:
            lines.append(line)
        while wide(word, size, bold) > room:  # a long link: cut it where the line ends
            cut = next(n for n in range(len(word), 0, -1) if n == 1 or wide(word[:n], size, bold) <= room)
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    return lines + [line]


def sections(summary, transcript):
    """[(heading, text)] in reading order. A summary the person rewrote without its headings stays in one piece."""
    found = []
    if summary.strip():
        parts = re.split(r"(?m)^(SUMMARY|KEY POINTS)[ ]*$", summary)
        if parts[0].strip():
            found.append(("Summary", parts[0]))
        found += [(name.capitalize(), text) for name, text in zip(parts[1::2], parts[2::2]) if text.strip()]
    if transcript.strip():
        found.append(("Transcript", transcript))
    return [(name, plain(text).strip()) for name, text in found]


def _string(text):
    return b"(" + re.sub(rb"([\\()])", rb"\\\1", text.encode("cp1252")) + b")"


# PDF's own one-byte letters: as Latin-1, apart from these.
OWN = {ord(c): code for c, code in zip("•…—–“”‘’™€", (0x80, 0x83, 0x84, 0x85, 0x8D, 0x8E, 0x8F, 0x90, 0x92, 0xA0))}


def _unicode(text):
    """A text a reader shows or gives to be edited. One byte a letter when possible, which halves the file."""
    codes = [OWN.get(ord(c), ord(c)) for c in text]
    if all(code < 0x7F or code > 0xA0 and code != 0xAD or ord(c) in OWN for c, code in zip(text, codes)) and max(codes, default=0) < 256:
        return b"(" + re.sub(rb"([\\()])", rb"\\\1", bytes(codes)).replace(b"\r", b"\\r") + b")"
    return b"<" + (b"\xfe\xff" + text.encode("utf-16-be")).hex().encode() + b">"


def _draw(x, y, text, size, colour, font="Helv"):
    return b"BT /%s %g Tf %s rg %g %g Td %s Tj ET\n" % (font.encode(), size, colour.encode(), x, y, _string(text))


class _Pages:
    """Lays the texts out: pages[n] = (fixed drawing, [(name, value, lines, box)])."""

    def __init__(self):
        self.pages = []
        self.turn()

    def turn(self):
        self.drawing, self.boxes, self.y = [], [], TOP
        self.pages.append((self.drawing, self.boxes))

    def room(self):
        return int((self.y - BOTTOM - 2 * PAD) // LEADING) - SPARE

    def box(self, name, value, lines):
        height = (len(lines) + SPARE) * LEADING + 2 * PAD
        self.boxes.append((name, value, lines, (EDGE - PAD, self.y - height, WIDTH - EDGE + PAD, self.y)))
        self.y -= height

    def section(self, heading, text):
        paragraphs = [wrap(one, WIDTH - 2 * EDGE) for one in text.split("\n")]
        if self.room() < 2 + min(6, len(paragraphs[0])):
            self.turn()
        self.y -= 16
        self.drawing.append(_draw(EDGE, self.y, heading, 13, CORAL, "HeBo"))
        self.y -= 8
        number, values, lines = 1, [], []

        def close():
            nonlocal number, values, lines
            while values and not values[-1]:  # blank lines at the foot of a page
                values.pop()
                lines.pop()
            if lines:
                self.box(f"{heading} {number}", "\r".join(values), lines)
                number += 1
            values, lines = [], []

        for paragraph in paragraphs:
            while paragraph:
                space = self.room() - len(lines)
                if len(paragraph) <= space:
                    if lines or paragraph != [""]:
                        values.append(" ".join(paragraph))
                        lines += paragraph
                    break
                if paragraph != [""] and len(paragraph) > WHOLE and space > 3:
                    values.append(" ".join(paragraph[:space]))
                    lines += paragraph[:space]
                    paragraph = paragraph[space:]
                close()
                self.turn()
        close()


def _look(box, lines, size, leading, colour, font):
    """How a box is drawn until someone types in it."""
    height = box[3] - box[1]
    text = b"T*\n".join(_string(line) + b" Tj " for line in lines)
    return (b"/Tx BMC q BT /%s %g Tf %s rg %g TL %g %g Td\n%sET Q EMC"
            % (font.encode(), size, colour.encode(), leading, PAD, height - PAD - size, text))


def make(title, details, summary, transcript):
    """The PDF file's bytes."""
    title, details = " ".join(plain(title).split()) or "EarNotes", " ".join(plain(details).split())
    pages = _Pages()
    head = wrap(title, WIDTH - 2 * EDGE, 20, True)
    height = len(head) * 25 + 2 * PAD
    pages.boxes.append(("Title", " ".join(head), head, (EDGE - PAD, pages.y - height, WIDTH - EDGE + PAD, pages.y)))
    pages.y -= height + 14
    pages.drawing.append(_draw(EDGE, pages.y, details, 9.5, MUTED))
    pages.y -= 12
    for heading, text in sections(summary, transcript):
        pages.section(heading, text)

    objects = []

    def add(body):
        objects.append(body)
        return len(objects)

    def stream(extra, data):
        data = zlib.compress(data, 9)
        return add(b"<<%s /Filter /FlateDecode /Length %d>>\nstream\n%s\nendstream" % (extra, len(data), data))

    fonts = b"/Font <</Helv %d 0 R /HeBo %d 0 R>>" % tuple(
        add(b"<</Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding>>" % name)
        for name in (b"Helvetica", b"Helvetica-Bold"))
    tree = add(b"")  # filled in below, when the pages are known
    kids, fields = [], []
    for number, (drawing, boxes) in enumerate(pages.pages, 1):
        foot = f"{number} of {len(pages.pages)}"
        content = stream(b"", b"".join(drawing) + _draw(EDGE, 34, "Made with EarNotes", 9, MUTED)
                         + _draw(WIDTH - EDGE - wide(foot, 9), 34, foot, 9, MUTED))
        page, own = add(b""), []
        for name, value, lines, box in boxes:
            main = name == "Title"
            size, leading, font = (20, 25, "HeBo") if main else (SIZE, LEADING, "Helv")
            look = stream(b"/Type /XObject /Subtype /Form /BBox [0 0 %g %g] /Resources <<%s>>" % (box[2] - box[0], box[3] - box[1], fonts),
                          _look(box, lines, size, leading, INK, font))
            own.append(add(b"<</Type /Annot /Subtype /Widget /FT /Tx /Ff 4096 /F 4 /T %s /TU %s /V %s /DA (/%s %g Tf %s rg)"
                           b" /Rect [%g %g %g %g] /P %d 0 R /MK <<>> /BS <</W 0>> /AP <</N %d 0 R>>>>"
                           % (_unicode(name), _unicode(name.rstrip(" 0123456789")), _unicode(value), font.encode(), size, INK.encode(),
                              *box, page, look)))
        refs = b" ".join(b"%d 0 R" % one for one in own)
        objects[page - 1] = (b"<</Type /Page /Parent %d 0 R /MediaBox [0 0 %d %d] /Resources <<%s>> /Contents %d 0 R /Tabs /S /Annots [%s]>>"
                             % (tree, WIDTH, HEIGHT, fonts, content, refs))
        kids.append(b"%d 0 R" % page)
        fields.append(refs)
    objects[tree - 1] = b"<</Type /Pages /Count %d /Kids [%s]>>" % (len(kids), b" ".join(kids))
    root = add(b"<</Type /Catalog /Pages %d 0 R /Lang (en) /ViewerPreferences <</DisplayDocTitle true>>"
               b" /AcroForm <</Fields [%s] /DR <<%s>> /DA (/Helv %g Tf 0 g)>>>>" % (tree, b" ".join(fields), fonts, SIZE))
    info = add(b"<</Title %s /Producer (EarNotes)>>" % _unicode(title))

    out, places = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"), []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % place for place in places)
    out += b"trailer\n<</Size %d /Root %d 0 R /Info %d 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, root, info, start)
    return bytes(out)


def save(path, *notes):
    """The old file stays whole until the new one is complete."""
    path = Path(path)
    new = path.with_name(path.name + ".part")
    try:
        new.write_bytes(make(*notes))
        new.replace(path)
    finally:
        new.unlink(missing_ok=True)
