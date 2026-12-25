import unittest

from app.video.routes import parse_visual_plan


class VideoTimelineTests(unittest.TestCase):
    def test_episode_relative_ranges_map_to_story_audio(self):
        script = """VISUAL PLAN:
00:24-00:32 — Parliament exterior | On-screen: Banking Bill
00:32-00:40 — Lok Sabha chamber | On-screen: Debate
00:40-00:48 — Committee papers | On-screen: Next steps
SOURCE: Example | https://example.com
"""
        beats = parse_visual_plan(script, 24.0, 2)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[0]["start_seconds"], 0.0)
        self.assertEqual(beats[-1]["end_seconds"], 24.0)
        self.assertAlmostEqual(beats[0]["end_seconds"], 8.0)
        self.assertAlmostEqual(beats[1]["start_seconds"], 8.0)
        self.assertAlmostEqual(beats[1]["end_seconds"], 16.0)

    def test_timestamp_only_beats_are_supported(self):
        script = """VISUAL PLAN:
00:24 — Parliament exterior | On-screen: Banking Bill
00:32 — Lok Sabha chamber | On-screen: Debate
00:40 — Committee papers | On-screen: Next steps
SOURCE: Example | https://example.com
"""
        beats = parse_visual_plan(script, 30.0, 2)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[0]["start_seconds"], 0.0)
        self.assertEqual(beats[0]["end_seconds"], 10.0)
        self.assertEqual(beats[1]["end_seconds"], 20.0)
        self.assertEqual(beats[2]["end_seconds"], 30.0)

    def test_gap_or_overlap_is_rejected(self):
        script = """VISUAL PLAN:
00:24-00:31 — Parliament exterior | On-screen: Banking Bill
00:32-00:40 — Lok Sabha chamber | On-screen: Debate
00:40-00:48 — Committee papers | On-screen: Next steps
SOURCE: Example | https://example.com
"""
        self.assertEqual(parse_visual_plan(script, 24.0, 2), [])

    def test_story_relative_plan_must_start_at_zero(self):
        script = """VISUAL PLAN:
00:01-00:09 — First | On-screen: One
00:09-00:17 — Second | On-screen: Two
00:17-00:25 — Third | On-screen: Three
SOURCE: Example | https://example.com
"""
        self.assertEqual(parse_visual_plan(script, 24.0, 2), [])


    def test_story_relative_variable_ranges_map_to_measured_audio(self):
        script = """VISUAL PLAN:
00:00-00:09 — National briefing graphic | On-screen: Cabinet decision
00:09-00:21 — Relevant document and location visuals | On-screen: What changes
00:21-00:34 — Public impact and next steps | On-screen: What happens next
SOURCE: Example | https://example.com
"""
        beats = parse_visual_plan(script, 31.5, 4)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[0]["start_seconds"], 0.0)
        self.assertAlmostEqual(beats[0]["end_seconds"], 31.5 * 9 / 34, places=2)
        self.assertAlmostEqual(beats[1]["end_seconds"], 31.5 * 21 / 34, places=2)
        self.assertEqual(beats[-1]["end_seconds"], 31.5)

    def test_story_relative_visual_plan_rejects_gaps(self):
        script = """VISUAL PLAN:
00:00-00:09 — First | On-screen: One
00:10-00:21 — Second | On-screen: Two
00:21-00:34 — Third | On-screen: Three
SOURCE: Example | https://example.com
"""
        self.assertEqual(parse_visual_plan(script, 30.0, 5), [])


    def test_markdown_numbered_en_dash_visual_plan(self):
        script = """VISUAL PLAN:
1. 00:00–00:06 — 'Stalin writes Centre' on dark background | On-screen: Stalin writes Centre
2. 00:06–00:13 — Mekedatu project wildlife clearance with water droplet icon | On-screen: Mekedatu project wildlife clearance
3. 00:13–00:19 — Cauvery rights water flow animation | On-screen: No backdoor clearances for Cauvery rights
SOURCE: Example | https://example.com
"""
        beats = parse_visual_plan(script, 19.5, 1)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[-1]["end_seconds"], 19.5)
        self.assertEqual(beats[0]["visual"], "'Stalin writes Centre' on dark background")
        self.assertEqual(beats[0]["on_screen_text"], "Stalin writes Centre")

    def test_combined_visual_text_is_split_not_duplicated(self):
        script = """VISUAL PLAN:
00:00-00:06 — Parliament exterior | On-screen: Banking Bill
00:06-00:13 — Lok Sabha chamber | On-screen: Debate
00:13-00:20 — Committee papers | On-screen: Next steps
SOURCE: Example | https://example.com
"""
        beats = parse_visual_plan(script, 35.2, 2)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[0]["visual"], "Parliament exterior")
        self.assertEqual(beats[0]["on_screen_text"], "Banking Bill")

    def test_parenthesized_visual_plan_heading_and_markdown_table(self):
        script = """VISUAL PLAN (3 scenes):
| **00:00–00:08** | Parliament exterior and bill graphic | On-screen: Banking Reforms Bill |
| **00:08–00:17** | Members in the Lok Sabha chamber | On-screen: Referred to committee |
| **00:17–00:26** | Standing committee document | On-screen: Finance Committee |
SOURCE: Example
"""
        beats = parse_visual_plan(script, 35.2, 2)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[0]["visual"], "Parliament exterior and bill graphic")
        self.assertEqual(beats[0]["on_screen_text"], "Banking Reforms Bill")
        self.assertEqual(beats[-1]["end_seconds"], 35.2)

    def test_visual_only_beats_do_not_duplicate_caption(self):
        script = """VISUAL PLAN:
00:00–00:08 — Parliament exterior
00:08–00:17 — Lok Sabha chamber
00:17–00:26 — Committee papers
SOURCE: Example
"""
        beats = parse_visual_plan(script, 35.2, 2)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[0]["visual"], "Parliament exterior")
        self.assertEqual(beats[0]["on_screen_text"], "")

    def test_story_relative_timestamp_only_plan_uses_audio_end(self):
        script = """VISUAL PLAN:
00:00 — Parliament exterior
00:08 — Lok Sabha chamber
00:17 — Committee papers
SOURCE: Example | https://example.com
"""
        beats = parse_visual_plan(script, 35.2, 2)
        self.assertEqual(len(beats), 3)
        self.assertEqual(beats[0]["start_seconds"], 0.0)
        self.assertEqual(beats[-1]["end_seconds"], 35.2)


if __name__ == "__main__":
    unittest.main()
