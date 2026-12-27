"""Publisher discovery. Follow only HTTPS links inside explicitly listed publisher domains."""
from pathlib import Path
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urljoin, urldefrag
from urllib.request import build_opener,Request,HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from lxml import html, etree
import re, json, hashlib, csv, os, time
from indicators import cutoff,BERLIN,require
ROOT=Path(__file__).parent
FEEDS=list(csv.reader((ROOT/'feeds.tsv').read_text().splitlines(),delimiter='\t'))
def domain(u):
    h=urlsplit(u).hostname or ''
    return re.sub(r'^(www\.|rss\.|feeds\.)','',h)
DOMAINS={domain(u) for c,n,u in FEEDS}|{'arstechnica.com','bbc.com','bbc.co.uk','dw.com','un.org'}
def valid(u):
    p=urlsplit(u)
    return p.scheme=='https' and p.netloc==p.hostname and not re.search(r'[\s\\]',u) and any(p.hostname==h or p.hostname.endswith('.'+h) for h in DOMAINS)
UA='GlobalMarketBrief/3.0'
class Guard(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        require(valid(newurl),'Unapproved redirect')
        if urlsplit(req.full_url).path=='/robots.txt':
            require(urlsplit(newurl).path=='/robots.txt','Unexpected robots redirect')
        else: require(permitted(newurl),'Publisher restriction')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def read(u):
    require(valid(u),'Unexpected host')
    with build_opener(Guard).open(Request(u,headers={'User-Agent':UA}),timeout=10) as r:
        raw=r.read(5500001)
        require(len(raw)<=5500000,'Oversize')
        return raw,r.geturl()
@lru_cache(None)
def policy(h):
    rp=RobotFileParser()
    try: rp.parse(read('https://'+h+'/robots.txt')[0].decode('utf8','ignore').splitlines())
    except HTTPError as e:
        if e.code!=404: raise
        rp.parse([])
    return rp
def permitted(u):
    return valid(u) and policy(urlsplit(u).hostname).can_fetch(UA,u)
def fetch(u):
    require(permitted(u),'No permission')
    return read(u)
def text(s):
    return ' '.join(s.split())
def stamp(s):
    try: dt=datetime.fromisoformat(s.replace('Z','+00:00'))
    except ValueError: dt=parsedate_to_datetime(s)
    if dt.tzinfo:dt=dt.astimezone(BERLIN)
    return dt.date()
def feed(spec,end):
    cat,name,url=spec
    try:
        raw,_=fetch(url)
        doc=etree.fromstring(raw,etree.XMLParser(no_network=True,resolve_entities=False))
        out=[]
        for item in doc.xpath('//*[local-name()="item" or local-name()="entry"]'):
            try:
                def val(tag):
                    return text(item.xpath('string(./*[local-name()="'+tag+'"][1])'))
                d=stamp(val('pubDate') or val('published') or val('date'))
                if not 0<=(end-d).days<=6: continue
                link=val('link') or item.xpath('string(./*[local-name()="link"]/@href)')
                link=urldefrag(link.replace('http://','https://',1)).url
                if not valid(link) or not val('title'): continue
                out.append(dict(cat=cat,source=name,url=link,date=d.isoformat(),headline=val('title')))
            except (TypeError,ValueError,IndexError):continue
        print(name,len(out),flush=True)
        return out
    except Exception as e:
        print(name,type(e).__name__,str(e)[:55],flush=True)
        return []
def discover(end):
    with ThreadPoolExecutor(max_workers=10) as pool:
        return list({v['url']:v for group in pool.map(lambda s:feed(s,end),FEEDS) for v in group}.values())
if __name__=='__main__':
    Path('/tmp/candidates.json').write_text(json.dumps(discover(cutoff()),ensure_ascii=False))

def words(t):
    return {x for x in re.findall(r"[a-z0-9]{3,}",t.lower()) if x not in "the why says with and from for how this what have after are that its first more into new year over than has will could their his not out she may amid".split()}

def article(x):
    raw,u=fetch(x["url"])
    require(domain(u)==domain(x['url']) or domain(u) in ('bbc.com','bbc.co.uk'),'Off publisher')
    page=html.fromstring(raw,parser=html.HTMLParser(encoding="utf-8",no_network=True))
    heads=page.xpath('//h1|//meta[@property="og:title"]/@content|//title')
    heads=[text(h if isinstance(h,str) else h.text_content()) for h in heads]
    w=words(x['headline'])
    require(any(len(w&words(h))>=max(2,len(w)*.55) for h in heads),'Title mismatch')
    dates=page.xpath('//meta[@property="article:published_time" or @name="datePublished"]/@content')
    if not dates:
        dates=re.findall(r'"datePublished"\s*:\s*"([0-9T:Z.+-]+)"',raw.decode('utf-8','ignore'))
    if dates:
        require(stamp(dates[0]).isoformat()==x["date"],'Publication mismatch')
    else:
        d=datetime.fromisoformat(x['date'])
        visible=text(page.text_content())
        require(any(s in visible for s in [d.strftime('%B %-d, %Y'),d.strftime('%-d %B %Y'),d.strftime('%b %-d, %Y'),x['date']]),'Missing article date')
    for el in page.xpath('//nav|//footer|//aside|//script|//style|//form|//noscript|//figure'):el.drop_tree()
    ps=page.xpath('//article//p|//*[@itemprop="articleBody"]//p')
    if len(ps)<3: ps=page.xpath('//main//p') or page.xpath('//p')
    paras=list(dict.fromkeys(t for p in ps if 55<=len(t:=text(p.text_content()))<=1400 and not re.search(r'official websites use|secure .gov|subscription benefits|posted .+filed under|cookie|subscribe|newsletter|sign up|all rights|read also|most popular|register now|read more|privacy policy|this article is|follow us|advertisement|copyright|sign in|javascript|free trial|terms of use|log in|click here',t,re.I)))
    require(len(paras)>=2 and len(w&words(" ".join(paras[:8])))>=2,'Insufficient evidence')
    return dict(x,url=u,body=paras[:14],digest=hashlib.sha256(raw).hexdigest())
