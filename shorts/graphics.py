"""Original 9:16 motion graphics. All distances are in full-resolution pixels."""
import math
import os
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageColor

SIZE = W, H = 1080, 1920
ICE = "#8ee6ff"
WHITE = "#fff9ec"
INK = "#101423"
RUST = "#ff9667"
CENTER = 480  # Keep the right-hand action rail free of essential text.


@lru_cache(maxsize=128)
def font(size, weight="bold"):
    folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    file = {"bold": "segoeuib.ttf", "black": "seguibl.ttf", "normal": "seguisb.ttf"}[weight]
    try:
        return ImageFont.truetype(str(folder / file), size)
    except OSError:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)


def fit(message, size, width, weight="bold"):
    for n in range(size, 24, -2):
        face = font(n, weight)
        if face.getlength(message) <= width:
            return face
    raise ValueError(f"Text too wide for the safe area: {message}")


def lines(words, face, width):
    rows = []
    for word in words:
        if face.getlength(word) > width:
            return []
        if not rows or face.getlength(" ".join(rows[-1] + [word])) > width:
            rows.append([])
        rows[-1].append(word)
    return rows


def dot(d, x, y, radius, fill, **kw):
    d.ellipse((x-radius, y-radius, x+radius, y+radius), fill=fill, **kw)


def gradient(stops):
    tile = Image.new("RGB", (1, H))
    for (a, start), (b, end) in zip(stops, stops[1:]):
        colors = list(zip(ImageColor.getrgb(start), ImageColor.getrgb(end)))
        for y in range(a, b):
            tile.putpixel((0, y), tuple(round(i+(j-i)*(y-a)/(b-a)) for i, j in colors))
    return tile.resize(SIZE)


@lru_cache(maxsize=1)
def sky():
    return gradient([(0, "#091227"), (350, "#293149"), (710, "#ae6150"),
                     (1020, "#ffb176"), (1260, "#f5a075"), (H, INK)])


@lru_cache(maxsize=1)
def halo():
    # Soft, narrow blue aureole surrounding the Sun in the otherwise dusty sky.
    rim = Image.radial_gradient("L").resize((850, 850), Image.Resampling.BICUBIC)
    glow = Image.merge("RGB", tuple(
        rim.point(lambda t: round(lo+(hi-lo)*math.exp(-(t/46)**2)))
        for hi, lo in [(252, 44), (255, 146), (250, 244)]))
    glow.putalpha(rim.point(lambda t: round(255*math.exp(-(t/109)**3.1)
                                           * min(1, max(0, (178-t)/32)))))
    return glow


@lru_cache(maxsize=1)
def terrain():
    """Overlapping ridges with cut-paper facets and scattered boulders."""
    tile = Image.new("RGBA", (W+130, 1100))
    d = ImageDraw.Draw(tile)
    rng = random.Random(31)
    for layer, (base, color, facet) in enumerate([
        (260, "#c56f51", "#e18e66"), (298, "#954c43", "#b95d49"),
        (348, "#64333a", "#88473f"), (414, "#3b2331", "#57303b"),
        (498, "#171724", "#29202c")]):
        points = []
        for x in range(0, W+170, 22):
            y = base + 25*math.sin(x/110+layer*2) + 8*math.sin(x/31+layer) + rng.uniform(-6, 6)
            y -= max(0, abs(x-560)-250)*(.28 if layer in [0, 2] else .13)
            points.append((x, int(y)))
        d.polygon(points+[(W+170, 1100), (0, 1100)], fill=color)
        for i, (x, y) in enumerate(points[:-1]):
            if rng.random() < .57:
                d.polygon([(x, y), points[i+1], (x+rng.randint(-36, 44), y+rng.randint(8, 50))], fill=facet)
        for _ in range(70):
            x = rng.randrange(W+120)
            y = points[x//22][1] + rng.randint(16, 77)
            r = rng.randint(2, 18)
            d.ellipse((x-r, y, x+r, y+r//4), fill=facet)
    return tile


def rover(d, x, y, scale):
    dark = "#191927"
    def line(points, color=dark, width=6):
        d.line([(x+a*scale, y+b*scale) for a, b in points], fill=color, width=round(scale*width))
    def block(x0, y0, x1, y1, color=dark):
        d.rectangle((x+x0*scale, y+y0*scale, x+x1*scale, y+y1*scale), fill=color)
    line([(-76, -14), (-35, -49), (50, -49), (78, -14)], width=9)
    line([(-4, -15), (-27, -44)], width=7)
    block(-65, -69, 67, -45)
    block(-43, -79, 19, -60)
    block(36, -125, 46, -65)
    block(25, -138, 66, -116)
    block(62, -134, 69, -120, "#ffd89d")
    line([(-45, -67), (-67, -105)], width=4)
    line([(-61, -104), (-71, -104)], width=6)
    line([(-64, -69), (68, -69)], "#ffa572", 2)
    for a in [-75, -3, 76]:
        dot(d, x+a*scale, y-16*scale, 20*scale, dark)
        dot(d, x+a*scale, y-16*scale, 9*scale, "#683e40")
        dot(d, x+a*scale, y-16*scale, 4*scale, dark)


def horizon(i, t, p):
    im = sky().copy()
    x = int(560-42*p) if i == 5 else int(670-18*t)
    y = int(854 + 19*min(t, 8)) if i != 5 else int(937+112*p)
    im.paste(halo(), (x-425, y-425), halo())
    d = ImageDraw.Draw(im)
    dot(d, x, y, 50, "#fffef1")
    shift = int(12*t) if i < 5 else round(95*p)
    im.paste(terrain(), (-shift, 820), terrain())
    rover(d, 313-shift, 1291, 1.45)
    return im


@lru_cache(maxsize=2)
def night(mars):
    im = gradient([(0, "#0c1326"), (845, "#232939" if mars else "#134452"),
                   (1270, "#181b2c"), (H, "#0a1020")])
    rng = random.Random(472)
    d = ImageDraw.Draw(im)
    for _ in range(350):
        dot(d, rng.randrange(W), rng.randrange(110, 1200), rng.choice([1, 1, 2]), "#49546a")
    return im


def beam(d, origin, end, color, t, width=5):
    x, y = origin
    dx, dy = end[0]-x, end[1]-y
    d.line((origin, end), fill=color, width=width)
    for phase in (0, .5):
        frac = (t*.72+phase) % 1
        dot(d, x+dx*frac, y+dy*frac, width+2, WHITE)


def scientific(i, t, p):
    im = night(True).copy()
    d = ImageDraw.Draw(im)
    rng = random.Random(416)
    if i == 2:
        # The same observer sees the Sun at two elevations.
        dot(d, 746, 2120, 1350, "#6b4445", outline="#cd805d", width=3)
        for _ in range(370):
            x, y = rng.randrange(W), rng.randrange(745, 1235)
            if math.hypot(x-746, y-2120)<1340:
                dot(d, x, y, rng.choice([2, 3, 4]), "#a76650")
        dot(d, 746, 2120, 1020, "#22202d", outline="#fa9663", width=14)
        d.text((168, 698), "SUNSET", font=font(32), fill=RUST, anchor="mm")
        d.text((746, 503), "NOON", font=font(32), fill=ICE, anchor="mm")
        for x, y, color in [(168, 810, RUST), (746, 616, ICE)]:
            beam(d, (x, y), (746, 1095), color, t, 7)
            dot(d, x, y, 63, None, outline=color, width=3)
            dot(d, x, y, 40, WHITE)
        dot(d, 746, 1095, 14, WHITE)
        d.text((420, 1022), "DUSTY AIR", font=font(32), anchor="mm", fill=WHITE)
    else:
        blue = i == 4
        src = (388, 846)
        beam(d, (70, 846), src, WHITE, t, 6)
        d.text((193, 785), "SUNLIGHT", font=font(27), anchor="mm", fill=WHITE)
        for angle in (-48, -29, 29, 48, -8, 0, 8):
            narrow = abs(angle) < 10
            rad = math.radians(angle)
            dist = 488 if narrow else 453
            end = (src[0]+dist*math.cos(rad), src[1]+dist*math.sin(rad))
            color = ICE if narrow else (RUST if abs(angle)>35 else "#ffca65")
            if narrow == blue:
                beam(d, src, end, color, t, 6)
            elif blue:
                d.line((src, end), fill="#6c4840", width=3)
        dot(d, *src, 54, "#ba674d", outline="#ffbb79", width=5)
        for _ in range(23):
            a = rng.uniform(0, math.tau)
            r = rng.randrange(42)
            dot(d, src[0]+math.cos(a)*r, src[1]+math.sin(a)*r, rng.randrange(2, 7), "#904936")
        d.text((352, 950), "DUST", font=font(29), fill=RUST, anchor="mm")
        if blue:
            d.text((716, 997), "FORWARD", font=font(32), fill=ICE, anchor="mm")
    return im


def diagram(scene, index, t, p):
    """Kinetic word diagrams for new stories. Keyword order is editorial."""
    im = night(False).copy()
    d = ImageDraw.Draw(im)
    items = scene["keywords"]
    colors = [ICE, "#ffc978", "#99f6c8"]
    for ring in range(3):
        r = 310 + 42*ring
        d.arc((CENTER-r, 846-r, CENTER+r, 846+r), t*22+ring*120, t*22+ring*120+152,
              fill="#528092", width=2)
    if len(items) == 1:
        dot(d, CENTER, 846, 266+10*math.sin(3*t), "#182735", outline=ICE, width=5)
    for j, item in enumerate(items):
        y = 846 + (j-(len(items)-1)/2)*240
        if j:
            beam(d, (CENTER, y-188), (CENTER, y-59), "#96aec1", t, 3)
        face = fit(item, 100 if len(items)==1 else 75, 495 if len(items)==1 else 710, "black")
        lift = int(38*(1-min(1, p*6))**3)
        d.text((CENTER, y+lift), item, font=face, fill=colors[(index+j)%3], anchor="mm")
    return im


def draw_words(d, rows, face, start, active, center_y, accent=ICE, opening=False):
    height = int(face.size*1.23)
    y = center_y - (len(rows)-1)*height/2
    k = start
    for row in rows:
        space = face.getlength(" ")
        total = sum(face.getlength(word) for word in row)+space*(len(row)-1)
        x = CENTER - total/2
        for word in row:
            width = face.getlength(word)
            color = accent if k == active else WHITE
            if k == active and not opening:
                d.rounded_rectangle((x-8, y-face.size*.57, x+width+8, y+face.size*.70),
                                    13, fill=accent)
                color = INK
            d.text((x, y), word, anchor="lm", font=face, fill=color)
            x += width+space
            k += 1
        y += height


def frame(story, cue, active, t, p):
    i = cue["scene"]
    scene = story["scenes"][i]
    mars = story["topic"] == "mars-blue-sunsets"
    if mars:
        im = horizon(i, t, p) if i in (0, 1, 5) else scientific(i, t, p)
    elif story["topic"] == "ai-chip-liquid-cooling":
        from . import cooling
        im = cooling.frame(i, t, p)
    else:
        im = diagram(scene, i, t, p)
    d = ImageDraw.Draw(im)
    if i == 0:
        draw_words(d, cue["lines"], cue["face"], 0, active, 397, opening=True)
    else:
        d.text((CENTER, 359), scene["label"], font=fit(scene["label"], 98, 810, "black"),
               fill=WHITE, anchor="mm")
        draw_words(d, cue["lines"], cue["face"], cue["index"], active, 1388)
    # One segment per scene, sized for a phone screen.
    n = len(story["scenes"])
    for j in range(n):
        x = 86 + j*800/n
        end = x+800/n-12
        d.rounded_rectangle((x, 174, end, 181), 3, fill="#686775")
        if j < i or (j == i and p > .01):
            d.rounded_rectangle((x, 174, end if j<i else x+(end-x)*p, 181), 3, fill=ICE)
    return im
