"""Neutral benchmark: compare image models with the same prompts and seeds.

No images are displayed. Results are saved under output/benchmark/<run>/.
Run with the existing ComfyUI server at localhost:8188.
"""
import argparse
import csv
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import generate as G


SCENES = {
    "still_life": (
        "A natural product photograph of one red ceramic mug on a wooden table, with a teaspoon "
        "to its right and a blue notebook to its left. Morning sunlight enters through a window "
        "from the left. The complete mug and both objects are visible, with natural shadows."
    ),
    "editorial": (
        "A full-body editorial photograph of a 60-year-old woman with long silver hair and round "
        "glasses, wearing a navy raincoat and brown boots, standing beside a mustard-yellow bicycle "
        "and holding a red umbrella in her right hand. A green mailbox stands on the right side of "
        "the frame, on a wet street. Overcast daylight and natural photographic textures."
    ),
}
MODELS = ("zimage", "qwenimg", "sdxl", "chroma")


def build(model, scene, seed):
    settings = dict(G.DEFAULTS[model], width=1024, height=1024, upscale=1.0, loras=[])
    prompt = SCENES[scene]
    wf = G.BUILDERS[model](prompt, "", seed, settings)
    # Do not place benchmark images among ordinary ComfyUI outputs.
    wf["S1"] = {"class_type": "PreviewImage", "inputs": {"images": wf["S1"]["inputs"]["images"]}}
    return settings, wf


def execute(base, workflow, timeout):
    pid = G.http(base + "/prompt", {"prompt": workflow, "client_id": uuid.uuid4().hex}, timeout=15)["prompt_id"]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hist = G.http(f"{base}/history/{pid}", timeout=15)
        if pid in hist:
            record = hist[pid]
            if record.get("status", {}).get("status_str") == "error":
                raise RuntimeError("ComfyUI reported a generation error")
            images = [im for node in record.get("outputs", {}).values() for im in node.get("images", [])]
            if not images:
                raise RuntimeError("ComfyUI returned no images")
            return images[0]
        time.sleep(2)
    raise TimeoutError(f"Benchmark exceeded {timeout} seconds; ComfyUI job ID: {pid}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--models", choices=MODELS, nargs="+", default=list(MODELS[:3]))
    p.add_argument("--scenes", choices=SCENES, nargs="+", default=list(SCENES))
    p.add_argument("--seeds", type=int, nargs="+", default=[42])
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--dry-run", action="store_true", help="Build workflow only; no server or file writes")
    args = p.parse_args()
    if any(not 0 <= s < 2**64 for s in args.seeds):
        p.error("Seeds must be in [0, 2**64)")
    jobs = [(m, sc, sd) for m in args.models for sc in args.scenes for sd in args.seeds]
    if args.dry_run:
        for model, scene, seed in jobs:
            _, wf = build(model, scene, seed)
            print(f"DRY RUN {model}/{scene}/{seed}: {len(wf)} nodes")
        return
    base = G.CFG["comfyui"]["url"].rstrip("/")
    stats = G.http(base + "/system_stats", timeout=5)
    run = G.DATA / "output" / "benchmark" / (time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
    run.mkdir(parents=True, exist_ok=False)
    manifest = {"models": args.models, "scenes": {sc: SCENES[sc] for sc in args.scenes},
                "seeds": args.seeds, "server": stats.get("system", {}), "notes": "Direct English prompts, no LLM, same dimensions, no negative or LoRA; time includes model loading."}
    (run / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    report = run / "results.csv"
    fields = ["model", "scene", "seed", "seconds", "status", "file", "error"]
    print(f"BENCHMARK {len(jobs)} jobs -> {run}", flush=True)
    with report.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=fields)
        writer.writeheader()
        for model, scene, seed in jobs:
            t = time.monotonic()
            row = dict(model=model, scene=scene, seed=seed, status="OK", file="", error="")
            print(f"START {model}/{scene}/{seed}", flush=True)
            try:
                settings, wf = build(model, scene, seed)
                im = execute(base, wf, args.timeout)
                data = G.http(base + "/view?" + urlencode({k: im.get(k, "") for k in ("filename", "subfolder", "type")}), timeout=30)
                target = G.save_generated_result(run, f"{model}_{scene}_s{seed}", data,
                                                 prompt=SCENES[scene], negative="", model=model,
                                                 seed=seed, settings=settings, workflow=wf)
                row["file"] = target.name
            except Exception as e:
                row.update(status="ERROR", error=f"{type(e).__name__}: {e}")
            row["seconds"] = round(time.monotonic() - t, 2)
            writer.writerow(row)
            out.flush()
            print(f"{row['status']} {model}/{scene}/{seed}: {row['seconds']} s", flush=True)
            if row["status"] == "ERROR":
                print("Stopping to avoid queuing additional jobs after an error.", flush=True)
                break


if __name__ == "__main__":
    main()
