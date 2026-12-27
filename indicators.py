"""Weekly KPI ledger. Dates are source publication dates, never fetch dates."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlsplit
import json, csv, hashlib, re

ROOT = Path(__file__).resolve().parent
BERLIN = ZoneInfo("Europe/Berlin")
IDS = "us_cpi us_rate us_gdp us_pmi eu_cpi eu_rate eu_gdp eu_pmi in_cpi in_rate in_gdp in_pmi sp500 nifty stoxx eu_reg de_reg eu_bev eu_phev cn_nev de_pmi".split()
MARKETS = {"sp500","nifty","stoxx"}
HOSTS = {
    "us_cpi":"bls.gov mql5.com", "us_rate":"federalreserve.gov", "us_gdp":"fred.stlouisfed.org ec.europa.eu",
    "eu_cpi":"ec.europa.eu", "eu_rate":"ecb.europa.eu", "eu_gdp":"ec.europa.eu",
    "in_cpi":"pib.gov.in mospi.gov.in","in_gdp":"pib.gov.in mospi.gov.in","in_rate":"rbi.org.in caalley.com",
    "sp500":"apnews.com investech.com", "stoxx":"investing.com stoxx.com", "nifty":"investing.com nseindia.com",
    "cn_nev":"cnevpost.com cpcaauto.com","de_reg":"vdik.de kba.de",
    **{k:"acea.auto" for k in ("eu_bev","eu_phev","eu_reg")},
    **{k:"spglobal.com mql5.com cmegroup.com advisorperspectives.com investing.com" for k in IDS if k.endswith("_pmi")}}
NOTES = dict(us_rate="Upper bound at the last two decisions.",eu_rate="Deposit facility, by decision date.",
    in_rate="RBI policy repo rate.",us_gdp="US real GDP YoY. Dates identify the published data vintage.",
    eu_gdp="Seasonally adjusted real GDP, year on year.",in_gdp="Real GDP, constant prices. Indian fiscal quarters.",
    eu_reg="EU only, monthly change from the same month last year.",de_reg="German passenger cars, change from the same month last year.",
    cn_nev="Domestic passenger-car retail sales, excluding wholesale and forecasts.")
def require(condition, msg):
    if not condition: raise ValueError(msg)

def cutoff(today=None):
    today = today or datetime.now(BERLIN).date()
    return today-timedelta(days=today.weekday()+1)

def month(d):
    return d.year*12+d.month-1

def day(p):
    return date.fromisoformat(p+"-01" if len(p)==7 else p)

def allowed(k,u):
    a=urlsplit(u)
    return (a.scheme=="https" and a.netloc==a.hostname and a.path.strip("/") and not re.search(r"[\s\\]",u)
            and any(a.hostname==h or a.hostname.endswith("."+h) for h in HOSTS[k].split()))

def validate(r):
    k,p = r["id"], r["period"]
    dt = date.fromisoformat(r["date"])
    value = D(r["value"])
    require(k in IDS and allowed(k,r["url"]) and r["source"].strip(), "Source mismatch "+k)
    require(dt.isoformat()==r["date"] and day(p)<=dt, "Impossible period "+k)
    lo,hi = ((1,10000000) if k in MARKETS else (0,100) if k.endswith("_pmi") or k in ("eu_phev","eu_bev","cn_nev")
        else (-10,50) if k.endswith("_rate") else (-100,500) if k.endswith("_reg") else (-50,60))
    require(value.is_finite() and lo<=value<=hi and value.as_tuple().exponent>=-4, "Invalid value "+k)
    if k in MARKETS or k.endswith("_rate"):
        require(p==dt.isoformat() and (k not in MARKETS or dt.weekday()<5), "Invalid decision or close")
    else:
        require(day(p).strftime("%Y-%m")==p and month(dt)>month(day(p)), "Incomplete month")
        if k.endswith("_gdp"):
            require(day(p).month in (1,4,7,10) and month(dt)-month(day(p))>=3,"Invalid quarter")
        if k.endswith("_pmi"):
            require(1<=dt.day<=10 and month(dt)-month(day(p))==1, "Exclude flash PMI")
    if r.get("effective"): require(dt<=day(r["effective"]), "Effective before decision")
    return r

def record(k,p,d,v,name,url,effective=None):
    return validate(dict(id=k,period=str(p),date=str(d),value=str(v),source=name,url=url,effective=effective))

def reviewed():
    with (ROOT/"reviewed.tsv").open(encoding="utf-8") as f:
        return [record(*row) for row in csv.reader(f,delimiter="\t") if row]

def change(k,a,b):
    if not a or not b: return None
    x,y=D(a["value"]),D(b["value"])
    z=(x/y-1)*100 if k in MARKETS else (x-y)*(100 if k.endswith("_rate") else 1)
    return str(z.quantize(D("0.01"),rounding=ROUND_HALF_UP))

def label(r):
    if not r: return "N/A"
    d,k=day(r["period"]),r["id"]
    if k in MARKETS: return d.strftime("%d %b %Y close")
    if k.endswith("_rate"): return d.strftime("%d %b %Y decision")
    if k.endswith("_gdp"):
        q=d.month//3+1
        if k=="in_gdp":
            yr=d.year-int(q==1)
            return f"Q{(q-2)%4+1} FY {yr}–{str(yr+1)[-2:]} ({d:%b}–{d.replace(month=d.month+2):%b %Y})"
        return f"Q{q} {d.year}"
    if k in ("eu_bev","eu_phev"): return d.strftime("Jan–%b %Y") if d.month>1 else d.strftime("Jan %Y")
    return d.strftime("%b %Y")+(" final" if k.endswith("_pmi") else "")

def make_row(k,records,end):
    dates={}
    for r in records:
        if r["id"]!=k or day(r["date"])>end: continue
        validate(r)
        p=r["period"]
        key=day(p)-timedelta(days=day(p).weekday()) if k in MARKETS else p
        old=dates.get(key)
        if old and old["date"]==r["date"] and D(old["value"])!=D(r["value"]):
            return dict(id=k,latest=None,previous=None,change=None,note="Conflicting sources for "+p)
        if not old or old["date"]<r["date"]: dates[key]=r
    obs=[dates[x] for x in sorted(dates,reverse=True)]
    a,b=(obs+[None,None])[:2]
    note=NOTES.get(k,"")
    if a:
        age=(end-day(a["date"])).days
        lag=month(end)-month(day(a["period"]))
        deadline=7 if k.endswith("_pmi") or k=="de_reg" else 12 if k=="cn_nev" else 16 if k in ("us_cpi","in_cpi") else 21 if k=="eu_cpi" else 28
        if k in MARKETS:
            expired=age>6
        elif k.endswith("_rate"): expired=age>70
        elif k.endswith("_gdp"): expired=lag>5
        else: expired=lag>2 or lag==2 and end.day>=deadline
        if expired:
            note="Latest expected release or close unverified. Last verified observation shown below."
            a,b=None,a
    if a and b:
        gap=month(day(a["period"]))-month(day(b["period"]))
        if k in MARKETS: comparable=7<=(end-day(b["period"])).days<=13
        elif k.endswith("_rate"): comparable=(day(a["date"])-day(b["date"])).days<=70
        elif k=="us_cpi" and (a["period"],b["period"])==("2026-11","2026-09"):
            comparable=True
            note="October 2026 YoY unavailable because October 2025 survey data were missing. September is the last comparable month."
        else: comparable=gap==(3 if k.endswith("_gdp") else 1)
        if not comparable:
            b=None
        elif k in ("eu_phev","eu_bev") and day(a["period"]).month==1:
            b=None
            note="January starts a new YTD series."
    if not a and not b: note="No verifiable observation by Sunday."
    elif a and not b: note+=" No comparable previous release available."
    if a and k.endswith("_rate") and b and day(a["date"])<=day(b["date"]):
        raise ValueError("Invalid policy order")
    if a and k=="us_gdp" and a["source"].startswith("Eurostat"): note+=" US row from Eurostat. US revisions may appear later."
    if a and a.get("effective"): note+=" Effective "+a["effective"]+"."
    if a and k=="in_cpi" and b and a["date"]==b["date"]:
        note+=" Provisional latest and final prior CPI from one release."
    return dict(id=k,latest=a,previous=b,change=change(k,a,b),note=note.strip())

def display(row):
    a,b=row["latest"],row["previous"]
    def num(x): return float(x["value"]) if x else None
    return dict(id=row["id"],period=label(a),previousPeriod=label(b),value=num(a),previous=num(b),
        date=a and a["date"],previousDate=b and b["date"],source=a and a["source"],previousSource=b and b["source"],
        url=a and a["url"],previousUrl=b and b["url"],
        checked=a and a.get("checkedThisRun"),previousChecked=b and b.get("checkedThisRun"),note=row["note"],change=row["change"])

def verify_snapshot(s):
    end=day(s["weekEnd"])
    require(end.weekday()==6 and end<=cutoff() and day(s["weekStart"])==end-timedelta(days=6),"Invalid snapshot week")
    require(datetime.fromisoformat(s["updatedAt"]).astimezone(BERLIN).date()>end,"Premature snapshot")
    require([r["id"] for r in s["rows"]]==IDS,"Wrong KPI set")
    for row in s["rows"]:
        k=row["id"]
        a,b=row["latest"],row["previous"]
        for r in (a,b):
            if r: require(validate(r)["id"]==k and day(r["date"])<=end,"Invalid source date")
        require(row["change"]==change(k,a,b),"Wrong delta")
        if not a or not b: require(row["note"],"Missing explanation")
        if a:
            expected=make_row(k,[x for x in (a,b) if x],end)
            require(expected["latest"] is not None and expected["change"]==row["change"] and
                      (not b or a["period"]>b["period"]),"Incomparable periods")

def history():
    files=sorted((ROOT/"kpi-history").glob("*.json"),reverse=True)
    manifest=ROOT/"kpi.sha256"
    hashes=dict(line.split()[::-1] for line in manifest.read_text().splitlines()) if manifest.exists() else {}
    require(set(hashes)=={f.name for f in files},"KPI file missing or unregistered")
    result=[]
    for f in files:
        raw=f.read_bytes()
        require(hashlib.sha256(raw).hexdigest()==hashes[f.name],"KPI checksum mismatch")
        s=json.loads(raw)
        verify_snapshot(s)
        require(f.stem==s["weekStart"],"KPI filename mismatch")
        result.append(s)
    return result
