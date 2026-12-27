"""Discover publications on publisher sites. All remote content is data only."""
from sources import *
from indicators import HOSTS, IDS
from concurrent.futures import ThreadPoolExecutor
import hashlib, logging, shutil, tempfile
from urllib.robotparser import RobotFileParser

log=logging.getLogger("collection")
AGENT="GlobalMarketBrief/2.0"
def trusted(u):
    require(any(allowed(k,u+"index" if urlsplit(u).path=="/" else u) for k in IDS),"Unexpected publisher")

class Guard(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        trusted(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def request(u):
    trusted(u)
    for i in range(3):
        try:
            with build_opener(Guard).open(Request(u,headers={"User-Agent":AGENT}),timeout=14) as res:
                data=res.read(10_000_001)
                require(len(data)<=10_000_000,"Response too large")
                return data
        except HTTPError as e:
            if e.code<500 or i==2: raise
        except OSError:
            if i==2: raise
        time.sleep(2**i)

@lru_cache(None)
def policy(host):
    rp=RobotFileParser()
    try: rp.parse(request("https://"+host+"/robots.txt").decode("utf8","replace").splitlines())
    except HTTPError as e:
        if e.code!=404: raise
        rp.parse([])
    return rp

@lru_cache(maxsize=32)
def fetch(u):
    trusted(u)
    require(policy(urlsplit(u).hostname).can_fetch(AGENT,u),"Disallowed by publisher")
    return request(u)

def doc(u):
    page=html.fromstring(fetch(u),parser=html.HTMLParser(encoding="utf-8",no_network=True))
    for el in page.xpath("//style|//script|//noscript"): el.drop_tree()
    return page

def text(el):
    return clean(" ".join(el.itertext()))

def links(u,pattern):
    seen=set()
    for a in doc(u).xpath("//a[@href]"):
        target=urljoin(u,a.get("href")).split("#")[0]
        title=text(a)
        if target not in seen and re.search(pattern,title+" "+target,re.I):
            seen.add(target)
            yield title,target

def pdf(b):
    require(b.startswith(b"%PDF"),"No PDF")
    return subprocess.run(["pdftotext","-layout","-","-"],input=b,timeout=18,check=True,
        stdout=subprocess.PIPE).stdout.decode("utf8")

def attempted(name,fn,*args):
    try: return list(fn(*args))
    except Exception as e:
        log.info("%s unavailable (%s)",name,type(e).__name__)
        return []

def evidence(rows,b):
    return [dict(r,contentHash=hashlib.sha256(b).hexdigest()) for r in rows]

def read_release(fn,u,d=None):
    raw=fetch(u)
    t=pdf(raw) if raw.startswith(b"%PDF") else text(doc(u))
    if fn==india and d is None:
        d=parse_date(find(r"Posted On:\s*(\d+ [a-z]+ 20\d\d)",t)[0])
    if fn==rbi:
        d=parse_date(find(r"(?:Date\s*:?\s*|dated )([a-z]+ \d+, 20\d\d)",t)[0])
    if fn==vdik:
        d=day(doc(u).xpath('//meta[@property="article:published_time"]/@content|//time/@datetime')[0][:10])
    if fn==manufacturing:
        ds=find(r"(\d{1,2} [a-z]+ 20\d\d)",t[:450])[0]
        d=parse_date(ds)
    return evidence(fn(t,u,d) if d else fn(t,u),raw)

def indexed(end,base,pattern,fn,stamp=None,n=6):
    out=[]
    for title,u in list(links(base,pattern))[:n]:
        d=None
        if stamp:
            m=re.search(stamp[0],u,re.I)
            if not m: continue
            d=datetime.strptime(m[1],stamp[1]).date()
            if d>end or (end-d).days>155: continue
        out+=attempted(fn.__name__,read_release,fn,u,d)
    return out

def fed_calendar(end):
    base="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
    return indexed(end,base,r"monetary\d{8}a\.htm$",fed,(r"monetary(\d{8})a","%Y%m%d"),200)

def eurostat(end):
    return indexed(end,"https://ec.europa.eu/eurostat/news/euro-indicators",
        r"annual inflation|GDP (?:up|down|stable|increas|decreas)",euro,(r"[/=]2-(\d{8})-","%d%m%Y"))

def india_feed(end):
    feed="https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"
    entries=etree.fromstring(fetch(feed),parser=etree.XMLParser(resolve_entities=False,no_network=True))
    out=[]
    for item in entries.findall(".//item"):
        if re.search(r"Consumer Price Index|Quarterly Estimates of (?:Gross Domestic Product|GDP)",item.findtext("title",""),re.I):
            u=item.findtext("link","").strip().replace("http://","https://",1)
            out+=attempted("PIB",read_release,india,u)
    return out

def mospi(end):
    out=[]
    for title,u in list(links("https://www.mospi.gov.in/",r"consumer price index|quarterly estimates of (?:GDP|gross domestic product)|CPI.*20\d\d"))[:5]:
        if ".pdf" not in u.lower(): continue
        try:
            b=fetch(u)
            t=clean(pdf(b))
            ds=find(r"(\d+)(?:st|nd|rd|th)? ([a-z]+),? (20\d\d)",t[:325])
            d=parse_date(" ".join(ds))
            out+=evidence([dict(r,source="MoSPI") for r in india(t,u,d)],b)
        except Exception as exc: log.info("MoSPI release unavailable (%s)",type(exc).__name__)
    return out

def cars(end):
    out=[]
    for i in (0,1):
        m=day(prev(end if not i else day(prev(end))))
        u="https://www.acea.auto/files/Press_release_car_registrations_"+m.strftime("%B_%Y.pdf")
        out+=attempted("ACEA",read_release,acea,u)
    return out

def china_feed(end):
    out=[]
    for path in ["tag/cpca/","tag/nev-penetration/"]:
        out+=attempted("CPCA",indexed,end,"https://cnevpost.com/"+path,
            "retail.*penetration|penetration.*retail|cpca.*retail|retail.*cpca",china,(r"/(20\d\d/\d\d/\d\d)/","%Y/%m/%d"),10)
        if any(day(r["date"])<=end and r["period"]==prev(end) for r in out): break
    return out

def pmi_feed(end):
    url="https://www.pmi.spglobal.com/Public/Release/PressReleases"
    pattern=r"(?:Germany|Eurozone|India|United States|\bUS\b).*Manufacturing"
    candidates=attempted("PMI index",links,url,pattern)
    if not candidates and shutil.which("google-chrome"):
        require(policy(urlsplit(url).hostname).can_fetch(AGENT,url),"PMI publisher policy")
        with tempfile.TemporaryDirectory() as temp:
            markup=subprocess.run(["google-chrome","--headless","--disable-gpu","--user-data-dir="+temp,
                "--virtual-time-budget=12000","--dump-dom",url],capture_output=True,timeout=50,check=True).stdout
            candidates=[(text(a),urljoin(url,a.get("href"))) for a in html.fromstring(markup).xpath("//a[@href]")
                        if re.search(pattern,text(a),re.I)]
    out=[]
    for title,u in candidates[:12]:
        if "flash" not in title.lower() and "pressrelease/" in u.lower():
            out+=attempted("PMI",read_release,manufacturing,u)
    return out

def nse_week(end):
    out=[]
    for days in (2,9):
        for i in range(5):
            d=end-timedelta(days=days+i)
            u="https://nsearchives.nseindia.com/content/indices/ind_close_all_"+d.strftime("%d%m%Y")+".csv"
            try:
                b=fetch(u)
                out+=evidence(nse(b.decode("utf-8-sig"),u,d),b)
                break
            except HTTPError as e:
                if e.code!=404: raise
    return out

def current_bls(end):
    t=text(doc("https://www.bls.gov/news.release/cpi.nr0.htm"))
    ds,=find(r"embargoed until.{0,60}day, ([a-z]+ \d+, 20\d\d)",t)
    d=parse_date(ds)
    u=d.strftime("https://www.bls.gov/news.release/archives/cpi_%m%d%Y.htm")
    return read_release(cpi_us,u,d)

def pib_month(d):
    from urllib.parse import urlencode
    url="https://www.pib.gov.in/AllReleasem.aspx?lang=1&reg=3"
    root=doc(url)
    select=root.xpath('//select[contains(@id,"ddlMinistry")]/option[contains(.,"Ministry of Statistics")]')
    require(len(select)==1,"No unique MoSPI ministry")
    data={el.get("name"):el.get("value","") for el in root.xpath('//input[@type="hidden"][@name]') if el.get("name").startswith("__")}
    for name,val in dict(Ministry=select[0].get("value"),day="0",Month=str(d.month),Year=str(d.year)).items():
        data["ctl00$ContentPlaceHolder1$ddl"+name]=val
    req=Request(url,data=urlencode(data).encode(),headers={"User-Agent":AGENT})
    with build_opener(Guard).open(req,timeout=22) as res:
        root=html.fromstring(res.read(4000000))
    out=[]
    for a in root.xpath('//a[contains(@href,"PRID=")]'):
        if not re.search(r"Consumer Price Index|Quarterly Estimates of (?:Gross Domestic Product|GDP)|Estimates of .*Gross Domestic Product.*Quarter",text(a),re.I): continue
        pid=find(r"PRID=(\d+)",a.get("href"))[0]
        u="https://www.pib.gov.in/PressReleasePage.aspx?PRID="+pid+"&lang=1&reg=6"
        out+=attempted("Indian statistical release",read_release,india,u)
    return out

def final_pmi(k,country):
    u="https://www.mql5.com/en/economic-calendar/"+country+"/markit-manufacturing-pmi"
    page=doc(u)
    title=text(page.find(".//title"))
    require("S&P Global Manufacturing PMI" in title and country.replace("-"," ") in title.lower(),"Wrong PMI")
    if k=="eu_pmi": require("eurozone" in text(page).lower(),"Eurozone coverage unclear")
    out=[]
    for item in page.xpath('//*[@id="eventHistory"]/*')[:6]:
        reference=item.xpath('./div[@class="event-table-history__period"]')
        actual=item.xpath('./div[contains(@class,"event-table-history__actual")]/span')
        if not actual or not reference or not re.fullmatch(r"[A-Za-z]{3} 20\d\d",text(reference[0])): continue
        stamp=item.xpath('./div[@class="event-table-history__date"]/@data-date')[0]
        from datetime import timezone
        d=datetime.fromtimestamp(int(stamp)/1000,timezone.utc).date()
        if d.day>10: continue
        p=parse_date("1 "+text(reference[0])).strftime("%Y-%m")
        if p!=prev(d) or not re.fullmatch(r"\d\d\.\d",text(actual[0])): continue
        out.append(record(k,p,d,text(actual[0]),"S&P Global via MQL5",u))
    return evidence(out,fetch(u))

def stoxx_week(end):
    u="https://stoxx.com/document/Indices/Current/HistoricalData/h_3msxxp.txt"
    b=fetch(u)
    return evidence(stoxx(b.decode("utf-8-sig"),u),b)


def ap_week(end):
    out=[]
    for offset in (2,9):
        for shift in range(3):
            d=end-timedelta(days=offset+shift)
            title=f"How major US stock indexes fared {d:%A} {d.month}/{d.day}/{d.year}"
            url="https://apnews.com/search?q="+title.replace(" ","+").replace("/","%2F")
            for name,u in links(url,r"How major US stock indexes fared"):
                if not re.search(rf"\b0?{d.month}/0?{d.day}/{d.year}\b",name): continue
                out+=attempted("AP",read_release,ap,u,d)
                break
            if any(r["date"]==str(d) for r in out): break
    return out

def rbi_circulars(end):
    base="https://www.caalley.com/corporate-laws-updates"
    out=[]
    for title,u in list(links(base,r"/rbi-update-[a-z]+-\d+-20\d\d$"))[:12]:
        d=datetime.strptime(u.rsplit("rbi-update-",1)[1],"%B-%d-%Y").date()
        if d>end or (end-d).days>95: continue
        for label,target in links(u,"Liquidity Adjustment Facility.*Change in rates|Standing Liquidity Facility for Primary Dealers"):
            if not target.lower().endswith(".pdf"): continue
            b=fetch(target)
            t=clean(pdf(b))
            require("RESERVE BANK OF INDIA" in t and "RBI/" in t and "Monetary Policy" in t and "(LAF)" in t,"RBI header")
            require(parse_date(find(r"([a-z]+ \d+, 20\d\d)",t[:500])[0])==d,"Wrong notification date")
            out.extend(evidence([dict(r,source="RBI circular via CAalley") for r in rbi(t,target,d)],b))
            break
    return out

def collect(end):
    jobs={
      "BLS current":lambda:current_bls(end),
      "PIB this month":lambda:pib_month(end),
      "PIB last month":lambda:pib_month(day(prev(end))),
      "BLS":lambda: indexed(end,"https://www.bls.gov/bls/news-release/cpi.htm",r"/archives/cpi_\d{8}\.htm",cpi_us,(r"cpi_(\d{8})","%m%d%Y"),100),
      "Fed":lambda:fed_calendar(end),
      "FRED":lambda:read_release(us_growth,"https://fred.stlouisfed.org/series/A191RO1Q156NBEA"),
      "ECB":lambda:indexed(end,"https://www.ecb.europa.eu/press/govcdec/mopo/%s/html/index_include.en.html"%end.year,
          r"/ecb\.mp\d{6}~.+\.en\.html",ecb,(r"mp(\d{6})~","%y%m%d"),100),
      "Eurostat":lambda:eurostat(end), "PIB":lambda:india_feed(end), "MoSPI":lambda:mospi(end),
      "RBI circular":lambda:rbi_circulars(end),
      "RBI":lambda:indexed(end,"https://www.rbi.org.in/Scripts/NotificationUser.aspx",
          r"Liquidity Adjustment Facility.{0,12}Change in rates|Resolution of the Monetary Policy Committee",rbi),
      "RBI statements":lambda:indexed(end,"https://www.rbi.org.in/Scripts/Annualpolicy.aspx",
          r"Resolution of the Monetary Policy Committee|Monetary Policy Statement",rbi),
      "ACEA":lambda:cars(end),
      "VDIK":lambda:indexed(end,"https://www.vdik.de/kategorie/pressemeldung/",r"/20\d\d/[^/]+/$",vdik,n=10),
      "CPCA":lambda:china_feed(end), "PMI":lambda:pmi_feed(end),
      "NSE":lambda:nse_week(end),"STOXX":lambda:stoxx_week(end),"AP":lambda:ap_week(end)}
    for k,c in zip(("us_pmi","eu_pmi","de_pmi","in_pmi"),("united-states","european-union","germany","india")):
        jobs[k]=lambda k=k,c=c:final_pmi(k,c)
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(lambda name: attempted(name,jobs[name]),jobs))
    results=dict(zip(jobs,results))
    for key,backup in [("us_cpi",cpi_backup),("sp500",sp_backup)]:
        eligible=[r for group in results.values() for r in group if r["id"]==key and day(r["date"])<=end]
        if not any((end-day(r["date"])).days<= (6 if key=="sp500" else 30) for r in eligible):
            results[key+" secondary"]=attempted(key,backup)

    return {name:[r for r in rows if day(r["date"])<=end] for name,rows in results.items()}

def cpi_backup():
    from datetime import timezone
    u="https://www.mql5.com/en/economic-calendar/united-states/consumer-price-index-yy"
    page=doc(u)
    title=text(page.find(".//title"))
    require(title.startswith("CPI y/y ") and "United States" in title,"Wrong CPI measure")
    rows=[]
    for item in page.xpath('//*[@id="eventHistory"]/*')[:5]:
        p=text(item.xpath('./div[@class="event-table-history__period"]')[0])
        values=item.xpath('./div[contains(@class,"event-table-history__actual")]/span')
        if not values or not re.fullmatch(r"-?\d+\.\d%",text(values[0])): continue
        stamp=item.xpath('./div[@class="event-table-history__date"]/@data-date')[0]
        d=datetime.fromtimestamp(int(stamp)/1000,timezone.utc).date()
        if parse_date("1 "+p).strftime("%Y-%m")!=prev(d): continue
        rows.append(record("us_cpi",prev(d),d,text(values[0])[:-1],"BLS via MQL5",u))
    return evidence(rows,fetch(u))

def sp_backup():
    u="https://www.investech.com/daily-data/"
    tables=[t for t in doc(u).xpath("//table") if text(t).startswith("DATE S&P 500 NASDAQ DJIA ")]
    require(len(tables)==1,"Unexpected daily index table")
    rows=[]
    for tr in tables[0].xpath(".//tr[td]"):
        cells=tr.xpath("./td")
        if len(cells)<3 or not re.fullmatch(r"[A-Za-z]{3} \d{1,2}, 20\d\d",text(cells[0])): continue
        d=parse_date(text(cells[0]))
        amount=text(cells[1])
        require(re.fullmatch(r"[\d,]+\.\d{2}",amount),"Missing index close")
        rows.append(record("sp500",d,d,amount.replace(",",""),"InvesTech Research",u))
    return evidence(rows,fetch(u))
