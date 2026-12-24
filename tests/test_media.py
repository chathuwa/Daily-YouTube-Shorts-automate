import re
import unittest

from shorts import media
from shorts.pipeline import ROOT


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.story = media.read(ROOT/"examples"/"mars.json")
        self.words = media.words_for(self.story)
        self.starts = [0.42*i for i in range(len(self.words))]

    def test_one_clock_and_safe_area(self):
        cues, scenes, srt = media.captions(self.story, self.starts, 25)
        self.assertEqual(len(scenes), 7)
        spoken = re.sub(r"(?m)^\d+\n.*-->.*\n", "", srt).split()
        self.assertEqual(spoken, self.words)
        self.assertEqual(media.clock(1.9999), "00:00:02,000")
        for cue in cues:
            self.assertEqual(cue["start"], self.starts[cue["index"]])
            for line in cue["lines"]:
                self.assertLessEqual(cue["face"].getlength(" ".join(line)), 802)
            self.assertLessEqual(len(cue["lines"]), 3 if not cue["scene"] else 2)

    def test_bad_timing_and_caption_changes_rejected(self):
        for bad in [[], self.starts[1:], self.starts[::-1], [0]*len(self.words),
                    self.starts[:-1]+[float("nan")]]:
            with self.assertRaises(ValueError):
                media.captions(self.story, bad, 25)
        self.story["scenes"][1]["captions"] = ["Different words."]
        with self.assertRaisesRegex(ValueError, "reproduce"):
            media.captions(self.story, self.starts, 25)

    def test_metadata_and_plan(self):
        result = media.metadata(self.story)
        self.assertEqual(result["title"], self.story["title"])
        for source in self.story["sources"]:
            self.assertIn(source["url"], result["description"])
            self.assertNotIn(source["excerpt"], result["description"])
        plan = media.narration_plan(self.story)
        self.assertTrue(20 <= plan["seconds"] <= 35)
        self.assertLess(plan["transcript"][-1]["end"], plan["seconds"])

    def test_new_topic_renders_all_diagrams(self):
        self.story["topic"] = "new-topic"
        cues, _, _ = media.captions(self.story, self.starts, 25)
        for cue in cues:
            im = media.art.frame(self.story, cue, cue["index"], cue["start"], .5)
            self.assertEqual(im.size, (1080, 1920))
