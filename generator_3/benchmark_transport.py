import generate as G
import time
from pathlib import Path
from hashlib import sha256
import json
from datetime import datetime


def main():
    if any(G.http(G.CFG['comfyui']['url']+'/queue', timeout=5).values()):
        raise SystemExit('ComfyUI busy; no benchmark submitted.')
    results=[]
    for backend in ('mcp','api'):
        g=dict(G.DEFAULTS['zimage'],width=512,height=512,upscale=1.0,loras=[])
        wf=G.wf_zimage('A white lighthouse on a rocky coast at dawn, calm sea, soft golden light, realistic landscape photograph.','',427,g)
        for node in wf.values():
            if node['class_type']=='SaveImage': node['inputs']['filename_prefix']='AIImages_G3_benchmark/'+backend+'_'+str(time.time_ns())
        t=time.monotonic()
        print('START',backend,flush=True)
        imgs=G.run_comfy(wf,lambda k,v,m,d: print(k,v,m,d,flush=True) if k in ('mcp_stage','progress') else None,backend=backend)
        secs=round(time.monotonic()-t,2)
        from PIL import Image
        # Read only files created by this neutral benchmark; never display.
        for im in imgs:
            p=Path('C:/work/ComfyUI/output')/im.get('subfolder','')/im['filename']
            with Image.open(p) as pic: size=pic.size; pixels=sha256(pic.convert('RGB').tobytes()).hexdigest()
            row=dict(backend=backend,seconds=secs,size=size,pixel_sha256=pixels,filename=im['filename'],execution=imgs.execution)
            results.append(row); print(json.dumps(row),flush=True)
        Path('benchmark_transport_result.json').write_text(json.dumps({'date':datetime.now().isoformat(),'note':'Identical graph except save prefix; API runs second and may reuse cached nodes. Not a speed comparison.','results':results},indent=2),encoding='utf-8')

if __name__=='__main__': main()
