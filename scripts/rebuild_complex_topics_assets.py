"""Generate searchable PDFs and infographics from the reviewed competition pages.

No Word draft, duplicate rule list, or existing Deployment/ copy is used.
"""
from __future__ import annotations

import argparse
import html
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "helpers"))
from _competition_pages import atomic_write, render_page  # noqa: E402

SECTIONS = ("purpose", "who", "topics", "what", "criterion", "judging", "outcome", "apply", "rights")
ASSET_DIR = "competition/complex_topics_clear_explanations"


def font_pair() -> tuple[Path, Path]:
    for regular, bold in (
        ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
        ("C:/Windows/Fonts/calibri.ttf", "C:/Windows/Fonts/calibrib.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
    ):
        if Path(regular).is_file() and Path(bold).is_file():
            return Path(regular), Path(bold)
    raise RuntimeError("Install Segoe UI, Calibri, DejaVu Sans, or Liberation Sans for Azerbaijani text")


def pdf_bytes(soup: BeautifulSoup, lang: str) -> bytes:
    regular, bold = font_pair()
    url = f"https://www.daab-waas.com/{lang}/complex-topics.html"
    title = soup.h1.get_text(" ", strip=True)
    stage = soup.select_one("[data-competition-stage]").get_text(" ", strip=True)
    parts = [f"<h1>{html.escape(title)}</h1><p class='notice'>{html.escape(stage)}</p>"]
    for sid in SECTIONS:
        section = soup.find(id=sid)
        if section is None:
            raise ValueError(f"Missing PDF section: {lang}/{sid}")
        for node in section.select("button, script, style"):
            node.decompose()
        section.attrs = {}
        for anchor in section.select("a[href]"):
            anchor["href"] = urljoin(url, anchor["href"])
        parts.append(str(section))
    parts.append(f"<p>{html.escape(url)}</p>")
    css = f"""@font-face{{font-family:Competition;src:url({regular.name});}}
    @font-face{{font-family:Competition;src:url({bold.name});font-weight:bold;}}
    body{{font-family:Competition;font-size:11pt;line-height:1.35;color:#0b2545}}
    h1{{font-size:23pt;color:#0b3a63}} h2{{font-size:16pt;page-break-after:avoid}}
    h3{{font-size:13pt;page-break-after:avoid}} p{{margin:0 0 9pt}}
    table{{border-collapse:collapse;width:100%;font-size:10pt}}
    td,th{{border:0.5pt solid #d9d9d9;padding:5pt;text-align:left}}
    .notice{{font-weight:bold}} a{{color:#0069b4}}"""
    story = pymupdf.Story(html="<html><body>" + "".join(parts) + "</body></html>",
                         user_css=css, archive=pymupdf.Archive(str(regular.parent)))
    with tempfile.TemporaryDirectory(prefix="daab-pdf-") as tmp:
        path = Path(tmp) / "presentation.pdf"
        writer = pymupdf.DocumentWriter(str(path))
        try:
            more = True
            count = 0
            while more:
                device = writer.begin_page(pymupdf.paper_rect("a4"))
                more, _ = story.place(pymupdf.Rect(48, 48, 547, 790))
                story.draw(device)
                writer.end_page()
                count += 1
                if count > 40:
                    raise ValueError("PDF did not finish within 40 pages")
        finally:
            writer.close()
            # MuPDF can retain its Windows file handle until disposal.
            device = None
            writer = None
        with pymupdf.open(path) as document:
            text = "".join(page.get_text() for page in document)
            if len(text) < 8000 or "\ufffd" in text:
                raise ValueError("PDF text layer is missing or damaged")
            if lang == "az" and ("Azərbaycan" not in text or text.count("ə") < 50):
                raise ValueError("The PDF font did not preserve Azerbaijani Unicode characters")
        return path.read_bytes()


def wrapped(draw, xy, text, font, width, fill, spacing=7):
    lines = []
    line = ""
    for word in text.split():
        candidate = (line + " " + word).strip()
        if line and draw.textlength(candidate, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    x, y = xy
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        y += font.size + spacing
    return y


def infographic(soup: BeautifulSoup, lang: str) -> Image.Image:
    regular, bold = font_pair()
    f = lambda size, heavy=False: ImageFont.truetype(str(bold if heavy else regular), size)
    image = Image.new("RGB", (1600, 1160), "#f5f8fb")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1600, 210), fill="#0b3a63")
    title = soup.h1.get_text(" ", strip=True)
    stage = soup.select_one("[data-competition-stage]").get_text(" ", strip=True)
    wrapped(draw, (44, 24), title, f(34, True), 1500, "white")
    wrapped(draw, (44, 85), stage, f(22), 1500, "white")
    titles = soup.select(".ct-formats .ct-topic-title")
    descriptions = soup.select(".ct-formats .ct-topic-desc")
    if len(titles) != 9 or len(descriptions) != 9:
        raise ValueError("Expected nine reviewed format descriptions")
    for index, (name, description) in enumerate(zip(titles, descriptions)):
        x = 40 + (index % 2) * 780
        y = 235 + (index // 2) * 155
        draw.rounded_rectangle((x, y, x + 740, y + 140), radius=14, fill="white", outline="#cbd9e7", width=2)
        end = wrapped(draw, (x + 20, y + 15), name.get_text(" ", strip=True), f(25, True), 700, "#0b3a63")
        end = wrapped(draw, (x + 20, end + 3), description.get_text(" ", strip=True), f(20), 700, "#17334e", spacing=5)
        if end > y + 138:
            raise ValueError(f"Infographic text exceeds its card: {lang}/{index}")
    owner = ("Təşkilatçı: Dünya Azərbaycanlı Alimlər Birliyi (DAAB)" if lang == "az"
             else "Organizer: World Association of Azerbaijani Scientists (WAAS)")
    wrapped(draw, (44, 1035), owner, f(22, True), 1500, "#0b3a63")
    wrapped(draw, (44, 1080), f"https://www.daab-waas.com/{lang}/complex-topics.html", f(22), 1500, "#17334e")
    return image


def build_assets(root: Path = ROOT, output: Path | None = None) -> None:
    output = output or root
    pending = []
    with tempfile.TemporaryDirectory(prefix="daab-media-") as tmp:
        for lang in ("az", "en"):
            # Read the actual regenerated page and verify it is the reviewed version.
            data = (root / lang / "complex-topics.html").read_bytes()
            if data != render_page("complex-topics", lang, root):
                raise ValueError(f"Regenerate {lang}/complex-topics.html before rebuilding media")
            soup = BeautifulSoup(data, "html.parser")
            png = Path(tmp) / f"{lang}.png"
            infographic(soup, lang).save(png, "PNG", optimize=True)
            dest = output / lang / ASSET_DIR
            pending.extend(((dest / "ICT_Competition_Guide_Infographic.png", png.read_bytes()),
                            (dest / "Complex_topic_simple_explanation.pdf", pdf_bytes(soup, lang))))
    for path, data in pending:
        atomic_write(path, data)
        print("generated", path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    build_assets(args.root.resolve(), args.output.resolve() if args.output else None)


if __name__ == "__main__":
    main()
