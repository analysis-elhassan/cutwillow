"""How captions look: six ready styles, and what a person can change in them.

The window draws the same thing over the video before anything is saved (app.js, "caption styles"), from the numbers in
STYLES, FONTS and the constants here. So a change in _events below needs the same change there."""
import os, re
from .files import AppError, settings, write_settings

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
# up and down: how far the font's line goes above and below, in letter sizes. grow: makes small and large fonts look the same size.
# wide: about the width of a letter. arabic: it has the Arabic and Urdu letters. other: the one to use when the words are in the other kind of letters.
# boxed: the one to use when there is a box behind the words, because its letters go up and down and FFmpeg draws the box along with them.
FONTS = {
    "montserrat": {"label": "Strong", "family": "CW Montserrat", "up": 1.109, "down": 0.453, "grow": 1, "wide": 0.6, "arabic": False, "other": "cairo"},
    "poppins": {"label": "Clean", "family": "CW Poppins", "up": 1.135, "down": 0.627, "grow": 1, "wide": 0.6, "arabic": False, "other": "cairo"},
    "anton": {"label": "Tall", "family": "CW Anton", "up": 1.4043, "down": 0.3291, "grow": 1.15, "wide": 0.45, "arabic": False, "other": "lalezar"},
    "baloo2": {"label": "Round", "family": "CW Baloo", "up": 1.05, "down": 0.524, "grow": 1.15, "wide": 0.53, "arabic": False, "other": "lalezar"},
    "bangers": {"label": "Comic", "family": "CW Bangers", "up": 1.401, "down": 0.356, "grow": 1.15, "wide": 0.43, "arabic": False, "other": "lalezar"},
    "caveat": {"label": "Hand", "family": "CW Caveat", "up": 0.974, "down": 0.315, "grow": 1.35, "wide": 0.4, "arabic": False, "other": "cairo"},
    "cairo": {"label": "Clean", "family": "CW Cairo", "up": 1.312, "down": 0.571, "grow": 1, "wide": 0.62, "arabic": True, "other": "poppins"},
    "lalezar": {"label": "Strong", "family": "CW Lalezar", "up": 0.979, "down": 0.588, "grow": 1.15, "wide": 0.52, "arabic": True, "other": "montserrat"},
    "notonastaliqurdu": {"label": "Nastaliq", "family": "CW Nastaliq", "up": 1.904, "down": 1.382, "grow": 0.8, "wide": 0.72, "arabic": True, "other": "poppins", "boxed": "cairo"},
}
# words: what happens while someone speaks. line: nothing, color: the word changes color, box: a box behind the word, one: one word at a
# time, build: the words appear one by one. em: the size of the letters, of the shorter side of the picture. The rest can be changed by the person.
STYLES = {
    "highlight": {"label": "Highlight", "words": "color", "em": 0.059, "outline": True, "font": "montserrat", "color": "#ffffff", "accent": "#ffd84d", "move": "pop"},
    "plain": {"label": "Plain", "words": "line", "em": 0.05, "outline": True, "font": "poppins", "color": "#ffffff", "accent": "#ffd84d", "move": "none"},
    "calm": {"label": "Calm", "words": "line", "em": 0.045, "band": True, "font": "poppins", "color": "#ffffff", "accent": "#ffd84d", "move": "fade"},
    "box": {"label": "Box", "words": "box", "em": 0.056, "font": "montserrat", "color": "#ffffff", "accent": "#2f8f5b", "move": "none"},
    "one": {"label": "One word", "words": "one", "em": 0.1, "outline": True, "caps": True, "font": "anton", "color": "#ffffff", "accent": "#ffd84d", "move": "pop"},
    "build": {"label": "Word by word", "words": "build", "em": 0.06, "outline": True, "font": "baloo2", "color": "#ffffff", "accent": "#ffd84d", "move": "none"},
}
MOVES = ["none", "fade", "pop", "slide"]
SIZES = {"small": 0.78, "medium": 1, "large": 1.25}
PLACES = ["bottom", "middle", "top"]
FIRST = "highlight"
TALL = 1.2            # letters are larger on a tall video, which is watched on a phone
ROW = 0.875           # how much of the picture's width one row can take
LINGER = 0.25         # seconds that a word on its own stays when nothing comes after it


def clean(style):
    """What came from the window, with only what is known in it."""
    s = style if isinstance(style, dict) else {}
    base = s["base"] if str(s.get("base")) in STYLES else FIRST
    b = STYLES[base]
    def one_of(what, known, other):
        return s[what] if str(s.get(what)) in known else other
    def color(what):
        return s[what].lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", str(s.get(what))) else b[what]
    return {"base": base, "font": one_of("font", FONTS, b["font"]), "color": color("color"), "accent": color("accent"), "move": one_of("move", MOVES, b["move"]),
            "size": one_of("size", SIZES, "medium"), "place": one_of("place", PLACES, "bottom")}


def last():
    """The style of the last captions, for the next video."""
    return clean(settings().get("captionStyle"))


def remember(style):
    write_settings(captionStyle=clean(style))


def table():
    """For the window."""
    return {"styles": STYLES, "fonts": FONTS, "moves": MOVES, "sizes": SIZES, "places": PLACES, "row": ROW, "tall": TALL, "linger": LINGER, "last": last()}


def font_file(name):
    path = os.path.join(HERE, name + ".ttf")
    if not os.path.isfile(path):
        raise AppError("A font is missing. Install Cutwillow again to get it.")
    return path


def font_for(style, lines):
    """The font that has the letters of these words."""
    arabic = any(re.search("[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefc]", x["text"]) for x in lines)
    f = style["font"]
    f = f if FONTS[f]["arabic"] == arabic else FONTS[f]["other"]
    b = STYLES[style["base"]]
    return FONTS[f].get("boxed", f) if b.get("band") or b["words"] == "box" else f


def spread(words, start, end):
    """Word times when they aren't known: a longer word takes longer. -> [[start, end]]"""
    size, at, out = sum(len(w) + 1 for w in words), start, []
    for w in words:
        to = at + (end - start) * (len(w) + 1) / size
        out.append([round(at, 2), round(to, 2)])
        at = to
    return out


def rows_of(words, most):
    """Words divided into rows of about the same length, as few as possible. most: letters in a row. -> [how many words]
    The window measures the real letters and sends its own; this is for when it didn't."""
    def fill(most):
        out, n = [0], 0
        for w in words:
            if out[-1] and n + len(w) > most:
                out.append(0)
                n = 0
            out[-1] += 1
            n += len(w) + 1
        return out
    rows = len(fill(most))
    return next(r for r in map(fill, range(max(map(len, words)), 10 ** 6)) if len(r) <= rows)


def light(color):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.3 * r + 0.59 * g + 0.11 * b > 140


def ass(lines, width, height, style, language=None):
    """-> (the font, the captions as a file for FFmpeg). lines: as check_lines gives them"""
    def t(s):
        c = round(s * 100)
        return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"
    def ink(color, clear="00"):
        return f"&H{clear}{color[5:7]}{color[3:5]}{color[1:3]}".upper()
    b, name = STYLES[style["base"]], font_for(style, lines)
    f, short = FONTS[name], min(width, height)
    tall, em = f["up"] + f["down"], short * b["em"] * f["grow"] * SIZES[style["size"]] * (1 if width > height else TALL)
    low = round(height * (0.07 if width > height else 0.16))      # nearer to the edge of a tall video, the buttons of phone apps cover it
    where, side = {"bottom": 2, "middle": 5, "top": 8}[style["place"]], width // 16
    edge = "#000000" if light(style["color"]) else "#ffffff"
    def kind(n, border, out, shadow, line):
        return (f"Style: {n},{f['family']},{em * tall:.1f},{ink(style['color'])},&H00FFFFFF,{line},{ink(edge)},0,0,0,0,100,100,0,0,{border},{out:.1f},{shadow:.1f},{where},{side},{side},{low},-1\n")      # the last -1: Arabic starts on the right by itself
    out = ("[Script Info]\nScriptType: v4.00+\n" f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
           + kind("Words", 1, em * 0.11 if b.get("outline") else 0, 0 if b.get("band") or b.get("outline") else em * 0.05, ink(edge)) + kind("Box", 3, em * 0.15, 0, ink(style["accent"])) + kind("Band", 3, em * 0.18, 0, ink("#101010" if edge == "#000000" else "#f4f4f4", "48"))
           + "\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    for x in lines:
        out += _events(x, b, style, f, em, t, ink, {"width": width, "height": height, "low": low, "tall": tall, "language": language})
    return name, out


def _events(x, b, style, f, em, t, ink, page):
    words = x["text"].split()
    caps = (lambda s: (s.replace("i", "İ") if page["language"] == "tr" else s).upper()) if b.get("caps") else (lambda s: s)
    said = [caps(w).replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}") for w in words]      # a mark that isn't seen, so that \\N in someone's words stays as it is
    room = ROW * page["width"] / (f["wide"] * (1.25 if caps("a") == "A" else 1))      # a very long word is written smaller
    fit = min(em, room / max(map(len, words)))
    a, end = x["start"], x["end"]
    ms = lambda s: round((s - a) * 1000)
    starts = [w[0] for w in x["times"]]
    until = starts[1:] + [end]
    begin = f"\\fs{fit * page['tall']:.1f}" if fit < em else ""
    high = fit * page["tall"]
    begin += {"none": "", "fade": "\\fad(140,100)", "pop": "\\fscx70\\fscy70\\t(0,90,\\fscx106\\fscy106)\\t(90,160,\\fscx100\\fscy100)\\fad(50,0)"}.get(style["move"], "")
    if style["move"] == "slide":
        y = {"bottom": page["height"] - page["low"], "middle": page["height"] // 2, "top": page["low"]}[style["place"]]
        begin += f"\\move({page['width'] / 2:g},{y + (-high if style['place'] == 'top' else high) / 2:.1f},{page['width'] / 2:g},{y},0,130)\\fad(110,80)"
    def event(layer, start, stop, kind, text):
        return f"Dialogue: {layer},{t(start)},{t(stop)},{kind},,0,0,0,,{'{' + begin + '}' if begin else ''}{text}\n"
    if b["words"] == "one":
        return "".join(event(1, max(a, w[0]), to, "Words", s) for w, n, s in zip(x["times"], until, said) if (to := min(n, w[1] + LINGER, end)) > max(a, w[0]))
    breaks, n = set(), 0
    for r in x["rows"] if x.get("rows") else rows_of(words, max(1, int(ROW * page["width"] / (fit * f["wide"])))):
        n += r
        breaks.add(n)
    def joined(parts):
        return "".join(p + ("" if i == len(parts) else "\\N" if i in breaks else " ") for i, p in enumerate(parts, 1))
    color, accent, out = ink(style["color"])[4:], ink(style["accent"])[4:], ""
    turns = lambda first, then: [f"{{{first}\\t({ms(s)},{ms(s) + 1},{then})\\t({ms(e)},{ms(e) + 1},{first})}}{w}" for w, s, e in zip(said, starts, until)]
    if b.get("band"):
        out += event(0, a, end, "Band", "{\\1a&HFF&}" + joined(said))
    if b["words"] == "box":      # the boxes are under the words, as a second copy of which only the box is seen
        out += event(0, a, end, "Box", "{\\1a&HFF&\\3a&HFF&}" + joined([w + "{\\3a&HFF&}" for w in turns("\\3a&HFF&", "\\3a&H00&")]))
        said = turns(f"\\1c&H{color}&", f"\\1c&H{'111111' if light(style['accent']) else 'FFFFFF'}&")
    elif b["words"] == "color":
        said = turns(f"\\1c&H{color}&", f"\\1c&H{accent}&")
    elif b["words"] == "build":
        said = [f"{{\\alpha&HFF&\\t({ms(s)},{ms(s) + 70},\\alpha&H00&)}}{w}" for w, s in zip(said, starts)]
    return out + event(1, a, end, "Words", joined(said))
