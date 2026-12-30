"""Testy lokalne bez uruchamiania LM Studio, ComfyUI ani tworzenia obrazow."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import generate as G


class ReproducibilityTests(unittest.TestCase):
    def test_workflow_roundtrip(self):
        for model, builder in G.BUILDERS.items():
            with self.subTest(model=model):
                g = dict(G.DEFAULTS[model], width=1024, height=768, upscale=1.5, loras=[])
                wf = builder("A red ceramic cup on a wooden table", "blur", 42, g)
                meta = G.settings_from_workflow(wf, model)
                self.assertEqual(meta["seed"], 42)
                self.assertEqual(meta["settings"]["width"], 1024)
                self.assertEqual(meta["settings"]["height"], 768)
                self.assertEqual(meta["settings"]["upscale"], 1.5)
                self.assertFalse(meta["source_required"])

    def test_duplicate_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            g = {"width": 1024, "height": 1024}
            wf = G.wf_zimage("A mountain at sunrise", "", 42, g)
            kw = dict(prompt="A mountain at sunrise", negative="", model="zimage",
                      seed=42, settings=g, workflow=wf)
            p1 = G.save_generated_result(d, "test_s42", b"first", **kw)
            p2 = G.save_generated_result(d, "test_s42", b"second", **kw)
            self.assertNotEqual(p1, p2)
            self.assertEqual(p1.read_bytes(), b"first")
            self.assertEqual(json.loads(p2.with_suffix(".json").read_text(encoding="utf-8"))["workflow"], wf)

    def test_qwen_rejects_unsupported_controls(self):
        for g in ({"init_image": "base.png"}, {"steps": 12}, {"scheduler": "karras"}):
            with self.subTest(g=g), self.assertRaises(ValueError):
                G.wf_qwenimg("A building", "", 42, dict(width=1024, height=1024, **g))

    def test_merging_checks_second_attempt(self):
        base = "A red cup sits on a wooden table."
        with patch.object(G, "_chat", side_effect=["Plan", base, "FIX: color", "A blue cup sits on a wooden table.", "OK"]) as chat:
            self.assertEqual(G.merge_prompt(base, "Blue cup"), "A blue cup sits on a wooden table.")
            self.assertEqual(chat.call_count, 5)
        with patch.object(G, "_chat", side_effect=["Plan", base, "FIX", base, "FIX"]):
            with self.assertRaises(ValueError):
                G.merge_prompt(base, "Blue cup")

    def test_truncated_output_is_not_used(self):
        with patch.object(G, "http", return_value={"choices": [{"finish_reason": "length", "message": {"content": "unfinished"}}]}):
            with self.assertRaises(ValueError):
                G.expand_prompt("A cup", "zimage")
            with self.assertRaises(ValueError):
                G._chat([], "test-model")


if __name__ == "__main__":
    unittest.main()
