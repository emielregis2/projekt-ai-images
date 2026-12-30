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
import argparse, json, os, random, sys, time, urllib.request, urllib.error, uuid
from pathlib import Path
from mcp_transport import ExecutionImages, execute as execute_mcp, read_settings
from region_edit import apply_region

HERE = Path(__file__).resolve().parent      # katalog programu (generator\)
DATA = HERE                                     # odrebne dane generator_3
CFG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
RUNTIME = json.loads((HERE / "runtime.json").read_text(encoding="utf-8"))
MCP_CONFIG = read_settings(HERE)

def default_backend():
    backend = MCP_CONFIG.get("backend", "mcp")
    if backend not in ("api", "mcp"):
        raise ValueError("Invalid execution backend")
    return backend


def http(url, data=None, timeout=900):
    req = urllib.request.Request(url, method="POST" if data is not None else "GET")
    if data is not None:
        req.data = json.dumps(data).encode("utf-8")
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw[:1] in (b"{", b"[") else raw


_NODE_CACHE = {}


def has_comfy_node(name, ttl=30):
    """Czy ComfyUI ma wezel o tej nazwie (np. szybki wezel v4). Wynik pamietany przez `ttl` sekund."""
    now = time.monotonic()
    hit = _NODE_CACHE.get(name)
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        ok = name in http(CFG["comfyui"]["url"].rstrip("/") + "/object_info/" + name, timeout=5)
    except Exception:
        ok = False
    _NODE_CACHE[name] = (now, ok)
    return ok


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
        raise ValueError("Odpowiedz LLM ucieta limitem tokenow; nie wysylam niepelnego promptu.")
    text = out["choices"][0]["message"]["content"].strip()
    if "</think>" in text:
        text = text.split("</think>", 1)[1].strip()
    return text.strip().strip('"')


def _chat(messages, model, max_tokens=2500, temperature=None, response_format=None):
    lm = CFG["lmstudio"]
    base = lm["url"].rstrip("/")
    payload = {
        "model": model, "temperature": lm.get("temperature", 0.7) if temperature is None else temperature,
        "max_tokens": max_tokens, "reasoning_effort": lm.get("reasoning_effort", "none"),
        "messages": messages}
    if response_format is not None:
        payload["response_format"] = response_format
    out = http(base + "/chat/completions", payload)
    if out["choices"][0].get("finish_reason") == "length":
        raise ValueError("Odpowiedz LLM ucieta limitem tokenow; nie wysylam niepelnego wyniku.")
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


def parse_vision_description(text):
    """Strictly separate the two blocks; never send the negative block as positive text."""
    import re
    raw = text.strip()
    # Models commonly add a single Markdown code fence or decorate the labels.
    # Normalize only the outer fence and recognized headings, never the description.
    fence = re.fullmatch(r"```(?:text|plaintext|markdown)?[ \t]*\r?\n(.*?)\r?\n```[ \t]*", raw, re.I | re.S)
    if fence:
        raw = fence.group(1).strip()
    if re.search(r"(?im)^[ \t>*_#`-]*REFUSED\b", raw):
        raise ValueError("Opis przerwany: obraz nie spelnia zasad projektu.")
    heading = re.compile(
        r"(?im)^[ \t]*(?:#{1,6}[ \t]+)?(?:\*\*|__)?"
        r"(PROMPT|NEGATIVE(?:[ \t]+PROMPT)?|POSITIVE[ \t]+PROMPT)"
        r"(?:\*\*|__)?[ \t]*:[ \t]*(?:\*\*|__)?[ \t]*"
    )
    def normalize_heading(match):
        label = "NEGATIVE" if match.group(1).upper().startswith("NEGATIVE") else "PROMPT"
        return label + ": "
    raw = heading.sub(normalize_heading, raw)
    raw = re.sub(r"(?im)^[ \t]*#{1,6}[ \t]+(PROMPT|NEGATIVE)[ \t]*$", normalize_heading, raw)
    markers = list(re.finditer(r"(?im)^[ \t]*(PROMPT|NEGATIVE)[ \t]*:", raw))
    labels = [m.group(1).upper() for m in markers]
    # One unambiguous positive description; repeated negative headings may be merged.
    if len(labels) < 2 or labels[0] != "PROMPT" or any(label != "NEGATIVE" for label in labels[1:]) or raw[:markers[0].start()].strip():
        raise ValueError("Model wizji zwrocil niepoprawny format PROMPT / NEGATIVE "
                         f"(rozpoznane naglowki: {', '.join(labels) or 'brak'}). Ponow opis.")
    parts = [raw[m.end():markers[i + 1].start() if i + 1 < len(markers) else len(raw)].strip()
             for i, m in enumerate(markers)]
    positive = parts[0]
    if not positive or not any(parts[1:]) or any(re.match(r"(?i)^[ \t>*_#`-]*REFUSED\b", part) for part in parts):
        raise ValueError("Model wizji zwrocil pusty lub odrzucony opis. Nie generuje obrazu.")
    if len(parts) == 2:
        return positive, parts[1]
    # The model can split a single negative list across two blocks. Deduplicate
    # exact terms case-insensitively while preserving their original order.
    terms, seen = [], set()
    for block in parts[1:]:
        for item in block.split(","):
            term = item.strip()
            key = term.casefold()
            if term and key not in seen:
                terms.append(term)
                seen.add(key)
    if not terms:
        raise ValueError("Model wizji zwrocil pusty prompt negatywny. Nie generuje obrazu.")
    negative = ", ".join(terms)
    return positive, negative


VISION_RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {
    "name": "vision_description", "strict": True, "schema": {
        "type": "object", "properties": {
            "status": {"type": "string", "enum": ["ok", "refused"]},
            "prompt": {"type": "string"}, "negative": {"type": "string"}},
        "required": ["status", "prompt", "negative"], "additionalProperties": False}}}


def parse_structured_vision(text):
    """Reject refusal, duplicate keys, incomplete or unexpected responses."""
    import re
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Powtorzone pole w odpowiedzi modelu wizji.")
            result[key] = value
        return result
    if text.strip().upper().startswith("REFUSED"):
        raise ValueError("Opis przerwany: obraz nie spelnia zasad projektu.")
    try:
        obj = json.loads(text, object_pairs_hook=unique_keys)
    except (ValueError, TypeError) as e:
        raise ValueError("Model wizji zwrocil niepoprawny JSON. Nie generuje obrazu.") from e
    if not isinstance(obj, dict) or set(obj) != {"status", "prompt", "negative"}:
        raise ValueError("Niepoprawna struktura odpowiedzi modelu wizji.")
    if obj["status"] == "refused":
        raise ValueError("Opis przerwany: obraz nie spelnia zasad projektu.")
    if obj["status"] != "ok" or not all(isinstance(obj[key], str) for key in ("prompt", "negative")):
        raise ValueError("Niepoprawny status lub typ pol odpowiedzi modelu wizji.")
    positive, negative = obj["prompt"].strip(), obj["negative"].strip()
    if not positive or not negative or any(re.search(r"(?im)^[ \t>*_#`-]*REFUSED\b", part) for part in (positive, negative)):
        raise ValueError("Pusty lub odrzucony opis. Nie generuje obrazu.")
    return positive, negative


def _vision_image_data(path):
    import base64, io
    raw = path.read_bytes()
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    else:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(raw)) as im:
            normalized = ImageOps.exif_transpose(im)
            if normalized.mode not in ("RGB", "RGBA", "L", "LA"):
                normalized = normalized.convert("RGBA" if "A" in normalized.getbands() else "RGB")
            buf = io.BytesIO()
            normalized.save(buf, format="PNG")
            raw, mime = buf.getvalue(), "image/png"
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def describe_image(path, detailed=False, return_blocks=False, *, variant=None, vision_model=None):
    pth = Path(path)
    if not pth.exists():
        sys.exit(f"Nie ma pliku: {path}")
    image_data = _vision_image_data(pth)
    sp = CFG["system_prompts"]
    if variant is not None and (not detailed or variant not in ("vision_detailed", "vision_detailed_v2_3")):
        raise ValueError("Nieznany wariant szczegolowego opisu.")
    system = sp[variant or "vision_detailed"] if detailed and "vision_detailed" in sp else sp["vision"]
    ask = ("Follow the safety check first. Return a single JSON object using the provided schema. "
           "If refused, set status to refused and both text fields to empty strings. "
           "Otherwise set status to ok and fill prompt and negative, without headings or Markdown." if detailed
           else "Describe this image as a text-to-image prompt.")
    if variant == "vision_detailed_v2_3":
        ask = ("Convert this image into one JSON object with status, prompt and negative, using the provided schema. "
               "Follow all system rules, including the refusal and age rules. "
               "If a person is visible, cover the seven categories as far as the visible, non-sexual facts support them. "
               "Look closely at feet, knees, hair length, grey strands, hands and lighting before writing. "
               "If refused, set status to refused and both text fields to empty strings. "
               "Otherwise complete both prompt and negative; never add headings or Markdown.")
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": [
            {"type": "text", "text": ask},
            {"type": "image_url", "image_url": {"url": image_data}}]}]
    model = vision_model or pick_vision_model()
    # Allow room for both blocks and model overhead; keep the requested word ranges.
    max_tokens = 3000 if detailed else 1500
    text = _chat(messages, model, max_tokens=max_tokens, temperature=0.4,
                 response_format=VISION_RESPONSE_FORMAT if detailed else None)
    if text.upper().startswith("REFUSED"):
        sys.exit("Opis przerwany: obraz nie spelnia zasad projektu (tylko fikcyjni doroslli).")
    if detailed:
        positive, negative = parse_structured_vision(text)
        return (positive, negative) if return_blocks else positive
    if return_blocks:
        raise ValueError("return_blocks requires detailed=True")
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
    for attempt in range(2):
        short = len(out.split()) < 0.9 * len(base_desc.split())
        verdict = _chat([{"role": "system", "content": sp["merge_check"]},
                         {"role": "user", "content": "USER'S CHANGES:\n" + change + "\n\nBASE:\n" + base_desc
                          + "\n\nREVISED:\n" + out}], model, max_tokens=600, temperature=0.0)
        if verdict.strip().upper() == "OK" and not short:
            return out
        if attempt == 1:
            raise ValueError("Nie potwierdzono poprawnego zastosowania zmiany. Poprzedni prompt pozostaje bez zmian.")
        problems = verdict.strip() if verdict.strip().upper() != "OK" else ""
        if short:
            problems += ("\nThe revision is much shorter than the base: restore every base detail the change does not affect and replace the removed details "
                         "with equally concrete details of the new scene (environment, textures, light, atmosphere) until it matches the base length; "
                         "never bring back anything that contradicts the change.")
        out = rewrite("\n\nREVIEW OF YOUR PREVIOUS ATTEMPT (fix all of this):\n" + problems
                      + "\n\nPREVIOUS ATTEMPT:\n" + out)

def translate_prompt(text, model=None):
    lm = CFG["lmstudio"]
    model = model or os.environ.get("LLM_MODEL") or lm.get("model") or ""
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
    import uuid, mimetypes, hashlib
    p = Path(path)
    boundary = "----aig" + uuid.uuid4().hex
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    raw = p.read_bytes()
    # Ten sam plik ma zawsze tę samą nazwę w ComfyUI. Zmiana zawartości tworzy nową nazwę.
    # Dzięki temu identyczna referencja nie unieważnia niepotrzebnie cache węzłów.
    name = f"aig2_{hashlib.sha256(raw).hexdigest()}{p.suffix.lower() or '.png'}"
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
            f'Content-Type: {mime}\r\n\r\n').encode()
    tail = (f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
            f'--{boundary}--\r\n').encode()
    req = urllib.request.Request(CFG["comfyui"]["url"].rstrip("/") + "/upload/image",
                                 data=head + raw + tail,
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


def save_generated_result(outdir, stem, data, *, prompt, negative, model, seed, settings, workflow, source=None, llm_model=None, execution=None, extra=None):
    """Zachowuje wynik i jego rzeczywiste parametry; powtorka nie nadpisuje poprzedniego obrazu."""
    outdir = Path(outdir)
    p = outdir / (stem + ".png")
    while any(p.with_suffix(ext).exists() for ext in (".png", ".txt", ".json")):
        p = outdir / (stem + "_r" + uuid.uuid4().hex[:8] + ".png")
    effective = dict(DEFAULTS[model], **settings)
    meta = {"schema": 1, "model": model, "seed": seed, "prompt": prompt,
            "negative_prompt": negative, "settings": effective, "workflow": workflow,
            "source": str(source) if source else None, "llm_model": llm_model,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if execution is not None:
        meta["execution"] = dict(execution)
    if extra:
        meta.update(extra)  # np. {"reference": {...}} - powiazanie edycji ze wzorcem (v4)
    p.write_bytes(data)
    p.with_suffix(".txt").write_text(prompt, encoding="utf-8")
    p.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def settings_from_workflow(workflow, model):
    """Odczytuje parametry zapisane w starszych PNG ComfyUI, bez uruchamiania workflow."""
    g = dict(DEFAULTS[model], upscale=1.0, denoise=1.0, loras=[])
    seed = None
    negative = ""
    source_required = False
    for node in workflow.values():
        cls, inputs = node.get("class_type"), node.get("inputs", {})
        if cls in ("EmptyLatentImage", "EmptySD3LatentImage", "ImageScale"):
            g.update({k: inputs[k] for k in ("width", "height") if k in inputs})
        if cls in ("KSampler", "CFGGuider", "BasicScheduler"):
            for key in ("cfg", "steps", "scheduler", "denoise"):
                if key in inputs:
                    g[key] = inputs[key]
            ref = inputs.get("negative")
            if isinstance(ref, list) and ref:
                neg_node = workflow.get(str(ref[0]), {})
                negative = neg_node.get("inputs", {}).get("text", "")
        if cls in ("KSampler", "KSamplerSelect"):
            g["sampler"] = inputs.get("sampler_name", g["sampler"])
        if cls in ("KSampler", "RandomNoise"):
            seed = inputs.get("seed", inputs.get("noise_seed"))
        if cls == "ModelSamplingAuraFlow":
            g["shift"] = inputs.get("shift", g["shift"])
        if cls == "ImageScaleBy":
            g["upscale"] = inputs.get("scale_by", 1.0)
        if cls == "LoadImage":
            source_required = True
        if cls == "LoraLoader":
            g["loras"].append([inputs["lora_name"], inputs["strength_model"]])
    if seed is None or not all(k in g for k in ("width", "height")):
        raise ValueError("Niekompletne metadane workflow.")
    return {"schema": 1, "model": model, "seed": seed, "settings": g,
            "negative_prompt": negative, "source_required": source_required,
            "workflow": workflow}


def model_signature(workflow):
    """Porownanie nazw i opcji loaderow; nie gwarantuje identycznosci samych wag."""
    classes = {"UNETLoader", "CheckpointLoaderSimple", "CLIPLoader", "VAELoader", "LoraLoader"}
    return sorted(json.dumps([n["class_type"], n["inputs"]], sort_keys=True)
                  for n in workflow.values() if n.get("class_type") in classes)


def _lora_chain(g, model_ref, clip_ref, prefix="LR"):
    """LoRA: g['loras'] = [(plik.safetensors, sila), ...] albo config.json -> loras. Zwraca (wezly, model_ref, clip_ref)."""
    nodes = {}
    for i, item in enumerate(g.get("loras", CFG.get("loras")) or []):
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
    Tryb img2img i niestandardowy harmonogram nie sa obslugiwane."""
    reference_edit = bool(g.get("reference_edit"))
    if reference_edit and not g.get("init_image"):
        raise ValueError("Edycja instrukcyjna Qwen wymaga obrazu referencyjnego.")
    if g.get("init_image") and not reference_edit:
        raise ValueError("Qwen-Image 2.1 Turbo: ten workflow nie obsluguje img2img.")
    if int(_opt(g, "qwenimg", "steps")) != 8 or _opt(g, "qwenimg", "scheduler") != "simple":
        raise ValueError("Qwen-Image 2.1 Turbo: workflow ma staly harmonogram 8 krokow.")
    q = CFG.get("qwenimg", {})
    if reference_edit:
        lat = {"L1": {"class_type": "LoadImage", "inputs": {"image": g["init_image"]}}}
        lref = ["5", 2]
    else:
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
    if reference_edit:
        if CFG.get("v4", {}).get("fast_encode", True) and has_comfy_node("AIGQwenImage21EditEncode"):
            # v4: jeden przebieg enkodera VL zamiast dwoch (negatyw przy cfg=1 nie jest uzywany)
            wf["5"] = {"class_type": "AIGQwenImage21EditEncode", "inputs": {
                "clip": ["2", 0], "prompt": pos, "vae": ["3", 0], "image": ["L1", 0], "resolution": 0,
                "vl_resolution": int(CFG.get("v4", {}).get("vl_resolution", 0))}}
        else:
            wf["5"]["inputs"].update({"vae": ["3", 0], "images.image_1": ["L1", 0], "resolution": 0})
    wf.update(lat)
    wf.update(_finish(g, ["11", 0], "qwenimg"))
    if g.get("edit_region") is not None:
        if not reference_edit or float(g.get("upscale",1)) != 1:
            raise ValueError("Region editing requires Qwen reference editing without upscale.")
        apply_region(wf, g["edit_region"])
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


def _ws_listen(base, cid, workflow, on_event, stop, ready=None):
    """Sluchacz zdarzen ComfyUI (websocket przez aiohttp); bledy sa ignorowane."""
    try:
        import asyncio, aiohttp
    except Exception:
        if ready is not None:
            ready.set()
        return

    async def run():
        url = base.replace("http", "ws", 1) + "/ws?clientId=" + cid
        async with aiohttp.ClientSession() as s:
            async with s.ws_connect(url, heartbeat=20) as ws:
                if ready is not None:
                    ready.set()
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
    finally:
        if ready is not None:
            ready.set()


def run_comfy_api(workflow, on_event=None):
    """on_event(kind, value, max, class_type): kind = start|cached|node|progress."""
    import uuid, threading
    base = CFG["comfyui"]["url"].rstrip("/")
    cid = uuid.uuid4().hex
    stop = threading.Event()
    ready = threading.Event()
    if on_event:
        threading.Thread(target=_ws_listen, args=(base, cid, workflow, on_event, stop, ready), daemon=True).start()
        ready.wait(timeout=max(0.0, float(RUNTIME.get("websocket_ready_timeout", 2))))
    try:
        try:
            pid = http(base + "/prompt", {"prompt": workflow, "client_id": cid})["prompt_id"]
        except urllib.error.HTTPError as e:
            sys.exit("ComfyUI odrzucil workflow: " + e.read().decode("utf-8", "replace")[:1200])
        deadline = time.monotonic() + max(30, float(RUNTIME.get("job_timeout_seconds", 1800)))
        interval = max(0.25, float(RUNTIME.get("history_poll_seconds", 1)))
        failures = 0
        while time.monotonic() < deadline:
            try:
                hist = http(f"{base}/history/{pid}", timeout=max(2, float(RUNTIME.get("history_request_timeout", 15))))
                failures = 0
            except (urllib.error.URLError, TimeoutError, OSError):
                # Odczyt historii jest tylko odczytem; nie ponawiamy zgłoszenia zadania.
                failures += 1
                if failures >= max(1, int(RUNTIME.get("max_history_failures", 3))):
                    raise ConnectionError(f"Utracono połączenie z ComfyUI. Zadanie {pid} może nadal działać. Nie wysłano ponownego zadania.") from None
                time.sleep(interval)
                continue
            if pid in hist:
                h = hist[pid]
                if h.get("status", {}).get("status_str") == "error":
                    sys.exit("Blad generowania: " + json.dumps(h["status"])[:1200])
                return ExecutionImages([im for n in h["outputs"].values() for im in n.get("images", [])], backend="api", prompt_id=pid)
            time.sleep(interval)
        raise TimeoutError(f"Przekroczono czas oczekiwania na zadanie {pid}; ComfyUI może nadal pracować. Nie wysłano ponownego zadania.")
    finally:
        stop.set()


def run_comfy(workflow, on_event=None, *, backend=None):
    """Choose backend explicitly; never auto-resubmit/fallback after errors."""
    backend = default_backend() if backend is None else backend
    if backend == "api":
        return run_comfy_api(workflow, on_event)
    if backend == "mcp":
        return execute_mcp(workflow, root=HERE, config=MCP_CONFIG, base=CFG["comfyui"]["url"],
                           runtime=RUNTIME, http=http, on_event=on_event)
    raise ValueError("Invalid backend")

def reference_meta(path):
    """Metadane wzorca (seed, prompt, model) z pliku JSON obok obrazu."""
    side = Path(path).with_suffix(".json")
    if not side.is_file():
        raise ValueError(f"Brak metadanych wzorca: {side.name} (potrzebny seed i prompt).")
    meta = json.loads(side.read_text(encoding="utf-8-sig"))  # utf-8-sig: toleruje BOM z edytorow Windows
    if meta.get("schema") != 1 or int(meta.get("seed", -1)) < 0:
        raise ValueError("Niepoprawne metadane wzorca.")
    return meta


def edit_reference(a):
    """v4: edycja Qwen wzorca z jego seedem i zapisem powiazania ze wzorcem."""
    from PIL import Image
    ref = Path(a.edytuj)
    if not ref.is_file():
        sys.exit(f"Brak pliku wzorca: {ref}")
    if not a.idea:
        sys.exit("Podaj instrukcje edycji jako argument, np.: --edytuj wzorzec.png \"change the gold to silver\"")
    meta = reference_meta(ref)
    instruction = a.idea
    if any(ord(c) > 127 for c in instruction):
        instruction = translate_prompt(instruction)
    with Image.open(ref) as im:
        w, h = (round(v / 32) * 32 for v in im.size)
    if min(w, h) < 512 or max(w, h) > 2560:
        sys.exit("Rozmiar wzorca poza zakresem 512-2560 px.")
    gen = dict(CFG["generation"])
    gen.update(reference_edit=True, reference_resolution=0, width=w, height=h, upscale=1.0,
               init_image=upload_image(str(ref)))
    seed = a.seed if a.seed is not None else int(meta["seed"])
    print(f"WZORZEC: {ref.name}  seed={seed}  (model wzorca: {meta.get('model')})\nINSTRUKCJA: {instruction}\n")
    outdir = DATA / "output"
    outdir.mkdir(exist_ok=True)
    base = CFG["comfyui"]["url"].rstrip("/")
    t0 = time.time()
    wf = wf_qwenimg(instruction, "", seed, gen)
    imgs = run_comfy(wf, backend=a.backend)
    for im in imgs:
        q = f"filename={im['filename']}&subfolder={im['subfolder']}&type={im['type']}"
        data = http(f"{base}/view?{q}")
        stamp = time.strftime("%Y%m%d_%H%M%S")
        p = save_generated_result(outdir, f"{stamp}_qwenimg_s{seed}", data, prompt=instruction, negative="",
                                  model="qwenimg", seed=seed, settings=gen, workflow=wf, source=str(ref),
                                  execution=getattr(imgs, "execution", None),
                                  extra={"reference": {"image": str(ref), "model": meta.get("model"),
                                                       "seed": meta.get("seed"), "prompt": meta.get("prompt")}})
        print(f"{p.name}  ({time.time()-t0:.0f}s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("idea", nargs="?")
    ap.add_argument("--model", choices=list(BUILDERS), default=CFG.get("model", "zimage"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--backend", choices=("mcp", "api"), default=default_backend())
    ap.add_argument("--lora", action="append", metavar="PLIK[:SILA]", help="LoRA z ComfyUI\\models\\loras (mozna powtorzyc); dotyczy zimage/zimageh")
    ap.add_argument("--n", type=int, default=1)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--opisz", metavar="OBRAZ", help="tylko opisz obraz i zapisz opis w folderze prompty")
    ap.add_argument("--z-obrazu", dest="z_obrazu", metavar="OBRAZ", help="opis z obrazu + zmiany z tekstu")
    ap.add_argument("--z-pliku", dest="z_pliku", metavar="PLIK", help="generuj z gotowego promptu w pliku")
    ap.add_argument("--edytuj", metavar="WZORZEC", help="v4: edycja instrukcyjna Qwen obrazu wzorcowego z jego seedem; instrukcja = argument 'idea'")
    a = ap.parse_args()
    if a.edytuj:
        return edit_reference(a)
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
        elif a.model in ("zimage", "zimageh"):
            gen["loras"] = list(CFG.get("loras", []))
        wf = BUILDERS[a.model](pos, CFG["negative_prompt"], seed, gen)
        imgs = run_comfy(wf, backend=a.backend)
        for im in imgs:
            q = f"filename={im['filename']}&subfolder={im['subfolder']}&type={im['type']}"
            data = http(f"{base}/view?{q}")
            stamp = time.strftime("%Y%m%d_%H%M%S")
            p = save_generated_result(outdir, f"{stamp}_{a.model}_s{seed}", data,
                                      prompt=pos, negative=CFG["negative_prompt"], model=a.model,
                                      seed=seed, settings=gen, workflow=wf,
                                      llm_model=os.environ.get("LLM_MODEL") or CFG["lmstudio"].get("model"),
                                      execution=getattr(imgs, "execution", None))
            print(f"[{i+1}/{a.n}] {p.name}  ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
