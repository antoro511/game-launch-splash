# -*- coding: utf-8 -*-
"""Unit tests for trigger logic, config handling and animation math.
No GUI / Windows required:  python -m unittest test_splash -v
"""
import unittest

from splash import (DEFAULT_CONFIG, SplashLogic, ease_out_cubic,
                    intro_scale, normalize_games, text_visible)


def make_logic(**overrides):
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(overrides)
    return SplashLogic(cfg)


class TestSplashLogic(unittest.TestCase):
    def test_show_on_new_process_then_hide_after_duration(self):
        logic = make_logic(duration_seconds=45)
        self.assertEqual(logic.poll(set(), now=0), "none")
        self.assertEqual(logic.poll({100}, now=1), "show")
        self.assertEqual(logic.poll({100}, now=30), "none")
        self.assertEqual(logic.poll({100}, now=46), "hide")
        self.assertEqual(logic.poll({100}, now=50), "none")

    def test_already_running_at_startup_not_covered(self):
        logic = make_logic()
        self.assertEqual(logic.poll({100}, now=0), "none")
        self.assertEqual(logic.poll({100}, now=10), "none")
        self.assertEqual(logic.poll(set(), now=20), "none")
        self.assertEqual(logic.poll({200}, now=21), "show")

    def test_trigger_if_already_running_opt_in(self):
        logic = make_logic(trigger_if_already_running=True)
        self.assertEqual(logic.poll({100}, now=0), "show")

    def test_game_exit_hides_immediately(self):
        logic = make_logic(duration_seconds=45)
        logic.poll(set(), now=0)
        self.assertEqual(logic.poll({100}, now=1), "show")
        self.assertEqual(logic.poll(set(), now=5), "hide")

    def test_manual_close_does_not_retrigger_same_pid(self):
        logic = make_logic()
        logic.poll(set(), now=0)
        self.assertEqual(logic.poll({100}, now=1), "show")
        logic.manual_close()
        self.assertEqual(logic.poll({100}, now=2), "none")

    def test_early_close_on_stable_window(self):
        logic = make_logic(duration_seconds=45, min_seconds=20,
                           early_close_on_stable_window=True,
                           window_stable_seconds=8)
        logic.poll(set(), now=0)
        self.assertEqual(logic.poll({100}, now=1), "show")
        self.assertEqual(logic.poll({100}, now=10, window_large=True), "none")
        self.assertEqual(logic.poll({100}, now=19, window_large=True), "none")
        self.assertEqual(logic.poll({100}, now=21, window_large=True), "hide")

    def test_window_unstable_resets_timer(self):
        logic = make_logic(duration_seconds=45, min_seconds=5,
                           early_close_on_stable_window=True,
                           window_stable_seconds=8)
        logic.poll(set(), now=0)
        logic.poll({100}, now=1)
        logic.poll({100}, now=6, window_large=True)
        logic.poll({100}, now=10, window_large=False)
        self.assertEqual(logic.poll({100}, now=12, window_large=True), "none")
        self.assertEqual(logic.poll({100}, now=19, window_large=True), "none")
        self.assertEqual(logic.poll({100}, now=20, window_large=True), "hide")


class TestMultiGameConfig(unittest.TestCase):
    def test_multiple_games_with_overrides(self):
        games = normalize_games({
            "duration_seconds": 30,
            "games": [
                {"name": "A", "process_name": "A.exe",
                 "steam_app_id": 111, "duration_seconds": 45},
                {"name": "B", "process_name": "B.exe", "image": "b.png"},
            ],
        })
        self.assertEqual(len(games), 2)
        self.assertEqual(games[0]["duration_seconds"], 45)
        self.assertEqual(games[0]["steam_app_id"], 111)
        self.assertEqual(games[1]["duration_seconds"], 30)  # global default
        self.assertEqual(games[1]["image"], "b.png")

    def test_duplicate_and_invalid_entries_skipped(self):
        games = normalize_games({"games": [
            {"process_name": "A.exe"},
            {"process_name": "a.exe"},
            {"name": "no process"},
            "junk",
        ]})
        self.assertEqual(len(games), 1)

    def test_flat_legacy_config_becomes_one_game(self):
        games = normalize_games({"process_name": "Old.exe",
                                 "duration_seconds": 12})
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["process_name"], "Old.exe")
        self.assertEqual(games[0]["duration_seconds"], 12)

    def test_empty_config_falls_back_to_example(self):
        games = normalize_games({})
        self.assertEqual(len(games), 1)
        self.assertTrue(games[0]["process_name"])


class TestNoTextByDefault(unittest.TestCase):
    def test_defaults_are_pure_image(self):
        self.assertFalse(DEFAULT_CONFIG["show_title_text"])
        self.assertFalse(DEFAULT_CONFIG["show_hint_text"])
        self.assertEqual(DEFAULT_CONFIG["title_text"], "")
        self.assertEqual(DEFAULT_CONFIG["hint_text"], "")
        self.assertFalse(text_visible(DEFAULT_CONFIG,
                                      "show_title_text", "title_text"))
        self.assertFalse(text_visible(DEFAULT_CONFIG,
                                      "show_hint_text", "hint_text"))

    def test_text_needs_both_switch_and_content(self):
        cfg = dict(DEFAULT_CONFIG, title_text="SOME GAME")
        self.assertFalse(text_visible(cfg, "show_title_text", "title_text"))
        cfg["show_title_text"] = True
        self.assertTrue(text_visible(cfg, "show_title_text", "title_text"))
        cfg["title_text"] = "   "
        self.assertFalse(text_visible(cfg, "show_title_text", "title_text"))


class TestIntroAnimation(unittest.TestCase):
    def test_ease_out_cubic(self):
        self.assertEqual(ease_out_cubic(0), 0)
        self.assertEqual(ease_out_cubic(1), 1)
        self.assertGreater(ease_out_cubic(0.5), 0.5)
        self.assertEqual(ease_out_cubic(-1), 0)
        self.assertEqual(ease_out_cubic(2), 1)

    def test_intro_scale_endpoints_and_monotonic(self):
        self.assertAlmostEqual(intro_scale(0, 0.88), 0.88)
        self.assertAlmostEqual(intro_scale(1, 0.88), 1.0)
        scales = [intro_scale(p / 10, 0.88) for p in range(11)]
        self.assertEqual(scales, sorted(scales))


if __name__ == "__main__":
    unittest.main()
