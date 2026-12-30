"""Neutral long-prompt test, same model and seed as prior benchmark. Metrics only."""
import argparse
import json
import time
import uuid
from urllib.parse import urlencode

import generate as G
from benchmark import SCENES, execute
from benchmark_review import review_image


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--vision-model", required=True)
    args = p.parse_args()
    base = G.CFG["comfyui"]["url"].rstrip("/")
    G.http(base + "/system_stats", timeout=5)
    root = G.DATA / "output" / "benchmark" / (time.strftime("%Y%m%d_%H%M%S") + "_long_" + uuid.uuid4().hex[:6])
    root.mkdir(parents=True, exist_ok=False)
    model = G.CFG["lmstudio"]["model"]
    rows = []
    for scene, original in SCENES.items():
        # Preserve the exact core requested scene; add only neutral photographic detail.
        system = ("Write 300 to 420 words of neutral photographic detail elaborating the provided scene. "
                  "Keep all original objects, colors, positions, action, and framing. "
                  "Do not introduce a new person or contradict the original scene. Include materials, "
                  "light, background and camera characteristics. Return only the description.")
        extra = G._chat([{"role": "system", "content": system}, {"role": "user", "content": original}],
                        model, max_tokens=1700, temperature=0.2)
        prompt = original + "\n\n" + extra
        words = len(prompt.split())
        if not 300 <= words <= 500:
            raise ValueError(f"Long prompt length outside planned range: {words}")
        settings = dict(G.DEFAULTS["zimage"], width=1024, height=1024, upscale=1.0, loras=[])
        wf = G.wf_zimage(prompt, "", 42, settings)
        wf["S1"] = {"class_type": "PreviewImage", "inputs": {"images": wf["S1"]["inputs"]["images"]}}
        print(f"START {scene}: {words} words", flush=True)
        t = time.monotonic()
        im = execute(base, wf, 900)
        data = G.http(base + "/view?" + urlencode({k: im.get(k, "") for k in ("filename", "subfolder", "type")}), timeout=30)
        target = G.save_generated_result(root, f"zimage_{scene}_long_s42", data, prompt=prompt, negative="",
                                         model="zimage", seed=42, settings=settings, workflow=wf, llm_model=model)
        row = dict(scene=scene, seed=42, words=words, seconds=round(time.monotonic()-t, 2), file=target.name)
        rows.append(row)
        (root / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"OK {scene}: {row['seconds']} s", flush=True)
    for row in rows:
        check = review_image(root / row["file"], row["scene"], args.vision_model)
        row["checks"] = check
        row["yes"] = sum(v == "yes" for v in check.values())
        row["no"] = sum(v == "no" for v in check.values())
        row["uncertain"] = sum(v == "uncertain" for v in check.values())
        (root / "results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
        print(f"REVIEW {row['scene']}: yes={row['yes']}, no={row['no']}, uncertain={row['uncertain']}", flush=True)
    print(f"Saved metrics in {root}", flush=True)


if __name__ == "__main__":
    main()
