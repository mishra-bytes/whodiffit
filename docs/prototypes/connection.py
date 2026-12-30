"""Prototype of the connection check in SECURITY.md section 2.3. Needs httpx2 and the openssl command."""
import os, subprocess, tempfile
os.chdir(tempfile.mkdtemp())
for n in ("good.test", "other.test"):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", n + ".key", "-out", n + ".pem", "-days", "2", "-subj", "/CN=" + n, "-addext", "subjectAltName=DNS:" + n], check=True, capture_output=True)
import httpx2 as h, httpcore2 as c, ipaddress, ssl, threading, http.server, time, gzip, socket
hits=[]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        hits.append((s.path,s.headers['host']))
        if s.path=='/slow':
            s.send_response(200); s.end_headers()
            for _ in range(100):
                s.wfile.write(b'x'); s.wfile.flush(); time.sleep(.2)
            return
        s.send_response(200); s.send_header('content-length','2'); s.end_headers(); s.wfile.write(b'ok')
    def log_message(*a): pass
    def handle(s):
        try: super().handle()
        except OSError: pass
def serve(cert):
    s=http.server.ThreadingHTTPServer(('127.0.0.1',0),H)
    if cert:
        x=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); x.load_cert_chain(cert+'.pem',cert+'.key'); s.socket=x.wrap_socket(s.socket,server_side=True)
    threading.Thread(target=s.serve_forever,daemon=True).start(); return s.server_port
class Refused(Exception): pass
BLOCK=[ipaddress.ip_network(n) for n in('169.254.0.0/16','fe80::/10','0.0.0.0/8')]
class Pinned(c.NetworkBackend):
    def __init__(s,resolve,private): s.r,s.p,s.b=resolve,private,c.SyncBackend(); s.used=[]
    def connect_tcp(s,host,port,timeout=None,local_address=None,socket_options=None):
        ips=[ipaddress.ip_address(i) for i in s.r(host)]
        for ip in ips:
            ip=getattr(ip,'ipv4_mapped',None) or ip
            if any(ip.version==n.version and ip in n for n in BLOCK) or ip.is_multicast or not(ip.is_global or any(ip in n for n in s.p)): raise Refused(f'{host} -> {ip}')
        s.used.append(str(ips[0])); return s.b.connect_tcp(str(ips[0]),port,timeout,local_address,socket_options)
    def connect_unix_socket(s,*a,**k): raise Refused('unix')
class T(h.HTTPTransport):
    def __init__(s,ctx,backend,guard):
        super().__init__(verify=ctx,trust_env=False); s._pool.close(); s._pool=c.ConnectionPool(ssl_context=ctx,network_backend=backend); s.guard=guard
    def handle_request(s,req): s.guard(req); return super().handle_request(req)
def guard(req):
    if req.headers.get_list('host')!=[req.url.netloc.decode()]: raise Refused('host header')
    if 'x-extra' in req.headers: raise Refused('unlisted header')
lo=[ipaddress.ip_network('127.0.0.1/32')]
def go(name,url,ips,private=lo,ca='good.test.pem',**kw):
    b=Pinned(lambda _:ips,private); ctx=ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context(); n=len(hits)
    try:
        with h.Client(transport=T(ctx,b,guard),trust_env=False) as k: r=k.get(url,**kw).text
    except Exception as e: r=type(e).__name__+': '+str(e)[:90]
    print(name.ljust(38),r,'| reached server:',len(hits)>n)
p=serve('good.test'); q=serve('other.test'); u=f'https://good.test:{p}/a'
go('approved private address',u,['127.0.0.1'])
go('private address not approved',u,['127.0.0.1'],private=[])
go('cloud metadata address',u,['169.254.169.254'],private=[ipaddress.ip_network('0.0.0.0/0')])
go('one good, one bad address',u,['127.0.0.1','10.0.0.5'])
go('mapped IPv6 loopback',u,['::ffff:127.0.0.1'],private=[])
go('right address, wrong certificate',f'https://good.test:{q}/a',['127.0.0.1'],ca='other.test.pem')
go('certificate not approved',u,['127.0.0.1'],ca=None)
go('other Host header',u,['127.0.0.1'],headers={'host':'evil.test'})
class A(h.Auth):
    def auth_flow(s,r): r.headers['x-extra']='1'; yield r
go('auth hook adds a header later',u,['127.0.0.1'],auth=A())
# whole-reply deadline and limits
b=Pinned(lambda _:['127.0.0.1'],lo); t=time.monotonic()
with h.Client(transport=T(ssl.create_default_context(cafile='good.test.pem'),b,guard),trust_env=False,timeout=5) as k:
    with k.stream('GET',f'https://good.test:{p}/slow') as r:
        for x in r.iter_raw():
            if time.monotonic()-t>1: break
print('slow reply stopped after %.1fs; a 5 s read timeout alone would allow 20 s'%(time.monotonic()-t))
