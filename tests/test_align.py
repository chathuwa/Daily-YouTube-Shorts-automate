"""Alignment checks are offline and don't need an installed speech model."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shorts import align


def events(words):
    return [{"word": w, "start": i * 0.2, "end": (i + 1) * 0.2, "conf": 1.0}
            for i, w in enumerate(words)]


class AlignmentTests(unittest.TestCase):
    words = "why can the sky near the setting sun look blue".split()

    def test_spoken_units_map_to_original_display_words(self):
        units, starts = align._tokens(["You’d", "see", "blue-green", "LIGHT!"])
        self.assertEqual(units, ["you'd", "see", "blue", "green", "light"])
        self.assertEqual(starts, [0, 1, 2, 4])

    def test_ambiguous_pronunciation_requires_review(self):
        for words in ([], ["2026"], ["®"], ["—"], ["100%"]):
            with self.subTest(words=words), self.assertRaises(ValueError):
                align._tokens(words)

    def test_exact_match_keeps_distinct_repeated_words(self):
        speech = events(self.words)
        for item in speech[5:]:
            item["start"] += 0.47
            item["end"] += 0.47
        self.assertEqual(align._starts(self.words, speech, speech, 3), [e["start"] for e in speech])

    def test_independent_transcript_can_veto_guided_alignment(self):
        for heard in ([], self.words[:-1] + ["red"], self.words + ["never"],
                      self.words[3:], self.words + self.words):
            with self.subTest(heard=heard), self.assertRaises(ValueError):
                align._starts(self.words, events(heard), events(self.words), 4)

    def test_reject_unreliable_or_missing_timestamps(self):
        good = events(self.words)
        for bad in (good[:-1], good + good, good[1:], [*good[:3], *good[4:]],
                    [{**good[0], "conf": 0.25}, *good[1:]],
                    [{**good[0], "start": -1}, *good[1:]],
                    [*good[:-1], {**good[-1], "end": 15}],
                    [*good[:-1], {**good[-1], "start": good[-2]["start"]}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                align._starts(self.words, good, bad, 5)

    def test_rejoin_only_confirmed_syllables(self):
        expected = self.words + ["forward"]
        guided = events(self.words + ["[unk]", "forward"])
        free = events(self.words + ["for", "forward"])
        starts = align._starts(expected, free, guided, 3)
        self.assertEqual(starts[-1], 2.0)
        free[-2]["word"] = "the"
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            align._starts(expected, free, guided, 3)

    def test_no_unrequested_download(self):
        with TemporaryDirectory() as tmp, patch.object(align, "MODEL", Path(tmp) / "missing"):
            with self.assertRaisesRegex(ValueError, "--setup"):
                align.align(Path("test.wav"), self.words)

    @patch("requests.get")
    def test_setup_rejects_corrupt_archive(self, get):
        get.return_value.__enter__.return_value.iter_content.return_value = [b"corrupt"]
        with TemporaryDirectory() as tmp, patch.object(align, "MODEL", Path(tmp) / "model"):
            with self.assertRaisesRegex(ValueError, "integrity"):
                align.setup()
            self.assertEqual(list(Path(tmp).iterdir()), [])
