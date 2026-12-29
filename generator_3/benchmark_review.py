"""Local VLM review for neutral benchmark scenes only. Never displays image pixels."""
import argparse
import base64
import csv
import json
from pathlib import Path

import generate as G
from benchmark import SCENES


CHECKS = {
    "still_life": ["One red ceramic mug", "Wooden table", "Teaspoon on right of mug",
                   "Blue notebook on left of mug", "Window light from left", "Complete mug and both objects visible",
                   "Natural shadows", "Photographic appearance"],
    "editorial": ["Full-body framing", "Older adult woman with silver hair and round glasses",
                  "Navy raincoat and brown boots", "Mustard-yellow bicycle", "Red umbrella",
                  "Umbrella in right hand", "Green mailbox on right side of frame", "Wet street and overcast daylight"],
}


def review_image(path, scene, model):
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    checks = CHECKS[scene]
    system = ("Judge objective visible evidence in a neutral test photograph. Do not guess missing or ambiguous "
              "details. Return only JSON: {\"checks\":[\"yes\",\"no\",\"uncertain\",...]} with one result per "
              "numbered item in the exact order. Use uncertain if visibility or orientation is unclear. "
              "Do not identify people. No additional content.")
    prompt = "For each checklist item, is it clearly visible?\n" + "\n".join(f"{i+1}. {c}" for i, c in enumerate(checks))
    result = G._chat([{"role": "system", "content": system}, {"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + encoded}}]}],
        model, max_tokens=700, temperature=0.0)
    if result.startswith("```"):
        result = result.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    parsed = json.loads(result)["checks"]
    if len(parsed) != len(checks) or any(v not in ("yes", "no", "uncertain") for v in parsed):
        raise ValueError("Invalid checklist response")
    return dict(zip(checks, parsed))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", help="Name of a benchmark run directory (not an arbitrary image path)")
    args = p.parse_args()
    if not args.run or Path(args.run).name != args.run:
        p.error("Only a benchmark run directory name is accepted")
    root = G.DATA / "output" / "benchmark"
    run = root / args.run
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    if any(SCENES.get(k) != v for k, v in manifest.get("scenes", {}).items()):
        p.error("Only original neutral benchmark scenes are accepted")
    rows = list(csv.DictReader((run / "results.csv").open(encoding="utf-8")))
    model = G.pick_vision_model()
    reviews = []
    for r in rows:
        if r["status"] != "OK" or r["scene"] not in manifest["scenes"]:
            continue
        file = r["file"]
        if Path(file).name != file or not file.endswith(".png"):
            raise ValueError("Unexpected benchmark file")
        path = run / file
        metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        if metadata.get("prompt") != SCENES[r["scene"]]:
            raise ValueError("Unexpected prompt: not a neutral benchmark image")
        check = review_image(path, r["scene"], model)
        row = dict(model=r["model"], scene=r["scene"], seed=r["seed"], checks=check,
                   yes=sum(v == "yes" for v in check.values()),
                   no=sum(v == "no" for v in check.values()),
                   uncertain=sum(v == "uncertain" for v in check.values()))
        reviews.append(row)
        print(f"{r['model']}/{r['scene']}: yes={row['yes']}, no={row['no']}, uncertain={row['uncertain']}", flush=True)
    report = {"reviewer": model, "notes": "VLM estimates; not independent human ground truth", "reviews": reviews}
    (run / "review.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
