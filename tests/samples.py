"""Generate fresh artificial ink strokes and a small mixed PDF. No downloaded samples."""

from math import cos, sin

from PIL import Image, ImageDraw, ImageFont

# A few freehand-style pen paths in a 6 by 10 character box. Each list is a pen lift.
STROKES = {
    "G": [[(5, 2), (4, 0), (2, 0), (0, 2), (0, 8), (2, 10), (5, 9), (6, 5), (3, 5)]],
    "A": [[(0, 10), (3, 0), (6, 10)], [(1, 6), (5, 6)]],
    "I": [[(0, 0), (6, 0)], [(3, 0), (3, 10)], [(0, 10), (6, 10)]],
    "N": [[(0, 10), (0, 0), (6, 10), (6, 0)]],
    "2": [[(0, 2), (1, 0), (4, 0), (6, 2), (5, 4), (0, 10), (6, 10)]],
    "4": [[(4, 0), (0, 7), (6, 7)], [(5, 2), (5, 10)]],
    "F": [[(0, 10), (0, 0), (6, 0)], [(0, 5), (4, 5)]],
    "L": [[(0, 0), (0, 10), (6, 10)]],
    "T": [[(0, 0), (6, 0)], [(3, 0), (3, 10)]],
    "E": [[(6, 0), (0, 0), (0, 10), (6, 10)], [(0, 5), (4, 5)]],
    "R": [[(0, 10), (0, 0), (4, 0), (6, 2), (5, 4), (0, 5), (6, 10)]],
    "V": [[(0, 0), (3, 10), (6, 0)]],
    "=": [[(0, 4), (6, 4)], [(0, 7), (6, 7)]],
    "π": [[(0, 3), (6, 3)], [(2, 3), (1, 10)], [(5, 3), (5, 9), (6, 10)]],
    "f": [[(5, 1), (4, 0), (2, 1), (2, 10)], [(0, 4), (4, 4)]],
}


def handwriting(words, tilt=0.13):
    paper = Image.new("RGB", (len(words) * 83 + 100, 208), "#fffdf8")
    ink = ImageDraw.Draw(paper)
    for n, letter in enumerate(words):
        for i, stroke in enumerate(STROKES.get(letter, [])):
            points = [
                (
                    54 + 83 * n + 9 * (x - tilt * y) + 2 * sin(y + n + i),
                    55 + 9 * y + 3 * cos(x + 2 * n) + 5 * sin(n),
                )
                for x, y in stroke
            ]
            ink.line(points, fill="#1e3359", width=6, joint="curve")
    return paper


def printed(words="Circuit board 842"):
    page = Image.new("RGB", (1040, 200), "white")
    ImageDraw.Draw(page).text((22, 40), words, fill="black", font=ImageFont.load_default(size=85))
    return page


def make_pdf(path, mixed=True):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(path), pagesize=(610, 500), invariant=1)
    pdf.setTitle("Power notebook")
    pdf.setFont("Helvetica", 20)
    pdf.drawString(50, 425, "Measuring inductance")
    pdf.showPage()
    if mixed:
        pdf.drawImage(ImageReader(printed()), 45, 300, width=520, height=100)
        pdf.showPage()
        pdf.setFont("Helvetica", 18)
        pdf.drawString(44, 430, "Signal response")
        pdf.drawImage(ImageReader(handwriting("FILTER")), 46, 300, width=322, height=105)
        pdf.showPage()
    pdf.save()


def script_samples(folder):
    """Synthetic font renderings, separate from the hand-drawn stroke tests."""
    from pathlib import Path

    for font_file in (
        "dkg.ttf",
        "Rufscript010.ttf",
        "DancingScript-Regular.otf",
        "KaushanScript-Regular.otf",
        "ComicNeue-Regular.otf",
    ):
        font = ImageFont.truetype(str(next(Path(folder).rglob(font_file))), 68)
        text = "Sensor output voltage 35"
        page = Image.new("RGB", (1030, 200), "#faf9ed")
        ImageDraw.Draw(page).text((42, 45), text, font=font, fill="#192850")
        print(font_file, flush=True)
        yield text, page


def compare():
    import io
    import sys
    from subprocess import check_output
    from time import perf_counter

    from ella.documents import recognize

    tests = [
        ("Circuit board 842", printed()),
        ("FILTER", handwriting("FILTER")),
        ("GAIN 24", handwriting("GAIN 24")),
        ("V = IR", handwriting("V = IR", 0.25)),
        ("2πf", handwriting("2πf")),
    ]
    import itertools

    for truth, image in itertools.chain(
        tests, script_samples(sys.argv[1]) if len(sys.argv) > 1 else []
    ):
        buff = io.BytesIO()
        image.save(buff, format="PNG")
        print("Expected", truth)
        start = perf_counter()
        text = recognize(image)
        print(f"RapidOCR {perf_counter() - start:.3f}s {text!r}")
        start = perf_counter()
        text = (
            check_output(["tesseract", "stdin", "stdout", "--psm", "7"], input=buff.getvalue())
            .decode()
            .strip()
        )
        print(f"Tesseract {perf_counter() - start:.3f}s {text!r}")


if __name__ == "__main__":
    compare()
