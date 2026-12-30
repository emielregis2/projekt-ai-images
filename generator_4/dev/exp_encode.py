"""Eksperyment: czas samego kodowania (enkoder VL + VAE referencji) bez samplingu.
python exp_encode.py res=0 res=512 [node=TextEncodeQwenImage21|name]"""
import json, sys, time
from pathlib import Path
import generate as G
import bench_skull as B

meta = json.loads(B.OLD.read_text(encoding="utf-8"))
ref = Path(meta["source"])
img = G.upload_image(ref)
base = G.CFG["comfyui"]["url"].rstrip("/")


def wf_for(res, prompt, cls="TextEncodeQwenImage21", extra=None):
    q = G.CFG.get("qwenimg", {})
    wf = {
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": q.get("clip", "qwen3vl_8b_bf16.safetensors"), "type": "qwen_image", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": q.get("vae", "qwen_image_2.1_vae_bf16.safetensors")}},
        "L1": {"class_type": "LoadImage", "inputs": {"image": img}},
        "5": {"class_type": cls, "inputs": {"clip": ["2", 0], "prompt": prompt, "negative_prompt": "", "vae": ["3", 0], "images.image_1": ["L1", 0], "resolution": res}},
        "11": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 2], "vae": ["3", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"images": ["11", 0], "filename_prefix": "exp_enc"}},
    }
    if extra:
        wf["5"]["inputs"].update(extra)
    return wf


for arg in sys.argv[1:]:
    k, v = arg.split("=", 1)
    if k != "res":
        continue
    for rep in (0, 1):
        t = time.perf_counter()
        G.run_comfy(wf_for(int(v), f"Change the gem to blue {v} {rep} {time.time()}"), backend="api")
        print(f"res={v} rep={rep}: {time.perf_counter()-t:.1f} s", flush=True)
