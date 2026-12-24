"""Check that text, controls and keyboard focus stay readable as the palette changes."""
import re
from pathlib import Path
import unittest


DESIGN = Path(__file__).resolve().parents[1]/"web"/"design"
THEME = (DESIGN/"tokens.css").read_text(encoding="utf8")
COLORS = dict(re.findall(r"--([\w-]+):#([0-9a-f]{6});", THEME))


def luminance(rgb):
    values = [int(rgb[i:i+2], 16) / 255 for i in (0, 2, 4)]
    linear = [x / 12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in values]
    return sum(x*w for x, w in zip(linear, (.2126, .7152, .0722)))


class StudioThemeTests(unittest.TestCase):
    def test_contrast(self):
        for foreground, backgrounds, threshold in [
            ("ink", ["paper", "canvas", "active", "tint", "cream"], 4.5),
            ("muted", ["paper", "canvas", "tint"], 4.5),
            ("text", ["paper", "canvas", "tint"], 4.5),
            ("paper", ["accent", "hot", "stage"], 4.5),
            ("good", ["paper", "mint"], 4.5),
            ("amber", ["paper", "warm"], 4.5),
            ("brown", ["cream"], 4.5),
            ("input", ["paper"], 3),
            ("focus", ["paper", "canvas", "tint"], 3),
        ]:
            for background in backgrounds:
                with self.subTest(foreground=foreground, background=background):
                    hi, lo = sorted([luminance(COLORS[name]) for name in (foreground, background)],
                                    reverse=True)
                    self.assertGreaterEqual((hi+.05)/(lo+.05), threshold)

    def test_shared_tokens(self):
        kit = (DESIGN/"kit.css").read_text(encoding="utf8")
        defined = set(re.findall(r"--([\w-]+)\s*:", THEME))
        references = set(re.findall(r"var\(--([\w-]+)", kit+THEME))
        self.assertFalse(references-defined, "Missing studio design token")
        self.assertNotRegex(kit, r"#[a-fA-F0-9]{3,8}\b|\b(?:hsl|rgb)a?\(")
        self.assertIn("prefers-reduced-motion:reduce", kit)
