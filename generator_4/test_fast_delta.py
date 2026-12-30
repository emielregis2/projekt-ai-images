"""Poprawnosc i szybkosc fast_chunk_gated_delta_rule wobec oryginalu z ComfyUI (GPU)."""
import os, sys, time
sys.path.insert(0, r"C:\work\ComfyUI")
os.chdir(r"C:\work\ComfyUI")
sys.argv = [sys.argv[0], "--disable-mmap"]
import torch
import comfy.options
comfy.options.enable_args_parsing()
import comfy.text_encoders.qwen35 as q35
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "comfy_nodes"))
os.environ["AIG_FAST_QWEN"] = "0"
import aig_fast_qwen as F2

dev = "cuda"
torch.manual_seed(0)


def mk(seq, heads=32, dim=128):
    q = torch.randn(1, seq, heads, dim, device=dev, dtype=torch.bfloat16)
    k = torch.randn(1, seq, heads, dim, device=dev, dtype=torch.bfloat16)
    v = torch.randn(1, seq, heads, dim, device=dev, dtype=torch.bfloat16)
    g = -torch.rand(1, seq, heads, device=dev) * 0.5
    b = torch.rand(1, seq, heads, device=dev)
    return q, k, v, g, b


def timeit(fn, *a, n=2):
    fn(*a); torch.cuda.synchronize()
    t = time.perf_counter()
    for _ in range(n):
        r = fn(*a)
    torch.cuda.synchronize()
    return r, (time.perf_counter() - t) / n


for seq in (200, 1100, 2000):
    a = mk(seq)
    (o1, s1), t1 = timeit(lambda *x: q35.torch_chunk_gated_delta_rule(*x[:3], g=x[3], beta=x[4], output_final_state=True), *a)
    (o2, s2), t2 = timeit(lambda *x: F2.fast_chunk_gated_delta_rule(*x[:3], g=x[3], beta=x[4], output_final_state=True), *a)
    err = (o1.float() - o2.float()).abs().max().item()
    rel = err / o1.float().abs().max().item()
    serr = (s1 - s2).abs().max().item() / s1.abs().max().item()
    print(f"seq={seq}: orig {t1*1000:.0f} ms, fast {t2*1000:.0f} ms ({t1/t2:.1f}x), max|d|={err:.2e} rel={rel:.1e} stateRel={serr:.1e}", flush=True)
