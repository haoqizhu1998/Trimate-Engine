"""Synthetic route geometry and read-only responses, with no external map data."""

from __future__ import annotations

import math
import unittest
from copy import deepcopy
from unittest.mock import Mock

from athlete_growth.interfaces.web.route_peers import compare
from athlete_growth.interfaces.web.tracks import TrackIndex

_DEG = 111_195
_DAY = "2026-01-03"


def loop(key, *, dx=0.0, dy=0.0, steps=300, rad=500, day="2026-01-01"):
    points = [
        [
            25 + (dx + rad * math.cos(math.tau * i / steps)) / _DEG,
            (dy + rad * math.sin(math.tau * i / steps)) / _DEG,
        ]
        for i in range(steps + 1)
    ]
    return {"id": key, "segments": [points], "distance_m": math.tau * rad, "date": day}


def mock_tracks(*runs):
    index = Mock(spec=TrackIndex)
    index.snapshot.return_value = {"runs": list(runs)}
    return index


class RoutePeerTests(unittest.TestCase):
    def setUp(self):
        self.run_now = loop("current", day=_DAY)

    def test_aligns_different_sampling_and_is_private(self):
        near = loop("near", dx=6, dy=8, steps=107)
        other = loop("other", dx=21, steps=580)
        future = loop("future", day="2026-01-04")
        same_day = loop("same", day=_DAY)
        tracks = mock_tracks(near, near, other, same_day, self.run_now, future)
        before = deepcopy(tracks.snapshot.return_value)
        result = compare(tracks, "current")
        self.assertEqual(result, {
            "status": "matched", "prior_count": 2,
            "matches": [
                {"id": "near", "near_percent": 100.0, "median_offset_m": 10.0,
                 "direction_percent": 100.0},
                {"id": "other", "near_percent": 100.0, "median_offset_m": 21.0,
                 "direction_percent": 100.0},
            ],
        })
        self.assertEqual(before, tracks.snapshot.return_value)
        tracks.snapshot.assert_called_once_with()

    def test_same_city_distance_and_endpoints_are_not_sufficient(self):
        reverse = loop("reverse")
        reverse["segments"][0].reverse()
        mirrored = loop("mirrored")
        for point in mirrored["segments"][0]:
            point[0] = 2 * mirrored["segments"][0][0][0] - point[0]
        parallel = loop("parallel", dy=40)
        excess = loop("different-distance")
        excess["distance_m"] *= 1.065
        tracks = mock_tracks(reverse, mirrored, parallel, excess, self.run_now)
        result = compare(tracks, "current")
        self.assertEqual(result, {"status": "no_matches", "prior_count": 4, "matches": []})

    def test_small_pause_is_allowed_and_long_gap_is_excluded(self):
        small, big = loop("small"), loop("big")
        for run, missing in ((small, 2), (big, 7)):
            points = run["segments"][0]
            run["segments"] = [points[:150], points[150 + missing:]]
        result = compare(mock_tracks(small, big, self.run_now), "current")
        self.assertEqual([r["id"] for r in result["matches"]], ["small"])

    def test_unusable_and_missing_tracks_are_not_labeled_first_attempt(self):
        self.assertEqual(compare(mock_tracks(), "unknown")["status"], "no_gps")
        bads = [
            loop("short", rad=60), loop("sparse", steps=30),
            {**self.run_now, "distance_m": None},
            {**self.run_now, "distance_m": 20_000},
            {**self.run_now, "segments": []},
            {**self.run_now, "date": None},
        ]
        for bad_point in ([31, -94], [0, 0], [1, True], [float("nan"), 2], [0], None,
                          [25.12, 0]):
            bad = loop("bad")
            bad["segments"][0][24] = bad_point
            bads.append(bad)
        for row in bads:
            with self.subTest(key=row["id"]):
                result = compare(mock_tracks(loop("test"), row), row["id"])
                self.assertEqual(result["status"], "insufficient_gps")
                self.assertEqual(result["matches"], [])

    def test_orientation_check_rejects_tightly_repeated_reversed_loops(self):
        def repeated(key, day):
            run = loop(key, day=day, rad=19, steps=26)
            run["segments"][0] *= 12
            run["distance_m"] *= 12
            return run
        target = repeated("target", _DAY)
        # Both directions fit entirely into a single 60 m disk.
        twin, reverse = repeated("same", "2025-01-01"), repeated("reverse", "2025-01-02")
        reverse["segments"][0].reverse()
        result = compare(mock_tracks(twin, reverse, target), "target")
        self.assertEqual([r["id"] for r in result["matches"]], ["same"])
