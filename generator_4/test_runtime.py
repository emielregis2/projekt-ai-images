"""Tests for transport and caching; no live jobs or images."""
import json
import threading
import unittest
import urllib.error
from unittest.mock import patch

import generate as G


class RuntimeTests(unittest.TestCase):
    def test_vision_blocks_separate_prompt_and_negative(self):
        self.assertEqual(G.parse_vision_description(
            "PROMPT:\nA blue ceramic mug on a wooden table.\n\nNEGATIVE:\nred mug, blurry, duplicate object"),
            ("A blue ceramic mug on a wooden table.", "red mug, blurry, duplicate object"))

    def test_vision_blocks_reject_missing_duplicate_or_refused(self):
        for text in ("REFUSED", "A blue mug.", "PROMPT: mug\nNEGATIVE:",
                     "NEGATIVE: blur\nPROMPT: mug", "PROMPT: mug\nNEGATIVE: blur\nPROMPT: other",
                     "**REFUSED**", "```text\nREFUSED\n```", "PROMPT: **REFUSED**\nNEGATIVE: blur",
                     "**PROMPT:** mug\n**NEGATIVE:** blur\n## PROMPT\nother",
                     "PROMPT: mug\nNEGATIVE: blur\nNEGATIVE: REFUSED",
                     "preamble\nPROMPT: mug\nNEGATIVE: blur\nNEGATIVE: red"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                G.parse_vision_description(text)

    def test_vision_blocks_accept_markdown_headings_and_fences(self):
        for text in (
            "**PROMPT:**\nA blue mug.\n\n**NEGATIVE:**\nred, blur",
            "**PROMPT**: A blue mug.\n**NEGATIVE PROMPT**: red, blur",
            "## Prompt\nA blue mug.\n## Negative\nred, blur",
            "```text\nPROMPT: A blue mug.\nNEGATIVE: red, blur\n```",
            "### Positive prompt: A blue mug.\n### Negative prompt: red, blur",
        ):
            with self.subTest(text=text):
                self.assertEqual(G.parse_vision_description(text), ("A blue mug.", "red, blur"))

    def test_vision_blocks_merge_duplicate_negative_labels(self):
        for text in (
            "PROMPT: A blue mug.\nNEGATIVE: red, blur\nNEGATIVE: Blur, duplicate object",
            "**PROMPT:** A blue mug.\n**NEGATIVE:** red, blur\n## NEGATIVE\nBlur, duplicate object",
        ):
            with self.subTest(text=text):
                self.assertEqual(G.parse_vision_description(text),
                                 ("A blue mug.", "red, blur, duplicate object"))

    def test_adaptive_vision_does_not_repeat_short_description(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fixture.png"
            Image.new('RGB', (32, 24), '#3377aa').save(p, 'PNG')
            with patch.object(G, "pick_vision_model", return_value="mock"), patch.object(
                G, "_chat", return_value='{"status":"ok","prompt":"A blue mug.","negative":"red mug, blur"}'
            ) as chat:
                self.assertEqual(G.describe_image(p, detailed=True, return_blocks=True),
                                 ("A blue mug.", "red mug, blur"))
                chat.assert_called_once()
                self.assertEqual(chat.call_args.kwargs["max_tokens"], 3000)
                self.assertEqual(chat.call_args.kwargs["response_format"], G.VISION_RESPONSE_FORMAT)
                self.assertIn("under 18", chat.call_args.args[0][0]["content"])

    def test_vision_variant_is_opt_in_and_keeps_safety(self):
        import tempfile
        from pathlib import Path
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'fixture.png'
            Image.new('RGB', (32, 24), '#3377aa').save(p, 'PNG')
            with patch.object(G, '_chat', return_value='{"status":"ok","prompt":"A blue square.","negative":"red, blur"}') as chat:
                G.describe_image(p, detailed=True, return_blocks=True, variant='vision_detailed', vision_model='fixed')
                G.describe_image(p, detailed=True, return_blocks=True, variant='vision_detailed_v2_3', vision_model='fixed')
                a, b = [call.args[0][0]['content'] for call in chat.call_args_list]
                self.assertEqual(a, G.CFG['system_prompts']['vision_detailed'])
                self.assertNotEqual(a, b)
                self.assertIn('under 18', b)
                self.assertIn('FINAL CHECK', b)
                self.assertTrue(all(call.args[1] == 'fixed' for call in chat.call_args_list))

    def test_structured_vision_rejects_refusal_and_ambiguous_json(self):
        for text in (
            'REFUSED',
            '{"status":"refused","prompt":"A blue mug.","negative":"red"}',
            '{"status":"ok","prompt":"mug","prompt":"other","negative":"red"}',
            '{"status":"ok","prompt":"mug","negative":"REFUSED"}',
            '{"status":"ok","prompt":"mug","negative":""}',
            '{"status":"ok","prompt":"mug","negative":"red"} {"status":"ok"}',
            '{"status":"ok","prompt":"mug","negative":[]}',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                G.parse_structured_vision(text)

    def test_vision_webp_transport_is_png_in_memory(self):
        import tempfile, base64, io
        from pathlib import Path
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'neutral.webp'
            Image.new('RGB', (32, 24), '#3377aa').save(path, 'WEBP')
            original = path.read_bytes()
            uri = G._vision_image_data(path)
            self.assertTrue(uri.startswith('data:image/png;base64,'))
            with Image.open(io.BytesIO(base64.b64decode(uri.split(',', 1)[1]))) as decoded:
                self.assertEqual((decoded.format, decoded.size), ('PNG', (32, 24)))
            self.assertEqual(path.read_bytes(), original)

    def test_isolated_data(self):
        self.assertEqual(G.DATA, G.HERE)
        self.assertEqual(G.HERE.name, "generator_4")

    def test_history_retry_does_not_resubmit(self):
        image = {"filename": "example.png", "subfolder": "", "type": "output"}
        replies = [{"prompt_id": "job1"}, urllib.error.URLError("test"), {"job1": {"status": {"status_str": "success"}, "outputs": {"1": {"images": [image]}}}}]
        with patch.object(G, "http", side_effect=replies) as http, patch.object(G.time, "sleep"):
            self.assertEqual(G.run_comfy({}, backend="api"), [image])
        self.assertEqual(sum(call.args[0].endswith("/prompt") for call in http.call_args_list), 1)

    def test_connection_lost(self):
        replies = [{"prompt_id": "job1"}] + [urllib.error.URLError("test")] * 3
        with patch.object(G, "http", side_effect=replies) as http, patch.object(G.time, "sleep"):
            with self.assertRaises(ConnectionError):
                G.run_comfy({}, backend="api")
        self.assertEqual(sum(call.args[0].endswith("/prompt") for call in http.call_args_list), 1)

    def test_websocket_ready_no_fixed_sleep(self):
        def ws(base, cid, workflow, callback, stop, ready):
            ready.set()
        with patch.object(G, "_ws_listen", side_effect=ws), patch.object(G, "http", side_effect=[{"prompt_id": "job1"}, {"job1": {"outputs": {}}}]), patch.object(G.time, "sleep") as sleep:
            self.assertEqual(G.run_comfy({}, on_event=lambda *a: None, backend="api"), [])
        sleep.assert_not_called()

    def test_catalog_cache(self):
        import gui
        class FakeApp:
            _cached_object_info = gui.App._cached_object_info
            _catalog_lock = threading.Lock()
            _catalog_cache = {}
        a = FakeApp()
        with patch.object(G, "http", return_value={"node": "dummy"}) as http:
            self.assertEqual(a._cached_object_info("http://localhost/", "KSampler"), a._cached_object_info("http://localhost/", "KSampler"))
            http.assert_called_once()

    def test_reference_size_preserves_proportions(self):
        from gui import reference_size
        self.assertEqual(reference_size(787, 976), (784, 976))
        self.assertEqual(reference_size(4000, 2000), (2560, 1280))
        self.assertEqual(reference_size(400, 800), (512, 1024))
        with self.assertRaises(ValueError):
            reference_size(100, 1000)

    def test_reconstruction_preset(self):
        import gui
        from unittest.mock import Mock, MagicMock
        fake = Mock()
        fake.reference_preset.get.return_value = "Rekonstrukcja"
        fake.input_path = "sample.png"
        fake.model_var.get.return_value = "zimage"
        im = MagicMock()
        im.__enter__.return_value.size = (787, 976)
        with patch.object(gui.Image, "open", return_value=im):
            self.assertTrue(gui.App._apply_reference_preset(fake))
        fake.i2i_var.set.assert_called_once_with(True)
        fake.size_var.set.assert_called_once_with("784 x 976")
        fake.den_var.set.assert_called_once_with(0.10)

    def test_fast_encode_node_used_when_available(self):
        settings = dict(G.DEFAULTS["qwenimg"], width=800, height=960, reference_edit=True, init_image="skull.png")
        with patch.object(G, "has_comfy_node", return_value=True):
            graph = G.wf_qwenimg("Change gold ornaments to silver", "", 42, settings)
        n = graph["5"]
        self.assertEqual(n["class_type"], "AIGQwenImage21EditEncode")
        self.assertEqual(n["inputs"]["image"], ["L1", 0])
        self.assertEqual(n["inputs"]["resolution"], 0)
        self.assertEqual(n["inputs"]["prompt"], "Change gold ornaments to silver")
        self.assertEqual(graph["6"]["inputs"]["positive"], ["5", 0])
        self.assertEqual(graph["10"]["inputs"]["latent_image"], ["5", 2])

    def test_fast_encode_can_be_disabled_in_config(self):
        settings = dict(G.DEFAULTS["qwenimg"], width=800, height=960, reference_edit=True, init_image="skull.png")
        with patch.object(G, "has_comfy_node", return_value=True), \
                patch.dict(G.CFG, {"v4": {"fast_encode": False}}):
            graph = G.wf_qwenimg("x", "", 1, settings)
        self.assertEqual(graph["5"]["class_type"], "TextEncodeQwenImage21")

    def test_reference_meta_reads_seed_and_tolerates_bom(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            img = Path(d) / "ref.png"
            img.write_bytes(b"x")
            img.with_suffix(".json").write_text(json.dumps({"schema": 1, "seed": 123, "model": "zimageh", "prompt": "p"}),
                                                encoding="utf-8-sig")
            self.assertEqual(G.reference_meta(img)["seed"], 123)
            img.with_suffix(".json").write_text(json.dumps({"schema": 1, "seed": -1}), encoding="utf-8")
            with self.assertRaises(ValueError):
                G.reference_meta(img)
            img.with_suffix(".json").unlink()
            with self.assertRaises(ValueError):
                G.reference_meta(img)

    def test_save_result_stores_reference_link(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = G.save_generated_result(d, "t", b"png", prompt="p", negative="", model="qwenimg", seed=5,
                                        settings={}, workflow={}, extra={"reference": {"seed": 5, "image": "r.png"}})
            meta = json.loads(Path(p).with_suffix(".json").read_text(encoding="utf-8"))
            self.assertEqual(meta["reference"]["seed"], 5)

    def test_native_qwen_edit_graph(self):
        settings = dict(G.DEFAULTS["qwenimg"], width=800, height=960, reference_edit=True, init_image="skull.png")
        with patch.object(G, "has_comfy_node", return_value=False):
            graph = G.wf_qwenimg("Change gold ornaments to silver", "", 42, settings)
        self.assertEqual(graph["L1"]["class_type"], "LoadImage")
        self.assertEqual(graph["5"]["inputs"]["images.image_1"], ["L1", 0])
        self.assertEqual(graph["5"]["inputs"]["resolution"], 0)
        self.assertEqual(graph["10"]["inputs"]["latent_image"], ["5", 2])
        self.assertFalse(any(n["class_type"] == "EmptyLatentImage" for n in graph.values()))
        with self.assertRaises(ValueError):
            G.wf_qwenimg("Change the vase to blue", "", 42, dict(settings, init_image=None))

    def test_instruction_mode_keeps_short_command(self):
        import gui
        from unittest.mock import Mock
        fake = Mock()
        fake.get_prompt.return_value = "Photo of a golden vase"
        fake.get_pl.return_value = "Change gold to silver"
        fake.reference_preset.get.return_value = "Edycja instrukcyjna"
        fake.busy = fake.gen_busy = False
        fake._apply_reference_preset.return_value = True
        fake.auto_gen.get.return_value = False
        gui.App.do_merge(fake)
        fake.set_prompt.assert_called_once_with("Change gold to silver")
        self.assertTrue(fake._qwen_instruction_ready)

    def test_reference_upload_stable_for_same_content(self):
        import tempfile, re, io
        from pathlib import Path
        names = []
        def fake_open(req, **kwargs):
            name = re.search(rb'filename="([^"]+)"', req.data).group(1).decode()
            names.append(name)
            return io.BytesIO((json.dumps({"name": name})).encode())
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d)/"a.png", Path(d)/"b.png"
            a.write_bytes(b"first sample"); b.write_bytes(b"first sample")
            with patch.object(G.urllib.request, "urlopen", side_effect=fake_open):
                self.assertEqual(G.upload_image(a), G.upload_image(b))
                b.write_bytes(b"different sample")
                self.assertNotEqual(G.upload_image(b), names[0])


if __name__ == "__main__":
    unittest.main()
