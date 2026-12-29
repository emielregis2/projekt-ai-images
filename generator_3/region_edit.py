"""Pure ComfyUI graph helpers for optional rectangular object/region edits."""


def normalize_region(region):
    if not isinstance(region, dict): raise ValueError('Invalid mask region.')
    fields=('x','y','width','height','source_width','source_height','feather')
    if any(type(region.get(k)) is not int for k in fields): raise ValueError('Mask coordinates must be integers.')
    r={k:region[k] for k in fields}
    x,y,w,h,sw,sh,f=(r[k] for k in fields)
    if not (1<=sw<=2560 and 1<=sh<=2560 and 8<=w<=sw and 8<=h<=sh and 0<=x<=sw-w and 0<=y<=sh-h and 0<=f<=min(w,h)//2):
        raise ValueError('Mask is outside the source image or too small.')
    return r


def apply_region(workflow, region):
    """Keep the source outside the requested rectangle; composite only the blend area."""
    r=normalize_region(region)
    if workflow.get('L1',{}).get('class_type')!='LoadImage' or workflow.get('11',{}).get('class_type')!='VAEDecode' or workflow.get('S1',{}).get('class_type')!='SaveImage':
        raise ValueError('Region editing requires a Qwen reference workflow.')
    x,y,w,h,sw,sh,f=(r[k] for k in ('x','y','width','height','source_width','source_height','feather'))
    if any(key in workflow for key in ('M0','M1','M2','M3','M4','M5')): raise ValueError('Mask node collision.')
    workflow.update({
        'M0':{'class_type':'SolidMask','inputs':{'value':0.0,'width':sw,'height':sh}},
        'M1':{'class_type':'SolidMask','inputs':{'value':1.0,'width':w,'height':h}},
        'M2':{'class_type':'FeatherMask','inputs':{'mask':['M1',0],'left':f,'top':f,'right':f,'bottom':f}},
        'M3':{'class_type':'MaskComposite','inputs':{'destination':['M0',0],'source':['M2',0],'x':x,'y':y,'operation':'add'}},
        'M4':{'class_type':'ImageScale','inputs':{'image':['11',0],'upscale_method':'lanczos','width':sw,'height':sh,'crop':'disabled'}},
        'M5':{'class_type':'ImageCompositeMasked','inputs':{'destination':['L1',0],'source':['M4',0],'x':0,'y':0,'resize_source':False,'mask':['M3',0]}},
    })
    workflow['S1']['inputs']['images']=['M5',0]
    return workflow
