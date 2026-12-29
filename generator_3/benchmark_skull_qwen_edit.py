"""One-off Qwen-Image 2.1 instruction-edit test on the supplied skull photo."""
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

from PIL import Image
import generate as G
from benchmark_skull_reference import metrics


def main():
    prior = G.DATA / "output" / "20261224-003_zimage_s98795142.json"
    meta = json.loads(prior.read_text(encoding="utf-8"))
    reference = Path(meta["source"])
    with Image.open(reference) as im:
        width, height = im.size
    instruction = ("Change only the gold-colored metallic filigree and gold metal ornaments on the black skull to polished, slightly aged silver metal. "
                   "Preserve the exact shape, arrangement, position, dimensions, and texture of every ornament. "
                   "Keep the skull, crossed bones, beads, red gemstone, teeth, background, composition, framing and lighting unchanged.")
    base = G.CFG["comfyui"]["url"].rstrip("/")
    queue = G.http(base + "/queue", timeout=5)
    if queue.get("queue_running") or queue.get("queue_pending"):
        raise RuntimeError("ComfyUI busy; no benchmark submitted.")
    root = G.DATA / "output" / "benchmark_skull_edit" / (time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
    root.mkdir(parents=True)
    config = dict(G.DEFAULTS["qwenimg"], width=round(width/32)*32, height=round(height/32)*32, upscale=1.0)
    source_name = G.upload_image(reference)
    workflow = G.wf_qwenimg(instruction, "", meta["seed"], config)
    workflow["L1"] = {"class_type": "LoadImage", "inputs": {"image": source_name}}
    workflow["5"]["inputs"].update({"vae": ["3", 0], "images.image_1": ["L1", 0], "resolution": 0})
    workflow["10"]["inputs"]["latent_image"] = ["5", 2]
    (root / "workflow.json").write_text(json.dumps(workflow, indent=2), encoding="utf-8")
    print("START Qwen edit", root.name, flush=True)
    started = time.perf_counter()
    images = G.run_comfy(workflow)
    if not images:
        raise RuntimeError("ComfyUI returned no image")
    data = G.http(base + "/view?" + urlencode({k: images[0].get(k, "") for k in ("filename", "subfolder", "type")}), timeout=60)
    path = G.save_generated_result(root, "qwen_edit_silver", data, prompt=instruction, negative="", model="qwenimg", seed=meta["seed"], settings=dict(config, init_image=source_name, reference_resolution=0), workflow=workflow, source=reference)
    with Image.open(path) as im:
        size = im.size
    report = {"file": path.name, "seconds": round(time.perf_counter()-started, 2), "source_size": [width,height], "output_size": size, "similarity": metrics(reference, path)}
    (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("DONE", json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
