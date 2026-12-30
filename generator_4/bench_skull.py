"""v4: pomiar edycji Qwen na neutralnej czaszce, z czasem na wezel.
Uzycie: python bench_skull.py [--backend api|mcp] [--runs warm,newinstr,newseed] [--tag nazwa]
Nie uruchamia nic, gdy kolejka ComfyUI nie jest pusta."""
import argparse, json, time
from pathlib import Path
import generate as G

OLD = Path(r"C:\Users\dariu\Dropbox\AI_Claude\Projekt AI Images\generator_2\output\benchmark_skull_edit\20261224_152405_4f21e2\qwen_edit_silver.json")
INSTR2 = ("Change only the red gemstone on the black skull to a deep blue sapphire. Preserve everything else: shape, ornaments, "
          "crossed bones, beads, teeth, background, composition, framing and lighting.")


def run(wf, backend):
    t0 = time.perf_counter()
    rows, last = [], [t0, None]

    def ev(kind, value, maximum, cls):
        now = time.perf_counter()
        if kind in ("start", "cached", "node"):
            if last[1] is not None:
                rows.append((last[1], round(now - last[0], 2)))
            last[0], last[1] = now, f"{cls}" + (" (cache)" if kind == "cached" else "")
    imgs = G.run_comfy(wf, ev, backend=backend)
    now = time.perf_counter()
    if last[1] is not None:
        rows.append((last[1], round(now - last[0], 2)))
    return imgs, round(now - t0, 2), rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="api")
    ap.add_argument("--runs", default="warm,newinstr,newseed")
    ap.add_argument("--tag", default="v4")
    ap.add_argument("--wf-patch", default="")  # json z poprawkami {"wezel.pole": wartosc}
    a = ap.parse_args()
    base = G.CFG["comfyui"]["url"].rstrip("/")
    q = G.http(base + "/queue", timeout=5)
    if q.get("queue_running") or q.get("queue_pending"):
        raise SystemExit("ComfyUI zajety, nic nie wyslano.")
    meta = json.loads(OLD.read_text(encoding="utf-8"))
    wf0 = meta["workflow"]
    ref = Path(meta["source"])
    wf0["L1"]["inputs"]["image"] = G.upload_image(ref)
    if a.wf_patch:
        for k, v in json.loads(a.wf_patch).items():
            n, f = k.split(".", 1)
            wf0[n]["inputs"][f] = v
    out = Path(G.DATA) / "output" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    res = []
    for i, name in enumerate(a.runs.split(",")):
        wf = json.loads(json.dumps(wf0))
        seed = int(meta["seed"]) + i + 1
        wf["9"]["inputs"]["noise_seed"] = seed
        if name == "newinstr":
            wf["5"]["inputs"]["prompt"] = INSTR2
        imgs, sec, rows = run(wf, a.backend)
        data = G.http(base + "/view?" + "&".join(f"{k}={imgs[0].get(k,'')}" for k in ("filename", "subfolder", "type")), timeout=60)
        (out / f"{a.tag}_{i}_{name}.png").write_bytes(data)
        print(f"[{name}] {sec} s  seed={seed}", flush=True)
        for c, s in rows:
            if s >= 0.5:
                print(f"    {s:7.2f}  {c}", flush=True)
        res.append(dict(run=name, seconds=sec, nodes=rows))
    (out / f"{a.tag}_report.json").write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
