"""Kody promptow i obrazow, pliki promptow w prompty\\ oraz porownanie wersji tekstu.

Bez zaleznosci od tkinter. Kod ma postac RRRRMMDD-NNN (np. 20261122-007); NNN rosnie w ciagu dnia.
Ten sam kod nosza: plik promptu (prompty\\KOD.txt), obrazy (output\\KOD_model_sSEED.png) i wpis w historii.
"""
import re
import threading
import time
import difflib
from pathlib import Path

_lock = threading.Lock()
SEP = "---"
IMG_SEP = "--- OBRAZY ---"


def _next_code(root):
    day = time.strftime("%Y%m%d")
    pat = re.compile(r"^" + day + r"-(\d+)")
    mx = 0
    for sub in ("prompty", "output"):
        d = Path(root) / sub
        if d.exists():
            for f in d.iterdir():
                m = pat.match(f.name)
                if m:
                    mx = max(mx, int(m.group(1)))
    return f"{day}-{mx + 1:03d}"


def save_prompt(root, text, kind, command="", source="", parent=""):
    """Nadaje kolejny kod i zapisuje prompty\\KOD.txt (naglowek z metadanymi, potem tekst promptu)."""
    with _lock:
        code = _next_code(root)
        d = Path(root) / "prompty"
        d.mkdir(exist_ok=True)
        head = [f"KOD: {code}", f"DATA: {time.strftime('%Y-%m-%d %H:%M:%S')}", f"RODZAJ: {kind}"]
        if source:
            head.append(f"ZDJECIE: {source}")
        if parent:
            head.append(f"RODZIC: {parent}")
        if command:
            head.append("POLECENIE: " + " ".join(command.split()))
        (d / f"{code}.txt").write_text("\n".join(head) + "\n" + SEP + "\n" + text.strip() + "\n", encoding="utf-8")
        return code


def append_image(root, code, image_name, model, seed):
    """Dopisuje do pliku promptu informacje o wygenerowanym obrazie."""
    p = Path(root) / "prompty" / f"{code}.txt"
    with _lock:
        if not p.exists():
            return
        raw = p.read_text(encoding="utf-8")
        if IMG_SEP not in raw:
            raw = raw.rstrip("\n") + "\n" + IMG_SEP + "\n"
        raw += f"{image_name}  ({model}, seed {seed})\n"
        p.write_text(raw, encoding="utf-8")


def parse_prompt_text(raw, code=""):
    head, _, body = raw.partition("\n" + SEP + "\n")
    meta = {}
    for line in head.splitlines():
        k, _, v = line.partition(": ")
        meta[k] = v
    images = []
    if "\n" + IMG_SEP in body:
        body, _, imgs = body.partition("\n" + IMG_SEP)
        images = [ln.split("  (")[0] for ln in imgs.splitlines() if ln.strip()]
    return {"code": meta.get("KOD", code.strip()), "time": meta.get("DATA", ""), "kind": meta.get("RODZAJ", ""),
            "source": meta.get("ZDJECIE", ""), "parent": meta.get("RODZIC", ""),
            "command": meta.get("POLECENIE", ""), "text": body.strip(), "images": images}


def load_prompt_file(root, code):
    p = Path(root) / "prompty" / f"{code.strip()}.txt"
    if not p.exists():
        return None
    return parse_prompt_text(p.read_text(encoding="utf-8"), code)


def diff_words(old, new):
    """Zwraca (segmenty_nowego_tekstu [(tekst, zmieniony?)], lista_usunietych_fragmentow)."""
    a = re.split(r"(\s+)", old)
    b = re.split(r"(\s+)", new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    segs, removed = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            segs.append(("".join(b[j1:j2]), False))
        else:
            if j2 > j1:
                segs.append(("".join(b[j1:j2]), True))
            if i2 > i1:
                removed.append("".join(a[i1:i2]).strip())
    return segs, [r for r in removed if r]
