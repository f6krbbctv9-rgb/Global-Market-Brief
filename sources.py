"""Public release readers. Reject unrecognised pages, forecasts and wrong geographies."""
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.parse import urljoin, urlsplit
from urllib.error import HTTPError
from lxml import html, etree
from datetime import datetime, date, timedelta
from decimal import Decimal as D
from functools import lru_cache
import re, subprocess, time, calendar, csv, io
from indicators import record, allowed, require, day, month, MARKETS

def clean(s):
    return " ".join(s.replace("\u00ad","").replace("−","-").replace("–","-").replace("\x02","-").split()).replace(" %","%")

def find(pattern,s):
    m=re.search(pattern,clean(s),re.I)
    if not m: raise ValueError("unrecognised release")
    return m.groups()

def parse_date(s):
    for fmt in ("%B %d, %Y","%b %d, %Y","%d %B %Y","%d %b %Y","%Y%m%d","%m%d%Y","%d%m%Y","%Y-%m-%d","%d.%m.%Y","%d-%m-%Y"):
        try: return datetime.strptime(clean(s),fmt).date()
        except ValueError: pass
    raise ValueError("unrecognised date")

def prev(d):
    return (d.replace(day=1)-timedelta(days=1)).strftime("%Y-%m")

def fraction(s):
    if "/" not in s: return D(s)
    n,_,f=s.rpartition("-")
    a,b=f.split("/")
    return D(n or 0)+D(a)/D(b)

def cpi_us(t,u,d):
    mon,yr=find(r"CONSUMER PRICE INDEX [-—] ([a-z]+) (20\d\d)",t)
    p=parse_date("1 "+mon+" "+yr).strftime("%Y-%m")
    require(p==prev(d),"CPI month")
    direction,v=find(r"over the last 12 months, the all items index (increased|decreased) ([\d.]+) percent before seasonal adjustment",t)
    return [record("us_cpi",p,d,(-1 if direction.lower()=="decreased" else 1)*D(v),"BLS",u)]

def fed(t,u,d):
    rate=r"(\d+(?:-\d/\d|/\d|\.\d+)?)"
    low,high=find(r"Committee decided to (?:maintain|raise|lower|keep|reduce) the target range for the federal funds rate.{0,50}? (?:at|to) "+rate+" to "+rate+" percent",t)
    require(fraction(high)-fraction(low)==D("0.25"),"Fed range width")
    return [record("us_rate",d,d,fraction(high),"Federal Reserve",u)]

def ecb(t,u,d):
    v,=find(r"interest rates on the deposit facility, the main refinancing operations and the marginal lending facility (?:will |are |remain |be |unchanged |increased |decreased |lowered |raised |reduced |set |kept |at |to )+(-?[\d.]+)%",t)
    eff=re.search(r"with effect from (\d+ [a-z]+ 20\d\d)",clean(t),re.I)
    return [record("eu_rate",d,d,v,"ECB",u,str(parse_date(eff[1])) if eff else None)]

def euro(t,u,d):
    if "flash estimate" in t.lower()[:600]: return []
    if "annual inflation rate was" in t.lower():
        v,p=find(r"euro area annual inflation rate was (-?[\d.]+)% in ([a-z]+ 20\d\d)",t)
        return [record("eu_cpi",parse_date("1 "+p).strftime("%Y-%m"),d,v,"Eurostat",u)]
    direction,v,q,y=find(r"Compared with the same quarter of the previous year, seasonally adjusted GDP (increased|decreased|fell|rose) by ([\d.]+)% in the euro area.{0,95}?in the (first|second|third|fourth) quarter of (20\d\d)",t)
    p=y+"-"+{"first":"01","second":"04","third":"07","fourth":"10"}[q.lower()]
    out=[record("eu_gdp",p,d,D(v)*(-1 if direction.lower() in ("decreased","fell") else 1),"Eurostat",u)]
    us=re.search(r"During the "+q+" quarter of "+y+r", GDP in the United States [^.]{0,80}?(?:.{0,160}?)Compared with the same quarter of the previous year, GDP (increased|decreased|fell|rose) by ([0-9.]+)% \(after ([+-]?[0-9.]+)% in the previous quarter",clean(t),re.I)
    if us:
        prior=(day(p)-timedelta(days=80)).strftime("%Y-%m")
        usv=D(us[2])*(-1 if us[1].lower() in ("decreased","fell") else 1)
        out.extend([record("us_gdp",p,d,usv,"Eurostat · US GDP",u),
                    record("us_gdp",prior,d,D(us[3]),"Eurostat · US GDP",u)])
    return out

def us_growth(t,u):
    q,y,v,d=find(r"Q([1-4]) (20\d\d):\s*(-?\d+\.\d+)\s*\|?\s*Percent Change from Quarter One Year Ago, Seasonally Adjusted.{0,60}?Updated: ([a-z]+ \d+, 20\d\d)",t)
    return [record("us_gdp",f"{y}-{int(q)*3-2:02}",parse_date(d),v,"BEA via FRED",u)]

def india(t,u,d):
    if "year-on-year inflation rate based on all india consumer price index" in clean(t).lower():
        mon,y,v=find(r"year-on-year inflation rate based on All India Consumer Price Index.{0,90}?month of ([a-z]+),? (20\d\d) over [a-z]+,? 20\d\d is (-?[\d.]+)\s*%",t)
        p=parse_date("1 "+mon+" "+y)
        require(prev(d)==p.strftime("%Y-%m"),"CPI month")
        out=[record("in_cpi",prev(d),d,v,"MoSPI via PIB",u)]
        a=re.search(r"CPI \(General\)\s+(?:-?\d+\.\d+\s+){2}(-?\d+\.\d+)\s+(?:-?\d+\.\d+\s+){2}(-?\d+\.\d+)",clean(t))
        if a and D(a[2])==D(v) and re.search(r"\bFinal\b",t,re.I):
            out.append(record("in_cpi",prev(p),d,a[1],"MoSPI via PIB",u))
        return out
    q,y,v=find(r"Real GDP or GDP at Constant Prices in Q([1-4]) of FY (20\d\d)-\d{2}.{0,195}?growth rate of (-?[\d.]+)\s*%",t)
    return [record("in_gdp",f"{int(y)+(q=='4')}-{int(q)*3%12+1:02}",d,v,"MoSPI via PIB",u)]

def rbi(t,u,d):
    v,=find(r"policy repo rate under the (?:liquidity adjustment facility|LAF)(?: \(LAF\))?(?: by [\d.]+ (?:bps|basis points?))?(?: from [\d.]+ per cent)? (?:to|at) ([\d.]+) per cent",t)
    return [record("in_rate",d,d,v,"RBI",u)]

def acea(t,u):
    d=parse_date(find(r"GMT\), (\d+ [a-z]+ 20\d\d)",t)[0])
    p=prev(d)
    require(day(p).strftime("%B %Y").lower() in clean(t)[:250].lower(),"ACEA month")
    a,b=find(r"battery[- ] *electric(?: cars)? and plug[- ] *in[- ] *hybrid(?: cars| vehicles|s) accounted for ([\d.]+)% and ([\d.]+)% of (?:EU|the EU)",t)
    # First EU row in the monthly market-by-power-source table, not EU+EFTA or YTD.
    table=clean(t).upper().split("NEW CAR REGISTRATIONS BY MARKET AND POWER SOURCE",1)[1]
    x,y,v=find(r"EUROPEAN UNION\s+(?:[\d,]+ [\d,]+ (?:[+-]?[\d.]+|n/a|-) ){6}([\d,]+) ([\d,]+) ([+-]?[\d.]+)",table)
    require(abs((D(x.replace(",",""))/D(y.replace(",",""))-1)*100-D(v))<=D("0.051"),"ACEA total mismatch")
    return [record(k,p,d,n,"ACEA",u+("#page=3" if k=="eu_reg" else "#page=1")) for k,n in
            [("eu_reg",v),("eu_bev",a),("eu_phev",b)]]

def vdik(t,u,d):
    names="Januar Februar März April Mai Juni Juli August September Oktober November Dezember".split()
    s=clean(t)
    m=re.search(r"(?:Im |im )?"+names[(d.month-2)%12]+r" "+str(day(prev(d)).year)+r".{0,180}?Pkw-Neuzulassungen.{0,85}?um (\d+,\d+) Prozent (zum Vorjahresmonat|stiegen|sanken|zulegten|zurückgingen)",s,re.I)
    if not m: raise ValueError("Missing German monthly registrations")
    sign=-1 if re.search("Rückgang|Rückgangs|Minus|sanken|zurückgingen",m[0],re.I) else 1
    require(sign<0 or re.search("Anstieg|stiegen|zulegten|Zuwachs|Plus",m[0],re.I),"Unclear direction")
    return [record("de_reg",prev(d),d,D(m[1].replace(",","."))*sign,"VDIK",u)]

def china(t,u,d):
    m=day(prev(d)).strftime("%B")
    v,=find(r"(?:China's |China’s )?NEV retail penetration(?: rate)? (?:reached|hit|rose to|fell to|stood at|was) ([\d.]+)% in "+m+r"\b",t)
    require("CPCA" in t,"CPCA attribution")
    return [record("cn_nev",prev(d),d,v,"CPCA via CnEVPost",u)]

PMI={"us_pmi":"US|United States","de_pmi":"Germany","eu_pmi":"Eurozone","in_pmi":"India"}
def manufacturing(t,u,d):
    require(d.day<=10 and "flash" not in t[:250].lower(),"Flash release")
    place,v=find(r"\b(US|United States|Germany|Eurozone|India) Manufacturing (?:PMI|Purchasing Managers[’']? Index)(?:®|™)?(?: \(\s*PMI\s*\))?(?:®|™)?\s*(?:[:\-]|was|registered|posted|rose to|fell to|at|came in at|increased to|dropped to|stood at|edged up to|eased to)\s*(\d{2}\.\d)\b",t)
    require(day(prev(d)).strftime("%B").lower() in t[:1800].lower(),"PMI month")
    k=next(k for k,r in PMI.items() if re.fullmatch(r,place,re.I))
    return [record(k,prev(d),d,v,"S&P Global",u)]

def ap(t,u,d):
    require(f"{d.month}/{d.day}/{d.year}" in t or f"{d.month:02}/{d.day:02}/{d.year}" in t,"AP date")
    v,=find(r"(?:The )?S&P 500 (?:rose|fell|added|lost|gained|slipped|dropped|sank|climbed|jumped|declined) [\d,.]+ points(?:, or [\d.]+%,)? to ([\d,]+\.\d{2})",t)
    return [record("sp500",d,d,v.replace(",",""),"Associated Press",u)]

def nse(t,u,d):
    for r in csv.DictReader(io.StringIO(t),skipinitialspace=True):
        if r["Index Name"].strip().upper()=="NIFTY 50":
            require(parse_date(r["Index Date"].strip())==d,"NSE date")
            return [record("nifty",d,d,r["Closing Index Value"].strip(),"NSE",u)]
    raise ValueError("No Nifty 50")

def stoxx(t,u):
    header,*body=t.strip().splitlines()
    require(header.strip()=="Date;Symbol;Indexvalue;","Wrong STOXX format")
    out=[]
    for line in body[-16:]:
        d,symbol,v=line.rstrip(";").split(";")
        require(symbol=="SXXP","Wrong STOXX index variant")
        out.append(record("stoxx",parse_date(d),parse_date(d),v,"STOXX",u))
    return out
