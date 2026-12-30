"""Profile a single warm Qwen edit on the previously tested decorative skull."""
import json
import time
import uuid
from urllib.parse import urlencode

import generate as G


def main():
    base = G.CFG["comfyui"]["url"].rstrip("/")
    q = G.http(base + "/queue", timeout=5)
    if q.get("queue_running") or q.get("queue_pending"):
        raise RuntimeError("ComfyUI busy; no benchmark submitted.")
    old = G.DATA / "output" / "benchmark_skull_edit" / "20261224_152405_4f21e2" / "qwen_edit_silver.json"
    meta = json.loads(old.read_text(encoding="utf-8"))
    wf = meta["workflow"]
    # Keep the reference and instruction exactly the same; change the seed to force sampling.
    seed = int(meta["seed"]) + 1
    wf["9"]["inputs"]["noise_seed"] = seed
    root = G.DATA / "output" / "benchmark_skull_speed" / (time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6])
    root.mkdir(parents=True)
    started = time.perf_counter()
    events = []
    def event(kind, value, maximum, cls):
        if kind in ("start", "cached", "node", "progress"):
            row = {"s": round(time.perf_counter()-started, 3), "event": kind, "node": cls, "value": value, "max": maximum}
            events.append(row)
            with (root / "events.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            if kind != "progress" or value == maximum:
                print(json.dumps(row), flush=True)
    print("START", root.name, flush=True)
    images = G.run_comfy(wf, event)
    elapsed = time.perf_counter()-started
    if not images:
        raise RuntimeError("ComfyUI returned no image")
    data = G.http(base + "/view?" + urlencode({k: images[0].get(k, "") for k in ("filename", "subfolder", "type")}), timeout=60)
    G.save_generated_result(root, "qwen_warm", data, prompt=meta["prompt"], negative="", model="qwenimg", seed=seed, settings=dict(meta["settings"], reference_edit=True), workflow=wf, source=meta["source"])
    report = {"seconds": round(elapsed, 2), "previous_seconds": 248.84, "seed": seed, "events": len(events)}
    (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("DONE", json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
