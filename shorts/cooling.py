"""Side view of a chip, a cold plate and an isolated secondary cooling loop."""
import math
from functools import lru_cache

from PIL import ImageDraw

from .graphics import ICE, INK, RUST, WHITE, dot, font, gradient, H

MINT = "#7af9bb"
SLATE = "#586a7b"
COPPER = "#d67847"


@lru_cache(maxsize=1)
def background():
    im = gradient([(0, "#071221"), (850, "#142f3e"), (1520, "#0a1825"), (H, "#040f18")])
    d = ImageDraw.Draw(im)
    for j in range(16, H, 48):
        for x in range(12, 1080, 48):
            dot(d, x, j, 1, "#39505d")
    return im


def chip(d, x, y):
    # Printed circuit board and contacts.
    d.rounded_rectangle((x-411, y+147, x+411, y+183), 12, "#499885")
    d.rectangle((x-408, y+166, x+408, y+180), "#2d665d")
    for a in range(x-240, x+241, 30):
        d.rectangle((a-7, y+120, a+7, y+146), "#f4c573")
    d.rounded_rectangle((x-300, y, x+300, y+125), 20, "#362733", outline=RUST, width=6)
    d.rounded_rectangle((x-267, y+19, x+267, y+106), 12, "#773d31")
    d.text((x, y+57), "CHIP", font=font(53, "black"), fill="#ffd6aa", anchor="mm")


def plate(d, x, base):
    d.rounded_rectangle((x-355, base-198, x+355, base), 22, "#84989f", outline="#e4e7db", width=4)
    d.rounded_rectangle((x-355, base-80, x+355, base), 14, SLATE)
    d.text((x, base-42), "METAL PLATE", font=font(36), fill=WHITE, anchor="mm")
    for a in (-318, 318):
        dot(d, x+a, base-38, 11, "#b6cccd")
        d.line((x+a-6, base-35, x+a+6, base-41), fill=SLATE, width=4)


def flow(d, points, color, t, speed=165, width=48, reverse=False):
    if reverse:
        points = list(reversed(points))
    d.line(points, fill=INK, width=width+15, joint="curve")
    d.line(points, fill=color, width=width, joint="curve")
    # An arclength clock keeps each moving pulse at the same speed through corners.
    phase = (t*speed) % 110
    for (x, y), (a, b) in zip(points, points[1:]):
        length = math.hypot(a-x, b-y)
        while phase < length:
            dot(d, x+(a-x)*phase/length, y+(b-y)*phase/length, width*.17, WHITE)
            phase += 110
        phase -= length


def exchanger(d, t):
    # A physical barrier separates the two fluid paths. Only heat crosses.
    d.rounded_rectangle((268, 615, 687, 1105), 40, SLATE, outline="#cadae0", width=5)
    for n in range(15):
        d.line((280, 639+n*31, 676, 639+n*31), fill="#809298", width=3)
    for origin, title, c1, c2 in [(109, "COOLANT", RUST, ICE), (850, "WATER", MINT, "#f5c874")]:
        a = 373 if origin < 480 else 584
        d.text((origin*.50+a*.50, 538), title, fill=c1, font=font(40), anchor="mm")
        flow(d, [(origin, 688), (a, 688), (a, 862)], c1, t)
        flow(d, [(a, 862), (a, 1035), (origin, 1035)], c2, t)
    for offset in range(3):
        pos = 435+45*((t*1.23)%1)
        y = 753+offset*96
        d.line((pos, y, pos+43, y), fill="#ffbd75", width=8)
        d.polygon([(pos+36, y-16), (pos+59, y), (pos+36, y+16)], fill="#ffbd75")
    d.text((480, 1182), "HEAT TRANSFER", fill="#ffbd75", font=font(36), anchor="mm")


def frame(i, t, p):
    im = background().copy()
    d = ImageDraw.Draw(im)
    if i == 4:
        exchanger(d, t)
        return im
    x, y = 480, 1095 if i == 0 else 969
    chip(d, x, y)
    lift = int(162*(1-min(1, p*1.6))**2) if i == 1 else 0
    plate(d, x, y-lift)
    level = y-135-lift
    if i == 2:
        d.text((480, 593), "COOLANT", font=font(45), fill=ICE, anchor="mm")
        d.line((480, 656, 480, level-63), fill=ICE, width=3)
    if i in (0, 5):
        # Return path through a heat exchanger above the processor.
        top = y-371
        flow(d, [(828, level), (865, level), (865, top), (520, top)], RUST, t)
        flow(d, [(440, top), (96, top), (96, level), (140, level)], ICE, t)
        d.rounded_rectangle((295, top-65, 665, top+62), 26, SLATE, outline="#c4d4d5", width=4)
        d.text((480, top-6), "EXCHANGER", font=font(44, "black"), fill=WHITE, anchor="mm")
    flow(d, [(130, level), (480, level)], ICE, t)
    flow(d, [(480, level), (830, level)], RUST, t)
    if i == 2:
        a = 114+732*p
        dot(d, a, level, 39, ICE if a<480 else RUST, outline=WHITE, width=7)
    if i == 3:
        y0 = y-4-int((t%1)*66)
        d.rounded_rectangle((211, y-78, 748, y-5), 5, SLATE)
        for n in range(5):
            x = 260+n*108
            d.line((x, y0, x, y0-38), fill="#ffbb73", width=8)
            d.polygon([(x-15, y0-31), (x+15, y0-31), (x, y0-54)], fill="#ffbb73")
        d.text((480, 645), "HEAT", font=font(50, "black"), fill=RUST, anchor="mm")
    return im
