import unittest

from shorts.editorial import rank, validate_story


DAY = "2025-01-03"
VIDEO = "AbC_d-E1234"


def candidate(video=VIDEO, region="US", published="2025-01-02T23:00:00Z"):
    return {
        "video_id": video, "url": f"https://www.youtube.com/watch?v={video}",
        "region": region, "title": "A demo", "channel": "Example",
        "observed_on": DAY, "observed_at": "2025-01-03T04:00:00Z", "published_at": published,
    }


def draft():
    question = "Why does a coin disappear behind a cup?"
    return {
        "day": DAY, "topic": "coin-illusion", "source_video_id": VIDEO,
        "why_today": "The demo appeared in two regions today.",
        "global_relevance": "The materials can be found almost anywhere.",
        "title": question,
        "sources": [
            {"url": "https://lab.example/coin", "title": "Coin", "publisher": "Lab"},
            {"url": "https://demo.example/light", "title": "Light", "publisher": "Demo"},
        ],
        "scenes": [
            {"text": question, "label": "Question", "keywords": ["Coin"], "source_ids": []},
            {"text": "Place a coin on a table and step back until it nearly disappears.",
             "label": "The coin", "keywords": ["Table", "Coin"], "source_ids": [1]},
            {"text": "Move a tall cup between the coin and your eyes, then move it away.",
             "label": "The cup", "keywords": ["Cup"], "source_ids": [2]},
            {"text": "The cup blocks the path that light takes from the coin to your eyes.",
             "label": "The answer", "keywords": ["Light"], "source_ids": [1, 2]},
        ],
        "review": {"verified": True, "english": True, "original": True,
                   "answers_question": True, "checked_on": DAY, "uncertainties": [],
                   "notes": "Fixture for offline tests only."},
    }


class RankTests(unittest.TestCase):
    def test_reach_then_recency_without_mutating_input(self):
        rows = [candidate(), candidate(region="IN"), candidate(),
                candidate("abcdefghijk", published="2025-01-01T10:00:00Z"),
                candidate("12345678901", published="2025-01-03T03:00:00Z")]
        result = rank(rows, DAY, set())
        self.assertEqual([r["video_id"] for r in result], [VIDEO, "12345678901", "abcdefghijk"])
        self.assertEqual(result[0]["regions"], ["IN", "US"])
        self.assertNotIn("regions", rows[0])
        self.assertEqual(rank(rows[:3], DAY, {VIDEO}), [])

    def test_exact_cutoff_and_midnight_in_colombo(self):
        row = candidate(published="2024-12-30T18:30:00Z")
        row["observed_at"] = "2025-01-03T00:00:00+05:30"
        self.assertEqual(rank([row], DAY, set())[0]["url"], row["url"])
        row["published_at"] = "2024-12-30T18:29:59Z"
        self.assertEqual(rank([row], DAY, set()), [])

    def test_missing_capture_time_is_supported(self):
        row = candidate()
        del row["observed_at"]
        self.assertEqual(len(rank([row], DAY, set())), 1)

    def test_ignore_stale_future_malformed_and_misdirected_rows(self):
        rows = [
            {}, None, candidate(published="2025-01-04T00:00:00Z"),
            candidate(published="2025-01-03T04:00:01Z"),
            candidate(published="2025-01-02T10:00:00"),
            candidate(published="2024-12-24T10:00:00Z"),
            candidate("bad?link"), candidate(region="USA"),
            {**candidate(), "observed_on": "2025-01-02"},
            {**candidate(), "observed_at": "2025-01-03T18:30:00Z"},
            {**candidate(), "url": "https://www.youtube.com/watch?v=12345678901"},
        ]
        self.assertEqual(rank(rows, DAY, set()), [])


class StoryTests(unittest.TestCase):
    def test_candidate_required_except_for_demo(self):
        story = draft()
        validate_story(story, [candidate()], DAY, set())
        del story["source_video_id"]
        validate_story(story, [], DAY, set(), demo=True)
        with self.assertRaisesRegex(ValueError, "fresh trend"):
            validate_story(story, [candidate()], DAY, set())
        with self.assertRaisesRegex(ValueError, "Previously covered"):
            validate_story(story, [], DAY, {story["topic"]}, demo=True)

    def test_uncertain_stale_and_incomplete_reviews_block_even_demo(self):
        for key, value in (
            ("verified", 1), ("english", False), ("original", "true"),
            ("answers_question", None), ("checked_on", "2025-01-01"),
            ("notes", " "), ("uncertainties", ["Unclear evidence"]), ("uncertainties", None),
        ):
            story = draft()
            story["review"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_story(story, [], DAY, set(), demo=True)

    def test_bad_sources(self):
        for url in (
            "http://insecure.example", "https://user@site.example", "https://127.0.0.1/",
            "https://localhost/", "https://lab.example/coin", "https://blog.lab.example/info",
            "https://site.example:443/", candidate()["url"],
            "https://host.local/file", f"https://youtu.be/{VIDEO}",
            f"https://www.youtube.com/shorts/{VIDEO}",
        ):
            story = draft()
            story["sources"][1]["url"] = url
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_story(story, [candidate()], DAY, set())

    def test_independence_requires_citations_from_both_publishers(self):
        story = draft()
        story["sources"][1]["publisher"] = "LAB"
        with self.assertRaisesRegex(ValueError, "independent"):
            validate_story(story, [candidate()], DAY, set())
        story = draft()
        for scene in story["scenes"][1:]:
            scene["source_ids"] = [1]
        with self.assertRaisesRegex(ValueError, "independent"):
            validate_story(story, [candidate()], DAY, set())

    def test_bad_script_and_invalid_references(self):
        for index, field, value in (
            (0, "text", "A different question?"), (1, "label", "L" * 31),
            (1, "text", "too long " * 60 + "to read."), (2, "keywords", []),
            (1, "keywords", ["A" * 17]), (2, "text", "<b>bad</b>"),
            (3, "text", "And then what?"), (1, "source_ids", []),
            (2, "source_ids", [True]), (3, "source_ids", [0, 1]),
            (2, "source_ids", [3]), (1, "source_ids", ["1"]),
        ):
            story = draft()
            story["scenes"][index][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_story(story, [candidate()], DAY, set())
