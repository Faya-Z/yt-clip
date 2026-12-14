"""Windows user-bound DPAPI storage for the official OAuth session.
Never send credentials to the browser or store them in plaintext. Callers serialize
all access via job_runner.locked(STATE_DIR), including token rotation and revocation.
"""
from __future__ import annotations
import ctypes, json, math, os, tempfile, time
from pathlib import Path
import cloud_editor as cloud

MAX_BYTES=256*1024
CHECK_INTERVAL=900

def dpapi(data:bytes, *, decrypt=False):
    if os.name!='nt':raise cloud.CloudError('Encrypted account storage requires Windows.')
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]
    buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    source=Blob(len(data),buf);out=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True);kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    args=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes=args;fn.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    try:
        if not fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(out)):
            raise cloud.CloudError('Windows could not access protected account credentials.')
        if not 0<out.cbData<=MAX_BYTES:raise cloud.CloudError('Invalid protected account size.')
        return ctypes.string_at(out.pbData,out.cbData)
    finally:
        ctypes.memset(buf,0,len(data))
        if out.pbData:
            ctypes.memset(out.pbData,0,out.cbData);kernel.LocalFree(out.pbData)

class Store:
    def __init__(self,root,*,protect=None,unprotect=None):
        self.root=Path(root);self.secret=self.root/'account.dpapi';self.public=self.root/'account_status.json'
        self.protect=protect or (lambda b:dpapi(b));self.unprotect=unprotect or (lambda b:dpapi(b,decrypt=True))
        self.supported=os.name=='nt' or (protect is not None and unprotect is not None)
    def state(self,status,detail,*,model='',checked=None):
        result=dict(status=status,detail=detail,model=model,checked=int(time.time()) if checked is None else checked)
        cloud.atomic_json(self.public,result);return result
    def status(self):
        if not self.supported:return dict(status='unsupported',detail='Saved account connection is supported on Windows.',model='',checked=0,saved=False)
        if not self.secret.is_file():return dict(status='disconnected',detail='Connect your ChatGPT account once.',model='',checked=0,saved=False)
        try:
            d=cloud.read_json(self.public)
            if d['status'] not in ('connected','unverified','reconnect') or not isinstance(d['checked'],int):raise ValueError()
            # Expose only known public fields. Do not forward arbitrary stored JSON.
            return {k:d[k] for k in ('status','detail','model','checked')}|{'saved':True}
        except (OSError,ValueError,KeyError,TypeError):return dict(status='unverified',detail='Saved login needs verification.',model='',checked=0,saved=True)
    def save(self,s):
        if not self.supported:raise cloud.CloudError('Encrypted account storage requires Windows.')
        obj=dict(schema=1,client=s.client,subject=s.subject,access=s._access,refresh=s._refresh,scopes=sorted(s.scopes),expiry=s.expiry)
        data=json.dumps(obj,allow_nan=False,separators=(',',':')).encode()
        if not 0<len(data)<MAX_BYTES:raise cloud.CloudError('Invalid account size.')
        encrypted=self.protect(data)
        if not 0<len(encrypted)<=MAX_BYTES:raise cloud.CloudError('Invalid protected account size.')
        self.root.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix='.account-',dir=self.root)
        try:
            with os.fdopen(fd,'wb') as f:f.write(encrypted);f.flush();os.fsync(f.fileno())
            os.replace(name,self.secret)
        finally:
            if os.path.exists(name):os.unlink(name)
    def load(self):
        try:
            if not self.supported or not 0<self.secret.stat().st_size<=MAX_BYTES:raise ValueError()
            d=json.loads(self.unprotect(self.secret.read_bytes()))
            if d['schema']!=1 or not cloud.issued_id(d['client']) or not isinstance(d['subject'],str) or not d['subject']:raise ValueError()
            reg=cloud.read_json(self.root/'registration.json')
            if reg['client_id']!=d['client'] or reg['subject']!=d['subject']:raise ValueError()
            for k in ('access','refresh'):
                if not isinstance(d[k],str) or not d[k] or any(c.isspace() for c in d[k]):raise ValueError()
            if not isinstance(d['scopes'],list) or not cloud.REQUIRED<=set(d['scopes']) or type(d['expiry']) not in (int,float) or not math.isfinite(d['expiry']):raise ValueError()
            s=cloud.Session(d['client'],d['subject'],'',d['access'],d['refresh'],set(d['scopes']),d['expiry'])
            s.on_renew=self.save;return s
        except (OSError,ValueError,TypeError,KeyError,cloud.CloudError):raise cloud.CloudError('Saved login cannot be opened. Reconnect ChatGPT.') from None
    def verify(self,s):
        models=s.models()
        if not models:raise cloud.CloudError('No advertised models returned.')
        def norm(x):return ''.join(c for c in x.casefold() if c.isalnum())
        chosen=[m for m in models if norm(m['slug']) in ('gpt63astra','gpt63astrastandard') or norm(m['display_name']) in ('gpt63astra','gpt63astrastandard')]
        # A green status means authenticated metadata access, not inference or allowance.
        detail='ChatGPT account verified. No AI generation used.' if len(chosen)==1 else 'Account verified, but GPT-6.3 Astra was not uniquely advertised. Choose an available model explicitly.'
        self.state('connected',detail,model=chosen[0]['slug'] if len(chosen)==1 else '')
        return models
    def failed(self,s=None,error=None):
        reason=str(error or '')
        reconnect=s is None or not s._access or 'HTTP 401' in reason or 'HTTP 403' in reason
        self.state('reconnect' if reconnect else 'unverified','Reconnect ChatGPT to verify access.' if reconnect else 'Connection could not be verified. Check network or plan access, then check again.')
    def connect(self):
        if not self.supported:raise cloud.CloudError('Saved account connection requires Windows.')
        s=None
        try:
            s=cloud.sign_in(self.root)
            if not isinstance(s._refresh,str) or not s._refresh:raise cloud.CloudError('The provider did not grant a renewable login.')
            self.save(s);s.on_renew=self.save;self.verify(s)
        except Exception as e:self.failed(s,e);raise
        finally:
            if s:s.clear()
    def check(self):
        s=None
        try:s=self.load();self.verify(s)
        except Exception as e:self.failed(s,e);raise
        finally:
            if s:s.clear()
    def disconnect(self):
        s=None;revoked=False
        try:
            if self.secret.exists():
                s=self.load();revoked=cloud.end_session(s)
        except Exception:pass
        finally:
            if s:s.clear()
            self.secret.unlink(missing_ok=True);self.public.unlink(missing_ok=True)
        return revoked
