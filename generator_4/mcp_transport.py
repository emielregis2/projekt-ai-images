"""Local-only MCP transport. No alternate submissions on errors. Standard library only."""
from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.error
import uuid
from pathlib import Path
from urllib.parse import urlparse


class ExecutionImages(list):
    """List-compatible return value preserving the old GUI/CLI contract."""
    def __init__(self, images=(), *, backend, prompt_id=None, journal=None):
        super().__init__(images)
        self.execution = dict(backend=backend, prompt_id=prompt_id)
        if journal:
            self.execution['journal'] = str(journal)


class MCPError(RuntimeError):
    pass


def require_local(url):
    u = urlparse(url)
    if u.scheme != 'http' or u.hostname not in ('127.0.0.1', 'localhost', '::1') or u.username or u.password or u.path not in ('', '/') or u.query or u.fragment or not u.port:
        raise MCPError('MCP requires an explicit local HTTP ComfyUI address.')
    return url.rstrip('/')


def read_settings(root):
    return json.loads((Path(root) / 'mcp_settings.json').read_text(encoding='utf-8-sig'))


def _atomic_json(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    # Dropbox/antywirus potrafi na chwile zablokowac swiezo zapisany plik (WinError 5/32): ponawiamy
    for attempt in range(40):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.25)


def _local_environment(root, config, base):
    root = Path(root).resolve()
    base = require_local(base)
    if require_local(config['url']) != base:
        raise MCPError('MCP and ComfyUI endpoint differ; no task submitted.')
    command = (root / config['command']).resolve()
    cli = (root / config['comfy_cli']).resolve()
    workspace = Path(config['comfy_workspace']).resolve()
    if not command.is_file() or not cli.is_file() or not (workspace / 'main.py').is_file():
        raise MCPError('MCP, comfy-cli or local ComfyUI workspace not found. Use direct API manually if needed.')
    home = root / '.mcp_home'
    local = home / 'AppData' / 'Local'
    ini = local / 'comfy-cli' / 'config.ini'
    ini.parent.mkdir(parents=True, exist_ok=True)
    expected = '[DEFAULT]\ndefault_workspace = '+str(workspace)+'\nenable_tracking = false\n'
    if not ini.exists() or ini.read_text(encoding='utf-8') != expected:
        ini.write_text(expected, encoding='utf-8')
    env = dict(os.environ)
    for key in list(env):
        if key.upper().startswith(('COMFY_', 'COMFYUI_')):
            env.pop(key)
    env.update(PYTHONUTF8='1', COMFY_BIN=str(cli), COMFY_NO_TELEMETRY='1', DO_NOT_TRACK='1',
               COMFY_PROJECT=str(root), COMFY_LOCAL_URL=base, COMFYUI_URL=base,
               USERPROFILE=str(home), HOME=str(home), LOCALAPPDATA=str(local),
               COMFY_CACHE_DIR=str(home/'cache'), COMFY_KNOWLEDGE_DISABLE='1')
    return command, env


class Client:
    def __init__(self, root, config, base, log_path):
        self.root, self.config, self.base, self.log_path = Path(root), config, base, Path(log_path)
        self.proc = None
        self.log = None
        self.messages = queue.Queue()
        self.seq = 0
        self.timeout = max(5, float(config.get('rpc_timeout_seconds', 90)))

    def __enter__(self):
        command, env = _local_environment(self.root, self.config, self.base)
        self.log = self.log_path.open('w', encoding='utf-8')
        try:
            self.proc = subprocess.Popen([str(command)], cwd=self.root, env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
                text=True, encoding='utf-8', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            threading.Thread(target=self._read, daemon=True).start()
            self.info = self.request('initialize', {'protocolVersion':'2025-11-25','capabilities':{},
                'clientInfo': {'name':'AIImagesGenerator3','version':'3.0'}}).get('serverInfo', {})
            self.request('notifications/initialized', notify=True)
            if self.info.get('name') != 'comfy-mcp':
                raise MCPError('Unexpected MCP server; no job submitted.')
            return self
        except BaseException:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.proc.stdout:
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict): self.messages.put(obj)
                except ValueError:
                    pass
        finally:
            self.messages.put(None)

    def request(self, method, params=None, *, notify=False, timeout=None, progress=None):
        self.seq += 1
        request_id = self.seq
        req = {'jsonrpc':'2.0','method':method}
        if params is not None: req['params'] = params
        if not notify: req['id'] = request_id
        try:
            self.proc.stdin.write(json.dumps(req, ensure_ascii=False)+'\n')
            self.proc.stdin.flush()
        except (OSError, ValueError) as e:
            raise MCPError(f'MCP write failed for {method}.') from e
        if notify: return None
        end = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            try:
                msg = self.messages.get(timeout=max(0.001, end-time.monotonic()))
            except queue.Empty as e:
                raise TimeoutError(f'MCP response timeout: {method}.') from e
            if msg is None: raise MCPError(f'MCP process ended during {method}.')
            if msg.get('method') == 'notifications/progress' and progress:
                p = msg.get('params', {})
                if p.get('progressToken') == request_id:
                    try: progress(p)
                    except Exception: pass
            if msg.get('id') == request_id:
                if 'error' in msg: raise MCPError(f'MCP JSON-RPC error for {method}: {str(msg["error"])[:300]}')
                if not isinstance(msg.get('result'), dict): raise MCPError('Invalid MCP result.')
                return msg['result']
            if time.monotonic() >= end:
                raise TimeoutError(f'MCP response timeout: {method}.')

    def call(self, name, args=None, *, timeout=None, progress=None):
        # Only the tools needed by the local generator. No installation/cloud/auth tool.
        if name not in {'server_info','validate_workflow','run_workflow','job'}:
            raise MCPError('Tool not allowed by the local generation transport.')
        args = dict(args or {})
        if name == 'job' and args.get('action') not in ('status','watch'):
            raise MCPError('Only read-only job operations are enabled.')
        if name == 'run_workflow' and args.get('confirm_spend') is not False:
            raise MCPError('Paid workflow execution is not allowed.')
        p = {'name':name,'arguments':args}
        if progress: p['_meta'] = {'progressToken': self.seq+1}
        r = self.request('tools/call', p, timeout=timeout, progress=progress)
        if r.get('isError'):
            raise MCPError(f'MCP tool {name} returned an error; see local job log.')
        if isinstance(r.get('structuredContent'), dict): return r['structuredContent']
        for item in r.get('content', []):
            if item.get('type') == 'text':
                try: result = json.loads(item['text'])
                except ValueError: continue
                if isinstance(result, dict): return result
        raise MCPError(f'MCP tool {name} returned no structured object.')

    def close(self):
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=3)
            except (subprocess.TimeoutExpired, OSError, ValueError):
                try: self.proc.terminate(); self.proc.wait(timeout=3)
                except (subprocess.TimeoutExpired, OSError):
                    try: self.proc.kill(); self.proc.wait(timeout=3)
                    except (subprocess.TimeoutExpired, OSError): pass
            try: self.proc.stdout.close()
            except (OSError, ValueError): pass
            self.proc = None
        if self.log is not None: self.log.close(); self.log = None

    def __exit__(self, *_): self.close()


def _emit(cb, kind, value=0, maximum=0, detail=''):
    if cb is not None: cb(kind, value, maximum, detail)


def _progress_adapter(cb, workflow):
    def event(p):
        msg = str(p.get('message', ''))
        m = re.fullmatch(r'node ([^:]+): (\d+)/(\d+)', msg)
        if m:
            node, v, total = m.groups()
            cls = workflow.get(node, {}).get('class_type', '')
            if cls in ('KSampler','KSamplerAdvanced','SamplerCustom','SamplerCustomAdvanced') and int(total)>0:
                _emit(cb,'progress',int(v),int(total),cls)
                return
        if msg:
            _emit(cb,'mcp_stage',detail=msg[:120])
    return event


def _history(http, base, pid, timeout):
    value = http(f'{base}/history/{pid}', timeout=timeout)
    if not isinstance(value, dict): raise MCPError('Invalid local job history response.')
    if pid not in value: return None
    h = value[pid]
    status = h.get('status', {})
    if status.get('status_str') != 'success':
        raise MCPError(f'ComfyUI job {pid} ended without confirmed success: {status.get("status_str", "unknown")}.')
    return [im for node in h.get('outputs', {}).values() for im in node.get('images', [])]


def execute(workflow, *, root, config, base, runtime, http, on_event=None, client_factory=Client):
    base = require_local(base)
    root = Path(root)
    job_dir = root/'jobs'/(time.strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:12])
    job_dir.mkdir(parents=True, exist_ok=False)
    file = job_dir/'workflow.json'
    _atomic_json(file, workflow)
    journal = job_dir/'execution.json'
    state = {'backend':'mcp','phase':'prepared','workflow':str(file),'prompt_id':None,'started_at':time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    _atomic_json(journal,state)
    pid = None
    submitted = False
    try:
        _emit(on_event,'mcp_stage',detail='MCP: connecting and validating workflow')
        with client_factory(root, config, base, job_dir/'mcp.stderr.log') as client:
            state['server'] = client.info
            validation = client.call('validate_workflow', {'workflow_path':str(file)})
            state['validation'] = {k:validation.get(k) for k in ('valid','spends_credits','errors','warnings')}
            if validation.get('valid') is not True or validation.get('spends_credits') is not False:
                raise MCPError('Workflow not confirmed valid and free; no job submitted.')
            state['phase']='submitting'
            _atomic_json(journal,state)
            submitted = True  # even if response lost, never submit a duplicate
            result = client.call('run_workflow', {'workflow_path':str(file),'wait':False,'confirm_spend':False})
            pid = result.get('prompt_id')
            if not isinstance(pid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',pid):
                pid=None; raise MCPError('No valid prompt ID returned; job may be running. Do not retry automatically.')
            state.update(phase='submitted',prompt_id=pid)
            _atomic_json(journal,state)
            _emit(on_event,'mcp_stage',detail=f'MCP: queued {pid[:8]}')
            deadline = time.monotonic() + max(30,float(runtime.get('job_timeout_seconds',1800)))
            watch_seconds = max(10,min(120,float(config.get('watch_seconds',30))))
            poll = max(.25,float(runtime.get('history_poll_seconds',1)))
            htimeout = max(2,float(runtime.get('history_request_timeout',15)))
            failures=0; watch_ok=True
            while time.monotonic() < deadline:
                try:
                    images=_history(http,base,pid,htimeout)
                    failures=0
                except (urllib.error.URLError,TimeoutError,OSError):
                    failures+=1
                    if failures >= max(1,int(runtime.get('max_history_failures',3))):
                        raise ConnectionError(f'Lost history for job {pid}; it may still be running. No duplicate submitted.') from None
                    time.sleep(poll); continue
                if images is not None:
                    if not images: raise MCPError(f'Job {pid} completed without image output.')
                    state.update(phase='success',image_count=len(images),outputs=images)
                    _atomic_json(journal,state)
                    _emit(on_event,'mcp_stage',detail='MCP: completed, saving output')
                    return ExecutionImages(images,backend='mcp',prompt_id=pid,journal=journal)
                remaining = deadline-time.monotonic()
                if watch_ok and remaining>=10:
                    bound=min(watch_seconds,remaining)
                    try:
                        client.call('job',{'action':'watch','prompt_id':pid,'timeout_seconds':bound},
                                    timeout=bound+10,progress=_progress_adapter(on_event,workflow))
                    except (MCPError,TimeoutError,OSError) as exc:
                        # Read-only fallback handles a lost watcher; NEVER rerun the workflow.
                        watch_ok=False
                        state['watch_warning']=str(exc)[:300]
                        _atomic_json(journal,state)
                        _emit(on_event,'mcp_stage',detail='MCP: watching via local history')
                else:
                    time.sleep(poll)
            raise TimeoutError(f'Job {pid} still not confirmed; no duplicate submitted.')
    except BaseException as exc:
        state['phase'] = 'unconfirmed' if submitted else 'failed_before_submit'
        state['error'] = str(exc)[:500]
        _atomic_json(journal,state)
        if isinstance(exc,Exception) and submitted:
            raise MCPError(f'{exc} Journal: {journal}. Do not start a duplicate before checking the queue.') from exc
        raise
