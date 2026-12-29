import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import generate as G
import mcp_transport as M
from region_edit import apply_region, normalize_region

PID='test-id'
IM=[{'filename':'neutral.png','type':'output','subfolder':''}]
OK={PID:{'status':{'status_str':'success'},'outputs':{'S1':{'images':IM}}}}


class FakeClient:
    info={'name':'comfy-mcp','version':'test'}
    def __init__(self, validate=None, fail_run=False, fail_watch=False):
        self.validate=validate if validate is not None else {'valid':True,'spends_credits':False}
        self.fail_run=fail_run; self.fail_watch=fail_watch; self.calls=[]
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def call(self,name,args,**kw):
        self.calls.append((name,args))
        if name=='validate_workflow': return self.validate
        if name=='run_workflow':
            if self.fail_run: raise TimeoutError('response lost')
            return {'prompt_id':PID}
        if name=='job':
            if self.fail_watch: raise M.MCPError('watch unavailable')
            return {}
        raise AssertionError(name)


class MCPTests(unittest.TestCase):
    def run_fake(self,client,http,root):
        return M.execute({},root=root,config={},base='http://127.0.0.1:8188',runtime={},http=http,client_factory=lambda *_:client)
    def test_completed_job(self):
        with tempfile.TemporaryDirectory() as td:
            c=FakeClient(); out=self.run_fake(c,lambda *a,**k:OK,td)
            self.assertEqual(list(out),IM)
            self.assertEqual(out.execution['prompt_id'],PID)
            j=json.loads(Path(out.execution['journal']).read_text())
            self.assertEqual(j['phase'],'success')
            self.assertEqual([x[0] for x in c.calls],['validate_workflow','run_workflow'])
            self.assertIs(c.calls[-1][1]['confirm_spend'],False)
    def test_invalid_or_paid_never_submits(self):
        for value in ({'valid':False,'spends_credits':False},{'valid':True,'spends_credits':True},{'valid':True}):
            with tempfile.TemporaryDirectory() as td:
                c=FakeClient(value)
                with self.assertRaises(M.MCPError):self.run_fake(c,None,td)
                self.assertEqual([x[0] for x in c.calls],['validate_workflow'])
    def test_lost_submit_not_retried(self):
        with tempfile.TemporaryDirectory() as td:
            c=FakeClient(fail_run=True)
            with self.assertRaises(M.MCPError):self.run_fake(c,None,td)
            self.assertEqual([x[0] for x in c.calls].count('run_workflow'),1)
            self.assertEqual(json.loads(next(Path(td).glob('jobs/*/execution.json')).read_text())['phase'],'unconfirmed')
    def test_watch_error_read_only_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            c=FakeClient(fail_watch=True); values=iter([{},OK])
            out=self.run_fake(c,lambda *a,**k:next(values),td)
            self.assertEqual(list(out),IM)
            self.assertEqual([x[0] for x in c.calls],['validate_workflow','run_workflow','job'])
            self.assertIn('watch_warning',json.loads(Path(out.execution['journal']).read_text()))
    def test_local_only(self):
        for url in ('https://localhost:8188','http://example.org:8188','http://localhost:8188/path','http://localhost:8188/?a=1'):
            with self.assertRaises(M.MCPError):M.require_local(url)
    def test_tool_allowlist(self):
        c=M.Client('.',{},'http://localhost:8188','x')
        for name,args in [('install_node',{}),('job',{'action':'cancel'}),('run_workflow',{'confirm_spend':True})]:
            with self.assertRaises(M.MCPError): c.call(name,args)
    def test_dispatch(self):
        with patch.object(G,'run_comfy_api') as a,patch.object(G,'execute_mcp') as m:
            G.run_comfy({},backend='api'); a.assert_called_once(); m.assert_not_called()
            G.run_comfy({},backend='mcp'); m.assert_called_once(); a.assert_called_once()
    def test_region_graph(self):
        wf={'L1':{'class_type':'LoadImage'},'11':{'class_type':'VAEDecode'},'S1':{'class_type':'SaveImage','inputs':{'images':['11',0]}}}
        r=dict(x=16,y=20,width=64,height=80,source_width=512,source_height=512,feather=8)
        apply_region(wf,r)
        self.assertEqual(wf['S1']['inputs']['images'],['M5',0])
        self.assertEqual(wf['M5']['inputs']['destination'],['L1',0])
        self.assertEqual(wf['M3']['inputs']['x'],16)
        with self.assertRaises(ValueError):normalize_region(dict(r,x=500))
        with self.assertRaises(ValueError):normalize_region(dict(r,feather=100))
        with self.assertRaises(ValueError):normalize_region(dict(r,x=1.5))

if __name__=='__main__':unittest.main()
