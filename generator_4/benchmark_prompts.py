"""Neutral prompt preparation benchmark. Prints metrics only, never prompts or images."""
import json
import time
import uuid
from pathlib import Path

import generate as G
from benchmark import SCENES


POLISH = {
    "still_life": ("Naturalna fotografia produktowa jednego czerwonego ceramicznego kubka na drewnianym stole, "
                   "z łyżeczką po jego prawej stronie i niebieskim notatnikiem po lewej. Poranne światło słoneczne "
                   "wpada z okna po lewej. Cały kubek i oba przedmioty są widoczne, z naturalnymi cieniami."),
    "editorial": ("Fotografia redakcyjna całej sylwetki 60-letniej kobiety z długimi siwymi włosami "
                  "i okrągłymi okularami, ubranej w granatowy płaszcz przeciwdeszczowy i brązowe buty, "
                  "stojącej obok musztardowożółtego roweru i trzymającej czerwony parasol w prawej ręce. "
                  "Zielona skrzynka pocztowa stoi po prawej stronie kadru, na mokrej ulicy. "
                  "Pochmurne światło dzienne i naturalne fotograficzne faktury."),
}


def main():
    root = G.DATA / "output" / "benchmark"
    run = root / (time.strftime("%Y%m%d_%H%M%S") + "_prompt_" + uuid.uuid4().hex[:6])
    run.mkdir(parents=True, exist_ok=False)
    results = []
    print(f"Prompt benchmark -> {run}", flush=True)
    for scene, text in POLISH.items():
        cases = [("translate", lambda: G.translate_prompt(text)),
                 ("expand", lambda: G.expand_prompt(text, "zimage")),
                 ("merge", lambda: G.merge_prompt(SCENES[scene], "Zmień czerwony kubek na żółty. Nic innego nie zmieniaj." if scene == "still_life" else "Zmień czerwony parasol na fioletowy. Nic innego nie zmieniaj."))]
        for mode, call in cases:
            t = time.monotonic()
            row = {"scene": scene, "mode": mode, "status": "OK", "source_words": len(text.split()),
                   "reference_words": len(SCENES[scene].split())}
            try:
                result = call()
                if not result.strip():
                    raise ValueError("Empty result")
                row.update(result_words=len(result.split()), result=result)
            except Exception as e:
                row.update(status="ERROR", error=type(e).__name__)
            row["seconds"] = round(time.monotonic() - t, 2)
            results.append(row)
            (run / "prompt_results.json").write_text(json.dumps({"results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{scene}/{mode}: {row['status']}; {row.get('result_words', 0)} words; {row['seconds']} s", flush=True)


if __name__ == "__main__":
    main()
