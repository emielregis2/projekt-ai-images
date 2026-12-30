"""AI Images Generator 4 - przyspieszenia Qwen-Image 2.1 dla ComfyUI (Windows + ROCm).

1. fast_chunk_gated_delta_rule: ta sama matematyka co torch_chunk_gated_delta_rule z ComfyUI, ale
   petla 63-krokowa (podstawianie w przod) zastapiona jednym solve_triangular, a czesci niezalezne od
   stanu liczone raz dla wszystkich chunkow. Enkoder VL liczy warstwy GatedDeltaNet przy kazdym
   przebiegu z obrazem; w oryginale to tysiace malych wywolan GPU.
2. AIGQwenImage21EditEncode: koduje prompt z obrazem referencyjnym TYLKO RAZ (oryginalny wezel
   TextEncodeQwenImage21 koduje drugi raz pusty negatyw, ktory przy cfg=1 nie jest uzywany) i pozwala
   podac mniejsza rozdzielczosc dla wizji (vl_resolution) niezaleznie od referencji dla VAE.

Wylaczenie: AIG_FAST_QWEN=0 przed startem ComfyUI albo usun ten plik z custom_nodes.
"""
import math
import os

import torch
import torch.nn.functional as F

ENABLED = os.environ.get("AIG_FAST_QWEN", "1") != "0"
# AIG_FAST_DTYPE: 0 = fp32 (jak oryginal), fp16 (domyslnie), bf16 = liczenie enkodera VL w polowicznej precyzji
_FD = os.environ.get("AIG_FAST_DTYPE", "fp16").lower()
FAST_DTYPE = _FD in ("fp16", "bf16", "1")
TARGET = torch.bfloat16 if _FD == "bf16" else torch.float16


def fast_chunk_gated_delta_rule(query, key, value, g, beta, chunk_size=64, initial_state=None, output_final_state=False):
    initial_dtype = query.dtype
    query = F.normalize(query, dim=-1)
    key = F.normalize(key, dim=-1)
    query, key, value, beta, g = [x.transpose(1, 2).contiguous().to(torch.float32) for x in (query, key, value, beta, g)]

    batch_size, num_heads, sequence_length, k_head_dim = key.shape
    v_head_dim = value.shape[-1]
    pad_size = (chunk_size - sequence_length % chunk_size) % chunk_size
    query = F.pad(query, (0, 0, 0, pad_size))
    key = F.pad(key, (0, 0, 0, pad_size))
    value = F.pad(value, (0, 0, 0, pad_size))
    beta = F.pad(beta, (0, pad_size))
    g = F.pad(g, (0, pad_size))
    total = sequence_length + pad_size
    query = query * (1 / (query.shape[-1] ** 0.5))

    v_beta = value * beta.unsqueeze(-1)
    k_beta = key * beta.unsqueeze(-1)
    query, key, value, k_beta, v_beta = [x.reshape(x.shape[0], x.shape[1], -1, chunk_size, x.shape[-1]) for x in (query, key, value, k_beta, v_beta)]
    g = g.reshape(g.shape[0], g.shape[1], -1, chunk_size)
    upper_incl = torch.triu(torch.ones(chunk_size, chunk_size, dtype=torch.bool, device=query.device), diagonal=0)

    g = g.cumsum(dim=-1)
    decay_mask = ((g.unsqueeze(-1) - g.unsqueeze(-2)).tril().exp().float()).tril()
    m = ((k_beta @ key.transpose(-1, -2)) * decay_mask).masked_fill(upper_incl, 0)  # scisle dolnotrojkatna
    eye = torch.eye(chunk_size, dtype=m.dtype, device=m.device)
    # oryginalna petla podstawiania w przod liczy (I + m)^-1
    attn = torch.linalg.solve_triangular(eye + m, eye.expand_as(m).contiguous(), upper=False)
    value = attn @ v_beta
    k_cumdecay = attn @ (k_beta * g.exp().unsqueeze(-1))
    state = value.new_zeros((batch_size, num_heads, k_head_dim, v_head_dim)) if initial_state is None else initial_state.to(value)
    out = torch.zeros_like(value)
    upper_excl = torch.triu(torch.ones(chunk_size, chunk_size, dtype=torch.bool, device=query.device), diagonal=1)

    # czesci niezalezne od stanu: raz dla wszystkich chunkow
    attn_intra = (query @ key.transpose(-1, -2) * decay_mask).masked_fill(upper_excl, 0)
    q_decay = query * g.exp().unsqueeze(-1)
    k_decay_t = (key * (g[..., -1:] - g).exp().unsqueeze(-1)).transpose(-1, -2)
    g_last = g[..., -1].exp()
    for i in range(total // chunk_size):
        v_new = value[:, :, i] - k_cumdecay[:, :, i] @ state
        out[:, :, i] = q_decay[:, :, i] @ state + attn_intra[:, :, i] @ v_new
        state = state * g_last[:, :, i, None, None] + k_decay_t[:, :, i] @ v_new

    if not output_final_state:
        state = None
    out = out.reshape(out.shape[0], out.shape[1], -1, out.shape[-1])[:, :, :sequence_length]
    return out.transpose(1, 2).contiguous().to(initial_dtype), state


def _patch():
    import comfy.text_encoders.qwen35 as q35
    defaults = list(q35.GatedDeltaNet.forward.__defaults__)
    for i, d in enumerate(defaults):
        if getattr(d, "__name__", "") == "torch_chunk_gated_delta_rule":
            defaults[i] = fast_chunk_gated_delta_rule
    q35.GatedDeltaNet.forward.__defaults__ = tuple(defaults)

    # Conv3d z krokiem rownym jadru == mnozenie macierzy po splaszczonych lataach. Na ROCm/Windows
    # Conv3d jest ok. 1000x wolniejszy (kilkanascie sekund na obraz referencyjny).
    def fast_patch_embed(self, x):
        w = self.proj.weight
        b = self.proj.bias
        x = x.view(-1, self.in_channels * self.temporal_patch_size * self.patch_size * self.patch_size)
        # piksele przychodza jako fp32, przez co cala wieza wizyjna i model jezykowy liczyly sie w fp32
        # (ok. 10x wolniej na tej karcie); liczymy w typie wag (bf16/fp16)
        if FAST_DTYPE and w.dtype in (torch.bfloat16, torch.float16):
            x = x.to(TARGET)
        w = w.view(self.embed_dim, -1).to(device=x.device, dtype=x.dtype)
        b = None if b is None else b.to(device=x.device, dtype=x.dtype)
        return F.linear(x, w, b)
    q35.Qwen35VisionPatchEmbed.forward = fast_patch_embed

    if FAST_DTYPE:
        # embeddingi (tekst + obraz) trafiaja do modelu jezykowego jako fp32, wiec cale 36 warstw MLP
        # liczylo sie w fp32; rzutujemy je na typ wag (bf16/fp16)
        import comfy.text_encoders.llama as _llama
        _orig_fwd = _llama.Llama2_.forward

        def _up(o):
            # wyjscie (kondycjonowanie) wraca do fp32: bf16 w samplerze DiT jest ok. 2x wolniejszy
            if torch.is_tensor(o):
                return o.float() if o.dtype in (torch.bfloat16, torch.float16) else o
            if isinstance(o, tuple):
                return tuple(_up(i) for i in o)
            if isinstance(o, list):
                return [_up(i) for i in o]
            return o

        def fwd_bf16(self, x, *a, **kw):
            emb = kw.get("embeds")
            if emb is not None and emb.dtype == torch.float32:
                try:
                    wdt = self.layers[0].mlp.gate_proj.weight.dtype
                except Exception:
                    wdt = None
                if wdt in (torch.bfloat16, torch.float16):
                    kw["embeds"] = emb.to(TARGET)
                    return _up(_orig_fwd(self, x, *a, **kw))
            return _orig_fwd(self, x, *a, **kw)
        _llama.Llama2_.forward = fwd_bf16


NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

if ENABLED:
    try:
        _patch()
        print("[aig_fast_qwen] szybka regula delta wlaczona")
    except Exception as e:  # nie blokuj ComfyUI
        print("[aig_fast_qwen] pominieto patch:", e)

    class AIGQwenImage21EditEncode:
        @classmethod
        def INPUT_TYPES(cls):
            return {"required": {
                "clip": ("CLIP",), "prompt": ("STRING", {"multiline": True, "default": ""}),
                "vae": ("VAE",), "image": ("IMAGE",),
                "resolution": ("INT", {"default": 0, "min": 0, "max": 4096, "step": 32}),
                "vl_resolution": ("INT", {"default": 0, "min": 0, "max": 4096, "step": 32}),
            }}

        RETURN_TYPES = ("CONDITIONING", "CONDITIONING", "LATENT")
        RETURN_NAMES = ("positive", "negative", "latent")
        FUNCTION = "encode"
        CATEGORY = "model/conditioning/qwen image"

        @staticmethod
        def _size(samples, res):
            if res > 0:
                ratio = samples.shape[3] / samples.shape[2]
                w = round(math.sqrt(res * res * ratio) / 32) * 32
                h = round(math.sqrt(res * res / ratio) / 32) * 32
            else:
                w, h = round(samples.shape[3] / 32) * 32, round(samples.shape[2] / 32) * 32
            return max(32, w), max(32, h)

        def encode(self, clip, prompt, vae, image, resolution=0, vl_resolution=0):
            import comfy.utils
            import comfy.model_management
            import node_helpers
            samples = image[:1].movedim(-1, 1)
            w, h = self._size(samples, resolution)
            if (w, h) == (samples.shape[3], samples.shape[2]):
                ref = image[:1]
            else:
                ref = comfy.utils.common_upscale(samples, w, h, "lanczos", "disabled").movedim(1, -1)
            ref_latent = vae.encode(ref)
            if vl_resolution > 0:
                vs = ref[:, :, :, :3].movedim(-1, 1)
                vw, vh = self._size(vs, vl_resolution)
                vl = comfy.utils.common_upscale(vs, vw, vh, "lanczos", "disabled").movedim(1, -1)
            else:
                vl = ref[:, :, :, :3]
            tokens = clip.tokenize(prompt, images=[vl], keep_vision=False, prevent_empty_text=True)
            pos = clip.encode_from_tokens_scheduled(tokens)
            pos = node_helpers.conditioning_set_values(pos, {"reference_latents": [ref_latent]}, append=True)
            latent = torch.zeros([1, 64, h // 16, w // 16], device=comfy.model_management.intermediate_device())
            return (pos, pos, {"samples": latent})

    NODE_CLASS_MAPPINGS["AIGQwenImage21EditEncode"] = AIGQwenImage21EditEncode
    NODE_DISPLAY_NAME_MAPPINGS["AIGQwenImage21EditEncode"] = "AIG Qwen Image 2.1 Edit Encode (fast)"
