import json
import unittest
from unittest.mock import call, patch

from shorts.weekly import build_report
from shorts.youtube import YouTubeError


DAY = "2026-01-08"


def video(day, seconds=2.0):
    return {"day": day, "video_id": day.replace("-", "") + "abc",
            "title": f"What happened on {day}?", "opening_seconds": seconds}


def stats(views, shares, opening, average):
    return {"views": views, "shares": shares, "opening_retention": opening,
            "average_view_percentage": average}


@patch("shorts.weekly.youtube.analytics")
class WeeklyTests(unittest.TestCase):
    def test_calendar_windows_and_comparisons(self, analytics):
        first, last = video("2026-01-01"), video("2026-01-07", 4)
        older, oldest = video("2025-12-31", 4), video("2025-12-25", 2)
        analytics.side_effect = [stats(900, 0, 60, 70), stats(100, 2, 86, 101),
                                 stats(800, 4, 90, 94), stats(200, 0, 70, 86)]
        report = build_report([first, last, older, oldest, first, video("2025-12-24"),
                               video(DAY), video("2026-01-09")], DAY)
        self.assertEqual(analytics.call_args_list, [
            call(first["video_id"], "2026-01-01", "2026-01-07"),
            call(last["video_id"], "2026-01-01", "2026-01-07"),
            call(older["video_id"], "2025-12-25", "2025-12-31"),
            call(oldest["video_id"], "2025-12-25", "2025-12-31"),
        ])
        current = report["week"]
        self.assertEqual(current["videos"][0]["title"], last["title"])
        self.assertEqual(current["videos"][0]["shares_per_1000"], 20)
        self.assertEqual(current["summary"], {
            "published": 2, "views": 1000, "shares": 2, "opening_seconds": 3,
            "opening_retention": 73, "average_view_percentage": 85.5, "shares_per_1000": 2,
        })
        self.assertEqual(report["change"]["opening_retention"], -7)
        self.assertEqual(report["change"]["shares_per_1000"], -2)
        self.assertIn("10%", report["metrics"]["opening_retention"])
        self.assertIn("four seconds against three", report["next_test"])
        json.dumps(report, allow_nan=False)

    def test_incomplete_data_does_not_become_zero_or_hide_valid_records(self, analytics):
        analytics.side_effect = [YouTubeError("private details"), stats(0, 0, 0, 0),
                                 stats(400, None, float("nan"), 110), stats(500, 0, 0, 72)]
        report = build_report([video(f"2026-01-0{i}") for i in range(1, 5)], DAY)
        week = report["week"]
        self.assertEqual(week["coverage"]["views"], 3)
        self.assertIsNone(week["summary"]["shares_per_1000"])
        self.assertIsNone(week["summary"]["views"])
        self.assertIsNone(report["change"]["views"])
        self.assertEqual(week["summary"]["average_view_percentage"], 91)
        self.assertEqual(week["coverage"]["opening_retention"], 1)
        self.assertEqual(week["videos"][0]["opening_retention"], 0)
        self.assertEqual(week["videos"][0]["shares_per_1000"], 0)
        self.assertIn("error", week["videos"][1])
        self.assertNotIn("private details", json.dumps(report, allow_nan=False))

    def test_shorter_questions_get_a_test_when_their_median_is_higher(self, analytics):
        analytics.side_effect = [stats(800, 8, x, 80) for x in (95, 96, 85, 86)]
        report = build_report([video("2026-01-01", 2), video("2026-01-02", 3),
                               video("2026-01-03", 3.5), video("2026-01-04", 4)], DAY)
        self.assertIn("95.5%", report["rationale"])
        self.assertIn("two seconds against three", report["next_test"])

    def test_empty_history(self, analytics):
        report = build_report([], DAY)
        analytics.assert_not_called()
        self.assertIsNone(report["week"]["summary"]["opening_retention"])
        self.assertEqual(report["week"]["summary"]["published"], 0)
        self.assertIn("baseline", report["rationale"])
        self.assertIn("Alternate", report["next_test"])
