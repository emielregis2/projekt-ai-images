import time, generate as G, exp_encode as E
def t(label, wf):
    s=time.perf_counter(); G.run_comfy(wf, backend="api"); print(f"{label}: {time.perf_counter()-s:.1f} s", flush=True)
w=E.wf_for(0,"Change the gem to blue A"); 
# A: bez VAE (tylko enkoder VL z obrazem)
a=E.wf_for(0,"Change the gem to blue B"); a["5"]["inputs"].pop("vae"); a["11"]["inputs"]["vae"]=["3",0]
t("VL tower+LM, bez VAE-encode", a)
t("VL tower+LM, bez VAE-encode (powt.)", E.wf_for(0,"Change the gem to blue C") if False else (lambda x:(x["5"]["inputs"].pop("vae"),x["5"]["inputs"].__setitem__("prompt","blue D"),x)[2])(E.wf_for(0,"x")))
# B: bez obrazu (sam tekst)
b=E.wf_for(0,"Change the gem to blue E"); b["5"]["inputs"].pop("images.image_1"); b["5"]["inputs"].pop("vae"); 
t("sam tekst, bez obrazu", b)
