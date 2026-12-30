#!/usr/bin/env python
"""Okienko: prompt + zdjecie -> opis bazowy -> edycja -> generowanie (ComfyUI).

Uruchom: gui.bat. Korzysta z generate.py (LM Studio + ComfyUI muszą działać).
"""
import os, sys, re, time, math, random, threading, queue, subprocess, ctypes, shutil, json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageGrab

HERE = Path(__file__).resolve().parent      # katalog programu (generator\)
DATA = HERE                                     # odrebne dane generator_3
sys.path.insert(0, str(HERE))
import generate as G
import historia as H
from region_picker import choose_region
from region_edit import normalize_region

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    BaseTk = TkinterDnD.Tk
    HAS_DND = True
except Exception:
    BaseTk = tk.Tk
    HAS_DND = False

IMG_TYPES = [("Obrazy", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Wszystkie", "*.*")]
EN_WORDS = {"the", "a", "an", "and", "with", "in", "of", "on", "her", "his", "is", "at", "wearing", "her", "from"}


SIZE_PRESETS = ["1024 x 1024", "1216 x 832", "832 x 1216", "1152 x 896", "896 x 1152", "1344 x 768",
                "768 x 1344", "1536 x 1024", "1024 x 1536", "1536 x 1536", "2048 x 2048"]


SAMPLERS = ["euler", "euler_ancestral", "heun", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_sde", "res_multistep", "uni_pc", "ddim"]
SCHEDULERS = ["simple", "normal", "karras", "exponential", "sgm_uniform", "beta", "ddim_uniform"]


def parse_size(text):
    """'1536 x 1024' -> (1536, 1024); zaokragla do wielokrotnosci 16, zakres 512-2560. None gdy zly zapis."""
    m = re.match(r"^\s*(\d{3,4})\s*[xX×*]\s*(\d{3,4})\s*$", text or "")
    if not m:
        return None
    w, h = (min(max(round(int(v) / 16) * 16, 512), 2560) for v in m.groups())
    return w, h


def reference_size(width, height):
    """Dopasuj do ograniczen panelu, zachowujac proporcje w granicach 16 pikseli."""
    if min(width, height) <= 0 or max(width, height) / min(width, height) > 5:
        raise ValueError("Nie można zachować proporcji w zakresie 512–2560 pikseli.")
    scale = min(1.0, 2560 / max(width, height))
    scale = max(scale, 512 / min(width, height))
    return tuple(min(2560, max(512, round(v * scale / 16) * 16)) for v in (width, height))


LOAD_NODES = {"UNETLoader", "CLIPLoader", "VAELoader", "CheckpointLoaderSimple", "T5TokenizerOptions", "QwenImage21Cache"}
ENC_NODES = {"CLIPTextEncode", "ConditioningZeroOut", "EmptySD3LatentImage", "ModelSamplingAuraFlow", "TextEncodeQwenImage21"}
SAMP_NODES = {"KSampler", "SamplerCustomAdvanced", "CFGGuider", "RandomNoise", "KSamplerSelect", "BasicScheduler"}


def needs_translation(text):
    """True, jesli tekst wyglada na polski (polskie litery albo malo angielskich slow)."""
    if any(ch in text for ch in "ąćęłńóśźżĄĆĘŁŃÓŚŹŻ"):
        return True
    words = [w.strip(".,;:!?()\"'").lower() for w in text.split()]
    return sum(w in EN_WORDS for w in words) < 2




try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass
try:  # wlasny identyfikator aplikacji: pasek zadan pokazuje ikone programu, a nie ikone Pythona
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AIImagesGenerator.Local.2")
except Exception:
    pass

BG, PANEL, ENTRY, FG, BORDER = "#1e1f22", "#2b2d31", "#383a40", "#e6e6e6", "#43464d"
ACCENT, ACCENT_HI, DIM, VIEW = "#4f8cff", "#6aa0ff", "#9aa0a6", "#141517"


class ImageViewer(tk.Canvas):
    """Podglad obrazu: kolko myszy = zoom (wzgledem kursora), przeciaganie = przesuwanie, dwuklik = dopasuj."""
    MIN, MAX = 0.02, 16.0

    def __init__(self, master, placeholder, on_zoom=None):
        super().__init__(master, bg=VIEW, highlightthickness=0, cursor="fleur")
        self.placeholder, self.on_zoom = placeholder, on_zoom
        self.img = None
        self.scale = 1.0
        self.ox = self.oy = 0.0
        self.fit_mode = True
        self._photo = None
        self._pan = None
        self.veil = None  # tekst zaslony (tryb dyskretny) albo None = obraz widoczny
        self.bind("<Configure>", self._on_conf)
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self._last_click = (0, 0, 0)

    def set_image(self, path):
        with Image.open(path) as im:
            self.img = im.convert("RGB")
        self.fit()

    def clear(self):
        self.img = None
        self.redraw()

    def _size(self):
        return max(self.winfo_width(), 2), max(self.winfo_height(), 2)

    def fit(self):
        if not self.img:
            return
        cw, ch = self._size()
        W, H = self.img.size
        self.fit_mode = True
        self.scale = min(cw / W, ch / H)
        self._clamp()
        self.redraw()

    def actual(self):
        self.zoom_to(1.0)

    def zoom_to(self, s, cx=None, cy=None):
        if not self.img:
            return
        cw, ch = self._size()
        cx = cw / 2 if cx is None else cx
        cy = ch / 2 if cy is None else cy
        s = max(self.MIN, min(self.MAX, s))
        ix, iy = (cx - self.ox) / self.scale, (cy - self.oy) / self.scale
        self.scale = s
        self.ox, self.oy = cx - ix * s, cy - iy * s
        self.fit_mode = False
        self._clamp()
        self.redraw()

    def _clamp(self):
        cw, ch = self._size()
        W, H = self.img.size
        w, h = W * self.scale, H * self.scale
        self.ox = (cw - w) / 2 if w <= cw else min(0, max(cw - w, self.ox))
        self.oy = (ch - h) / 2 if h <= ch else min(0, max(ch - h, self.oy))

    def _on_conf(self, e):
        if self.img and self.fit_mode:
            self.fit()
        else:
            if self.img:
                self._clamp()
            self.redraw()

    def _wheel(self, e):
        if self.img:
            self.zoom_to(self.scale * (1.25 if e.delta > 0 else 1 / 1.25), e.x, e.y)

    def _press(self, e):
        now = time.time()
        lt, lx, ly = self._last_click
        self._last_click = (now, e.x, e.y)
        if now - lt < 0.35 and abs(e.x - lx) < 6 and abs(e.y - ly) < 6:
            self._last_click = (0, 0, 0)
            self.fit()
            return
        self._pan = (e.x, e.y, self.ox, self.oy)

    def _drag(self, e):
        if self.img and self._pan:
            self.ox = self._pan[2] + e.x - self._pan[0]
            self.oy = self._pan[3] + e.y - self._pan[1]
            self.fit_mode = False
            self._clamp()
            self.redraw()

    def redraw(self):
        self.delete("all")
        cw, ch = self._size()
        if self.veil is not None:  # tryb dyskretny: nigdy nie rysuj obrazu
            self.create_text(cw / 2, ch / 2, text=(self.veil if self.img else self.placeholder), fill=DIM,
                             font=("Segoe UI", 10), width=max(cw - 40, 100), justify="center")
            self._notify()
            return
        if not self.img:
            self.create_text(cw / 2, ch / 2, text=self.placeholder, fill=DIM, font=("Segoe UI", 10))
            self._notify()
            return
        W, H = self.img.size
        s = self.scale
        x0, y0 = max(0, int(math.floor(-self.ox / s))), max(0, int(math.floor(-self.oy / s)))
        x1, y1 = min(W, int(math.ceil((cw - self.ox) / s))), min(H, int(math.ceil((ch - self.oy) / s)))
        if x1 > x0 and y1 > y0:
            R = Image.Resampling
            res = R.NEAREST if s >= 4 else (R.BILINEAR if s >= 1 else R.LANCZOS)
            crop = self.img.crop((x0, y0, x1, y1)).resize((max(1, round((x1 - x0) * s)), max(1, round((y1 - y0) * s))), res)
            self._photo = ImageTk.PhotoImage(crop)
            self.create_image(self.ox + x0 * s, self.oy + y0 * s, image=self._photo, anchor="nw")
        self._notify()

    def _notify(self):
        if self.on_zoom:
            self.on_zoom(self.scale if self.img else None, self.fit_mode)


class App(BaseTk):
    def __init__(self):
        super().__init__()
        self._dark()
        self.title("AI Images Generator 3")
        self._blank_icon = tk.PhotoImage(width=16, height=16)  # zapas: przezroczysta ikona zamiast domyslnego piorka
        try:
            self.iconbitmap(default=str(HERE / "icon.ico"))  # ikona okna, paska zadan i wszystkich okienek dodatkowych
            self._app_icon = tk.PhotoImage(file=str(HERE / "icon.png"))
            self.iconphoto(True, self._app_icon)
        except Exception:
            try:
                self.iconphoto(True, self._blank_icon)
            except Exception:
                pass
        self._booting = False
        self._pipe = None   # (etap, razem) przy automatyce wieloetapowej: opis/zmiana -> generowanie
        self._svc_lock = threading.Lock()
        self._catalog_lock = threading.Lock()
        self._catalog_cache = {}
        self._probe_running = False
        self.q = queue.Queue()
        self.busy = False        # tor LLM (opis, zmiana promptu, tlumaczenie)
        self._done = None
        self.gen_busy = False    # tor generowania obrazu (ComfyUI) - dziala rownolegle z torem LLM
        self._gen_done = None
        self._gen_t0 = None
        self._gen_stage = ""
        self._gen_pending = False  # automatyczne generowanie czeka na koniec biezacego obrazu
        self._restored_loras = None
        self._qwen_instruction_ready = False
        self.input_path = None
        self._edit_region = None
        self.results = []
        self.history = []      # historia zmian - tylko biezaca sesja
        self.cur_code = ""
        self.cur_text = ""
        self.res_idx = -1
        self._refs = {}
        self._t0 = None
        self._stage = ""
        self._build()
        self._dark_widgets()
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(max(1300, self.winfo_reqwidth()), sw - 80)
        h = min(max(self.winfo_reqheight() + 4, sh - 110), sh - 60)
        self.state("normal")
        self.minsize(min(w, 1100), min(h, 700))
        self.geometry(f"{w}x{h}+{max((sw - w) // 2, 0)}+{max((sh - h) // 3, 0)}")
        self.state("zoomed")  # start zmaksymalizowany (przycisk przywracania daje okno o rozmiarze powyzej)
        self.report_callback_exception = self._on_exc
        self.bind("<Control-e>", lambda e: self.open_big_editor())
        self.after(100, self._poll)
        self.after(300, self.check_services)
        self.after(500, self._tick)
        self.after(800, self.startup_services)

    # ---------- automatyka: polecenie PL (Enter) -> nowy prompt EN -> generowanie ----------
    def _pl_enter(self, event=None):
        if self.get_pl().strip():
            self.do_merge()  # pole 2 puste -> do_merge sam przechodzi na "Pomysl -> nowy prompt"
        return "break"

    def _prompt_changed(self, text, msg, kind=None, command=""):
        self.set_prompt(text)
        if kind:
            self._reg_prompt(text, kind, command, parent=(self.cur_code if kind == "zmiana" else ""))
        self.set_pl("")  # polecenie zostalo wdrozone w prompcie (Ctrl+Z w polu 3 je przywroci)
        if self.auto_gen.get():
            self.status(msg + " Generuję nowy obraz...")
            self._auto_generate()
        else:
            self.status(msg)

    # ---------- automatyka: nowe zdjecie + puste pola -> opisz i generuj ----------
    def _find_prompt_for_image(self, path):
        """Szuka gotowego promptu obrazu: plik .txt obok obrazu albo prompty/KOD.txt (kod z nazwy pliku).
        Zwraca (tekst, kod) lub None."""
        p = Path(path)
        m = re.match(r"^(\d{8}-\d{3})", p.stem)
        code = m.group(1) if m else ""
        txt = ""
        side = p.with_suffix(".txt")
        if side.exists():
            try:
                txt = side.read_text(encoding="utf-8").strip()
            except Exception:
                txt = ""
        if not txt and code:
            d = H.load_prompt_file(DATA, code)
            if d:
                txt = d["text"]
        if not txt:
            return None
        if code and not H.load_prompt_file(DATA, code):
            code = ""
        return txt, code

    def _maybe_auto(self):
        if not self.auto_run.get() or not self.input_path:
            return
        found = self._find_prompt_for_image(self.input_path)
        if found:
            if self.busy:
                self.status("Zdjęcie wczytane, ale trwa inna operacja - automatyka pominięta.")
                return
            text, code = found
            self._sync_manual()  # nie gub recznych zmian w polu 2
            self.set_prompt(text)
            self.set_pl("")
            if code:
                # wczytany prompt jest promptem ORYGINALNYM (baza do porownan w historii)
                if not any(e["code"] == code for e in self.history):
                    self.history.append({"code": code, "time": time.strftime("%H:%M:%S"),
                                         "kind": "wczytany z obrazu (baza)", "command": "", "text": text.strip(),
                                         "parent": "", "source": str(self.input_path),
                                         "images": [str(self.input_path)]})
                    self.q.put(("hist", None))
                self.cur_code, self.cur_text = code, text.strip()
            else:
                self._reg_prompt(text, "wczytany z obrazu", source=str(self.input_path), parent="")
            self._open_result(str(self.input_path))  # ten sam obraz w oknie wynikowym (bez generowania)
            self.status("Wczytano obraz i jego prompt (kod %s) - nie generuję. Zmień prompt albo kliknij GENERUJ." % (code or "-"))
            return
        if self.busy:
            # poprzednia operacja jeszcze trwa - nowe zdjecie czeka i ruszy samo, gdy sie skonczy
            self._auto_wait = self.input_path
            self._auto_tries = 0
            self.status("Nowe zdjęcie czeka na koniec poprzedniej operacji - opis i generowanie ruszą automatycznie.")
            self.after(1500, self._auto_after_busy)
            return
        # nowe zdjecie = nowa praca: zachowaj reczne zmiany jako wersje w historii, wyczysc pola i zacznij od opisu
        self._sync_manual()
        self.set_prompt("")
        self.set_pl("")
        self.cur_code, self.cur_text = "", ""
        self.do_describe(auto_generate=True)

    def _auto_after_busy(self):
        """Czeka az skonczy sie poprzednia operacja, potem uruchamia automatyke dla ostatnio wczytanego zdjecia."""
        if self.input_path is None or self.input_path != getattr(self, "_auto_wait", None):
            return  # w miedzyczasie wczytano inne zdjecie lub je wyczyszczono
        if self.busy:
            self._auto_tries += 1
            if self._auto_tries < 400:  # ok. 10 minut
                self.after(1500, self._auto_after_busy)
            return
        self._auto_wait = None
        self._maybe_auto()

    # ---------- kody promptow i historia zmian (tylko biezaca sesja) ----------
    def _reg_prompt(self, text, kind, command="", source="", parent=None):
        """Nadaje kod angielskiemu promptowi, zapisuje prompty/KOD.txt i dopisuje wpis do historii sesji."""
        if parent is None:
            parent = self.cur_code
        code = H.save_prompt(DATA, text, kind, command, str(source or ""), parent or "")
        self.history.append({"code": code, "time": time.strftime("%H:%M:%S"), "kind": kind, "command": command,
                             "text": text.strip(), "parent": parent or "", "source": str(source or ""), "images": []})
        self.cur_code, self.cur_text = code, text.strip()
        self.q.put(("hist", None))
        return code

    def _sync_manual(self):
        """Jesli prompt w polu 2 zostal zmieniony recznie, zapisuje go jako osobna wersje z nowym kodem."""
        t = self.get_prompt()
        if t and t != self.cur_text:
            self._reg_prompt(t, "ręczna edycja", parent=self.cur_code)

    def _attach_image(self, code, path):
        for e in self.history:
            if e["code"] == code:
                e["images"].append(path)
        self.q.put(("hist", None))

    def _open_result(self, path):
        if path not in self.results:
            self.results.append(path)
        self.res_idx = self.results.index(path)
        self._show_result()

    def open_history(self):
        old = getattr(self, "_hist_win", None)
        try:
            if old is not None and old.winfo_exists():
                old.lift()
                old.focus_force()
                self._hist_refresh()
                return
        except Exception:
            pass
        top = tk.Toplevel(self)
        self._hist_win = top
        top.title("Historia zmian (bieżąca sesja)")
        top.configure(bg=BG)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = int(sw * 0.78), int(sh * 0.8)
        top.geometry(f"{w}x{h}+{(sw - w) // 2}+{max((sh - h) // 3, 0)}")
        top.minsize(900, 520)
        st = ttk.Style(self)
        st.configure("Treeview", background=ENTRY, fieldbackground=ENTRY, foreground=FG, rowheight=26, bordercolor=BORDER)
        st.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "#ffffff")])
        st.configure("Treeview.Heading", background=PANEL, foreground=FG, relief="flat")
        top.columnconfigure(1, weight=1)
        top.rowconfigure(0, weight=1)
        left = ttk.Frame(top, padding=8)
        left.grid(row=0, column=0, sticky="ns")
        right = ttk.Frame(top, padding=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(3, weight=3)
        right.rowconfigure(5, weight=1)

        tv = ttk.Treeview(left, columns=("kod", "godz", "rodzaj", "cmd"), show="headings", height=20, selectmode="browse")
        for c, t, wd in (("kod", "Kod", 105), ("godz", "Godz.", 62), ("rodzaj", "Rodzaj", 105), ("cmd", "Polecenie / opis", 250)):
            tv.heading(c, text=t)
            tv.column(c, width=wd, anchor="w")
        vsb = ttk.Scrollbar(left, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        tv.grid(row=0, column=0, sticky="ns")
        vsb.grid(row=0, column=1, sticky="ns")
        left.rowconfigure(0, weight=1)
        self._hist_lock = False
        scale = ttk.Scale(left, orient="horizontal", from_=0, to=1)
        scale.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(left, text="Oś czasu: przesuń suwak lub użyj strzałek ↑ ↓ na liście", foreground=DIM,
                  wraplength=460).grid(row=2, column=0, columnspan=2, sticky="w")

        def mk_text(parent, height, scroll=False):
            f = ttk.Frame(parent)
            t = tk.Text(f, wrap="word", height=height, font=("Segoe UI", 10), bg=ENTRY, fg=FG, insertbackground=FG,
                        selectbackground=ACCENT, relief="flat", highlightthickness=1, highlightbackground=BORDER,
                        padx=8, pady=6, state="disabled")
            if scroll:
                sb = ttk.Scrollbar(f, orient="vertical", command=t.yview)
                t.configure(yscrollcommand=sb.set)
                sb.pack(side="right", fill="y")
            t.pack(side="left", fill="both", expand=True)
            return f, t

        ttk.Label(right, text="Co chciałem:", font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w")
        f, self._hist_cmd = mk_text(right, 3)
        f.grid(row=1, column=0, sticky="ew", pady=(2, 8))
        ttk.Label(right, text="Co zostało wdrożone w prompcie angielskim (na zielono: dodane lub zmienione):",
                  font=("Segoe UI", 10, "bold")).grid(row=2, column=0, sticky="w")
        f, self._hist_new = mk_text(right, 8, scroll=True)
        f.grid(row=3, column=0, sticky="nsew", pady=(2, 8))
        self._hist_new.tag_configure("add", background="#1f4d2e", foreground="#d6f5dd")
        ttk.Label(right, text="Usunięte lub zastąpione fragmenty:", font=("Segoe UI", 10, "bold")).grid(row=4, column=0, sticky="w")
        f, self._hist_del = mk_text(right, 4, scroll=True)
        f.grid(row=5, column=0, sticky="nsew", pady=(2, 8))
        self._hist_del.tag_configure("del", foreground="#ff8a8a")
        self._hist_del.tag_configure("dim", foreground=DIM)
        ttk.Label(right, text="Obrazy z tego kodu (kliknij, żeby pokazać w oknie głównym):",
                  font=("Segoe UI", 10, "bold")).grid(row=6, column=0, sticky="w")
        self._hist_thumbs = ttk.Frame(right)
        self._hist_thumbs.grid(row=7, column=0, sticky="ew", pady=(2, 8))
        btns = ttk.Frame(right)
        btns.grid(row=8, column=0, sticky="ew")
        ttk.Button(btns, text="Zamknij", command=top.destroy).pack(side="right")
        ttk.Button(btns, text="Przywróć ten prompt do pola 2", style="Accent.TButton",
                   command=self._hist_restore).pack(side="right", padx=6)

        def on_scale(v):
            if self._hist_lock:
                return
            kids = tv.get_children()
            i = int(round(float(v)))
            if 0 <= i < len(kids):
                tv.selection_set(kids[i])
                tv.see(kids[i])

        scale.configure(command=on_scale)
        tv.bind("<<TreeviewSelect>>", self._hist_show)
        top.bind("<Escape>", lambda e: top.destroy())
        self._hist_tv, self._hist_scale, self._hist_n, self._hist_refs = tv, scale, 0, []
        try:
            top.update()
            hwnd = ctypes.windll.user32.GetParent(top.winfo_id())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except Exception:
            pass
        self._hist_refresh()
        tv.focus_set()

    def _hist_alive(self):
        w = getattr(self, "_hist_win", None)
        try:
            return w is not None and w.winfo_exists()
        except Exception:
            return False

    def _hist_label(self, e):
        if e["command"]:
            return " ".join(e["command"].split())[:90]
        if e["kind"] == "opis zdjęcia":
            return "(opis zdjęcia: " + (Path(e["source"]).name if e["source"] else "?") + ")"
        if e["kind"] == "ręczna edycja":
            return "(ręczna edycja promptu w polu 2)"
        return ""

    def _hist_refresh(self):
        if not self._hist_alive():
            return
        tv = self._hist_tv
        old_sel = tv.selection()
        grew = len(self.history) > self._hist_n
        self._hist_n = len(self.history)
        self._hist_lock = True
        for iid in tv.get_children():
            tv.delete(iid)
        for e in self.history:
            tv.insert("", "end", iid=e["code"], values=(e["code"], e["time"], e["kind"], self._hist_label(e)))
        kids = tv.get_children()
        self._hist_scale.configure(to=max(len(kids) - 1, 1))
        self._hist_lock = False
        if kids:
            pick = kids[-1] if (grew or not old_sel or old_sel[0] not in kids) else old_sel[0]
            tv.selection_set(pick)
            tv.see(pick)
            self._hist_show()

    def _hist_set(self, widget, text):
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.config(state="disabled")

    def _hist_selected(self):
        sel = self._hist_tv.selection()
        if not sel:
            return None
        return next((x for x in self.history if x["code"] == sel[0]), None)

    def _hist_show(self, _e=None):
        e = self._hist_selected()
        if not e:
            return
        kids = self._hist_tv.get_children()
        self._hist_lock = True
        try:
            self._hist_scale.set(kids.index(e["code"]))
        finally:
            self._hist_lock = False
        self._hist_set(self._hist_cmd, self._hist_label(e) or "-")
        par = next((x for x in self.history if x["code"] == e["parent"]), None)
        nt, dt = self._hist_new, self._hist_del
        nt.config(state="normal")
        nt.delete("1.0", "end")
        dt.config(state="normal")
        dt.delete("1.0", "end")
        if par:
            segs, removed = H.diff_words(par["text"], e["text"])
            for txt, ch in segs:
                nt.insert("end", txt, ("add",) if ch else ())
            for r in removed:
                dt.insert("end", "− " + r + "\n", "del")
            if not removed:
                dt.insert("end", "(nic nie usunięto)", "dim")
        else:
            nt.insert("end", e["text"])
            dt.insert("end", "(to pierwsza wersja - nie ma poprzedniej do porównania)", "dim")
        nt.config(state="disabled")
        dt.config(state="disabled")
        for c in self._hist_thumbs.winfo_children():
            c.destroy()
        self._hist_refs = []
        for pth in e["images"]:
            if self._stealth_on():
                lb = tk.Label(self._hist_thumbs, text="", width=16, height=6,
                              bg="#2b2b2b", fg=DIM, cursor="hand2", bd=0)
                lb.pack(side="left", padx=(0, 6))
                lb.bind("<Button-1>", lambda ev, p=pth: self._open_result(p))
                continue
            try:
                im = Image.open(pth)
                im.thumbnail((150, 150))
                ph = ImageTk.PhotoImage(im)
            except Exception:
                continue
            self._hist_refs.append(ph)
            lb = tk.Label(self._hist_thumbs, image=ph, bg=BG, cursor="hand2", bd=0)
            lb.pack(side="left", padx=(0, 6))
            lb.bind("<Button-1>", lambda ev, p=pth: self._open_result(p))
        if not e["images"]:
            ttk.Label(self._hist_thumbs, text="(do tego kodu nie wygenerowano jeszcze obrazu)", foreground=DIM).pack(side="left")

    def _hist_restore(self):
        e = self._hist_selected()
        if not e:
            return
        self.set_prompt(e["text"])
        self.cur_code, self.cur_text = e["code"], e["text"]
        self.status(f"Przywrócono prompt {e['code']} do pola 2.")

    # ---------- polskie tlumaczenie promptu (na zadanie) ----------
    def show_polish(self):
        text = self.get_prompt()
        if not text:
            messagebox.showinfo("Tłumaczenie", "Pole promptu jest puste.")
            return
        cache = getattr(self, "_pl_cache", None)
        if cache and cache[0] == text:
            self._popup_polish(cache[1])
            return
        self._use_llm()

        def fn():
            self.ensure_services(lm=True)
            self.q.put(("stage", ("Tłumaczę prompt na polski", None)))
            return G.translate_to_polish(text)

        def done(pl):
            self._pl_cache = (text, pl)
            self.status("Gotowe - polskie tłumaczenie w osobnym oknie.")
            self._popup_polish(pl)

        self.bg("Tłumaczę prompt na polski", fn, done)

    def _popup_polish(self, pl):
        old = getattr(self, "_plwin", None)
        try:
            if old is not None and old.winfo_exists():
                old.destroy()
        except Exception:
            pass
        top = tk.Toplevel(self)
        self._plwin = top
        top.title("Polskie tłumaczenie promptu (tylko do czytania)")
        top.configure(bg=BG)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = int(sw * 0.55), int(sh * 0.75)
        top.geometry(f"{w}x{h}+{(sw - w) // 2}+{max((sh - h) // 3, 0)}")
        top.minsize(500, 300)
        bar = ttk.Frame(top, padding=8)
        bar.pack(side="bottom", fill="x")
        body = ttk.Frame(top, padding=(8, 8, 8, 0))
        body.pack(side="top", fill="both", expand=True)
        sb = ttk.Scrollbar(body, orient="vertical")
        sb.pack(side="right", fill="y")
        txt = tk.Text(body, wrap="word", font=("Segoe UI", 12), yscrollcommand=sb.set, bg=ENTRY, fg=FG,
                      insertbackground=FG, selectbackground=ACCENT, relief="flat", highlightthickness=1,
                      highlightbackground=BORDER, highlightcolor=ACCENT, padx=10, pady=8, spacing2=2)
        sb.config(command=txt.yview)
        txt.pack(side="left", fill="both", expand=True)
        txt.insert("1.0", pl)
        txt.config(state="disabled")

        def copy():
            self.clipboard_clear()
            self.clipboard_append(pl)
            self.status("Skopiowano polskie tłumaczenie do schowka.")

        t = pl.strip()
        ttk.Label(bar, text=f"{len(t.split())} słów - tłumaczenie wierne, wyłącznie do czytania (nie zmienia promptu)",
                  foreground=DIM).pack(side="left")
        ttk.Button(bar, text="Zamknij", command=top.destroy).pack(side="right")
        ttk.Button(bar, text="Kopiuj", command=copy).pack(side="right", padx=6)
        top.bind("<Escape>", lambda e: top.destroy())
        try:
            top.update()
            hwnd = ctypes.windll.user32.GetParent(top.winfo_id())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except Exception:
            pass
        txt.focus_set()

    # ---------- duzy edytor promptu ----------
    def open_big_editor(self):
        old = getattr(self, "_big", None)
        if old is not None:
            try:
                if old.winfo_exists():
                    old.lift()
                    old.focus_force()
                    return
            except Exception:
                pass
        top = tk.Toplevel(self)
        self._big = top
        top.title("Edytor promptu")
        top.configure(bg=BG)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = int(sw * 0.8), int(sh * 0.82)
        top.geometry(f"{w}x{h}+{(sw - w) // 2}+{max((sh - h) // 3, 0)}")
        top.minsize(700, 400)
        top.transient(self)

        bar = ttk.Frame(top, padding=8)
        bar.pack(side="bottom", fill="x")
        body = ttk.Frame(top, padding=(8, 8, 8, 0))
        body.pack(side="top", fill="both", expand=True)
        sb = ttk.Scrollbar(body, orient="vertical")
        sb.pack(side="right", fill="y")
        txt = tk.Text(body, wrap="word", font=("Segoe UI", 12), undo=True, yscrollcommand=sb.set,
                      bg=ENTRY, fg=FG, insertbackground=FG, selectbackground=ACCENT, relief="flat",
                      highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT, padx=10, pady=8,
                      spacing2=2)
        sb.config(command=txt.yview)
        txt.pack(side="left", fill="both", expand=True)
        txt.insert("1.0", self.get_prompt())
        txt.edit_reset()

        cnt = tk.StringVar()

        def update_count(_e=None):
            t = txt.get("1.0", "end").strip()
            cnt.set(f"{len(t.split())} słów, {len(t)} znaków")

        def apply(close):
            self.set_prompt(txt.get("1.0", "end").strip())
            if close:
                top.destroy()

        def discard():
            top.destroy()

        update_count()
        txt.bind("<KeyRelease>", update_count)
        txt.bind("<<Paste>>", lambda e: top.after(50, update_count))
        txt.bind("<Control-Return>", lambda e: (apply(True), "break")[1])
        txt.bind("<Control-s>", lambda e: (apply(False), "break")[1])

        ttk.Label(bar, textvariable=cnt, foreground=DIM).pack(side="left")
        ttk.Button(bar, text="Odrzuć zmiany", command=discard).pack(side="right")
        ttk.Button(bar, text="Zastosuj", command=lambda: apply(False)).pack(side="right", padx=6)
        ttk.Button(bar, text="Zastosuj i zamknij (Ctrl+Enter)", style="Accent.TButton",
                   command=lambda: apply(True)).pack(side="right")
        top.protocol("WM_DELETE_WINDOW", lambda: apply(True))
        try:
            top.update()
            hwnd = ctypes.windll.user32.GetParent(top.winfo_id())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except Exception:
            pass
        txt.focus_set()

    # ---------- tryb ciemny ----------
    def _dark(self):
        self.configure(bg=BG)
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=ENTRY, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, troughcolor=ENTRY, focuscolor=BG,
                    insertcolor=FG, selectbackground=ACCENT, selectforeground="#ffffff")
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("TLabelframe", background=BG, bordercolor=BORDER)
        s.configure("TLabelframe.Label", background=BG, foreground="#9fb4ff", font=("Segoe UI", 9, "bold"))
        s.configure("TButton", background=PANEL, foreground=FG, bordercolor=BORDER, padding=(8, 4), focusthickness=0)
        s.map("TButton", background=[("active", "#3a3d44"), ("pressed", "#44474f"), ("disabled", "#25262a")],
              foreground=[("disabled", "#777777")])
        s.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", bordercolor=ACCENT,
                    font=("Segoe UI", 11, "bold"))
        s.map("Accent.TButton", background=[("active", ACCENT_HI), ("pressed", "#3b74e0"), ("disabled", "#2c3f66")])
        s.configure("TCheckbutton", background=BG, foreground=FG, indicatorcolor=ENTRY, indicatorbackground=ENTRY)
        s.map("TCheckbutton", background=[("active", BG)], indicatorcolor=[("selected", ACCENT)])
        s.configure("TCombobox", fieldbackground=ENTRY, background=PANEL, foreground=FG, arrowcolor=FG,
                    bordercolor=BORDER, selectbackground=ENTRY, selectforeground=FG)
        s.map("TCombobox", fieldbackground=[("readonly", ENTRY)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", ENTRY)], selectforeground=[("readonly", FG)])
        s.configure("TSpinbox", fieldbackground=ENTRY, background=PANEL, foreground=FG, arrowcolor=FG, bordercolor=BORDER)
        s.configure("TEntry", fieldbackground=ENTRY, foreground=FG, bordercolor=BORDER)
        s.configure("TProgressbar", troughcolor=ENTRY, background=ACCENT, bordercolor=BORDER,
                    lightcolor=ACCENT, darkcolor=ACCENT)
        for k, v in (("background", ENTRY), ("foreground", FG), ("selectBackground", ACCENT),
                     ("selectForeground", "#ffffff")):
            self.option_add(f"*TCombobox*Listbox.{k}", v)

    def _dark_widgets(self):
        def walk(w):
            for c in w.winfo_children():
                cls = c.winfo_class()
                if cls == "Text":
                    c.config(bg=ENTRY, fg=FG, insertbackground=FG, selectbackground=ACCENT, relief="flat",
                             highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT, padx=6, pady=4)
                walk(c)
        walk(self)
        for w in (self.in_box, self.in_label):
            w.config(bg=VIEW)
        self.in_label.config(fg=DIM)
        for w in (self.lbl_comfy, self.lbl_lm, self.lbl_ready):
            w.config(bg=BG)
        try:
            self.update()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except Exception:
            pass

    # ---------- budowa okna ----------
    def _build(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        left = ttk.Frame(self, padding=8)
        left.grid(row=0, column=0, sticky="ns")
        right = ttk.Frame(self, padding=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        # 1. obraz wejsciowy
        f1 = ttk.LabelFrame(left, text=" 1. Zdjęcie do opracowania promptu (opcjonalnie) ", padding=6)
        f1.pack(fill="x")
        self.in_box = tk.Frame(f1, width=520, height=230, bg="#2b2b2b")
        self.in_box.pack()
        self.in_box.pack_propagate(False)
        hint = "Przeciągnij tu zdjęcie" if HAS_DND else "Wybierz zdjęcie przyciskiem"
        self.in_label = tk.Label(self.in_box, text=hint + "\nlub wklej ze schowka", fg="#bbbbbb", bg="#2b2b2b")
        self.in_label.pack(expand=True, fill="both")
        if HAS_DND:
            for w in (self.in_box, self.in_label):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self._on_drop)
        row = ttk.Frame(f1)
        row.pack(fill="x", pady=(6, 0))
        ttk.Button(row, text="Wybierz…", command=self.pick_image).pack(side="left")
        ttk.Button(row, text="Wklej ze schowka", command=self.paste_image).pack(side="left", padx=4)
        ttk.Button(row, text="Wyczyść", command=self.clear_input).pack(side="left")
        self.btn_describe = ttk.Button(row, text="Opisz zdjęcie → prompt", command=self.do_describe)
        self.btn_describe.pack(side="right")
        self.auto_run = tk.BooleanVar(value=True)
        tk.Checkbutton(f1, text="Auto: po wczytaniu nowego zdjęcia opisz je i wygeneruj pierwszy obraz",
                       variable=self.auto_run, bg=BG, fg=FG, selectcolor="#2f5fb3", activebackground=BG,
                       activeforeground=FG, highlightthickness=0, bd=0, font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))

        # 2. prompt
        f2 = ttk.LabelFrame(left, text=" 2. Prompt (angielski) - edytuj swobodnie ", padding=6)
        f2.pack(fill="both", expand=True, pady=(8, 0))
        pf = ttk.Frame(f2)
        pf.pack(fill="both", expand=True)
        psb = ttk.Scrollbar(pf, orient="vertical")
        psb.pack(side="right", fill="y")
        self.prompt = tk.Text(pf, height=6, width=64, wrap="word", font=("Segoe UI", 10), undo=True,
                              yscrollcommand=psb.set)
        psb.config(command=self.prompt.yview)
        self.prompt.pack(side="left", fill="both", expand=True)
        row = ttk.Frame(f2)
        row.pack(fill="x", pady=(4, 0))
        ttk.Button(row, text="Powiększ edytor (Ctrl+E)", command=self.open_big_editor).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="Wczytaj…", command=self.load_prompt).pack(side="left")
        ttk.Button(row, text="Zapisz…", command=self.save_prompt).pack(side="left", padx=4)
        ttk.Button(row, text="Wyczyść", command=lambda: self.set_prompt("")).pack(side="left")
        self.btn_pl = ttk.Button(row, text="Pokaż polskie tłumaczenie", command=self.show_polish)
        self.btn_pl.pack(side="left", padx=(4, 0))

        # 3. polecenie po polsku
        f3 = ttk.LabelFrame(left, text=" 3. Polecenie po polsku (pomysł albo zmiana promptu) ", padding=6)
        f3.pack(fill="x", expand=False, pady=(8, 0))
        pf3 = ttk.Frame(f3)
        pf3.pack(fill="x", expand=False)
        psb3 = ttk.Scrollbar(pf3, orient="vertical")
        psb3.pack(side="right", fill="y")
        self.pl = tk.Text(pf3, height=7, width=64, wrap="word", font=("Segoe UI", 10), undo=True,
                          yscrollcommand=psb3.set)
        psb3.config(command=self.pl.yview)
        self.pl.pack(side="left", fill="both", expand=True)
        row = ttk.Frame(f3)
        row.pack(fill="x", pady=(4, 0))
        self.btn_idea = ttk.Button(row, text="Pomysł → nowy prompt", command=self.do_idea)
        self.btn_idea.pack(side="left")
        self.btn_merge = ttk.Button(row, text="Zastosuj zmianę do promptu", command=self.do_merge)
        self.btn_merge.pack(side="left", padx=4)
        ttk.Button(row, text="Historia zmian", command=self.open_history).pack(side="right")
        self.auto_gen = tk.BooleanVar(value=True)
        tk.Checkbutton(f3, text="Auto: po zastosowaniu zmiany od razu generuj nowy obraz (Enter = zastosuj zmianę do promptu, Shift+Enter = nowa linia)",
                       variable=self.auto_gen, bg=BG, fg=FG, selectcolor="#2f5fb3", activebackground=BG,
                       activeforeground=FG, highlightthickness=0, bd=0, font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))
        self.pl.bind("<Return>", self._pl_enter)
        self.pl.bind("<Shift-Return>", lambda e: None)

        # 4. generowanie
        f4 = ttk.LabelFrame(left, text=" 4. Generowanie ", padding=6)
        f4.pack(fill="x", pady=(8, 0))
        g = ttk.Frame(f4)
        g.pack(fill="x")
        ttk.Label(g, text="Model obrazu").grid(row=0, column=0, sticky="w")
        self.model_var = tk.StringVar(value="zimage")
        self.model_combo = ttk.Combobox(g, textvariable=self.model_var, values=["zimage"], width=10, state="readonly")
        self.model_combo.grid(row=0, column=1, padx=4)
        self.model_combo.bind("<MouseWheel>", lambda e: "break")  # kolko myszy nie zmienia modelu przy przewijaniu
        ttk.Label(g, text="Ile obrazów").grid(row=0, column=2, padx=(10, 0))
        self.n_var = tk.IntVar(value=1)
        n_spin = ttk.Spinbox(g, from_=1, to=8, textvariable=self.n_var, width=4)
        n_spin.grid(row=0, column=3, padx=4)
        n_spin.bind("<MouseWheel>", lambda e: "break")
        ttk.Label(g, text="Seed").grid(row=0, column=4, padx=(10, 0))
        self.seed_var = tk.StringVar(value="")
        ttk.Entry(g, textvariable=self.seed_var, width=12).grid(row=0, column=5, padx=4)
        self.keep_seed = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Zachowaj seed", variable=self.keep_seed).grid(row=1, column=6, sticky="w")
        ttk.Label(g, text="(puste = losowy)", foreground="#777").grid(row=0, column=6)
        ttk.Label(g, text="Model językowy").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.llm_var = tk.StringVar(value=G.CFG["lmstudio"].get("model", ""))
        self.llm_combo = ttk.Combobox(g, textvariable=self.llm_var, values=[], width=34)
        self.llm_combo.grid(row=1, column=1, columnspan=5, sticky="w", padx=4, pady=(6, 0))
        self.llm_combo.bind("<MouseWheel>", lambda e: "break")
        ttk.Label(g, text="Rozmiar obrazu").grid(row=2, column=0, sticky="w", pady=(6, 0))
        gw, gh = G.CFG["generation"]["width"], G.CFG["generation"]["height"]
        self.size_var = tk.StringVar(value=f"{gw} x {gh}")
        self.size_combo = ttk.Combobox(g, textvariable=self.size_var, width=14, values=SIZE_PRESETS)
        self.size_combo.grid(row=2, column=1, sticky="w", padx=4, pady=(6, 0))
        self.size_combo.bind("<MouseWheel>", lambda e: "break")
        ttk.Label(g, text="(wybierz albo wpisz własny, np. 1536 x 1024; ok. 1 mln pikseli = najszybciej)",
                  foreground="#777").grid(row=2, column=2, columnspan=5, sticky="w", padx=(10, 0), pady=(6, 0))
        # --- ustawienia znane z ComfyUI ---
        def spin(parent, var, lo, hi, step, width=6):
            sp = ttk.Spinbox(parent, from_=lo, to=hi, increment=step, textvariable=var, width=width)
            sp.bind("<MouseWheel>", lambda e: "break")
            return sp

        self.steps_var = tk.StringVar()
        self.cfg_var = tk.StringVar()
        self.shift_var = tk.StringVar()
        self.sampler_var = tk.StringVar()
        self.sched_var = tk.StringVar()
        self.up_var = tk.StringVar(value="brak")
        ttk.Label(g, text="Kroki").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.steps_spin = spin(g, self.steps_var, 1, 150, 1)
        self.steps_spin.grid(row=3, column=1, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(g, text="CFG").grid(row=3, column=2, padx=(10, 0), pady=(6, 0))
        spin(g, self.cfg_var, 0, 30, 0.5).grid(row=3, column=3, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(g, text="Shift").grid(row=3, column=4, padx=(10, 0), pady=(6, 0))
        self.shift_spin = spin(g, self.shift_var, 0, 10, 0.5)
        self.shift_spin.grid(row=3, column=5, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(g, text="Sampler").grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.sampler_combo = ttk.Combobox(g, textvariable=self.sampler_var, values=SAMPLERS, width=14)
        self.sampler_combo.grid(row=4, column=1, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(g, text="Scheduler").grid(row=4, column=2, padx=(10, 0), pady=(6, 0))
        self.sched_combo = ttk.Combobox(g, textvariable=self.sched_var, values=SCHEDULERS, width=10)
        self.sched_combo.grid(row=4, column=3, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(g, text="Powiększ").grid(row=4, column=4, padx=(10, 0), pady=(6, 0))
        up = ttk.Combobox(g, textvariable=self.up_var, values=["brak", "x1.25", "x1.5", "x2"], width=7, state="readonly")
        up.grid(row=4, column=5, sticky="w", padx=4, pady=(6, 0))
        for w_ in (self.sampler_combo, self.sched_combo, up):
            w_.bind("<MouseWheel>", lambda e: "break")
        self.i2i_var = tk.BooleanVar(value=False)
        self.den_var = tk.DoubleVar(value=0.6)
        tk.Checkbutton(g, text="Zdjęcie z sekcji 1 jako baza (img2img)", variable=self.i2i_var, bg=BG, fg=FG,
                       selectcolor="#2f5fb3", activebackground=BG, activeforeground=FG, highlightthickness=0, bd=0,
                       font=("Segoe UI", 9)).grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(g, text="Siła zmian").grid(row=5, column=3, sticky="e", pady=(6, 0))
        self.den_scale = ttk.Scale(g, from_=0.1, to=1.0, variable=self.den_var, orient="horizontal", length=110)
        self.den_scale.grid(row=5, column=4, columnspan=2, sticky="w", padx=4, pady=(6, 0))
        self.den_lbl = ttk.Label(g, text="0.60", width=5)
        self.den_lbl.grid(row=5, column=6, sticky="w", pady=(6, 0))
        self.den_var.trace_add("write", lambda *a: self.den_lbl.config(text=f"{self.den_var.get():.2f}"))
        self.reference_preset = tk.StringVar(value="Rekonstrukcja")
        ttk.Label(g, text="Tryb referencji").grid(row=7, column=0, sticky="w", pady=(6, 0))
        ref_modes = ttk.Combobox(g, textvariable=self.reference_preset, values=("Rekonstrukcja", "Edycja", "Edycja instrukcyjna", "Inspiracja", "Ręczny"), state="readonly", width=20)
        ref_modes.grid(row=7, column=1, columnspan=2, sticky="w", padx=4, pady=(6, 0))
        ref_modes.bind("<<ComboboxSelected>>", lambda e: self._reference_mode_changed())
        ref_modes.bind("<MouseWheel>", lambda e: "break")
        self.mask_label = tk.StringVar(value="Obszar: caly obraz")
        ttk.Button(g, textvariable=self.mask_label, command=self.pick_region).grid(row=7, column=3, columnspan=4, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(g, text="Negatyw").grid(row=6, column=0, sticky="nw", pady=(6, 0))
        self.neg_text = tk.Text(g, height=2, width=60, wrap="word", font=("Segoe UI", 9), undo=True)
        self.neg_text.grid(row=6, column=1, columnspan=6, sticky="ew", padx=4, pady=(6, 0))
        self.neg_text.insert("1.0", G.CFG.get("negative_prompt", ""))
        self.model_var.trace_add("write", lambda *a: self._model_defaults())
        self._model_defaults()
        self.auto_tr = tk.BooleanVar(value=True)
        tk.Checkbutton(f4, text="Tłumacz prompt na angielski przed generowaniem (gdy jest po polsku)",
                       variable=self.auto_tr, bg=BG, fg=FG, selectcolor="#2f5fb3", activebackground=BG,
                       activeforeground=FG, highlightthickness=0, bd=0, font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))
        self.btn_gen = ttk.Button(f4, text="GENERUJ  ▶", command=self.do_generate, style="Accent.TButton")
        self.btn_gen.pack(fill="x", pady=(8, 0), ipady=6)
        self.gen_hint = ttk.Label(f4, text="", foreground="#e67e22")
        self.gen_hint.pack(anchor="w", pady=(3, 0))
        self.progress = ttk.Progressbar(f4, mode="indeterminate")
        self.progress.pack(fill="x", pady=(6, 0))
        self.stage_var = tk.StringVar(value="")
        ttk.Label(f4, textvariable=self.stage_var, foreground="#c9d1d9", wraplength=500).pack(anchor="w", pady=(4, 0))

        # prawa strona: wynik
        head = ttk.Frame(right)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1, uniform="h")
        head.columnconfigure(2, weight=1, uniform="h")
        ttk.Label(head, text="Wynik", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w")
        nav = ttk.Frame(head)  # nawigacja po wynikach: wysrodkowana nad obrazem
        nav.grid(row=0, column=1)
        ttk.Button(nav, text="◀", width=3, command=lambda: self.nav(-1)).pack(side="left")
        self.res_info = ttk.Label(nav, text="—", width=46, anchor="center")
        self.res_info.pack(side="left", padx=6)
        ttk.Button(nav, text="▶", width=3, command=lambda: self.nav(1)).pack(side="left")
        self.stealth = tk.BooleanVar(value=False)  # tryb dyskretny: domyslnie wylaczony
        self._peek = False
        sf = ttk.Frame(head)
        sf.grid(row=0, column=2, sticky="e")
        # sam kwadracik (bez opisu): ciemny gdy wylaczony, czerwony gdy wlaczony
        self._sq_img = tk.PhotoImage(width=26, height=26)
        self.cb_stealth = tk.Checkbutton(sf, image=self._sq_img, variable=self.stealth, command=self._apply_veil,
                                         indicatoron=False, bg="#2b2b2b", selectcolor="#e53935",
                                         activebackground="#555555", highlightthickness=1,
                                         highlightbackground="#8a8a8a", highlightcolor="#8a8a8a",
                                         bd=0, cursor="hand2")
        self.cb_stealth.pack(side="left")
        self.btn_peek = ttk.Button(sf, text="Pokaż")
        self._peek_shown = False
        self.btn_peek.bind("<ButtonPress-1>", self._peek_on)
        self.btn_peek.bind("<ButtonRelease-1>", self._peek_off)
        # utrata fokusu okna (alt-tab) = natychmiast ukryj
        self.bind("<FocusOut>", lambda e: self.after(60, self._focus_lost))
        self.zoom_var = tk.StringVar(value="")
        self.viewer = ImageViewer(right, "Tu pojawi się wygenerowany obraz", self._on_zoom)
        self.viewer.grid(row=1, column=0, sticky="nsew", pady=4)
        acts = ttk.Frame(right)
        acts.grid(row=2, column=0, sticky="ew")
        ttk.Button(acts, text="Przywroc ustawienia", command=self.restore_result_settings).pack(side="left")
        ttk.Button(acts, text="Uzyj jako bazy", command=self.use_result_as_input).pack(side="left", padx=4)
        ttk.Button(acts, text="Edytuj wzorzec (ten sam seed)", command=self.edit_same_seed).pack(side="left")
        ttk.Button(acts, text="Folder output", command=lambda: os.startfile(DATA / "output")).pack(side="right")
        ttk.Button(acts, text="Zapisz jako…", command=self.save_result).pack(side="right", padx=(4, 0))
        ttk.Button(acts, text="Usuń ten obraz", command=self.delete_result).pack(side="right", padx=4)

        zr = ttk.Frame(right)
        zr.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        ttk.Button(zr, text="Dopasuj do okna", command=lambda: self.viewer.fit()).pack(side="left")
        ttk.Button(zr, text="100%", width=6, command=lambda: self.viewer.actual()).pack(side="left", padx=4)
        ttk.Button(zr, text="＋", width=3, command=lambda: self.viewer.zoom_to(self.viewer.scale * 1.25)).pack(side="left")
        ttk.Button(zr, text="－", width=3, command=lambda: self.viewer.zoom_to(self.viewer.scale / 1.25)).pack(side="left", padx=4)
        ttk.Label(zr, textvariable=self.zoom_var, width=22).pack(side="left", padx=6)

        # pasek stanu
        bar = ttk.Frame(self, padding=(8, 2))
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.lbl_ready = tk.Label(bar, text="● Sprawdzam usługi…", fg="#e67e22", font=("Segoe UI", 10, "bold"))
        self.lbl_ready.pack(side="left", padx=(0, 16))
        self.lbl_comfy = tk.Label(bar, text="● ComfyUI", fg="#c0392b")
        self.lbl_comfy.pack(side="left")
        ttk.Button(bar, text="Start", width=6, command=self.start_comfy).pack(side="left", padx=(2, 12))
        self.lbl_lm = tk.Label(bar, text="● LM Studio", fg="#c0392b")
        self.lbl_lm.pack(side="left")
        ttk.Button(bar, text="Start", width=6, command=self.start_lm).pack(side="left", padx=(2, 12))
        self.backend_var = tk.StringVar(value=G.default_backend())
        ttk.Label(bar, text="Transport:").pack(side="left", padx=(0, 2))
        backend_combo = ttk.Combobox(bar, textvariable=self.backend_var, values=("mcp", "api"), state="readonly", width=5)
        backend_combo.pack(side="left", padx=(0, 8))
        backend_combo.bind("<MouseWheel>", lambda e: "break")
        self.status_var = tk.StringVar(value="Gotowe.")
        ttk.Label(bar, textvariable=self.status_var).pack(side="left", padx=10)
        self.btn_quit = ttk.Button(bar, text="Zako\u0144cz prac\u0119", command=self.quit_all)
        self.btn_quit.pack(side="right", padx=(8, 0))
        self.bind("<Control-Shift-V>", lambda e: self.paste_image())
        self.bind("<Control-s>", lambda e: self.save_result())

    # ---------- pomocnicze ----------
    def status(self, text):
        self.status_var.set(text)

    def _on_exc(self, exc, val, tb):
        messagebox.showerror("Błąd programu", f"{exc.__name__}: {val}")

    def get_prompt(self):
        return self.prompt.get("1.0", "end").strip()

    def set_prompt(self, text):
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", text)

    def set_pl(self, text):
        self.pl.delete("1.0", "end")
        self.pl.insert("1.0", text)

    def get_pl(self):
        return self.pl.get("1.0", "end").strip()

    def _show(self, label, path, w, h):
        try:
            img = Image.open(path)
            img.thumbnail((max(w, 50), max(h, 50)))
            photo = ImageTk.PhotoImage(img)
        except Exception as e:
            label.config(image="", text=f"Nie można otworzyć: {e}")
            return
        label.config(image=photo, text="")
        self._refs[label] = photo

    # ---------- tryb dyskretny ----------
    def _stealth_on(self):
        st = getattr(self, "stealth", None)
        return bool(st is not None and st.get())

    def _sync_peek_btn(self):
        """Przycisk 'Pokaż' widoczny tylko w trybie dyskretnym i tylko gdy wynik jest gotowy."""
        v = getattr(self, "viewer", None)
        want = bool(self._stealth_on() and v is not None and v.img is not None)
        if want and not self._peek_shown:
            self.btn_peek.pack(side="left", padx=(8, 0))
            self._peek_shown = True
        elif not want and self._peek_shown:
            self.btn_peek.pack_forget()
            self._peek_shown = False
            if getattr(self, "_peek", False):
                self._peek = False
                self._apply_veil()

    def _veiled(self):
        st = getattr(self, "stealth", None)
        return bool(st is not None and st.get() and not getattr(self, "_peek", False))

    def _apply_veil(self):
        on = bool(self.stealth.get())
        self.cb_stealth.config(activebackground="#ff5a55" if on else "#555555")
        self._sync_peek_btn()
        txt_col = "#4f525a" if on else FG  # tlo pol to ENTRY (#383a40): prawie niewidoczny tekst
        for w in (self.prompt, self.pl):
            w.config(fg=txt_col, insertbackground=txt_col)
        v = self._veiled()
        self.viewer.veil = "" if v else None
        self.viewer.redraw()
        self._refresh_input_thumb()
        try:
            if self._hist_alive():
                self._hist_show()
        except Exception:
            pass

    def _refresh_input_thumb(self):
        if not self.input_path:
            return
        if self._veiled():
            self.in_label.config(image="", text="")
            self._refs.pop(self.in_label, None)
        else:
            self._show(self.in_label, self.input_path, 510, 220)

    def _peek_on(self, _e=None):
        self._peek = True
        self._apply_veil()

    def _peek_off(self, _e=None):
        if self._peek:
            self._peek = False
            self._apply_veil()

    def _focus_lost(self):
        if not getattr(self, "_peek", False):
            return  # nic do ukrywania - nie dotykaj fokusu (lista rozwijana Combobox ma okno nieznane dla Pythona)
        try:
            name = str(self.tk.call("focus", "-displayof", str(self)))  # nazwa okna jako tekst, bez nametowidget
        except Exception:
            name = ""
        if not name or name == "none":
            self._peek_off()

    # ---------- zdjecie wejsciowe ----------
    def _reference_mode_changed(self):
        if self.reference_preset.get() != "Edycja instrukcyjna":
            self._set_edit_region(None)
        self._qwen_instruction_ready = False
        self._apply_reference_preset()

    def _apply_reference_preset(self):
        mode = self.reference_preset.get()
        native = mode == "Edycja instrukcyjna"
        self.den_scale.state(["disabled"] if native else ["!disabled"])
        if native:
            if not self.input_path:
                self.status("Wybierz zdjęcie, a następnie wpisz instrukcję edycji w sekcji 3.")
                return False
            if "qwenimg" not in self.model_combo.cget("values"):
                self.status("Qwen-Image 2.1 niedostępny. Poczekaj na wykrycie modeli przez ComfyUI.")
                return False
            try:
                with Image.open(self.input_path) as im:
                    w, h = (round(v / 32) * 32 for v in im.size)
                if min(w, h) < 512 or max(w, h) > 2560:
                    raise ValueError("Edycja instrukcyjna: rozmiar referencji powinien wynosić 512–2560 px.")
            except (OSError, ValueError) as e:
                self.status(str(e)); return False
            self.model_var.set("qwenimg")
            self.i2i_var.set(True)
            self.size_var.set(f"{w} x {h}")
            self.up_var.set("brak")
            self.status("Qwen: wpisz konkretną zmianę w sekcji 3. Suwak siły zmian nie dotyczy tej edycji.")
            return True
        if not self.input_path or mode == "Ręczny":
            return True
        if mode == "Inspiracja":
            self.i2i_var.set(False)
            return True
        if self.model_var.get() == "qwenimg":
            if "zimage" not in self.model_combo.cget("values"):
                self.status("Brak zgodnego modelu img2img.")
                return False
            self.model_var.set("zimage")
        try:
            with Image.open(self.input_path) as im:
                w, h = reference_size(*im.size)
        except (OSError, ValueError) as e:
            self.status(str(e))
            return False
        self.i2i_var.set(True)
        self.size_var.set(f"{w} x {h}")
        strength = 0.10 if mode == "Rekonstrukcja" else 0.40
        self.den_var.set(strength)
        self.up_var.set("brak")
        self.status(f"{mode}: baza img2img, {w} x {h}, siła zmian {strength:.2f}")
        return True

    def _set_edit_region(self, region):
        self._edit_region = normalize_region(region) if region is not None else None
        if hasattr(self, "mask_label"):
            r = self._edit_region
            self.mask_label.set(f"Obszar: {r['width']} x {r['height']}" if r else "Obszar: caly obraz")

    def pick_region(self):
        if not self.input_path or self.reference_preset.get() != "Edycja instrukcyjna":
            self.status("Wybierz obraz i tryb Edycja instrukcyjna (Qwen), aby zaznaczyc obszar.")
            return
        if self.busy or self.gen_busy:
            self.status("Poczekaj na zakonczenie zadania.")
            return
        try:
            self._set_edit_region(choose_region(self, self.input_path, self._edit_region))
        except (OSError, ValueError) as e:
            messagebox.showerror("Obszar edycji", str(e))

    def set_input(self, path, auto=True):
        self._set_edit_region(None)
        self.input_path = Path(path)
        self._refresh_input_thumb()
        self.status(f"Zdjęcie: {self.input_path.name}")
        if auto:
            self._qwen_instruction_ready = False
            if self._apply_reference_preset() and self.reference_preset.get() != "Edycja instrukcyjna":
                self.after(150, self._maybe_auto)

    def clear_input(self):
        self._set_edit_region(None)
        self.input_path = None
        self._qwen_instruction_ready = False
        self.i2i_var.set(False)
        self.in_label.config(image="", text="Brak zdjęcia")
        self._refs.pop(self.in_label, None)

    def pick_image(self):
        d = DATA / "wejscie"
        d.mkdir(exist_ok=True)
        p = filedialog.askopenfilename(initialdir=d, filetypes=IMG_TYPES)
        if p:
            self.set_input(p)

    def paste_image(self):
        clip = ImageGrab.grabclipboard()
        if isinstance(clip, Image.Image):
            d = DATA / "wejscie"
            d.mkdir(exist_ok=True)
            p = d / f"schowek_{time.strftime('%Y%m%d_%H%M%S')}.png"
            clip.convert("RGB").save(p)
            self.set_input(p)
        elif isinstance(clip, list) and clip:
            self.set_input(clip[0])
        else:
            messagebox.showinfo("Schowek", "W schowku nie ma obrazu.")

    def _on_drop(self, event):
        files = self.tk.splitlist(event.data)
        if files:
            self.set_input(files[0])

    # ---------- prompt: plik ----------
    def load_prompt(self):
        d = DATA / "prompty"
        d.mkdir(exist_ok=True)
        p = filedialog.askopenfilename(initialdir=d, filetypes=[("Tekst", "*.txt"), ("Wszystkie", "*.*")])
        if p:
            raw = Path(p).read_text(encoding="utf-8")
            if raw.startswith("KOD: "):  # plik z prompty\KOD.txt: bez naglowka, z odzyskaniem kodu
                d = H.parse_prompt_text(raw)
                self.set_prompt(d["text"])
                self.cur_code, self.cur_text = d["code"], d["text"]
            else:
                self.set_prompt(raw.strip())

    def save_prompt(self):
        d = DATA / "prompty"
        d.mkdir(exist_ok=True)
        p = filedialog.asksaveasfilename(initialdir=d, defaultextension=".txt", filetypes=[("Tekst", "*.txt")])
        if p:
            Path(p).write_text(self.get_prompt(), encoding="utf-8")
            self.status(f"Zapisano: {Path(p).name}")

    # ---------- praca w tle ----------
    def bg(self, label, fn, done=None, lane="main"):
        gen = lane == "gen"
        if gen and self.gen_busy:
            self.status("Poczekaj - poprzedni obraz jeszcze się generuje.")
            return
        if not gen and self.busy:
            self.status("Poczekaj - poprzednia operacja jeszcze trwa.")
            return
        if gen:
            self.gen_busy = True
            self._gen_done = done
            self._gen_t0 = time.time()
            self._gen_stage = label
            self._set_indeterminate()
        else:
            self.busy = True
            self._done = done
            self._t0 = time.time()
            self._stage = label
            if not self.gen_busy:  # pasek postepu nalezy do generowania, jesli trwa
                self._set_indeterminate()
        self.status(label)
        pre = "g" if gen else ""

        def work():
            try:
                res = fn()
            except SystemExit as e:
                self.q.put((pre + "error", str(e.code) if e.code else "Przerwano."))
            except Exception as e:
                self.q.put((pre + "error", f"{type(e).__name__}: {e}"))
            else:
                self.q.put((pre + "ok", res))
            finally:
                self.q.put((pre + "idle", None))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "status":
                    self.status(val)
                elif kind == "stage":
                    self._on_stage(val)
                elif kind == "quit":
                    try:
                        self.progress.stop()
                    except Exception:
                        pass
                    self.destroy()
                    return
                elif kind == "prompt":
                    self.set_prompt(val)
                elif kind == "description":
                    positive, negative = val
                    self.set_prompt(positive)
                    self.neg_text.delete("1.0", "end")
                    self.neg_text.insert("1.0", negative)
                elif kind == "gen_translation":
                    code, parent, original, translated = val
                    self.history.append({"code": code, "time": time.strftime("%H:%M:%S"),
                                         "kind": "tlumaczenie", "command": original, "text": translated,
                                         "parent": parent, "source": "", "images": []})
                    if self.cur_code == parent and self.get_prompt() == original:
                        self.cur_code, self.cur_text = code, translated
                        self.set_prompt(translated)
                    self._hist_refresh()
                elif kind == "attach":
                    self._attach_image(*val)
                elif kind == "pl":
                    self.set_pl(val)
                elif kind == "result":
                    self.add_result(val)
                elif kind == "ok":
                    if self._done:
                        self._done(val)
                elif kind == "error":
                    self._pipe = None
                    self.status("Błąd.")
                    messagebox.showerror("Błąd", val)
                elif kind == "idle":
                    self.busy = False
                    self._reset_bar()
                elif kind == "gstage":
                    self._on_gstage(val)
                elif kind == "gok":
                    if self._gen_done:
                        self._gen_done(val)
                elif kind == "gerror":
                    self._pipe = None
                    self._gen_pending = False
                    self.status("Błąd.")
                    messagebox.showerror("Błąd", val)
                elif kind == "gidle":
                    self.gen_busy = False
                    self._reset_bar(gen=True)
                    if self._gen_pending:
                        fn, done = self._gen_pending
                        self._gen_pending = False
                        self.bg("Start zakolejkowanego generowania", fn, done, lane="gen")
                elif kind == "hist":
                    self._hist_refresh()
                elif kind == "svc":
                    self._apply_services(val)
                elif kind == "ready":
                    self._set_ready(*val)
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _use_llm(self):
        name = self.llm_var.get().strip()
        if name:
            os.environ["LLM_MODEL"] = name
        else:
            os.environ.pop("LLM_MODEL", None)

    # ---------- pasek postepu ----------
    def _set_indeterminate(self):
        if str(self.progress["mode"]) != "indeterminate":
            self.progress.stop()
            self.progress.config(mode="indeterminate", value=0)
        self.progress.start(12)

    def _set_determinate(self, pct):
        if str(self.progress["mode"]) != "determinate":
            self.progress.stop()
            self.progress.config(mode="determinate")
        self.progress["value"] = max(0, min(100, pct))

    def _reset_bar(self, gen=False):
        if gen:
            t0, self._gen_t0 = self._gen_t0, None
        else:
            t0, self._t0 = self._t0, None
        if self.gen_busy:      # pasek nalezy do generowania, ktore jeszcze trwa
            return
        if self.busy:          # generowanie sie skonczylo, a tor LLM jeszcze pracuje
            self._set_indeterminate()
            return
        self.progress.stop()
        self.progress.config(mode="determinate", value=0)
        if t0:
            self.stage_var.set(f"Zakończono · łącznie {int(time.time() - t0)} s")

    def _on_stage(self, val):
        text, pct = val
        if self.gen_busy and not self.busy:  # etap uslugi (ComfyUI/LM Studio) uruchamiany z toru generowania
            return self._on_gstage(val)
        self._stage = text
        if self.gen_busy:
            return
        if pct is None:
            self._set_indeterminate()
        else:
            self._set_determinate(pct)

    def _on_gstage(self, val):
        text, pct = val
        self._gen_stage = text
        if pct is None:
            self._set_indeterminate()
        else:
            self._set_determinate(pct)

    def _gen_blocker(self):
        """Powod, dla ktorego GENERUJ nie moze teraz ruszyc (None = mozna generowac)."""
        if self.gen_busy:
            return "Trwa generowanie obrazu - w tym czasie możesz już zmieniać prompt (pola 2 i 3)."
        if self.busy:
            return "Trwa inna operacja - GENERUJ będzie aktywny po jej zakończeniu."
        if self._booting:
            return "Uruchamiam usługi (ComfyUI / LM Studio) - poczekaj na zielony stan GOTOWY."
        if self.reference_preset.get() == "Edycja instrukcyjna":
            if not self.input_path or not self._qwen_instruction_ready:
                return "Qwen: wybierz zdjęcie, wpisz zmianę w sekcji 3 i zastosuj ją."
            if self.model_var.get() != "qwenimg" or not self.i2i_var.get():
                return "Edycja instrukcyjna wymaga Qwen-Image 2.1 oraz zdjęcia bazowego."
        if not self.get_prompt().strip():
            return ("Brak promptu: wpisz polecenie po polsku w polu 3 i naciśnij Enter, "
                    "albo wczytaj zdjęcie lub prompt.")
        if not parse_size(self.size_var.get()):
            return "Zły rozmiar obrazu - wpisz np. 1536 x 1024."
        if self.i2i_var.get() and not self.input_path:
            return "Zaznaczono img2img, ale w sekcji 1 nie ma zdjęcia."
        return None

    def _refresh_gen_btn(self):
        why = self._gen_blocker()
        self.btn_gen.state(["disabled"] if why else ["!disabled"])
        self.gen_hint.config(text=why or "")

    def _tick(self):
        self._refresh_gen_btn()
        self._sync_peek_btn()
        now = time.time()
        main = gen = None
        if self.busy and self._t0:
            pre = f"Etap {self._pipe[0]}/{self._pipe[1]}: " if self._pipe else ""
            main = f"{pre}{self._stage} · {int(now - self._t0)} s"
        if self.gen_busy and self._gen_t0:
            pre = f"Etap {self._pipe[0]}/{self._pipe[1]}: " if (self._pipe and not self.busy) else ""
            gen = f"{pre}{self._gen_stage} · {int(now - self._gen_t0)} s"
        if gen or main:
            self.stage_var.set(gen or main)  # pasek postepu pokazuje generowanie, jesli trwa
            self.status_var.set("⏳ " + (gen if not main else (main if not gen else f"{gen}   |   LLM: {main}")))
        self.after(500, self._tick)

    def _auto_generate(self):
        self._pipe = (2, 2)
        self.do_generate()

    # ---------- akcje LLM ----------
    def do_describe(self, auto_generate=False):
        if not self.input_path:
            messagebox.showinfo("Zdjęcie", "Najpierw dodaj zdjęcie (przeciągnij, wybierz lub wklej).")
            return
        path = self.input_path
        self._pipe = (1, 2) if auto_generate else None

        self._use_llm()

        def fn():
            self.ensure_services(lm=True)
            self.q.put(("stage", ("Model wizji opisuje zdjęcie (adaptacyjna dlugosc opisu)", None)))
            desc, negative = G.describe_image(path, detailed=True, return_blocks=True)
            self._reg_prompt(desc, "opis zdjęcia", source=path, parent="")
            self.q.put(("description", (desc, negative)))  # opis angielski od razu w polu 2
            return desc

        def done(d):
            self.status("Opis bazowy gotowy w polu 2 - edytuj go lub generuj. Polskie tłumaczenie: przycisk 'Pokaż polskie tłumaczenie'.")
            if auto_generate:
                self.status("Opis gotowy - automatycznie generuję obraz...")
                self._auto_generate()

        self.bg("Model wizji opisuje zdjęcie", fn, done)

    def do_idea(self):
        idea = self.get_pl()
        if not idea:
            messagebox.showinfo("Pomysł", "Wpisz pomysł po polsku w polu 3.")
            return
        self._use_llm()
        fam = self.model_var.get()
        self._pipe = (1, 2) if self.auto_gen.get() else None
        self.bg("Model językowy pisze prompt…", lambda: (self.ensure_services(lm=True), G.expand_prompt(idea, fam))[1],
                lambda d: self._prompt_changed(d, "Prompt gotowy.", "pomysł", idea))

    def do_merge(self):
        base, change = self.get_prompt(), self.get_pl()
        self._sync_manual()
        if not change:
            messagebox.showinfo("Zmiana", "Wpisz po polsku, co zmienić (pole 3).")
            return
        if self.reference_preset.get() == "Edycja instrukcyjna":
            if self.busy or self.gen_busy:
                self.status("Poczekaj na zakończenie bieżącej operacji.")
                return
            if not self._apply_reference_preset():
                return
            self.set_prompt(change)
            self._reg_prompt(change, "edycja instrukcyjna", command=change, source=self.input_path)
            self.set_pl("")
            self._qwen_instruction_ready = True
            if self.auto_gen.get():
                self._auto_generate()
            else:
                self.status("Instrukcja gotowa. Kliknij GENERUJ.")
            return
        if not base:
            if self.input_path and not self.busy:
                return self._describe_then_merge(change)
            return self.do_idea()
        self._use_llm()
        self._pipe = (1, 2) if self.auto_gen.get() else None
        self.bg("Model językowy stosuje zmianę…", lambda: (self.ensure_services(lm=True), G.merge_prompt(base, change))[1],
                lambda d: self._prompt_changed(d, "Prompt zaktualizowany.", "zmiana", change))

    def _describe_then_merge(self, change):
        """Pole 2 puste, a zdjecie wczytane: opisz zdjecie, a potem zastosuj do opisu polecenie z pola 3."""
        path = self.input_path
        total = 3 if self.auto_gen.get() else 2
        self._use_llm()
        self._pipe = (1, total)

        def fn():
            self.ensure_services(lm=True)
            self.q.put(("stage", ("Model wizji opisuje zdjęcie (adaptacyjna dlugosc opisu)", None)))
            desc, negative = G.describe_image(path, detailed=True, return_blocks=True)
            self._reg_prompt(desc, "opis zdjęcia", source=str(path), parent="")
            self.q.put(("description", (desc, negative)))
            self._pipe = (2, total)
            self.q.put(("stage", ("Model językowy stosuje zmianę…", None)))
            return G.merge_prompt(desc, change)

        self.bg("Model wizji opisuje zdjęcie", fn,
                lambda d: self._prompt_changed(d, "Prompt zaktualizowany.", "zmiana", change))

    def do_translate(self):
        text = self.get_prompt()
        if not text:
            messagebox.showinfo("Tłumaczenie", "Pole promptu jest puste - wpisz tekst po polsku.")
            return
        self._use_llm()
        self.bg("Tłumaczę na angielski…", lambda: (self.ensure_services(lm=True), G.translate_prompt(text))[1],
                lambda d: (self.set_prompt(d), self.status("Przetłumaczone - sprawdź i generuj.")))

    def _make_handler(self, i, n):
        st = {"t1": None, "v1": 0}

        def ev(kind, v, m, cls):
            band, txt = None, None
            if kind == "start":
                band, txt = 2, "ComfyUI rozpoczął pracę…"
            elif kind == "cached":
                band, txt = 20, "Modele już w pamięci - pomijam wczytywanie"
            elif kind == "node":
                if cls in LOAD_NODES:
                    band, txt = 8, "Wczytuję modele do pamięci (pierwszy raz trwa dłużej)…"
                elif cls in ENC_NODES:
                    band, txt = 22, "Koduję prompt…"
                elif cls in SAMP_NODES:
                    band, txt = 25, "Rysuję obraz…"
                elif cls == "VAEDecode":
                    band, txt = 92, "Dekoduję obraz…"
                elif cls == "SaveImage":
                    band, txt = 97, "Zapisuję obraz…"
            elif kind == "mcp_stage":
                self.q.put(("gstage", (f"Obraz {i + 1}/{n}: {cls}", None)))
                return
            elif kind == "progress":
                band = 25 + 65 * v / max(m, 1)
                txt = f"Rysuję obraz: krok {v}/{m}"
                now = time.time()
                if st["t1"] is None or v <= st["v1"]:
                    st["t1"], st["v1"] = now, v
                else:
                    eta = (now - st["t1"]) / (v - st["v1"]) * (m - v)
                    txt += f" (jeszcze ok. {int(eta)} s)"
            if txt:
                self.q.put(("gstage", (f"Obraz {i + 1}/{n}: {txt}", (100 * i + band) / n)))

        return ev

    # ---------- generowanie ----------
    def do_generate(self):
        native_edit = self.reference_preset.get() == "Edycja instrukcyjna"
        if native_edit and (not self._qwen_instruction_ready or not self.input_path or self.model_var.get() != "qwenimg" or not self.i2i_var.get()):
            self.status("Qwen: najpierw zastosuj instrukcję z sekcji 3 do obrazu bazowego.")
            return
        pos = self.get_prompt()
        if not pos:
            self._pipe = None
            messagebox.showinfo("Prompt", "Prompt jest pusty.")
            return
        model = self.model_var.get()
        size = parse_size(self.size_var.get())
        if not size:
            self._pipe = None
            messagebox.showinfo("Rozmiar obrazu", "Wpisz rozmiar w formie 1536 x 1024 (szerokość x wysokość).")
            return
        gen = self._gen_settings(size)
        if model in ("zimage", "zimageh"):
            saved = self._restored_loras
            gen["loras"] = list(saved[1] if saved and saved[0] == model else G.CFG.get("loras", []))
        neg = self.neg_text.get("1.0", "end").strip()
        use_init = bool(self.i2i_var.get() and self.input_path)
        init_path = str(self.input_path) if use_init else None
        if use_init and model == "qwenimg" and not native_edit:
            self._pipe = None
            messagebox.showinfo("img2img", "Ten workflow Qwen-Image Turbo nie obsluguje obrazu bazowego.")
            return
        if native_edit:
            gen.update(reference_edit=True, reference_resolution=0)
            # Natywna edycja Qwen wykorzystuje faktyczny rozmiar referencji.
            try:
                with Image.open(init_path) as im:
                    source_size = im.size
                    size = tuple(round(v / 32) * 32 for v in source_size)
                if min(size) < 512 or max(size) > 2560:
                    raise ValueError("Rozmiar referencji poza zakresem 512–2560 px.")
            except (OSError, ValueError) as e:
                self.status(str(e)); return
            gen.update(width=size[0], height=size[1], upscale=1.0)
            if self._edit_region is not None:
                r = normalize_region(self._edit_region)
                if (r["source_width"], r["source_height"]) != source_size:
                    self.status("Maska nie pasuje do wymiarow zdjecia. Zaznacz obszar ponownie.")
                    return
                gen["edit_region"] = dict(r)
            neg = ""
        self.size_var.set(f"{size[0]} x {size[1]}")
        try:
            n = min(8, max(1, int(self.n_var.get())))
        except Exception:
            n = 1
        s = self.seed_var.get().strip()
        if s and (not s.isdigit() or int(s) > 2**64 - n):
            messagebox.showinfo("Seed", "Podaj poprawny seed lub pozostaw puste pole.")
            return
        seed0 = int(s) if s.isdigit() else random.randint(0, 2**32 - 1)
        if not s and self.keep_seed.get():
            self.seed_var.set(str(seed0))
        self._sync_manual()
        code0 = self.cur_code

        auto = self.auto_tr.get()
        self._use_llm()
        llm_model = self.llm_var.get().strip()
        backend = self.backend_var.get()  # freeze selection at submission time
        # v4: powiazanie edycji ze wzorcem (ustawia je przycisk "Edytuj wzorzec (ten sam seed)")
        ref_info = dict(self._edit_ref) if (native_edit and getattr(self, "_edit_ref", None)
                                            and str(self._edit_ref.get("image")) == str(init_path)) else None

        def fn():
            self.ensure_services(comfy=True, lm=bool(auto and needs_translation(pos)))
            text = pos
            code = code0
            if auto and needs_translation(pos):
                self.q.put(("gstage", ("Tłumaczę prompt na angielski…", None)))
                text = G.translate_prompt(pos, model=llm_model)
                code = H.save_prompt(DATA, text, "tlumaczenie", command=pos, parent=code0)
                self.q.put(("gen_translation", (code, code0, pos, text)))
            base = G.CFG["comfyui"]["url"].rstrip("/")
            if init_path:
                self.q.put(("gstage", ("Wgrywam zdjęcie bazowe do ComfyUI…", None)))
                gen["init_image"] = G.upload_image(init_path)
            outdir = DATA / "output"
            outdir.mkdir(exist_ok=True)
            for i in range(n):
                seed = seed0 + i
                self.q.put(("gstage", (f"Obraz {i + 1}/{n} (seed {seed}): wysyłam do ComfyUI…", 100 * i / n)))
                wf = G.BUILDERS[model](text, neg, seed, gen)
                imgs = G.run_comfy(wf, self._make_handler(i, n), backend=backend)
                for im in imgs:
                    qs = f"filename={im['filename']}&subfolder={im['subfolder']}&type={im['type']}"
                    data = G.http(f"{base}/view?{qs}")
                    p = G.save_generated_result(outdir, f"{code}_{model}_s{seed}", data,
                                                prompt=text, negative=neg, model=model, seed=seed,
                                                settings=gen, workflow=wf, source=init_path,
                                                llm_model=llm_model, execution=getattr(imgs, "execution", None),
                                                extra=({"reference": ref_info} if ref_info else None))
                    H.append_image(DATA, code, p.name, model, seed)
                    self.q.put(("attach", (code, str(p))))
                    self.q.put(("result", str(p)))
            return f"Gotowe: {n} obr."

        def done(r):
            self._pipe = None
            self.status(r)

        if self.gen_busy:
            self._gen_pending = (fn, done)
            self.status("Zapisano parametry najnowszego zadania w kolejce.")
        else:
            self.bg("Start generowania", fn, done, lane="gen")

    # ---------- wyniki ----------
    def add_result(self, path):
        self.results.append(path)
        self.res_idx = len(self.results) - 1
        self._show_result()

    def _show_result(self):
        if not self.results or self.res_idx < 0:
            return
        p = Path(self.results[self.res_idx])
        try:
            self.viewer.set_image(p)
        except Exception as e:
            self.status(f"Nie można otworzyć obrazu: {e}")
        self.res_info.config(text=f"{self.res_idx + 1}/{len(self.results)}  {p.name}")
        self._sync_peek_btn()

    def _on_zoom(self, scale, fit):
        if scale is None:
            self.zoom_var.set("")
        else:
            self.zoom_var.set(f"{scale * 100:.0f}%" + ("  (dopasowano)" if fit else ""))

    def nav(self, d):
        if self.results:
            self.res_idx = (self.res_idx + d) % len(self.results)
            self._show_result()

    def save_result(self):
        if not self.results:
            messagebox.showinfo("Zapisz", "Nie ma jeszcze wygenerowanego obrazu.")
            return
        src = Path(self.results[self.res_idx])
        start = Path.home() / "Pictures"
        p = filedialog.asksaveasfilename(
            initialdir=start if start.exists() else Path.home(), initialfile=src.name, defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg"), ("WebP", "*.webp")])
        if not p:
            return
        dst = Path(p)
        ext = dst.suffix.lower()
        if ext in (".jpg", ".jpeg"):
            Image.open(src).convert("RGB").save(dst, quality=95)
        elif ext == ".webp":
            Image.open(src).save(dst, quality=95)
        else:
            shutil.copyfile(src, dst)
        self.status(f"Zapisano: {dst}")

    def use_result_as_input(self):
        if self.results and self.restore_result_settings(for_edit=True):
            if self.model_var.get() == "qwenimg":
                self.set_input(self.results[self.res_idx], auto=False)
                self.reference_preset.set("Edycja instrukcyjna")
                self._reference_mode_changed()
                return
            self.set_input(self.results[self.res_idx], auto=False)
            self.i2i_var.set(True)
            self.status("Obraz jest baza img2img; zmien prompt i wybierz sile zmian.")

    def edit_same_seed(self):
        """v4: edycja instrukcyjna Qwen wzorca z jego seedem. Dziala dla obrazu z dowolnego modelu."""
        if not self.results or self.busy or self.gen_busy:
            self.status("Wybierz obraz wzorcowy i poczekaj na zakonczenie operacji.")
            return
        p = Path(self.results[self.res_idx])
        try:
            side = p.with_suffix(".json")
            if side.exists():
                meta = json.loads(side.read_text(encoding="utf-8"))
                if meta.get("schema") != 1:
                    raise ValueError("Nieznana wersja metadanych.")
            else:
                match = re.search(r"_(zimageh|zimage|qwenimg|chroma|sdxl)_s\d+", p.stem)
                if not match:
                    raise ValueError("Brak metadanych wzorca (seed, prompt).")
                with Image.open(p) as im:
                    wf = json.loads(im.info.get("prompt", "{}"))
                meta = G.settings_from_workflow(wf, match.group(1))
            seed = int(meta["seed"])
            if seed < 0:
                raise ValueError("Niepoprawny seed we wzorcu.")
            if "qwenimg" not in self.model_combo.cget("values"):
                raise ValueError("Qwen-Image 2.1 niedostepny. Poczekaj na wykrycie modeli przez ComfyUI.")
        except Exception as e:
            messagebox.showerror("Wzorzec", str(e))
            return
        self._sync_manual()
        self.set_input(str(p), auto=False)
        self.reference_preset.set("Edycja instrukcyjna")
        self._reference_mode_changed()
        if self.model_var.get() != "qwenimg":
            return  # _apply_reference_preset podal powod w pasku stanu
        self.seed_var.set(str(seed))
        self.keep_seed.set(True)
        self.n_var.set(1)
        self._edit_ref = {"image": str(p), "model": meta.get("model"), "seed": seed, "prompt": meta.get("prompt")}
        self.status(f"Wzorzec wczytany (seed {seed}). Wpisz w sekcji 3 instrukcje zmiany i zastosuj ja; edycja uzyje tego samego seeda.")

    def restore_result_settings(self, for_edit=False):
        """Przywraca prompt i ustawienia z pliku JSON albo starego PNG ComfyUI."""
        if not self.results or self.busy or self.gen_busy:
            self.status("Wybierz obraz i poczekaj na zakonczenie operacji.")
            return False
        p = Path(self.results[self.res_idx])
        try:
            side = p.with_suffix(".json")
            if side.exists():
                meta = json.loads(side.read_text(encoding="utf-8"))
                if meta.get("schema") != 1:
                    raise ValueError("Nieznana wersja metadanych.")
            else:
                match = re.search(r"_(zimageh|zimage|qwenimg|chroma|sdxl)_s\d+", p.stem)
                if not match:
                    raise ValueError("Nie rozpoznano modelu z nazwy obrazu.")
                with Image.open(p) as im:
                    wf = json.loads(im.info.get("prompt", "{}"))
                meta = G.settings_from_workflow(wf, match.group(1))
            model, gen = meta["model"], meta["settings"]
            if model not in G.BUILDERS or model not in self.model_combo.cget("values"):
                raise ValueError("Model nie jest obecnie dostepny.")
            prompt = meta.get("prompt") or p.with_suffix(".txt").read_text(encoding="utf-8").strip()
            source = meta.get("source")
            needs_source = bool(gen.get("init_image") or meta.get("source_required"))
            if needs_source and not for_edit and (not source or not Path(source).is_file()):
                raise ValueError("Nie ma oryginalnego obrazu bazowego; powtorka nie bylaby wierna.")
            seed = int(meta["seed"])
            width, height = int(gen["width"]), int(gen["height"])
            if not prompt or seed < 0 or width <= 0 or height <= 0:
                raise ValueError("Niekompletne metadane.")
            old_wf = meta.get("workflow")
            if old_wf:
                check_gen = dict(gen)
                if needs_source:
                    check_gen["init_image"] = "reference.png"
                new_wf = G.BUILDERS[model](prompt, meta.get("negative_prompt", ""), seed, check_gen)
                if G.model_signature(old_wf) != G.model_signature(new_wf):
                    if not messagebox.askyesno("Model zmieniony", "Pliki lub opcje modeli roznia sie od oryginalnego workflow. Wynik moze byc inny. Kontynuowac?"):
                        return False
            self._sync_manual()
            self.model_var.set(model)
            native = bool(model == "qwenimg" and gen.get("reference_edit"))
            self.reference_preset.set("Edycja instrukcyjna" if native else "Ręczny")
            self._qwen_instruction_ready = native and not for_edit
            self.den_scale.state(["disabled"] if native else ["!disabled"])
            self.seed_var.set(str(seed))
            self.n_var.set(1)
            self.size_var.set(f"{width} x {height}")
            for var, key in ((self.steps_var, "steps"), (self.cfg_var, "cfg"),
                             (self.sampler_var, "sampler"), (self.sched_var, "scheduler"),
                             (self.shift_var, "shift")):
                v = gen.get(key, G.DEFAULTS[model].get(key))
                var.set("" if v is None else str(v))
            self.up_var.set({1.0: "brak", 1.25: "x1.25", 1.5: "x1.5", 2.0: "x2"}.get(float(gen.get("upscale", 1)), "brak"))
            self.den_var.set(float(gen.get("denoise", 0.6)) if needs_source else 0.6)
            self.i2i_var.set(needs_source and not for_edit)
            self._set_edit_region(None)
            if needs_source and not for_edit:
                self.set_input(source, auto=False)
                if native and gen.get("edit_region") is not None:
                    self._set_edit_region(gen["edit_region"])
            self.neg_text.delete("1.0", "end")
            self.neg_text.insert("1.0", meta.get("negative_prompt", ""))
            self._restored_loras = (model, gen.get("loras", []))
            self.set_prompt(prompt)
            self.auto_tr.set(False)  # nie tlumacz ponownie dokladnego promptu ze starego obrazu
            self._reg_prompt(prompt, "przywrocenie ustawien", source=str(p))
            self.status("Przywrocono prompt i parametry (w tym seed). Kliknij GENERUJ, aby powtorzyc.")
            return True
        except Exception as e:
            messagebox.showerror("Metadane", str(e))
            return False

    def result_to_prompt(self):
        if not self.results:
            return
        t = Path(self.results[self.res_idx]).with_suffix(".txt")
        if t.exists():
            self.set_prompt(t.read_text(encoding="utf-8").strip())
            self.status("Wczytano prompt tego obrazu.")

    def delete_result(self):
        if not self.results:
            return
        p = Path(self.results[self.res_idx])
        if not messagebox.askyesno("Usuń", f"Usunąć {p.name} razem z plikiem promptu?\n(Folder jest synchronizowany z Dropboxem.)"):
            return
        for f in (p, p.with_suffix(".txt"), p.with_suffix(".json")):
            try:
                f.unlink()
            except FileNotFoundError:
                pass
        del self.results[self.res_idx]
        self.res_idx = min(self.res_idx, len(self.results) - 1)
        if self.results:
            self._show_result()
        else:
            self.viewer.clear()
            self.res_info.config(text="—")

    # ---------- uslugi (ComfyUI / LM Studio) ----------
    def _model_defaults(self):
        """Po zmianie modelu obrazu wpisuje jego zalecane ustawienia (kroki, CFG, sampler, scheduler, shift)."""
        d = G.DEFAULTS.get(self.model_var.get())
        if not d:
            return
        self.steps_var.set(str(d["steps"]))
        self.cfg_var.set(str(d["cfg"]))
        self.sampler_var.set(d["sampler"])
        self.sched_var.set(d["scheduler"])
        self.shift_var.set("" if d["shift"] is None else str(d["shift"]))
        self.shift_spin.state(["disabled"] if d["shift"] is None else ["!disabled"])
        fixed = self.model_var.get() == "qwenimg"
        self.steps_spin.state(["disabled"] if fixed else ["!disabled"])
        self.sched_combo.state(["disabled"] if fixed else ["!disabled"])
        if self._restored_loras and self._restored_loras[0] != self.model_var.get():
            self._restored_loras = None

    def _gen_settings(self, size):
        """Zbiera ustawienia z panelu 4 w slownik dla workflow; zle liczby zastepuje domyslnymi."""
        d = G.DEFAULTS[self.model_var.get()]
        def num(var, fn, default):
            try:
                return fn(var.get())
            except Exception:
                return default
        gen = dict(G.CFG["generation"], width=size[0], height=size[1])
        gen["steps"] = max(1, num(self.steps_var, int, d["steps"]))
        gen["cfg"] = max(0.0, num(self.cfg_var, float, d["cfg"]))
        if d["shift"] is not None:
            gen["shift"] = num(self.shift_var, float, d["shift"])
        gen["sampler"] = self.sampler_var.get().strip() or d["sampler"]
        gen["scheduler"] = self.sched_var.get().strip() or d["scheduler"]
        gen["upscale"] = {"brak": 1.0, "x1.25": 1.25, "x1.5": 1.5, "x2": 2.0}.get(self.up_var.get(), 1.0)
        gen["denoise"] = round(float(self.den_var.get()), 2)
        return gen

    def _probe(self):
        res = {"comfy": False, "lm": False, "llms": [], "loaded": [], "ckpts": [], "unets": [], "clips": [], "samplers": [], "schedulers": []}
        try:
            G.http(G.CFG["comfyui"]["url"].rstrip("/") + "/system_stats", timeout=2)
            res["comfy"] = True
            base = G.CFG["comfyui"]["url"].rstrip("/") + "/object_info/"
            for node, field, key in (("CheckpointLoaderSimple", "ckpt_name", "ckpts"),
                                     ("UNETLoader", "unet_name", "unets"),
                                     ("CLIPLoader", "clip_name", "clips"),
                                     ("KSampler", "sampler_name", "samplers"),
                                     ("KSampler", "scheduler", "schedulers")):
                try:  # zainstalowane pliki modeli (do listy "Model obrazu")
                    oi = self._cached_object_info(base, node)
                    res[key] = list(oi[node]["input"]["required"][field][0])
                except Exception:
                    pass
        except Exception:
            pass
        try:
            root = G.CFG["lmstudio"]["url"].rstrip("/")
            root = root[:-3] if root.endswith("/v1") else root
            data = G.http(root + "/api/v0/models", timeout=2)["data"]
            res["lm"] = True
            res["llms"] = [m["id"] for m in data if m.get("type") == "llm"]
            res["loaded"] = [m["id"] for m in data if m.get("state") == "loaded"]
        except Exception:
            pass
        return res

    def _cached_object_info(self, base, node):
        key = base + node
        ttl = max(0, float(G.RUNTIME.get("model_catalog_ttl_seconds", 60)))
        with self._catalog_lock:
            cached = self._catalog_cache.get(key)
            if cached and time.monotonic() - cached[0] < ttl:
                return cached[1]
            value = G.http(key, timeout=3)
            self._catalog_cache[key] = (time.monotonic(), value)
            return value

    def check_services(self):
        if not self._probe_running:
            self._probe_running = True
            def work():
                try:
                    self.q.put(("svc", self._probe()))
                finally:
                    self._probe_running = False
            threading.Thread(target=work, daemon=True).start()
        self.after(int(1000 * max(2, float(G.RUNTIME.get("service_probe_seconds", 10)))), self.check_services)

    def _set_ready(self, text, color):
        self.lbl_ready.config(text="● " + text, fg=color)
        short = {"#27ae60": "gotowy", "#e67e22": "uruchamianie…"}.get(color, "usługi niegotowe")
        self.title(f"AI Images Generator 3 - {short}")

    def _apply_services(self, r):
        self.lbl_comfy.config(fg="#27ae60" if r["comfy"] else "#c0392b")
        self.lbl_lm.config(fg="#27ae60" if r["lm"] else "#c0392b")
        if r["comfy"]:  # na liscie tylko modele obrazu, ktore naprawde da sie uruchomic
            imgs = ["zimage"]
            if G.CFG.get("zimageh", {}).get("clip") in r["clips"]:
                imgs.append("zimageh")  # Z-Image + enkoder Heretic
            qi = G.CFG.get("qwenimg", {})
            if qi.get("unet") in r["unets"] and qi.get("clip") in r["clips"]:
                imgs.append("qwenimg")  # Qwen-Image 2.1 Turbo
            ch = G.CFG.get("chroma", {})
            if ch.get("unet") in r["unets"] and ch.get("t5") in r["clips"]:
                imgs.append("chroma")
            if G.CFG.get("sdxl", {}).get("checkpoint") in r["ckpts"]:
                imgs.append("sdxl")
            self.model_combo.config(values=imgs)
            if self.model_var.get() not in imgs:
                self.model_var.set(imgs[0])
        if r["samplers"]:
            self.sampler_combo.config(values=r["samplers"])
        if r["schedulers"]:
            self.sched_combo.config(values=r["schedulers"])
        llms = r["llms"]
        if llms:
            self.llm_combo.config(values=llms)
            if not self.llm_var.get():
                self.llm_var.set(llms[0])
        if self._booting:
            return  # w trakcie uruchamiania baner pokazuje postep
        if r["comfy"] and r["lm"]:
            m = self.llm_var.get().strip()
            if m and m not in r["loaded"]:
                self._set_ready("GOTOWY – można generować (model językowy załaduje się przy pierwszym użyciu)",
                                "#27ae60")
            else:
                self._set_ready("GOTOWY – można generować", "#27ae60")
        else:
            miss = [n for n, ok in (("ComfyUI", r["comfy"]), ("LM Studio", r["lm"])) if not ok]
            self._set_ready("NIE GOTOWY – nie działa: " + ", ".join(miss) + " (kliknij Start)", "#c0392b")

    def startup_services(self):
        """Przy starcie programu uruchamia brakujace uslugi w tle i pokazuje postep w banerze."""
        def work():
            try:
                self.ensure_services(comfy=True, lm=True)
            except Exception as e:
                self.q.put(("ready", (str(e)[:120], "#c0392b")))
            self.q.put(("svc", self._probe()))

        threading.Thread(target=work, daemon=True).start()

    def _svc_up(self, which):
        try:
            if which == "comfy":
                G.http(G.CFG["comfyui"]["url"].rstrip("/") + "/system_stats", timeout=2)
            else:
                root = G.CFG["lmstudio"]["url"].rstrip("/")
                root = root[:-3] if root.endswith("/v1") else root
                G.http(root + "/api/v0/models", timeout=2)
            return True
        except Exception:
            return False

    def ensure_services(self, comfy=False, lm=False):
        with self._svc_lock:  # jeden start naraz (autostart przy uruchomieniu vs. klikniecie GENERUJ)
            self._ensure_services(comfy, lm)

    def _ensure_services(self, comfy=False, lm=False):
        """Wolane z watku roboczego: uruchamia brakujace uslugi i czeka, az zaczna odpowiadac."""
        todo = []
        orange = "#e67e22"
        if (lm and not self._svc_up("lm")) or (comfy and not self._svc_up("comfy")):
            self._booting = True
        if lm and not self._svc_up("lm"):
            todo.append(("lm", "serwer LM Studio", 120))
            self.q.put(("stage", ("Uruchamiam serwer LM Studio", None)))
            self.q.put(("ready", ("Uruchamiam LM Studio… (proszę czekać)", orange)))
            lms = Path.home() / ".lmstudio" / "bin" / "lms.exe"
            subprocess.Popen([str(lms) if lms.exists() else "lms", "server", "start"], cwd=HERE,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        if comfy and not self._svc_up("comfy"):
            todo.append(("comfy", "ComfyUI", 240))
            self.q.put(("stage", ("Uruchamiam ComfyUI", None)))
            self.q.put(("ready", ("Uruchamiam ComfyUI… (proszę czekać)", orange)))
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 6  # zminimalizowane okno konsoli
            subprocess.Popen(["cmd", "/c", "start_comfyui.bat"], cwd=HERE,
                             creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=si)
        t0 = time.time()
        try:
            for which, name, limit in todo:
                while not self._svc_up(which):
                    if time.time() - t0 > limit:
                        hint = " Uruchom aplikację LM Studio i spróbuj ponownie." if which == "lm" else ""
                        raise RuntimeError(f"{name} nie uruchomił się w ciągu {limit} s.{hint}")
                    self.q.put(("stage", (f"Czekam na uruchomienie: {name}", None)))
                    self.q.put(("ready", (f"Czekam na {name}… ({int(time.time() - t0)} s)", orange)))
                    time.sleep(2)
        finally:
            self._booting = False
            if todo:
                self.q.put(("svc", self._probe()))

    def start_comfy(self):
        subprocess.Popen(["cmd", "/c", "start_comfyui.bat"], cwd=HERE, creationflags=subprocess.CREATE_NEW_CONSOLE)
        self.status("Uruchamiam ComfyUI (okno konsoli) - poczekaj, aż kropka zazieleni się.")

    def start_lm(self):
        subprocess.Popen("lms server start", shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
        self.status("Uruchamiam serwer LM Studio…")

    def quit_all(self):
        txt = ("Uslugi sa wspoldzielone przez generatory i LM Studio.\n\n"
               "TAK: zakoncz wszystko (takze ComfyUI i serwer LM Studio).\n"
               "NIE: zamknij tylko Generator 3, pozostaw uslugi.\n"
               "ANULUJ: wroc do programu." )
        if self.busy or self.gen_busy:
            txt = "Trwa zadanie. Zamkniecie okna moze przerwac odbior wyniku; zadanie ComfyUI moze nadal pracowac.\n\n" + txt
        choice = messagebox.askyesnocancel("Zakonczyc prace?", txt, parent=self, default="cancel")
        if choice is None:
            return
        if choice is False:
            self.destroy()
            return
        self.btn_quit.config(state="disabled")
        self.status("Ko\u0144cz\u0119 prac\u0119: zamykam ComfyUI i LM Studio...")
        threading.Thread(target=self._quit_worker, daemon=True).start()

    def _quit_worker(self):
        nw = subprocess.CREATE_NO_WINDOW
        lms = Path.home() / ".lmstudio" / "bin" / "lms.exe"
        lms = str(lms) if lms.exists() else "lms"
        try:  # ComfyUI: najpierw zwolnij VRAM, potem zamknij proces (wraz z oknem konsoli)
            try:
                import urllib.request, json as _json
                rq = urllib.request.Request("http://127.0.0.1:8188/free",
                                            data=_json.dumps({"unload_models": True, "free_memory": True}).encode(),
                                            headers={"Content-Type": "application/json"})
                urllib.request.urlopen(rq, timeout=5).read()
            except Exception:
                pass
            ps = ("$c=Get-NetTCPConnection -LocalPort 8188 -State Listen -ErrorAction SilentlyContinue | Select -First 1;"
                  "if($c){$p=$c.OwningProcess;$pp=(Get-CimInstance Win32_Process -Filter \"ProcessId=$p\").ParentProcessId;"
                  "$pn=(Get-Process -Id $pp -ErrorAction SilentlyContinue).ProcessName;"
                  "if($pn -eq 'cmd'){taskkill /F /T /PID $pp}else{taskkill /F /T /PID $p}}")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=nw, timeout=30,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
        for args in (["unload", "--all"], ["server", "stop"]):  # LM Studio: modele i serwer
            try:
                subprocess.run([lms] + args, creationflags=nw, timeout=60,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
        self.q.put(("quit", None))


if __name__ == "__main__":
    App().mainloop()
