"""Experimental official Sign in with ChatGPT plan-usage client.
Local personal project. No consumer session cookies, API keys or paid fallback.
Web app V6.4 may opt into Windows-encrypted saved credentials via account_store.
The standalone connection test still uses an in-memory session.
"""
from __future__ import annotations
import base64, hashlib, hmac, json, os, re, secrets, tempfile, time, uuid, webbrowser
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

AUTH='https://auth.openai.com'
API='https://api.openai.com/v1'
AUTHORIZE=AUTH+'/api/accounts/authorize'
TOKEN=AUTH+'/api/accounts/oauth/token'
DISCOVERY=AUTH+'/.well-known/openid-configuration'
JWKS=AUTH+'/.well-known/jwks.json'
SCOPES='openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
REQUIRED={'resource.invoke','chatgpt.tokens.use.direct'}
USAGE='https://chatgpt.com/settings/usage'
MAX_RESPONSE=8*1024*1024
class CloudError(Exception):pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=build_opener(NoRedirect())

def retry_file_lock(operation,*args,**kwargs):
    # Windows can briefly deny replacement while a reader or scanner holds a
    # handle. Retry only local sharing/access errors, never a cloud request.
    delays=(0.05,0.10,0.20,0.40,0.80,1.00)
    for delay in (*delays,None):
        try:return operation(*args,**kwargs)
        except PermissionError as exc:
            if delay is None or getattr(exc,'winerror',None) not in (5,32,33):raise
            time.sleep(delay)


def atomic_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.tmp-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(obj,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        retry_file_lock(os.replace,tmp,path)
    except BaseException:
        # A cleanup failure must not hide the original failure or overwrite
        # the old checkpoint. Temporary files are not considered checkpoints.
        try:retry_file_lock(Path(tmp).unlink,missing_ok=True)
        except OSError:pass
        raise

def read_json(path):return json.loads(Path(path).read_text('utf-8'))

def http(url,*,body=None,form=None,token=None,timeout=60):
    allowed={AUTHORIZE,TOKEN,DISCOVERY,JWKS,API+'/models',API+'/responses'}
    if url not in allowed:raise CloudError('Unapproved endpoint')
    if body is not None and form is not None:raise CloudError('Conflicting request encoding')
    headers={'Accept':'application/json'};data=None
    if body is not None:
        data=json.dumps(body,ensure_ascii=False,allow_nan=False).encode();headers['Content-Type']='application/json';headers['Accept']='text/event-stream'
    if form is not None:data=urlencode(form).encode();headers['Content-Type']='application/x-www-form-urlencoded'
    if token is not None:
        if not isinstance(token,str) or not token or any(c.isspace() for c in token):raise CloudError('Invalid session credential')
        headers['Authorization']='Bearer '+token
    try:return OPENER.open(Request(url,data=data,headers=headers),timeout=timeout)
    except HTTPError as e:
        code=e.code;e.close()
        raise CloudError(f'Provider HTTP {code}; no automatic retry or paid fallback. Check connection and ChatGPT usage.') from None
    except (URLError,TimeoutError,OSError):raise CloudError('Network request failed. No automatic retry.') from None

def json_request(url,**kw):
    with http(url,**kw) as r:
        data=r.read(MAX_RESPONSE+1)
    if len(data)>MAX_RESPONSE:raise CloudError('Oversized provider response')
    try:return json.loads(data)
    except (ValueError,UnicodeError):raise CloudError('Invalid provider response') from None

def challenge(verifier):return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).decode().rstrip('=')
def issued_id(value):return isinstance(value,str) and bool(re.fullmatch(r'oaiapp_[A-Za-z0-9_-]{1,250}',value))
def make_params(host,redirect,state,nonce,verifier,client=None):
    if not host.startswith('urn:uuid:') or (client is not None and not issued_id(client)):raise CloudError('Invalid local registration')
    p=dict(client_id=client or 'dynamic_agent_client',ext_agent_host_id=host,response_type='code',redirect_uri=redirect,scope=SCOPES,resource=API,state=state,nonce=nonce,code_challenge_method='S256',code_challenge=challenge(verifier))
    if client is None:p['agent_name_hint']='StreamCut'
    return p

def callback(path,state,client=None):
    u=urlsplit(path)
    if u.path!='/auth/callback' or len(u.query)>16384:raise CloudError('Invalid callback')
    q=parse_qs(u.query,keep_blank_values=True)
    if any(len(v)!=1 for v in q.values()):raise CloudError('Ambiguous callback')
    d={k:v[0] for k,v in q.items()}
    if not hmac.compare_digest(d.get('state',''),state):raise CloudError('Invalid callback state')
    if 'error' in d:raise CloudError('Authorization declined or unavailable')
    cid=d.get('client_id',client)
    if not issued_id(cid) or (client and cid!=client) or not d.get('code'):raise CloudError('Incomplete or mismatched registration')
    return cid,d['code']

def verify_id(token,client,nonce,*,key=None):
    import jwt
    # Only accept a supported asymmetric signature from the published JWKS.
    try:
        header=jwt.get_unverified_header(token)
        if header.get('alg')!='RS256' or not header.get('kid'):raise ValueError('Unsupported ID signature')
        if key is None:
            discovery=json_request(DISCOVERY)
            if discovery.get('issuer')!=AUTH or discovery.get('jwks_uri')!=JWKS:raise ValueError('OIDC metadata mismatch')
            keys=json_request(JWKS).get('keys',[])
            candidates=[k for k in keys if k.get('kid')==header['kid'] and k.get('kty')=='RSA' and k.get('use','sig')=='sig' and k.get('alg','RS256')=='RS256']
            if len(candidates)!=1:raise ValueError('Missing signing key')
            key=jwt.PyJWK.from_dict(candidates[0],algorithm='RS256').key
        claims=jwt.decode(token,key,algorithms=['RS256'],audience=client,issuer=AUTH,options={'require':['exp','iat','iss','aud','sub','nonce']})
        if not hmac.compare_digest(claims['nonce'],nonce) or not isinstance(claims['sub'],str) or not claims['sub']:raise ValueError('ID nonce/identity mismatch')
        aud=claims['aud']
        if (isinstance(aud,list) and len(aud)>1 and claims.get('azp')!=client) or ('azp' in claims and claims['azp']!=client):raise ValueError('ID authorized party mismatch')
        return claims
    except Exception:raise CloudError('ID token could not be verified. No credentials saved.') from None

def token_set(data,client,nonce,previous=None,*,verify=verify_id):
    if not isinstance(data,dict) or not isinstance(data.get('id_token'),str) or not isinstance(data.get('access_token'),str) or not data['access_token'] or str(data.get('token_type','')).lower()!='bearer':raise CloudError('Incomplete token exchange')
    claims=verify(data['id_token'],client,nonce)
    if previous and claims['sub']!=previous['subject']:raise CloudError('Sign-in does not match saved account')
    scopes=set(str(data.get('scope','')).split())
    if not REQUIRED<=scopes:raise CloudError('ChatGPT plan permission not granted. No inference attempted.')
    expiry=data.get('expires_in')
    if type(expiry) not in (int,float) or not 0<expiry<=86400*7:raise CloudError('Invalid session lifetime')
    return Session(client,claims['sub'],claims.get('email',''),data['access_token'],data.get('refresh_token'),scopes,time.time()+expiry)

class Session:
    def __init__(self,client,subject,email,access,refresh,scopes,expiry):
        self.client=client;self.subject=subject;self.email=email;self._access=access;self._refresh=refresh;self.scopes=scopes;self.expiry=expiry;self.on_renew=None
    def __repr__(self):return '<StreamCut ChatGPT session; credentials redacted>'
    def access(self):
        if not self._access or not REQUIRED<=self.scopes:raise CloudError('Session unavailable; sign in again. No fallback.')
        if time.time()>=self.expiry-30:self.renew()
        return self._access
    def renew(self):
        # Official OAuth refresh, with optional protected persistence callback. No inference retry.
        if not isinstance(self._refresh,str) or not self._refresh:raise CloudError('Session expired; sign in again. No fallback.')
        try:
            d=json_request(TOKEN,form=dict(grant_type='refresh_token',client_id=self.client,refresh_token=self._refresh,resource=API))
            scopes=set(str(d['scope']).split()) if 'scope' in d else set(self.scopes)
            access=d.get('access_token');refresh=d.get('refresh_token',self._refresh);expiry=d.get('expires_in')
            if not REQUIRED<=scopes or not isinstance(access,str) or not access or any(c.isspace() for c in access) or not isinstance(refresh,str) or not refresh or str(d.get('token_type','')).lower()!='bearer' or type(expiry) not in (int,float) or not 30<expiry<=86400*7:raise CloudError('Invalid refresh response or plan grant.')
            self._access,self._refresh,self.scopes,self.expiry=access,refresh,scopes,time.time()+expiry
            if self.on_renew:self.on_renew(self)
        except Exception:
            # The old refresh token may already have rotated. Do not repeat the grant.
            self.clear();raise CloudError('Could not renew the session; sign in again. No automatic retry or fallback.') from None
    def models(self):
        rows=json_request(API+'/models',token=self.access()).get('models',[])
        return [{'slug':m['slug'],'display_name':m.get('display_name',m['slug'])} for m in rows if isinstance(m,dict) and m.get('visibility')=='list' and isinstance(m.get('slug'),str)]
    def clear(self):self._access=None;self._refresh=None;self.scopes=set()

def sign_in(state_dir):
    # The proof of concept retains only host/registration identifiers, not tokens.
    # It is single-profile and requires explicit sign-in per process.
    import jwt  # Fail before opening browser when cryptographic dependency missing.
    state_dir=Path(state_dir);state_dir.mkdir(parents=True,exist_ok=True)
    hostfile=state_dir/'host.json';regfile=state_dir/'registration.json'
    if not hostfile.exists():atomic_json(hostfile,{'host':'urn:uuid:'+str(uuid.uuid4())})
    host=read_json(hostfile)['host'];old=read_json(regfile) if regfile.exists() else None
    client=old['client_id'] if old else None
    state,nonce,verifier=(secrets.token_urlsafe(32),secrets.token_urlsafe(32),secrets.token_urlsafe(64))
    result={}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if urlsplit(self.path).path!='/auth/callback':self.send_error(404);return
            try:result['callback']=callback(self.path,state,client);message=b'Callback received. Return to StreamCut to complete verification.';status=200
            except CloudError as e:
                # Ignore invalid-state callbacks; they must not consume the attempt.
                if str(e)=='Invalid callback state':self.send_error(400);return
                result['error']=str(e);message=b'Authorization was not completed. Return to StreamCut.';status=400
            self.send_response(status);self.send_header('Content-Type','text/plain; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Length',str(len(message)));self.end_headers();self.wfile.write(message)
    with HTTPServer(('127.0.0.1',0),Handler) as server:
        server.timeout=1;redirect=f'http://127.0.0.1:{server.server_port}/auth/callback'
        params=make_params(host,redirect,state,nonce,verifier,client)
        if not webbrowser.open(AUTHORIZE+'?'+urlencode(params)):raise CloudError('Could not open browser')
        deadline=time.monotonic()+180
        while not result and time.monotonic()<deadline:server.handle_request()
    if 'callback' not in result:raise CloudError(result.get('error','Sign-in timed out'))
    cid,code=result['callback']
    data=json_request(TOKEN,form=dict(grant_type='authorization_code',client_id=cid,code=code,code_verifier=verifier,redirect_uri=redirect,resource=API))
    session=token_set(data,cid,nonce,old)
    atomic_json(regfile,{'client_id':cid,'subject':session.subject})
    return session

def read_sse(lines,usage_observer=None):
    # Parse SSE data records; only a completed terminal event may commit output.
    text=[];pending=[];total=0;done=False
    def consume(raw):
        nonlocal done
        if raw=='[DONE]':return
        try:e=json.loads(raw)
        except ValueError:raise CloudError('Malformed response event') from None
        if not isinstance(e,dict):raise CloudError('Malformed response event')
        kind=e.get('type')
        if kind in ('response.failed','response.incomplete','error','response.refusal.delta','response.refusal.done'):raise CloudError('Model request failed, was incomplete, or declined. No output committed; check usage.')
        if kind=='response.output_text.delta':
            if not isinstance(e.get('delta'),str):raise CloudError('Malformed text delta')
            text.append(e['delta'])
        if kind=='response.completed':
            if e.get('response',{}).get('status','completed')!='completed':raise CloudError('Invalid completion')
            usage=e.get('response',{}).get('usage')
            if usage_observer is not None and isinstance(usage,dict):
                usage_observer({k:v for k,v in usage.items() if k in ('input_tokens','output_tokens','total_tokens') and type(v) is int and v>=0})
            done=True
    for line in lines:
        total+=len(line)
        if total>MAX_RESPONSE:raise CloudError('Response exceeds local limit')
        try:s=line.decode('utf-8').rstrip('\r\n') if isinstance(line,bytes) else line.rstrip('\r\n')
        except UnicodeError:raise CloudError('Invalid response encoding') from None
        if not s:
            if pending:consume('\n'.join(pending));pending=[]
            if done:break
        elif s.startswith('data:'):pending.append(s[5:].lstrip(' '))
    if pending and not done:consume('\n'.join(pending))
    output=''.join(text).strip()
    if not done or not output:raise CloudError('No complete model output; no result committed')
    return output

def respond(session,model,content,instructions,*,usage_observer=None):
    if not isinstance(model,str) or not model or not isinstance(content,list) or not content:raise CloudError('Invalid model request')
    if any(not isinstance(x,dict) or x.get('type') not in ('input_text','input_image') for x in content):raise CloudError('Only text and still image evidence supported')
    body=dict(model=model,input=[dict(role='user',content=content)],instructions=instructions,store=False,stream=True)
    if len(json.dumps(body,ensure_ascii=False).encode())>12*1024*1024:raise CloudError('Evidence exceeds per-request limit')
    token=session.access()
    try:
        with http(API+'/responses',body=body,token=token,timeout=300) as r:
            return read_sse(r,usage_observer)
    except TimeoutError:
        raise CloudError('Timed out waiting for streamed AI output. Validated progress retained. Resume the saved job to retry unfinished work. This attempt may count toward usage.') from None
    except (ConnectionError, OSError):
        raise CloudError('AI connection interrupted during response. No automatic retry. Check your connection and resume the saved job.') from None

def end_session(session):
    """Best-effort revocation of renewable session, then clear memory unconditionally."""
    refresh=session._refresh
    try:
        if not refresh:return False
        discovery=json_request(DISCOVERY)
        endpoint=discovery.get('revocation_endpoint','')
        u=urlsplit(endpoint)
        if discovery.get('issuer')!=AUTH or u.scheme!='https' or u.netloc!='auth.openai.com' or not u.path.startswith('/') or u.query or u.fragment:return False
        data=urlencode(dict(token=refresh,token_type_hint='refresh_token',client_id=session.client)).encode()
        with OPENER.open(Request(endpoint,data=data,headers={'Content-Type':'application/x-www-form-urlencoded'}),timeout=15) as r:return r.status==200
    except Exception:return False
    finally:session.clear()
