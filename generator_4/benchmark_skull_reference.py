"""One-off neutral reference benchmark for the supplied decorative skull photograph.

No image previews. Uses the exact saved description, fixed seed and near-source dimensions.
Results are isolated from the normal GUI output history.
"""
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import numpy as np
from PIL import Image, ImageChops, ImageStat

import generate as G


def metrics(source, result):
    with Image.open(source) as a, Image.open(result) as b:
        a = a.convert("RGB").resize((256, 256), Image.Resampling.LANCZOS)
        b = b.convert("RGB").resize((256, 256), Image.Resampling.LANCZOS)
        mae = sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3
        def dhash(im):
            v = np.asarray(im.convert("L").resize((9, 8), Image.Resampling.LANCZOS))
            return v[:, :-1] > v[:, 1:]
        return {"mae_0_255": round(mae, 3), "dhash_distance_0_64": int(np.count_nonzero(dhash(a) != dhash(b)))}


def main():
    original = G.DATA / "output" / "20261224-001_zimage_s1939575985.json"
    meta = json.loads(original.read_text(encoding="utf-8"))
    prompt_record = G.DATA / "prompty" / "20261224-001.txt"
    reference = Path(next(line.split(": ", 1)[1] for line in prompt_record.read_text(encoding="utf-8").splitlines() if line.startswith("ZDJECIE: ")))
    with Image.open(reference) as im:
        source_size = im.size
    width, height = (max(16, round(v / 16) * 16) for v in source_size)
    root = G.DATA / "output" / "benchmark_skull" / (time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
    root.mkdir(parents=True)
    config = dict(meta["settings"], width=width, height=height)
    baseline = metrics(reference, original.with_suffix(".png"))
    report = {"source_size": source_size, "test_size": [width, height], "seed": meta["seed"], "baseline": baseline, "tests": []}
    def save():
        (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    save()
    print("START", root.name, "source", source_size, "test", (width, height), "baseline", baseline, flush=True)
    upload = G.upload_image(reference)
    base = G.CFG["comfyui"]["url"].rstrip("/")
    for denoise in (0.10, 0.25, 0.40):
        settings = dict(config, init_image=upload, denoise=denoise)
        wf = G.BUILDERS["zimage"](meta["prompt"], meta["negative_prompt"], meta["seed"], settings)
        t0 = time.perf_counter()
        print("GENERATING", denoise, flush=True)
        images = G.run_comfy(wf)
        if not images:
            raise RuntimeError("No output returned")
        data = G.http(base + "/view?" + urlencode({k: images[0].get(k, "") for k in ("filename", "subfolder", "type")}), timeout=60)
        path = G.save_generated_result(root, f"denoise_{denoise:.2f}", data, prompt=meta["prompt"], negative=meta["negative_prompt"], model="zimage", seed=meta["seed"], settings=settings, workflow=wf, source=reference)
        row = dict(denoise=denoise, seconds=round(time.perf_counter()-t0, 2), file=path.name, **metrics(reference, path))
        report["tests"].append(row)
        save()
        print("RESULT", json.dumps(row), flush=True)
    print("DONE", root.name, flush=True)


if __name__ == "__main__":
    main()
