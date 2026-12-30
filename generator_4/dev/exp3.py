import torch, time, torch.nn.functional as F
dev="cuda"
def tm(f,n=5):
    f(); torch.cuda.synchronize(); t=time.perf_counter()
    for _ in range(n): f()
    torch.cuda.synchronize(); return (time.perf_counter()-t)/n
for dt in (torch.float32, torch.float16, torch.bfloat16):
    a=torch.randn(1100,4096,device=dev,dtype=dt); w=torch.randn(12288,4096,device=dev,dtype=dt)
    s=tm(lambda: F.linear(a,w)); print(f"GEMM 1100x4096x12288 {str(dt):15s} {s*1000:7.1f} ms  {2*1100*4096*12288/s/1e12:5.1f} TFLOPS", flush=True)
# conv3d vs linear (patch embed): 3000 patches, in=3,t=2,p=16 -> 1152
x=torch.randn(3000*3*2*16*16,device=dev,dtype=torch.float16)
conv=torch.nn.Conv3d(3,1152,(2,16,16),stride=(2,16,16)).to(dev).half()
xv=x.view(-1,3,2,16,16)
with torch.no_grad():
    y1=conv(xv).view(-1,1152); s1=tm(lambda: conv(xv),2)
    w=conv.weight.view(1152,-1); b=conv.bias
    y2=F.linear(x.view(-1,3*2*16*16),w,b); s2=tm(lambda: F.linear(x.view(-1,3*2*16*16),w,b))
print(f"patch embed: conv3d {s1*1000:.1f} ms, linear {s2*1000:.2f} ms, max diff {(y1-y2).abs().max().item():.2e}", flush=True)
