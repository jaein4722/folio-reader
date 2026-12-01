"""Snowlit's brand art as SVG: the app icon concepts and the social preview (1280x640, GitHub's size).

Run `python make_brand.py` to rewrite the SVG files next to it. Colours are the tokens in docs/DESIGN.md;
random stars and snowflakes use a fixed seed, so the output is the same on every run.
"""
from __future__ import annotations

import random
from pathlib import Path

HERE = Path(__file__).parent
NIGHT, NIGHT_DEEP, SNOW, INK_SOFT, LAMP = "#1B3C53", "#121C26", "#F5F7FA", "#DCE6EE", "#E9A54B"


def dots(rng: random.Random, n: int, box: tuple[float, float, float, float], r: tuple[float, float],
         o: tuple[float, float], fill: str = SNOW) -> str:
    x0, y0, x1, y1 = box
    return "".join(f'<circle cx="{rng.uniform(x0, x1):.1f}" cy="{rng.uniform(y0, y1):.1f}" r="{rng.uniform(*r):.2f}" '
                   f'fill="{fill}" opacity="{rng.uniform(*o):.2f}"/>' for _ in range(n))


# ---------------------------------------------------------------- app icon
# macOS icon grid: a 824 px rounded square inside the 1024 px canvas (the system adds no mask on macOS).
TILE = '<rect x="100" y="100" width="824" height="824" rx="185" fill="url(#bg)"/>'
DEFS_BG = (f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2A4D69"/>'
           f'<stop offset="1" stop-color="{NIGHT_DEEP}"/></linearGradient>'
           f'<radialGradient id="lamp"><stop offset="0" stop-color="{LAMP}" stop-opacity=".75"/>'
           f'<stop offset=".45" stop-color="{LAMP}" stop-opacity=".22"/><stop offset="1" stop-color="{LAMP}" stop-opacity="0"/></radialGradient>'
           f'<linearGradient id="snow" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#E9EFF5"/>'
           f'<stop offset="1" stop-color="#BACBDB"/></linearGradient>'
           '<clipPath id="tile"><rect x="100" y="100" width="824" height="824" rx="185"/></clipPath>')


def icon(body: str, seed: int, flakes: int = 14, defs: str = "") -> str:
    rng = random.Random(seed)
    snow = dots(rng, flakes, (170, 170, 860, 520), (4, 9), (.55, .95))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">'
            f'<defs>{DEFS_BG}{defs}</defs>{TILE}<g clip-path="url(#tile)">{snow}{body}</g></svg>')


def book(cx: float, cy: float, w: float, lit: bool = True) -> str:
    """An open book seen from the front, its pages lit from inside."""
    h = w * .34
    page = "#FFF3DC" if lit else SNOW
    line = "#E7C99A" if lit else "#C9D6E2"
    left = (f'M{cx} {cy + h * .55} C{cx - w * .18} {cy + h * .32} {cx - w * .36} {cy + h * .32} {cx - w * .5} {cy + h * .45} '
            f'L{cx - w * .5} {cy - h * .45} C{cx - w * .36} {cy - h * .62} {cx - w * .18} {cy - h * .62} {cx} {cy - h * .35} Z')
    right = (f'M{cx} {cy + h * .55} C{cx + w * .18} {cy + h * .32} {cx + w * .36} {cy + h * .32} {cx + w * .5} {cy + h * .45} '
             f'L{cx + w * .5} {cy - h * .45} C{cx + w * .36} {cy - h * .62} {cx + w * .18} {cy - h * .62} {cx} {cy - h * .35} Z')
    lines = ""
    for k in range(4):
        y = cy - h * .22 + k * h * .17
        lines += (f'<path d="M{cx - w * .42} {y + 4} C{cx - w * .3} {y - 8} {cx - w * .16} {y - 8} {cx - w * .07} {y + 2}" '
                  f'stroke="{line}" stroke-width="{w * .012:.1f}" fill="none" stroke-linecap="round"/>')
        lines += (f'<path d="M{cx + w * .07} {y + 2} C{cx + w * .16} {y - 8} {cx + w * .3} {y - 8} {cx + w * .42} {y + 4}" '
                  f'stroke="{line}" stroke-width="{w * .012:.1f}" fill="none" stroke-linecap="round"/>')
    spine = f'<path d="M{cx} {cy - h * .35} L{cx} {cy + h * .55}" stroke="#D9B98A" stroke-width="{w * .01:.1f}"/>'
    return f'<path d="{left}" fill="{page}"/><path d="{right}" fill="{page}"/>{lines}{spine}'


BOOK_DEFS = (
    '<linearGradient id="pageL" x1="250" y1="0" x2="512" y2="0" gradientUnits="userSpaceOnUse">'
    '<stop offset="0" stop-color="#EFD5A4"/><stop offset=".7" stop-color="#FCEFD3"/><stop offset="1" stop-color="#FFF9EC"/></linearGradient>'
    '<linearGradient id="gutter" x1="512" y1="0" x2="470" y2="0" gradientUnits="userSpaceOnUse">'
    '<stop offset="0" stop-color="#9C7440" stop-opacity=".55"/><stop offset="1" stop-color="#9C7440" stop-opacity="0"/></linearGradient>'
    '<linearGradient id="edges" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#EEDCB6"/>'
    '<stop offset="1" stop-color="#CDB07C"/></linearGradient>'
    '<linearGradient id="cover" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#34506A"/>'
    '<stop offset="1" stop-color="#1F3346"/></linearGradient>'
    f'<radialGradient id="rise" cx=".5" cy=".75" r=".6"><stop offset="0" stop-color="{LAMP}" stop-opacity=".55"/>'
    f'<stop offset=".5" stop-color="{LAMP}" stop-opacity=".16"/><stop offset="1" stop-color="{LAMP}" stop-opacity="0"/></radialGradient>'
    f'<radialGradient id="fly2"><stop offset="0" stop-color="#FFF1CC"/><stop offset=".3" stop-color="{LAMP}" stop-opacity=".7"/>'
    f'<stop offset="1" stop-color="{LAMP}" stop-opacity="0"/></radialGradient>'
)


def book_hq() -> str:
    """An open book seen from the front, a little from above: curved pages over a page block and a cover,
    the gutter in shadow, the pages lit from inside. The left half is drawn once and mirrored."""
    lines = "".join(
        f'<path d="M286 {y} C344 {y - 15} 420 {y - 15} 484 {y + 3}" stroke="#D8B884" stroke-width="5" fill="none" '
        f'stroke-linecap="round" opacity="{.75 - k * .06:.2f}"/>' for k, y in enumerate(range(600, 680, 17)))
    half = (
        '<g id="half">'
        '<path d="M512 748 C440 716 330 716 232 738 L232 604 C330 570 440 570 512 596 Z" fill="url(#cover)"/>'
        '<path d="M512 730 C440 698 330 698 248 718 L248 700 C330 680 440 680 512 712 Z" fill="url(#edges)"/>'
        '<path d="M250 707 C330 687 440 687 512 718" stroke="#C9A66F" stroke-width="2.5" fill="none" opacity=".8"/>'
        '<path d="M250 713 C330 693 440 693 512 724" stroke="#C9A66F" stroke-width="2.5" fill="none" opacity=".6"/>'
        '<path d="M512 712 C440 680 330 680 250 700 L250 570 C330 536 440 534 512 572 Z" fill="url(#pageL)"/>'
        '<path d="M250 570 C330 536 440 534 512 572" stroke="#FFFFFF" stroke-width="4" fill="none" opacity=".7"/>'
        f'{lines}'
        '<path d="M512 572 L512 712 C496 702 482 690 474 676 L474 590 C486 582 498 576 512 572 Z" fill="url(#gutter)"/>'
        '</g>')
    return (half + '<use href="#half" transform="translate(1024 0) scale(-1 1)"/>'
            '<path d="M512 574 L512 712" stroke="#B8935C" stroke-width="3"/>')


def icon_lamplit_book() -> str:
    ground = '<path d="M60 770 C300 712 720 712 980 770 L980 1000 L60 1000 Z" fill="url(#snow)"/>'
    pool = f'<ellipse cx="512" cy="772" rx="300" ry="34" fill="{LAMP}" opacity=".1"/>'
    glow = ('<circle cx="512" cy="620" r="360" fill="url(#lamp)"/>'
            '<ellipse cx="512" cy="470" rx="250" ry="280" fill="url(#rise)"/>')
    flies = "".join(f'<circle cx="{x}" cy="{y}" r="{r * 3.4}" fill="url(#fly2)"/><circle cx="{x}" cy="{y}" r="{r * .55:.1f}" fill="#FFF4D6"/>'
                    for x, y, r in [(452, 486, 9), (566, 440, 11), (628, 512, 7), (500, 392, 6), (604, 346, 5),
                                    (290, 430, 8), (744, 380, 7)])
    return icon(ground + pool + glow + book_hq() + flies, seed=3, defs=BOOK_DEFS)


def icon_monogram() -> str:
    s = (f'<text x="512" y="700" text-anchor="middle" font-family="Georgia, \'Times New Roman\', serif" font-size="620" '
         f'fill="{SNOW}">S</text>')
    glow = f'<circle cx="676" cy="318" r="120" fill="url(#lamp)"/><circle cx="676" cy="318" r="18" fill="{LAMP}"/>'
    ground = '<path d="M60 820 C300 780 720 780 980 820 L980 1000 L60 1000 Z" fill="url(#snow)" opacity=".9"/>'
    return icon(ground + glow + s, seed=5, flakes=10)


def icon_peaks() -> str:
    back = '<path d="M100 640 L330 360 L460 500 L600 300 L924 640 Z" fill="#456882"/>'
    caps = (f'<path d="M330 360 L280 421 L318 410 L345 432 L372 410 Z" fill="{SNOW}"/>'
            f'<path d="M600 300 L536 383 L580 368 L610 392 L650 362 Z" fill="{SNOW}"/>')
    ground = '<path d="M60 700 C300 650 720 650 980 700 L980 1000 L60 1000 Z" fill="url(#snow)"/>'
    glow = '<circle cx="512" cy="700" r="280" fill="url(#lamp)"/>'
    return icon(back + caps + ground + glow + book(512, 720, 400), seed=9, flakes=10)


def icon_small() -> str:
    """The same book for 16-48 px (toolbar, favicon): full-bleed tile, a bigger book and its glow, no snow or
    fireflies, which turn into noise at that size."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">'
            f'<defs>{DEFS_BG}{BOOK_DEFS}<clipPath id="full"><rect width="1024" height="1024" rx="224"/></clipPath></defs>'
            f'<rect width="1024" height="1024" rx="224" fill="url(#bg)"/><g clip-path="url(#full)">'
            f'<circle cx="512" cy="560" r="470" fill="url(#lamp)"/>'
            f'<g transform="translate(512 600) scale(1.55) translate(-512 -641)">{book_hq()}</g></g></svg>')


# ---------------------------------------------------------------- social preview (the banner as vector art)
def social_preview() -> str:
    rng = random.Random(42)
    W, H = 1280, 640
    defs = (
        '<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0A1230"/>'
        '<stop offset=".62" stop-color="#1C2B57"/><stop offset="1" stop-color="#26376A"/></linearGradient>'
        '<radialGradient id="moonglow"><stop offset="0" stop-color="#EEF3FB" stop-opacity=".35"/>'
        '<stop offset="1" stop-color="#EEF3FB" stop-opacity="0"/></radialGradient>'
        '<linearGradient id="beam" x1="1" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#EEF3FB" stop-opacity=".28"/>'
        '<stop offset="1" stop-color="#EEF3FB" stop-opacity="0"/></linearGradient>'
        '<linearGradient id="field" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#C9D4E6"/>'
        '<stop offset=".35" stop-color="#E3E9F3"/><stop offset="1" stop-color="#F3F6FA"/></linearGradient>'
        f'<radialGradient id="booklight"><stop offset="0" stop-color="{LAMP}" stop-opacity=".75"/>'
        f'<stop offset=".4" stop-color="{LAMP}" stop-opacity=".25"/><stop offset="1" stop-color="{LAMP}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="fly"><stop offset="0" stop-color="#FFE3A6"/><stop offset=".35" stop-color="{LAMP}" stop-opacity=".55"/>'
        f'<stop offset="1" stop-color="{LAMP}" stop-opacity="0"/></radialGradient>'
    )
    sky = f'<rect width="{W}" height="{H}" fill="url(#sky)"/>'
    stars = dots(rng, 150, (0, 0, W, 330), (.6, 1.9), (.35, 1))
    moon = ('<circle cx="1084" cy="118" r="150" fill="url(#moonglow)"/>'
            '<circle cx="1084" cy="118" r="44" fill="#EEF2FA"/>'
            '<circle cx="1071" cy="106" r="6" fill="#D5DCEA"/><circle cx="1097" cy="131" r="5" fill="#D9E0EC"/>'
            '<circle cx="1093" cy="98" r="3" fill="#DCE2EE"/>')
    beam = '<polygon points="1060,150 1100,160 840,470 720,470" fill="url(#beam)"/>'
    far = ('<polygon points="0,330 140,290 300,250 420,300 545,238 690,310 790,262 900,296 1010,244 1130,300 1280,262 1280,470 0,470" '
           'fill="#22305F"/>')
    near = ('<polygon points="0,380 160,330 330,372 410,330 520,368 640,320 760,372 905,348 1040,382 1190,350 1280,372 1280,480 0,480" '
            'fill="#2D3E73"/>')
    caps = "".join(f'<polygon points="{p}" fill="{SNOW}" opacity=".85"/>' for p in (
        "545,238 515,262 533,258 548,268 568,256", "1010,244 980,268 998,264 1015,272 1040,262",
        "300,250 270,272 290,268 305,276 323,266"))
    near_caps = "".join(f'<polygon points="{p}" fill="{SNOW}" opacity=".85"/>' for p in (
        "410,330 380,352 398,348 412,356 432,346", "640,320 612,342 630,338 644,346 664,336",
        "905,348 880,366 898,362 912,370 930,360", "1190,350 1165,368 1183,364 1197,372 1215,362"))
    field = '<path d="M0 462 C240 448 520 452 760 458 S1120 470 1280 456 L1280 640 L0 640 Z" fill="url(#field)"/>'
    mist = '<ellipse cx="860" cy="486" rx="140" ry="12" fill="#FFFFFF" opacity=".35"/>'
    table = ('<path d="M490 462 C520 446 640 440 720 446 L722 470 C650 476 540 480 494 478 Z" fill="#4A5571"/>'
             '<path d="M492 470 C540 478 650 474 722 468 L722 474 C650 482 540 486 494 480 Z" fill="#3A4560"/>'
             '<path d="M515 476 L552 476 L560 592 L522 592 Z" fill="#3A4560"/>')
    book_ = (f'<circle cx="606" cy="446" r="140" fill="url(#booklight)"/>'
             '<path d="M560 452 L604 440 L604 452 Z" fill="#FFF3D6"/><path d="M604 440 L650 448 L650 456 L604 452 Z" fill="#FFE7B5"/>'
             '<path d="M560 452 L604 452 L650 456 L604 457 Z" fill="#F2D49A"/>')
    figure = ('<ellipse cx="745" cy="596" rx="96" ry="18" fill="#9EA9BF"/>'
              '<rect x="652" y="570" width="186" height="34" rx="14" fill="#A9B3C7"/>'
              '<path d="M702 438 C696 470 676 530 672 584 L818 584 C812 530 792 470 786 438 C774 424 714 424 702 438 Z" fill="#1A2134"/>'
              '<circle cx="744" cy="412" r="25" fill="#1A2134"/>'
              '<path d="M719 402 C722 380 766 380 769 402 C760 392 728 392 719 402 Z" fill="#232B42"/>')
    flies = ""
    for x, y, r in [(88, 372, 3), (196, 388, 3.4), (300, 350, 2.6), (330, 420, 3), (118, 452, 3.6), (262, 476, 3.2),
                    (410, 470, 2.6), (60, 498, 3), (150, 540, 3.4), (372, 520, 2.8), (238, 560, 2.6), (462, 430, 2.4)]:
        flies += f'<circle cx="{x}" cy="{y}" r="{r * 4}" fill="url(#fly)"/><circle cx="{x}" cy="{y}" r="{r * .6:.1f}" fill="#FFF0C8"/>'
    falling = dots(rng, 240, (0, 0, W, H), (.8, 2.6), (.35, .95))
    serif = "'Cormorant Garamond', Georgia, 'Times New Roman', serif"
    sans = "-apple-system, 'Segoe UI', 'Apple SD Gothic Neo', 'Malgun Gothic', 'Noto Sans KR', sans-serif"
    text = (f'<text x="72" y="134" font-family="{serif}" font-size="94" fill="{SNOW}" letter-spacing="1">Snowlit</text>'
            f'<text x="72" y="188" font-family="{sans}" font-size="24" fill="{INK_SOFT}">Read papers by a light you choose.</text>'
            f'<text x="72" y="222" font-family="{sans}" font-size="15" fill="#B4C0D3">형설지공(螢雪之功) · 내가 고른 AI의 빛으로 논문을 읽다</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><defs>{defs}</defs>'
            f'{sky}{stars}{moon}{beam}{far}{caps}{near}{near_caps}{field}{mist}{table}{book_}{figure}{flies}{falling}{text}</svg>')


if __name__ == "__main__":
    for name, svg in [("icon-lamplit-book.svg", icon_lamplit_book()), ("icon-monogram.svg", icon_monogram()),
                      ("icon-peaks.svg", icon_peaks()), ("icon-small.svg", icon_small()),
                      ("social-preview.svg", social_preview())]:
        (HERE / name).write_text(svg + "\n", encoding="utf-8")
        print("wrote", name)
