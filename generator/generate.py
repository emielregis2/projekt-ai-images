#!/usr/bin/env python
"""Pomysl (PL) -> LM Studio (rozwija do promptu) -> ComfyUI (generuje obraz).

Tylko biblioteka standardowa. Modele (config.json -> "model" albo --model):
  zimage  Z-Image Turbo  - fotorealizm, 8 krokow, bez negative promptu
  chroma  Chroma1-HD     - niecenzurowany, realny negative prompt
  sdxl    checkpoint SDXL/SD1.5 (config.json -> sdxl.checkpoint)

Przyklady:
    python generate.py "kot astronauta na Marsie, styl vintage"
    python generate.py "..." --model chroma --n 4 --seed 123
    python generate.py "..." --no-llm
"""
import argparse, json, os, random, sys, time, urllib.request, urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent      # katalog programu (generator\)
DATA = HERE.parent                              # katalog projektu: output\, prompty\, wejscie\
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))


def http(url, data=None, timeout=900):
    req = urllib.request.Request(url, method="POST" if data is not None else "GET")
    if data is not None:
        req.data = json.dumps(data).encode("utf-8")
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw[:1] in (b"{", b"[") else raw


def expand_prompt(idea, family):
    lm = CFG["lmstudio"]
    base = lm["url"].rstrip("/")
    model = os.environ.get("LLM_MODEL") or lm.get("model") or ""
    if not model:
        models = http(base + "/models")["data"]
        llms = [m["id"] for m in models if "embed" not in m["id"].lower()]
        if not llms:
            sys.exit("LM Studio: brak zaladowanego modelu jezykowego (lms load <model>).")
        model = llms[0]
    system = CFG["system_prompts"].get(family, CFG["system_prompts"]["default"])
    out = http(base + "/chat/completions", {
        "model": model, "temperature": lm.get("temperature", 0.8), "max_tokens": 2500, "reasoning_effort": lm.get("reasoning_effort", "none"),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": idea}]})
    if out["choices"][0].get("finish_reason") == "length":
        print("UWAGA: odpowiedz LLM ucieta limitem tokenow - zwieksz max_tokens.")
    text = out["choices"][0]["message"]["content"].strip()
    if "</think>" in text:
        text = text.split("</think>", 1)[1].strip()
    return text.strip().strip('"')


def _chat(messages, model, max_tokens=2500, temperature=None):
    lm = CFG["lmstudio"]
    base = lm["url"].rstrip("/")
    out = http(base + "/chat/completions", {
        "model": model, "temperature": lm.get("temperature", 0.7) if temperature is None else temperature,
        "max_tokens": max_tokens, "reasoning_effort": lm.get("reasoning_effort", "none"),
        "messages": messages})
    if out["choices"][0].get("finish_reason") == "length":
        print("UWAGA: odpowiedz LLM ucieta limitem tokenow.")
    text = out["choices"][0]["message"]["content"].strip()
    if "</think>" in text:
        text = text.split("</think>", 1)[1].strip()
    return text.strip().strip('"')


def pick_vision_model():
    lm = CFG["lmstudio"]
    name = os.environ.get("VISION_MODEL") or lm.get("vision_model") or ""
    if name:
        return name
    root = lm["url"].rstrip("/")
    root = root[:-3] if root.endswith("/v1") else root
    for m in http(root + "/api/v0/models")["data"]:
        if m.get("type") == "vlm":
            return m["id"]
    sys.exit("Brak modelu z wizja w LM Studio (type=vlm). Pobierz model VL razem z plikiem mmproj.")


def _trim_sentence(t):
    """Jesli odpowiedz zostala ucieta w pol zdania, odcina ostatni niepelny fragment."""
    t = t.rstrip()
    if t and t[-1] in '.!?"\u201d)':
        return t
    k = max(t.rfind(". "), t.rfind(".\n"), t.rfind("! "), t.rfind("? "))
    return t[:k + 1].rstrip() if k > len(t) // 2 else t


def _words(t):
    return len(t.split())


def describe_image(path, detailed=False, min_words=350):
    import base64, mimetypes
    pth = Path(path)
    if not pth.exists():
        sys.exit(f"Nie ma pliku: {path}")
    mime = mimetypes.guess_type(pth.name)[0] or "image/jpeg"
    b64 = base64.b64encode(pth.read_bytes()).decode("ascii")
    sp = CFG["system_prompts"]
    system = sp["vision_detailed"] if detailed and "vision_detailed" in sp else sp["vision"]
    ask = ("Describe this image in dense, precise detail." if detailed
           else "Describe this image as a text-to-image prompt.")
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": [
            {"type": "text", "text": ask},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}]
    model = pick_vision_model()
    max_tokens = 2000 if detailed else 1500
    text = _chat(messages, model, max_tokens=max_tokens, temperature=0.4)
    if text.upper().startswith("REFUSED"):
        sys.exit("Opis przerwany: obraz nie spelnia zasad projektu (tylko fikcyjni doroslli).")
    if detailed:
        best = text
        for _ in range(2):
            if _words(best) >= min_words:
                break
            messages = messages + [
                {"role": "assistant", "content": best},
                {"role": "user", "content": (
                    f"This description has only {_words(best)} words. Rewrite it as a longer and more detailed "
                    "description of about 400 words, adding precise observations of the most important visible elements. "
                    "Output only the description.")}]
            more = _chat(messages, model, max_tokens=max_tokens, temperature=0.4)
            if _words(more) > _words(best):
                best = more
        text = _trim_sentence(best)
    return text


def translate_to_polish(text):
    lm = CFG["lmstudio"]
    model = os.environ.get("LLM_MODEL") or lm.get("model") or ""
    if not model:
        model = [m["id"] for m in http(lm["url"].rstrip("/") + "/models")["data"] if "embed" not in m["id"].lower()][0]
    return _chat([{"role": "system", "content": CFG["system_prompts"]["translate_pl"]},
                  {"role": "user", "content": text}], model, max_tokens=6000, temperature=0.2)


def merge_prompt(base_desc, change):
    lm = CFG["lmstudio"]
    model = os.environ.get("LLM_MODEL") or lm.get("model") or ""
    if not model:
        model = [m["id"] for m in http(lm["url"].rstrip("/") + "/models")["data"] if "embed" not in m["id"].lower()][0]
    sp = CFG["system_prompts"]
    base_user = ("BASE DESCRIPTION (lower priority):\n" + base_desc
                 + "\n\nUSER'S CHANGES (FINAL ORDER, HIGHEST PRIORITY - they override the base; may be in Polish):\n" + change)
    # 1) plan: co dokladnie w calym opisie trzeba zmienic, zeby zmiana byla spojna i dominujaca
    plan = _chat([{"role": "system", "content": sp["merge_plan"]}, {"role": "user", "content": base_user}],
                 model, max_tokens=1500, temperature=0.2)

    def rewrite(extra=""):
        return _chat([{"role": "system", "content": sp["merge"]},
                      {"role": "user", "content": base_user + "\n\nEDIT PLAN:\n" + plan + extra}],
                     model, max_tokens=4000, temperature=0.3)

    # 2) przepisanie calego opisu wedlug planu
    out = rewrite()
    # 3) kontrola: czy zmiana dominuje, brak sprzecznosci, nic waznego nie zgubione; jedna poprawka w razie potrzeby
    for _ in range(1):
        short = len(out.split()) < 0.9 * len(base_desc.split())
        verdict = _chat([{"role": "system", "content": sp["merge_check"]},
                         {"role": "user", "content": "USER'S CHANGES:\n" + change + "\n\nBASE:\n" + base_desc
                          + "\n\nREVISED:\n" + out}], model, max_tokens=600, temperature=0.0)
        if verdict.strip().upper().startswith("OK") and not short:
            break
        problems = verdict.strip() if not verdict.strip().upper().startswith("OK") else ""
        if short:
            problems += ("\nThe revision is much shorter than the base: restore every base detail the change does not affect and replace the removed details "
                         "with equally concrete details of the new scene (environment, textures, light, atmosphere) until it matches the base length; "
                         "never bring back anything that contradicts the change.")
        out = rewrite("\n\nREVIEW OF YOUR PREVIOUS ATTEMPT (fix all of this):\n" + problems
                      + "\n\nPREVIOUS ATTEMPT:\n" + out)
    return out

def translate_prompt(text):
    lm = CFG["lmstudio"]
    model = os.environ.get("LLM_MODEL") or lm.get("model") or ""
    if not model:
        model = [m["id"] for m in http(lm["url"].rstrip("/") + "/models")["data"] if "embed" not in m["id"].lower()][0]
    return _chat([{"role": "system", "content": CFG["system_prompts"]["translate"]},
                  {"role": "user", "content": text}], model, temperature=0.2)


DEFAULTS = {  # ustawienia domyslne per model (to samo co wartosci poczatkowe w oknie)
    "zimage": {"steps": 8, "cfg": 1.0, "sampler": "res_multistep", "scheduler": "simple", "shift": 3.0},
    "zimageh": {"steps": 8, "cfg": 1.0, "sampler": "res_multistep", "scheduler": "simple", "shift": 3.0},
    "qwenimg": {"steps": 8, "cfg": 1.0, "sampler": "euler", "scheduler": "simple", "shift": None},
    "chroma": {"steps": 26, "cfg": 3.5, "sampler": "euler", "scheduler": "beta", "shift": 1.0},
    "sdxl": {"steps": 30, "cfg": 6.5, "sampler": "dpmpp_2m", "scheduler": "karras", "shift": None},
}


def _opt(g, model, key):
    v = g.get(key)
    return DEFAULTS[model][key] if v is None else v


def upload_image(path):
    """Wgrywa plik do ComfyUI (/upload/image); zwraca nazwe dla wezla LoadImage."""
    import uuid, mimetypes
    p = Path(path)
    boundary = "----aig" + uuid.uuid4().hex
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    name = f"aig_{int(time.time())}{p.suffix.lower() or '.png'}"
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
            f'Content-Type: {mime}\r\n\r\n').encode()
    tail = (f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
            f'--{boundary}--\r\n').encode()
    req = urllib.request.Request(CFG["comfyui"]["url"].rstrip("/") + "/upload/image",
                                 data=head + p.read_bytes() + tail,
                                 headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["name"]


def _latent(g, vae_ref, empty_class):
    """Wezly latentu: pusty (txt2img) albo zakodowane zdjecie wejsciowe (img2img). Zwraca (wezly, ref, denoise)."""
    if g.get("init_image"):
        nodes = {
            "L1": {"class_type": "LoadImage", "inputs": {"image": g["init_image"]}},
            "L2": {"class_type": "ImageScale", "inputs": {"image": ["L1", 0], "upscale_method": "lanczos",
                   "width": g["width"], "height": g["height"], "crop": "center"}},
            "L3": {"class_type": "VAEEncode", "inputs": {"pixels": ["L2", 0], "vae": vae_ref}},
        }
        return nodes, ["L3", 0], float(g.get("denoise", 0.6))
    nodes = {"L1": {"class_type": empty_class,
                    "inputs": {"width": g["width"], "height": g["height"], "batch_size": 1}}}
    return nodes, ["L1", 0], 1.0


def _finish(g, decode_ref, prefix):
    """Opcjonalne powiekszenie (Lanczos) i zapis."""
    nodes, ref = {}, decode_ref
    f = float(g.get("upscale") or 1)
    if f > 1.001:
        nodes["U1"] = {"class_type": "ImageScaleBy",
                       "inputs": {"image": decode_ref, "upscale_method": "lanczos", "scale_by": f}}
        ref = ["U1", 0]
    nodes["S1"] = {"class_type": "SaveImage", "inputs": {"images": ref, "filename_prefix": prefix}}
    return nodes


def _lora_chain(g, model_ref, clip_ref, prefix="LR"):
    """LoRA: g['loras'] = [(plik.safetensors, sila), ...] albo config.json -> loras. Zwraca (wezly, model_ref, clip_ref)."""
    nodes = {}
    for i, item in enumerate(g.get("loras") or CFG.get("loras") or []):
        name, strength = (item if isinstance(item, (list, tuple)) else (item, 1.0))
        if not name:
            continue
        k = f"{prefix}{i}"
        nodes[k] = {"class_type": "LoraLoader", "inputs": {
            "model": model_ref, "clip": clip_ref, "lora_name": name,
            "strength_model": float(strength), "strength_clip": float(strength)}}
        model_ref, clip_ref = [k, 0], [k, 1]
    return nodes, model_ref, clip_ref


def wf_zimage(pos, neg, seed, g, clip_name=None):
    # cfg=1 (Turbo jest destylowany): negatyw wyzerowany; przy cfg>1 uzywany jest prawdziwy negatyw
    # clip_name: enkoder tekstu (domyslnie standardowy qwen_3_4b; wariant 'zimageh' uzywa enkodera Heretic)
    lat, lref, den = _latent(g, ["3", 0], "EmptySD3LatentImage")
    cfg = float(_opt(g, "zimage", "cfg"))
    clip_name = clip_name or CFG.get("zimage", {}).get("clip", "qwen_3_4b.safetensors")
    lora_nodes, lora_model, lora_clip = _lora_chain(g, ["1", 0], ["2", 0])
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "z_image_turbo_bf16.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": clip_name, "type": "lumina2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": lora_model, "shift": float(_opt(g, "zimage", "shift"))}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": pos, "clip": lora_clip}},
        "6": ({"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": lora_clip}} if cfg > 1.0
              else {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["5", 0]}}),
        "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["6", 0],
              "latent_image": lref, "seed": seed, "steps": int(_opt(g, "zimage", "steps")), "cfg": cfg,
              "sampler_name": _opt(g, "zimage", "sampler"), "scheduler": _opt(g, "zimage", "scheduler"),
              "denoise": den}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
    }
    wf.update(lat)
    wf.update(lora_nodes)
    wf.update(_finish(g, ["9", 0], "zimage"))
    return wf


def wf_zimageh(pos, neg, seed, g):
    """Z-Image Turbo z enkoderem tekstu Heretic (bez odmow); config.json -> zimageh.clip."""
    return wf_zimage(pos, neg, seed, g, clip_name=CFG.get("zimageh", {}).get("clip", "qwen3-4b-heretic.safetensors"))


QWENIMG_SIGMAS = "1.0, 0.978453, 0.95418, 0.926626, 0.89508, 0.845148, 0.704534, 0.414568, 0"  # szablon ComfyUI: Turbo, 8 krokow


def wf_qwenimg(pos, neg, seed, g):
    """Qwen-Image 2.1 Turbo (7B, 8 krokow, cfg 1) wg szablonu ComfyUI image_qwen_image_2_1_turbo_t2i.
    Uwaga: tryb img2img nie jest obslugiwany (zdjecie wejsciowe jest tylko kodowane, szum startuje od zera)."""
    q = CFG.get("qwenimg", {})
    lat, lref, _den = _latent(g, ["3", 0], "EmptyLatentImage")
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": q.get("unet", "qwen_image_2.1_turbo_bf16.safetensors"), "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": q.get("clip", "qwen3vl_8b_bf16.safetensors"), "type": "qwen_image", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": q.get("vae", "qwen_image_2.1_vae_bf16.safetensors")}},
        "4": {"class_type": "QwenImage21Cache", "inputs": {"model": ["1", 0], "device": "auto", "dtype": "default"}},
        "5": {"class_type": "TextEncodeQwenImage21", "inputs": {"clip": ["2", 0], "prompt": pos, "negative_prompt": "", "resolution": 1024}},
        "6": {"class_type": "CFGGuider", "inputs": {"model": ["4", 0], "positive": ["5", 0], "negative": ["5", 1], "cfg": float(_opt(g, "qwenimg", "cfg"))}},
        "7": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": _opt(g, "qwenimg", "sampler")}},
        "8": {"class_type": "ManualSigmas", "inputs": {"sigmas": QWENIMG_SIGMAS}},
        "9": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "10": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["9", 0], "guider": ["6", 0], "sampler": ["7", 0],
               "sigmas": ["8", 0], "latent_image": lref}},
        "11": {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["3", 0]}},
    }
    wf.update(lat)
    wf.update(_finish(g, ["11", 0], "qwenimg"))
    return wf


def wf_chroma(pos, neg, seed, g):
    lat, lref, den = _latent(g, ["3", 0], "EmptySD3LatentImage")
    wf = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": CFG.get("chroma", {}).get("unet", "Chroma1-HD.safetensors"), "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": CFG.get("chroma", {}).get("t5", "t5xxl_fp8_e4m3fn_scaled.safetensors"), "type": "chroma", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": float(_opt(g, "chroma", "shift"))}},
        "5": {"class_type": "T5TokenizerOptions", "inputs": {"clip": ["2", 0], "min_padding": 0, "min_length": 0}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": pos, "clip": ["5", 0]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["5", 0]}},
        "9": {"class_type": "CFGGuider", "inputs": {"model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "cfg": float(_opt(g, "chroma", "cfg"))}},
        "10": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": _opt(g, "chroma", "sampler")}},
        "11": {"class_type": "BasicScheduler", "inputs": {"model": ["4", 0], "scheduler": _opt(g, "chroma", "scheduler"), "steps": int(_opt(g, "chroma", "steps")), "denoise": den}},
        "12": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "13": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["12", 0], "guider": ["9", 0], "sampler": ["10", 0],
               "sigmas": ["11", 0], "latent_image": lref}},
        "14": {"class_type": "VAEDecode", "inputs": {"samples": ["13", 0], "vae": ["3", 0]}},
    }
    wf.update(lat)
    wf.update(_finish(g, ["14", 0], "chroma"))
    return wf


def wf_sdxl(pos, neg, seed, g):
    lat, lref, den = _latent(g, ["1", 2], "EmptyLatentImage")
    wf = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CFG["sdxl"]["checkpoint"]}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": pos, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["1", 1]}},
        "5": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
              "latent_image": lref, "seed": seed, "steps": int(_opt(g, "sdxl", "steps")), "cfg": float(_opt(g, "sdxl", "cfg")),
              "sampler_name": _opt(g, "sdxl", "sampler"), "scheduler": _opt(g, "sdxl", "scheduler"), "denoise": den}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
    }
    wf.update(lat)
    wf.update(_finish(g, ["6", 0], "sdxl"))
    return wf


BUILDERS = {"zimage": wf_zimage, "zimageh": wf_zimageh, "qwenimg": wf_qwenimg, "chroma": wf_chroma, "sdxl": wf_sdxl}


def _ws_listen(base, cid, workflow, on_event, stop):
    """Sluchacz zdarzen ComfyUI (websocket przez aiohttp); bledy sa ignorowane."""
    try:
        import asyncio, aiohttp
    except Exception:
        return

    async def run():
        url = base.replace("http", "ws", 1) + "/ws?clientId=" + cid
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(url, heartbeat=20) as ws:
                while not stop.is_set():
                    try:
                        msg = await ws.receive(timeout=1)
                    except asyncio.TimeoutError:
                        continue
                    if msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        continue
                    ev = json.loads(msg.data)
                    d, typ = ev.get("data", {}), ev.get("type")
                    node = d.get("node")
                    cls = workflow.get(str(node), {}).get("class_type", "") if node else ""
                    if typ == "execution_start":
                        on_event("start", 0, 0, "")
                    elif typ == "execution_cached":
                        on_event("cached", 0, 0, "")
                    elif typ == "executing" and node:
                        on_event("node", 0, 0, cls)
                    elif typ == "progress":
                        on_event("progress", d.get("value", 0), d.get("max", 1), cls)

    try:
        asyncio.run(run())
    except Exception:
        pass


def run_comfy(workflow, on_event=None):
    """on_event(kind, value, max, class_type): kind = start|cached|node|progress."""
    import uuid, threading
    base = CFG["comfyui"]["url"].rstrip("/")
    cid = uuid.uuid4().hex
    stop = threading.Event()
    if on_event:
        threading.Thread(target=_ws_listen, args=(base, cid, workflow, on_event, stop), daemon=True).start()
        time.sleep(0.7)
    try:
        try:
            pid = http(base + "/prompt", {"prompt": workflow, "client_id": cid})["prompt_id"]
        except urllib.error.HTTPError as e:
            sys.exit("ComfyUI odrzucil workflow: " + e.read().decode("utf-8", "replace")[:1200])
        while True:
            hist = http(f"{base}/history/{pid}")
            if pid in hist:
                h = hist[pid]
                if h.get("status", {}).get("status_str") == "error":
                    sys.exit("Blad generowania: " + json.dumps(h["status"])[:1200])
                return [im for n in h["outputs"].values() for im in n.get("images", [])]
            time.sleep(1.0)
    finally:
        stop.set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("idea", nargs="?")
    ap.add_argument("--model", choices=list(BUILDERS), default=CFG.get("model", "zimage"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--lora", action="append", metavar="PLIK[:SILA]", help="LoRA z ComfyUI\\models\\loras (mozna powtorzyc); dotyczy zimage/zimageh")
    ap.add_argument("--n", type=int, default=1)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--opisz", metavar="OBRAZ", help="tylko opisz obraz i zapisz opis w folderze prompty")
    ap.add_argument("--z-obrazu", dest="z_obrazu", metavar="OBRAZ", help="opis z obrazu + zmiany z tekstu")
    ap.add_argument("--z-pliku", dest="z_pliku", metavar="PLIK", help="generuj z gotowego promptu w pliku")
    a = ap.parse_args()
    if a.opisz:
        desc = describe_image(a.opisz)
        pdir = DATA / "prompty"
        pdir.mkdir(exist_ok=True)
        outp = pdir / (Path(a.opisz).stem + ".txt")
        outp.write_text(desc, encoding="utf-8")
        print(f"OPIS BAZOWY:\n{desc}\n\nZapisano: {outp}\nEdytuj plik, potem: gen.bat --z-pliku \"{outp}\"")
        return

    base = CFG["comfyui"]["url"].rstrip("/")
    if a.z_pliku:
        pos = Path(a.z_pliku).read_text(encoding="utf-8").strip()
    elif a.z_obrazu:
        desc = describe_image(a.z_obrazu)
        print(f"OPIS BAZOWY:\n{desc}\n")
        pos = merge_prompt(desc, a.idea) if a.idea else desc
    else:
        if not a.idea:
            ap.error("podaj opis obrazu")
        pos = a.idea if a.no_llm else expand_prompt(a.idea, a.model)
    print(f"MODEL: {a.model}\nPROMPT: {pos}\n")

    outdir = DATA / "output"
    outdir.mkdir(exist_ok=True)
    for i in range(a.n):
        seed = (a.seed if a.seed is not None else random.randint(0, 2**32 - 1)) + i
        t0 = time.time()
        gen = dict(CFG["generation"])
        if a.lora:
            gen["loras"] = [(s.rsplit(":", 1)[0], float(s.rsplit(":", 1)[1])) if ":" in s else (s, 1.0) for s in a.lora]
        imgs = run_comfy(BUILDERS[a.model](pos, CFG["negative_prompt"], seed, gen))
        for im in imgs:
            q = f"filename={im['filename']}&subfolder={im['subfolder']}&type={im['type']}"
            data = http(f"{base}/view?{q}")
            stamp = time.strftime("%Y%m%d_%H%M%S")
            p = outdir / f"{stamp}_{a.model}_s{seed}.png"
            p.write_bytes(data)
            p.with_suffix(".txt").write_text(pos, encoding="utf-8")
            print(f"[{i+1}/{a.n}] {p.name}  ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
