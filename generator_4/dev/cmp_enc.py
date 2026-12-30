"""Zapisuje kondycjonowanie enkodera VL dla danego trybu (env AIG_PATCH, AIG_FAST_DTYPE) do pliku, by porownac fp32 vs bf16.
Uzycie: python cmp_enc.py NAZWA   (zapisuje C:\\work\\dl\\enc_NAZWA.pt)"""
import os, sys
sys.path.insert(0, r"C:\work\ComfyUI")
os.chdir(r"C:\work\ComfyUI")
import torch, numpy as np
from PIL import Image
import folder_paths, comfy.sd

name = sys.argv[1]
REF = r"C:\Users\dariu\Dropbox\AI_Claude\Projekt AI Images\wejscie\schowek_20261121_232957.png"
im = Image.open(REF).convert("RGB").resize((800, 960))
img = torch.from_numpy(np.asarray(im).astype("float32") / 255.0)[None]
path = folder_paths.get_full_path("text_encoders", "qwen3vl_8b_bf16.safetensors")
clip = comfy.sd.load_clip(ckpt_paths=[path], embedding_directory=None, clip_type=comfy.sd.CLIPType.QWEN_IMAGE)
if os.environ.get("AIG_PATCH", "1") == "1":
    sys.path.insert(0, os.path.join(r"C:\Users\dariu\Dropbox\AI_Claude\Projekt AI Images\generator_4", "comfy_nodes"))
    import aig_fast_qwen  # noqa
kv = os.environ.get("KV", "1") == "1"
tok = clip.tokenize("change the gem to blue", images=[img], keep_vision=kv, prevent_empty_text=True)
out = clip.encode_from_tokens_scheduled(tok)
for k, v in out[0][1].items():
    if torch.is_tensor(v):
        vf = v.float().cpu()
        print("  extra", k, tuple(v.shape), v.dtype, "nan", int(torch.isnan(vf).sum()), "absmax", float(vf.nan_to_num().abs().max()), flush=True)
        torch.save(vf, rf"C:\work\dl\enc_{name}_{k}.pt")
    else:
        print("  extra", k, type(v).__name__, flush=True)
c = out[0][0].float().cpu()
print(name, "shape", tuple(c.shape), "dtype", out[0][0].dtype, "nan", int(torch.isnan(c).sum()), "inf", int(torch.isinf(c).sum()), "absmax", float(c.nan_to_num().abs().max()), flush=True)
torch.save(c, rf"C:\work\dl\enc_{name}.pt")
