#!/usr/bin/env python3
"""Rebuild Complex Topics flyer PNG/PDF assets from the current HTML rules."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(r"C:\dev\daab-waas-web-site")
FONT = Path(r"C:\Windows\Fonts\arial.ttf")
FONT_BD = Path(r"C:\Windows\Fonts\arialbd.ttf")

INK = (8, 38, 59)
BLUE = (0, 105, 180)
BLUE_DARK = (11, 58, 99)
TEAL = (20, 120, 110)
GREEN = (34, 120, 80)
ORANGE = (180, 100, 40)
BG = (245, 248, 251)
WHITE = (255, 255, 255)
MUTED = (70, 90, 110)
LINE = (210, 220, 230)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BD if bold else FONT), size)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.ImageFont, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def draw_wrapped(draw, xy, text, fnt, fill, max_w, line_gap=6):
    x, y = xy
    for line in wrap(draw, text, fnt, max_w):
        draw.text((x, y), line, font=fnt, fill=fill)
        y += int(fnt.size + line_gap)
    return y


def card(draw, box, fill=WHITE, outline=LINE, radius=18):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=2)


def pill(draw, xy, text, fnt, bg, fg=WHITE, pad_x=14, pad_y=8):
    x, y = xy
    tw = draw.textlength(text, font=fnt)
    w, h = tw + pad_x * 2, fnt.size + pad_y * 2
    draw.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=bg)
    draw.text((x + pad_x, y + pad_y - 2), text, font=fnt, fill=fg)
    return x + w + 10, y


def make_infographic(lang: str) -> Image.Image:
    W, H = 1600, 1000
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # header bar
    d.rectangle((0, 0, W, 110), fill=BLUE_DARK)
    title_en = "Complex Topics, Clear Explanations"
    title_az = "Çətin mövzu, aydın izah"
    title = title_en if lang == "en" else title_az
    sub = (
        "WAAS / DAAB open competition overview"
        if lang == "en"
        else "DAAB / WAAS açıq müsabiqə icmalı"
    )
    d.text((48, 28), title, font=font(36, True), fill=WHITE)
    d.text((48, 74), sub, font=font(20), fill=(200, 220, 235))

    # ownership strip
    own = (
        "The initiative belongs to WAAS / DAAB (owner, initiator, organizer). Support is expected from the State Committee for Work with the Diaspora, the Ministry of Science and Education, and ANAS — anticipated, not confirmed."
        if lang == "en"
        else "Təşəbbüs DAAB / WAAS-a məxsusdur (sahib, təşəbbüskar, təşkilatçı). Diasporla İş üzrə Dövlət Komitəsinin, Elm və Təhsil Nazirliyinin və AMEA-nın dəstək verməsi gözlənilir — gözlənilən, təsdiqlənməmiş."
    )
    card(d, (40, 130, W - 40, 210), fill=(232, 241, 248), outline=(180, 205, 220))
    draw_wrapped(d, (60, 150), own, font(22), INK, W - 140)

    # left: formats
    card(d, (40, 230, 760, 720))
    left_title = "Nine submission formats" if lang == "en" else "Doqquz təqdimat formatı"
    d.text((60, 250), left_title, font=font(26, True), fill=BLUE_DARK)
    formats_en = [
        "Article — about 2,000–5,000 words",
        "Video lecture — about 8–20 minutes",
        "Presentation — about 15–30 slides",
        "Teaching pack — volume to be agreed",
        "Educational cartoon — volume to be agreed",
        "Animation — volume to be agreed",
        "Comic — volume to be agreed",
        "Infographic — volume to be agreed",
        "Interactive material — volume to be agreed",
    ]
    formats_az = [
        "Məqalə — təxminən 2 000–5 000 söz",
        "Videomühazirə — təxminən 8–20 dəqiqə",
        "Təqdimat — təxminən 15–30 slayd",
        "Tədris paketi — həcm ayrıca razılaşdırılır",
        "Tədris cizgi filmi — həcm ayrıca razılaşdırılır",
        "Animasiya — həcm ayrıca razılaşdırılır",
        "Komiks — həcm ayrıca razılaşdırılır",
        "İnfoqrafika — həcm ayrıca razılaşdırılır",
        "İnteraktiv material — həcm ayrıca razılaşdırılır",
    ]
    y = 300
    for item in formats_en if lang == "en" else formats_az:
        d.ellipse((68, y + 8, 80, y + 20), fill=BLUE)
        draw_wrapped(d, (95, y), item, font(20), INK, 620)
        y += 40

    note = (
        "One format or a combination. Ranges are recommendations, not fixed limits."
        if lang == "en"
        else "Bir format və ya birləşmə. Həcmlər tövsiyədir, sabit limit deyil."
    )
    draw_wrapped(d, (60, 670), note, font(18), MUTED, 660)

    # right: outcome + process
    card(d, (800, 230, 1560, 520))
    out_t = "Outcome" if lang == "en" else "Nəticə"
    d.text((820, 250), out_t, font=font(26, True), fill=BLUE_DARK)
    out_body = (
        "Selected works are published in the WAAS / DAAB digital repository. "
        "The best works may receive recognition (diplomas, certificates, nominations). "
        "No material prize fund has been set aside; any material awards appear only if confirmed in the official call. "
        "Quality badge: WAAS Selected Lecture (EN) / DAAB Seçilmiş mühazirə (AZ)."
        if lang == "en"
        else "Seçilmiş işlər DAAB / WAAS rəqəmsal repozitoriyasında yayımlanır. "
        "Ən yaxşı işlər tanına bilər (diplom, sertifikat, nominasiya). "
        "Maddi mükafat fondu ayrılmayıb; maddi mükafat yalnız rəsmi elanda təsdiqlənərsə olur. "
        "Keyfiyyət nişanı: DAAB Seçilmiş mühazirə (AZ) / WAAS Selected Lecture (EN)."
    )
    draw_wrapped(d, (820, 300), out_body, font(20), INK, 700)

    card(d, (800, 540, 1560, 720))
    proc_t = "How entries are judged" if lang == "en" else "İşlər necə qiymətləndirilir"
    d.text((820, 560), proc_t, font=font(26, True), fill=BLUE_DARK)
    steps = (
        ["1. Technical check", "2. Dual expert review", "3. Shortlist / final talk", "4. Publication & recognition"]
        if lang == "en"
        else ["1. Texniki yoxlama", "2. İkili ekspert rəyi", "3. Qısa siyahı / final", "4. Yayım və tanınma"]
    )
    x, y_pill = 820, 615
    for i, s in enumerate(steps):
        if i == 2:
            x, y_pill = 820, 665
        color = BLUE if i in (0, 3) else TEAL
        x, _ = pill(d, (x, y_pill), s, font(16, True), color)

    # footer institutions
    card(d, (40, 740, W - 40, 960), fill=WHITE)
    inst_t = "Organizing institutions" if lang == "en" else "Təşkilatçı qurumlar"
    d.text((60, 760), inst_t, font=font(24, True), fill=BLUE_DARK)
    institutions_en = [
        "World Association of Azerbaijani Scientists (WAAS / DAAB)",
        "State Committee on Diaspora Affairs of the Republic of Azerbaijan",
        "Ministry of Science and Education of the Republic of Azerbaijan",
        "Azerbaijan National Academy of Sciences",
    ]
    institutions_az = [
        "Dünya Azərbaycanlı Alimlər Birliyi (DAAB / WAAS)",
        "Azərbaycan Respublikasının Diasporla İş üzrə Dövlət Komitəsi",
        "Azərbaycan Respublikasının Elm və Təhsil Nazirliyi",
        "Azərbaycan Milli Elmlər Akademiyası",
    ]
    y = 805
    for item in institutions_en if lang == "en" else institutions_az:
        d.rectangle((60, y + 6, 72, y + 18), fill=GREEN)
        d.text((85, y), item, font=font(18), fill=INK)
        y += 32
    foot = (
        "Day-to-day delivery remains with WAAS / DAAB. Official call confirms final rules and any deadline."
        if lang == "en"
        else "Gündəlik icra DAAB / WAAS-dadır. Yekun qaydalar və son tarix rəsmi elanda təsdiqlənir."
    )
    draw_wrapped(d, (60, 930), foot, font(17), MUTED, W - 140)
    return img


def make_slide(lang: str, page: int, total: int, title: str, bullets: list[str], footer: str) -> Image.Image:
    W, H = 1920, 1080
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 16), fill=BLUE)
    d.rectangle((0, H - 70, W, H), fill=BLUE_DARK)
    brand = "WAAS / DAAB — Complex Topics, Clear Explanations" if lang == "en" else "DAAB / WAAS — Çətin mövzu, aydın izah"
    d.text((60, H - 48), brand, font=font(22), fill=WHITE)
    d.text((W - 160, H - 48), f"{page}/{total}", font=font(22), fill=WHITE)
    d.text((60, 70), title, font=font(48, True), fill=BLUE_DARK)
    d.line((60, 140, 520, 140), fill=BLUE, width=4)
    y = 180
    for b in bullets:
        d.ellipse((70, y + 14, 88, y + 32), fill=TEAL)
        y = draw_wrapped(d, (110, y), b, font(30), INK, W - 220, line_gap=10) + 18
    if footer:
        draw_wrapped(d, (60, H - 160), footer, font(22), MUTED, W - 120)
    return img


def slides_for(lang: str) -> list[Image.Image]:
    if lang == "en":
        content = [
            (
                "The initiative",
                [
                    "Complex Topics, Clear Explanations belongs to WAAS / DAAB.",
                    "It builds an open knowledge base of clear, scientifically accurate ICT explanations.",
                    "Core activity: an open competition; lasting result: a digital repository.",
                ],
                "Working overview aligned with daab-waas.com",
            ),
            (
                "Who may take part",
                [
                    "School pupils, students, teachers, lecturers, scientists, IT professionals and others.",
                    "Individual entries or recommended teams of two or three.",
                    "First year aimed at Azerbaijan and the diaspora; Azerbaijani and English accepted.",
                ],
                "",
            ),
            (
                "What is submitted",
                [
                    "One format or a combination of nine: Article, Video lecture, Presentation, Teaching pack,",
                    "Educational cartoon, Animation, Comic, Infographic, Interactive material.",
                    "Recommended ranges (not fixed limits): article 2,000–5,000 words; video 8–20 min; slides 15–30.",
                ],
                "",
            ),
            (
                "Main criterion and judging",
                [
                    "Simplicity and scientific accuracy for every format.",
                    "Planned path: technical check → dual expert review → shortlist / final talk → selection.",
                    "Proposed working score sheet totals 100 points; clarity and science carry the highest weights.",
                ],
                "",
            ),
            (
                "Outcome and recognition",
                [
                    "Selected works are published, with authors named, in the WAAS / DAAB repository.",
                    "Best works may receive recognition such as diplomas, certificates or nominations.",
                    "No material prize fund is confirmed; any material awards appear only in the official call.",
                    "Quality badge: WAAS Selected Lecture (EN) / DAAB Seçilmiş mühazirə (AZ).",
                ],
                "",
            ),
            (
                "Organizing institutions",
                [
                    "World Association of Azerbaijani Scientists (WAAS / DAAB)",
                    "State Committee on Diaspora Affairs of the Republic of Azerbaijan",
                    "Ministry of Science and Education of the Republic of Azerbaijan",
                    "Azerbaijan National Academy of Sciences",
                    "Day-to-day delivery remains with WAAS / DAAB.",
                ],
                "Dates and final rules will be confirmed in the official call.",
            ),
        ]
    else:
        content = [
            (
                "Təşəbbüs",
                [
                    "«Çətin mövzu, aydın izah» DAAB / WAAS-a məxsus təşəbbüsdür.",
                    "Məqsəd: çətin İKT mövzularının sadə və elmi cəhətdən düzgün izahından ibarət açıq bilik bazası.",
                    "Əsas fəaliyyət açıq müsabiqədir; uzunömürlü nəticə rəqəmsal repozitoriyadır.",
                ],
                "daab-waas.com ilə uyğunlaşdırılmış işçi icmal",
            ),
            (
                "Kimlər iştirak edə bilər",
                [
                    "Şagirdlər, tələbələr, müəllimlər, alimlər, İT mütəxəssisləri və digərləri.",
                    "Fərdi və ya tövsiyə olunan 2–3 nəfərlik komanda.",
                    "İlk il Azərbaycan və diaspora auditoriyasına yönəlir; Azərbaycan və ingilis dilləri qəbul olunur.",
                ],
                "",
            ),
            (
                "Nə təqdim edilir",
                [
                    "Doqquz formatdan biri və ya birləşmə: Məqalə, Videomühazirə, Təqdimat, Tədris paketi,",
                    "Tədris cizgi filmi, Animasiya, Komiks, İnfoqrafika, İnteraktiv material.",
                    "Tövsiyə həcmlər (sabit limit deyil): məqalə 2 000–5 000 söz; video 8–20 dəq; təqdimat 15–30 slayd.",
                ],
                "",
            ),
            (
                "Əsas meyar və qiymətləndirmə",
                [
                    "Bütün formatlar üçün sadəlik və elmi dəqiqlik.",
                    "Planlaşdırılan yol: texniki yoxlama → ikili ekspert rəyi → qısa siyahı / final → seçim.",
                    "İşçi bal vərəqi 100 baldır; aydın izah və elmi düzgünlük ən yüksək çəkiyə malikdir.",
                ],
                "",
            ),
            (
                "Nəticə və tanınma",
                [
                    "Seçilmiş işlər müəllif adları ilə DAAB / WAAS repozitoriyasında yayımlanır.",
                    "Ən yaxşı işlər diplom, sertifikat və ya nominasiya ilə tanına bilər.",
                    "Maddi mükafat fondu təsdiqlənməyib; maddi mükafat yalnız rəsmi elanda ola bilər.",
                    "Keyfiyyət nişanı: DAAB Seçilmiş mühazirə (AZ) / WAAS Selected Lecture (EN).",
                ],
                "",
            ),
            (
                "Təşkilatçı qurumlar",
                [
                    "Dünya Azərbaycanlı Alimlər Birliyi (DAAB / WAAS)",
                    "Azərbaycan Respublikasının Diasporla İş üzrə Dövlət Komitəsi",
                    "Azərbaycan Respublikasının Elm və Təhsil Nazirliyi",
                    "Azərbaycan Milli Elmlər Akademiyası",
                    "Gündəlik icra DAAB / WAAS-dadır.",
                ],
                "Tarixlər və yekun qaydalar rəsmi elanda təsdiqlənəcək.",
            ),
        ]
    total = len(content)
    return [make_slide(lang, i + 1, total, t, b, f) for i, (t, b, f) in enumerate(content)]


def save_png(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG", optimize=True)


def save_pdf(images: list[Image.Image], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = [im.convert("RGB") for im in images]
    rgb[0].save(path, "PDF", save_all=True, append_images=rgb[1:], resolution=150.0)


def main() -> None:
    targets = [
        ROOT / "en" / "competition" / "complex_topics_clear_explanations",
        ROOT / "az" / "competition" / "complex_topics_clear_explanations",
        ROOT / "Deployment" / "en" / "competition" / "complex_topics_clear_explanations",
        ROOT / "Deployment" / "az" / "competition" / "complex_topics_clear_explanations",
    ]
    for dest in targets:
        lang = "en" if "\\en\\" in str(dest) or "/en/" in str(dest).replace("\\", "/") else "az"
        # detect lang from path parts
        lang = "en" if dest.parts[-3] == "en" else "az"
        print("Building", lang, "->", dest)
        save_png(make_infographic(lang), dest / "ICT_Competition_Guide_Infographic.png")
        save_pdf(slides_for(lang), dest / "Complex_topic_simple_explanation.pdf")
    print("Done.")


if __name__ == "__main__":
    main()
