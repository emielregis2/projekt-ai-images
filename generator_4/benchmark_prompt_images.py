"""Compare neutral translated and expanded prompts at fixed image settings, without display."""
import argparse
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import generate as G
from benchmark import SCENES, execute
from benchmark_review import review_image


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", help="Directory name from benchmark_prompts.py")
    p.add_argument("--vision-model", required=True)
    args = p.parse_args()
    if not args.run or Path(args.run).name != args.run:
        p.error("Expected benchmark run name")
    run = G.DATA / "output" / "benchmark" / args.run
    cases = json.loads((run / "prompt_results.json").read_text(encoding="utf-8"))["results"]
    cases = [r for r in cases if r["status"] == "OK" and r["mode"] in ("translate", "expand") and r["scene"] in SCENES]
    base = G.CFG["comfyui"]["url"].rstrip("/")
    G.http(base + "/system_stats", timeout=5)
    out = run / ("variants_" + time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
    out.mkdir(exist_ok=False)
    print(f"Variant benchmark -> {out}", flush=True)
    rows = []
    for r in cases:
        text, scene, mode = r["result"], r["scene"], r["mode"]
        settings = dict(G.DEFAULTS["zimage"], width=1024, height=1024, upscale=1.0, loras=[])
        wf = G.wf_zimage(text, "", 42, settings)
        wf["S1"] = {"class_type": "PreviewImage", "inputs": {"images": wf["S1"]["inputs"]["images"]}}
        print(f"START {scene}/{mode}", flush=True)
        t = time.monotonic()
        im = execute(base, wf, 900)
        data = G.http(base + "/view?" + urlencode({k: im.get(k, "") for k in ("filename", "subfolder", "type")}), timeout=30)
        target = G.save_generated_result(out, f"zimage_{scene}_{mode}_s42", data, prompt=text, negative="",
                                         model="zimage", seed=42, settings=settings, workflow=wf)
        row = dict(scene=scene, mode=mode, seed=42, words=len(text.split()), seconds=round(time.monotonic()-t, 2), file=target.name)
        rows.append(row)
        (out / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"OK {scene}/{mode}: {row['seconds']} s", flush=True)
    for row in rows:
        check = review_image(out / row["file"], row["scene"], args.vision_model)
        row["checks"] = check
        row["yes"] = sum(v == "yes" for v in check.values())
        row["no"] = sum(v == "no" for v in check.values())
        row["uncertain"] = sum(v == "uncertain" for v in check.values())
        (out / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"REVIEW {row['scene']}/{row['mode']}: yes={row['yes']}, no={row['no']}, uncertain={row['uncertain']}", flush=True)


if __name__ == "__main__":
    main()
