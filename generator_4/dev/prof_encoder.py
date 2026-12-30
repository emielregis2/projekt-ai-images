"""Czas modulow enkodera VL Qwen-Image 2.1 (hooki z synchronizacja; bez profilera HIP, ktory wisi)."""
import os, sys, time, collections
sys.path.insert(0, r"C:\work\ComfyUI")
os.chdir(r"C:\work\ComfyUI")
sys.argv = [sys.argv[0], "--disable-mmap"]
import torch
import comfy.options
comfy.options.enable_args_parsing()
import comfy.sd, comfy.utils, folder_paths
from PIL import Image
import numpy as np

REF = r"C:\Users\dariu\Dropbox\AI_Claude\Projekt AI Images\wejscie\schowek_20261121_232957.png"
W = int(os.environ.get("PW", "800")); H = int(os.environ.get("PH", "960"))
im = Image.open(REF).convert("RGB").resize((W, H))
img = torch.from_numpy(np.asarray(im).astype("float32") / 255.0)[None]

path = folder_paths.get_full_path("text_encoders", "qwen3vl_8b_bf16.safetensors")
clip = comfy.sd.load_clip(ckpt_paths=[path], embedding_directory=None, clip_type=comfy.sd.CLIPType.QWEN_IMAGE)
print("loaded", flush=True)


def enc(text):
    tok = clip.tokenize(text, images=[img], keep_vision=True, prevent_empty_text=True)
    return clip.encode_from_tokens_scheduled(tok)


if os.environ.get("AIG_PATCH", "1") == "1":
    sys.path.insert(0, os.path.join(r"C:\Users\dariu\Dropbox\AI_Claude\Projekt AI Images\generator_4", "comfy_nodes"))
    import aig_fast_qwen  # noqa: F401  (stosuje patche)
dtl = []
def _dt(m, a, o):
    if len(dtl) < 3 or (type(m).__name__ == "MLP" and len(dtl) < 6):
        dtl.append((type(m).__name__, str(a[0].dtype), str(getattr(m, 'gate_proj', getattr(m, 'linear_fc1', None)).weight.dtype)))
for n, m in clip.cond_stage_model.named_modules():
    if type(m).__name__ in ("MLP",):
        m.register_forward_hook(_dt)
        print("LM MLP", n, type(m.gate_proj).__name__, m.gate_proj.weight.dtype, getattr(m.gate_proj, 'comfy_cast_weights', None), flush=True)
        break
enc("warm up")
print("dtypes (mod, act, weight):", dtl, flush=True)
torch.cuda.synchronize()
t = time.perf_counter(); enc("change the gem to blue"); torch.cuda.synchronize()
print(f"encode pass: {time.perf_counter()-t:.1f} s", flush=True)

root = clip.cond_stage_model
acc = collections.OrderedDict()
starts = {}


def pre(name):
    def f(m, a, kw=None):
        torch.cuda.synchronize(); starts[name] = time.perf_counter()
    return f


def post(name):
    def f(m, a, o):
        torch.cuda.synchronize()
        acc[name] = acc.get(name, 0.0) + time.perf_counter() - starts[name]
    return f


seen = 0
for n, m in root.named_modules():
    cls = type(m).__name__
    if cls in ("Qwen35VisionModel", "Qwen35VisionPatchEmbed", "Qwen35VisionBlock", "Qwen35VisionPatchMerger", "Llama2_", "GatedDeltaNet", "GatedAttention", "MLP"):
        key = cls
        m.register_forward_pre_hook(pre(f"{n}|{cls}"))
        m.register_forward_hook(post(f"{n}|{cls}"))
t = time.perf_counter(); enc("change the gem to red"); torch.cuda.synchronize()
print(f"hooked pass: {time.perf_counter()-t:.1f} s", flush=True)
by = collections.defaultdict(float); cnt = collections.Counter()
for k, v in acc.items():
    c = k.split("|")[1]; by[c] += v; cnt[c] += 1
for c, v in sorted(by.items(), key=lambda x: -x[1]):
    print(f"  {c:28s} {v:7.2f} s  ({cnt[c]} wywolan)", flush=True)
print("model dtype:", next(root.parameters()).dtype, flush=True)
