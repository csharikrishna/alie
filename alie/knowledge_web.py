"""Public HTTPS only, DNS-pinned connections; trusted SearXNG is a separate local route.
Run network/extraction operations in a bounded child via knowledge_cli.
"""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from urllib.parse import urlsplit, urljoin, urlencode, urlunsplit, unquote
from .common import ContractError, strict_json
from .knowledge_store import text, limit_int, MAX_TEXT

MAX_WIRE=2*1024**2


def public_url(url):
    text(url,4096,'URL')
    if any(ord(c)<33 or ord(c)==127 or c=='\\' for c in url):raise ContractError('unsafe URL characters')
    try:
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username is not None or p.password is not None or p.port not in (None,443):raise ValueError()
        host=p.hostname.encode('idna').decode('ascii').lower().rstrip('.')
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?',host) or '.' not in host or len(host)>253 or any(not label or len(label)>63 or label.startswith('-') or label.endswith('-') for label in host.split('.')):raise ValueError()
        # No IP literals, numeric aliases, internal suffixes or single-label names.
        if not re.search(r'[a-z]',host.split('.')[-1]) or host.endswith(('.localhost','.local','.internal','.test','.invalid','.onion','.home.arpa')):raise ValueError()
        target=(p.path or '/')+('?' + p.query if p.query else '')
        target.encode('ascii')
        if target.startswith('//'):raise ValueError()
        return urlunsplit(('https',host,p.path or '/',p.query,'')),host,target
    except (ValueError,UnicodeError) as e:raise ContractError('public HTTPS URL required') from e


def reject_url_credentials(url):
    """Check bounded nested percent encodings without changing the wire URL."""
    from .knowledge_repository import reject_credentials
    for _ in range(5):
        reject_credentials(url)
        decoded=unquote(url)
        if decoded==url:return
        url=decoded
    raise ContractError('excessive nested URL encoding')


def media_type(response):
    values=response.headers.get_all('Content-Type') or []
    if len(values)!=1:raise ContractError('missing or ambiguous content type')
    return response.headers.get_content_type()


def public_addresses(host):
    entries=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM,proto=socket.IPPROTO_TCP)
    addresses=[]
    for family,_,_,_,sockaddr in entries:
        if family not in (socket.AF_INET,socket.AF_INET6):raise ContractError('unexpected DNS address family')
        ip=ipaddress.ip_address(sockaddr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified or getattr(ip,'ipv4_mapped',None) or (ip.version==6 and (ip in ipaddress.ip_network('64:ff9b::/96') or ip in ipaddress.ip_network('64:ff9b:1::/48') or ip.sixtofour or ip.teredo)):
            raise ContractError('DNS includes prohibited network destination')
        if (family,sockaddr) not in addresses:addresses.append((family,sockaddr))
    if not addresses or len(addresses)>16:raise ContractError('DNS address limit')
    return addresses


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,addresses,timeout):
        super().__init__(host,443,timeout=timeout,context=ssl.create_default_context());self.addresses=addresses
    def connect(self):
        deadline=time.monotonic()+self.timeout
        for family,addr in self.addresses:
            raw=socket.socket(family,socket.SOCK_STREAM)
            try:
                remaining=deadline-time.monotonic()
                if remaining<=0:raise TimeoutError('connection deadline')
                raw.settimeout(remaining);raw.connect(addr)
                if ipaddress.ip_address(raw.getpeername()[0])!=ipaddress.ip_address(addr[0]):raise ContractError('peer address mismatch')
                # TLS verifies original hostname, never the numeric DNS address.
                self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
                return
            except OSError:
                raw.close()
            except BaseException:
                raw.close();raise
        raise ContractError('public HTTPS connection failed')


def read_response(res,deadline,maximum=MAX_WIRE):
    encodings=res.headers.get_all('Content-Encoding') or []
    if len(encodings)>1 or (encodings and encodings[0].lower().strip()!='identity'):raise ContractError('compressed or ambiguous response encoding rejected')
    lengths=res.headers.get_all('Content-Length') or []
    transfers=res.headers.get_all('Transfer-Encoding') or []
    if len(lengths)>1 or len(transfers)>1 or (lengths and transfers):raise ContractError('ambiguous response framing')
    if transfers and transfers[0].lower().strip()!='chunked':raise ContractError('unsupported transfer encoding')
    if lengths and (not re.fullmatch(r'[0-9]{1,12}',lengths[0]) or int(lengths[0])>maximum):raise ContractError('response too large or invalid')
    out=bytearray()
    while True:
        if time.monotonic()>=deadline:raise ContractError('response deadline exceeded')
        piece=res.read1(min(16384,maximum+1-len(out)))
        if not piece:break
        out.extend(piece)
        if len(out)>maximum:raise ContractError('response size limit')
    if lengths and len(out)!=int(lengths[0]):raise ContractError('truncated response')
    return bytes(out)


def fetch(url):
    deadline=time.monotonic()+20;seen=set();history=[]
    for _ in range(5):
        normalized,host,target=public_url(url)
        reject_url_credentials(normalized)
        if normalized in seen:raise ContractError('redirect loop')
        seen.add(normalized);history.append(normalized)
        addresses=public_addresses(host)
        remaining=deadline-time.monotonic()
        if remaining<=0:raise ContractError('fetch deadline exceeded')
        conn=PinnedHTTPS(host,addresses,min(5,remaining))
        try:
            conn.request('GET',target,headers={'User-Agent':'ALIE-Research/0.12','Accept':'text/html,text/plain,application/xhtml+xml','Accept-Encoding':'identity','Connection':'close'})
            res=conn.getresponse()
            if res.status in (301,302,303,307,308):
                locations=res.headers.get_all('Location') or []
                if len(locations)!=1 or not locations[0] or any(ord(c)<33 or ord(c)==127 or c=='\\' for c in locations[0]):raise ContractError('invalid redirect')
                url=urljoin(normalized,locations[0]);continue
            if res.status!=200:raise ContractError(f'website HTTP {res.status}')
            content_type=media_type(res)
            if content_type not in ('text/html','text/plain','application/xhtml+xml'):raise ContractError('unsupported web media type')
            data=read_response(res,deadline)
            if content_type=='text/plain':
                try:body=data.decode('utf-8-sig')
                except UnicodeError as e:raise ContractError('UTF-8 plain text required') from e
                parser='utf8-v1'
            else:
                # Reuse upstream parser, never its network download helpers.
                try:from trafilatura import extract
                except ImportError as e:raise ContractError('install reviewed Trafilatura before HTML retrieval') from e
                body=extract(data,url=normalized,include_comments=False,include_tables=True,output_format='txt',favor_precision=True)
                parser='trafilatura'
            return {'url':normalized,'redirects':history,'title':host,'body':text(body,MAX_TEXT,'extracted content'),'parser':parser,'raw':data}
        finally:conn.close()
    raise ContractError('redirect limit exceeded')


def discovery_row(item, *, snippet_key='snippet'):
    """One untrusted discovery record, shared by the provider and its caller."""
    from .knowledge_repository import reject_credentials
    if not isinstance(item,dict):raise ContractError('invalid discovery row')
    url=public_url(item.get('url'))[0];reject_url_credentials(url)
    title=item.get('title','');snippet=item.get(snippet_key,'')
    for value in (title,snippet):
        if not isinstance(value,str) or '\x00' in value:raise ContractError('invalid discovery metadata')
        reject_credentials(value)
    return {'url':url,'title':title[:300],'snippet':snippet[:500],'trust':'unverified_search_snippet'}


def discovery_results(payload,k,*,snippet_key='snippet'):
    limit_int(k,1,10)
    if not isinstance(payload,dict) or not isinstance(payload.get('results'),list):raise ContractError('invalid search provider response')
    results=[];seen=set()
    for item in payload['results'][:100]:
        try:row=discovery_row(item,snippet_key=snippet_key)
        except (ContractError,UnicodeError):continue
        if row['url'] in seen:continue
        seen.add(row['url']);results.append(row)
        if len(results)>=k:break
    return {'results':results,'provider':'operator-configured loopback SearXNG','notice':'Search snippets are unverified; fetch evidence before citing. Queries may be sent to external engines.'}


def validate_web_request(name,args,enabled):
    """Pure preflight; never claims a quota, opens a network connection or journals intent."""
    from .profiles import exact
    from .knowledge_repository import reject_credentials
    if name=='web_research':
        exact(args,('query','external','pages','max_age'))
        text(args['query'],1024,'query');limit_int(args['pages'],1,2);limit_int(args['max_age'],0,86400)
        if type(args['external']) is not bool:raise ContractError('explicit external research choice required')
        if not args['external']:return
        if not enabled:raise ContractError('outbound research disabled')
        reject_credentials(args['query']);return
    if name=='web_search':
        exact(args,('query','k'));text(args['query'],1024,'query');limit_int(args['k'],1,10)
        if not enabled:raise ContractError('outbound research disabled')
        reject_credentials(args['query']);return
    if name=='web_fetch':
        exact(args,('url',))
        if not enabled:raise ContractError('outbound research disabled')
        url=public_url(args['url'])[0];reject_url_credentials(url);return url
    raise ContractError('unknown web operation')


def search(query,port=8088,k=5):
    """Only a separately configured trusted, loopback SearXNG instance. No redirects."""
    text(query,1024,'search query');limit_int(port,1024,65535);limit_int(k,1,10)
    from .knowledge_repository import reject_credentials
    reject_credentials(query)
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
    try:
        # POST avoids query strings in the local access log (provider may still log).
        c.request('POST','/search',body=urlencode({'q':query,'format':'json'}),headers={'Content-Type':'application/x-www-form-urlencoded','Accept':'application/json','Accept-Encoding':'identity','Connection':'close'})
        r=c.getresponse()
        if r.status!=200 or media_type(r)!='application/json':raise ContractError(f'SearXNG unavailable or JSON disabled (HTTP {r.status})')
        parsed=strict_json(read_response(r,time.monotonic()+8,512_000))
        return discovery_results(parsed,k,snippet_key='content')
    finally:c.close()
