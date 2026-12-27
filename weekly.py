"""Build the last completed Berlin week. Nothing is pushed until CI has passed."""
from indicators import *
import argparse, logging, os
from build import build

# Only accept non-Friday closes when a known holiday directly follows the close.
# https://www.nyse.com/trade/hours-calendars
# https://www.stoxx.com/document/News/2026/December/DDN_STOXX_Dissemination_Calendar_2027.pdf
# https://nsearchives.nseindia.com/content/circulars/CMTR78111.pdf
FRIDAY_CLOSURES={
    'sp500':{'2027-01-01','2027-03-26','2027-06-18','2027-12-24'},
    'stoxx':{'2027-01-01','2027-03-26'},
    'nifty':{'2027-03-26'}  # Require the actual special trading close on Diwali.
}
def close_day(k,d):
    friday=d+timedelta(days=4-d.weekday())
    return d==friday-timedelta(days=int(str(friday) in FRIDAY_CLOSURES[k]))

def assemble(end,records,stamp):
    rows=[make_row(k,records,end) for k in IDS]
    return dict(weekStart=str(end-timedelta(days=6)),weekEnd=str(end),updatedAt=stamp,rows=rows)

def annotate(snapshot, live):
    """Distinguish retrieval during this run from a previously checked observation."""
    seen={(r["id"],r["period"],D(r["value"]),r["date"]):r["contentHash"] for r in live if "contentHash" in r}
    for row in snapshot["rows"]:
        for field in ("latest","previous"):
            obs=row[field]
            if obs:
                digest=seen.get((row["id"],obs["period"],D(obs["value"]),obs["date"]))
                obs=dict(obs)
                obs["checkedThisRun"]=bool(digest)
                if digest: obs["verificationHash"]=digest
                row[field]=obs
    return snapshot

def gate(snapshot,live):
    rows=snapshot["rows"]
    valid={r["id"] for r in rows if r["latest"] is not None}
    require(len(valid)>=18 and len(valid & MARKETS)>=2,"Too many missing observations. Last build retained.")
    require(not any("Conflicting sources" in r["note"] for r in rows),"Source conflict. Last build retained.")
    end=day(snapshot["weekEnd"])
    if live is not None:
        fresh={r["id"] for r in live if day(r["date"])<=end and (end-day(r["date"])).days<=100}
        require(len(fresh)>=5,"Collection outage. Last build retained.")
        require(any(r["id"] in MARKETS and 0<=(end-day(r["date"])).days<=6 for r in live) or
                all(any(r["id"]==k and 0<=(end-day(r["date"])).days<=6 for r in reviewed()) for k in MARKETS),
                "No current market evidence")

def publish(s):
    verify_snapshot(s)
    folder=ROOT/"kpi-history"
    folder.mkdir(exist_ok=True)
    file=folder/(s["weekStart"]+".json")
    manifest=ROOT/"kpi.sha256"
    old=manifest.read_bytes() if manifest.exists() else b""
    raw=(json.dumps(s,ensure_ascii=False,indent=2)+"\n").encode()
    with file.open("xb") as f: f.write(raw)
    try:
        manifest.write_bytes(old+(hashlib.sha256(raw).hexdigest()+"  "+file.name+"\n").encode())
        build()
    except Exception:
        file.unlink()
        manifest.write_bytes(old)
        raise

def run(check=False,baseline=False):
    end=cutoff()
    past=history()
    if baseline:
        require(not past and end>=date(2026,12,20),"Baseline already installed")
        end=date(2026,12,20)
    if not check and past and past[0]["weekEnd"]==str(end):
        print("Already published",end)
        return
    records=reviewed()
    for s in past:
        for row in s["rows"]:
            records.extend(x for x in (row["latest"],row["previous"]) if x)
    live=None
    if not baseline:
        from collect import collect
        results=collect(end)
        live=[]
        for name,group in results.items():
            print(name,len(group),"observations through",end)
            live.extend(group)
        # Missing files alone never prove a market holiday.
        for r in live:
            if r["id"] in MARKETS and not close_day(r['id'],day(r['date'])):
                if not any(x["id"]==r["id"] and r["date"]==x["date"] for x in records): continue
            records.append(r)
    s=assemble(end,records,datetime.now(BERLIN).isoformat(timespec="seconds"))
    annotate(s,live or [])
    verify_snapshot(s)
    report=["### KPI checks through "+str(end),"","Indicator | Latest | Prior | Change | Evidence","---|---|---|---|---"]
    for row in s["rows"]:
        a,b=row["latest"],row["previous"]
        def shown(obs): return obs["value"]+" · "+label(obs) if obs else "N/A"
        state=("published this week" if day(a["date"])>=end-timedelta(days=6) else "earlier release") if a else row["note"]
        if a and not a.get("checkedThisRun"): state+=" · saved observation, not reconfirmed"
        report.append(" | ".join([row["id"],shown(a),shown(b),row["change"] or "N/A",state]))
        if not a or not b: print("::warning::",row["id"],row["note"])
    print("\n".join(report))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as file:
            file.write("\n".join(report)+"\n")
    gate(s,live)
    if not check: publish(s)

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    p=argparse.ArgumentParser()
    p.add_argument("--check",action="store_true")
    p.add_argument("--baseline",action="store_true")
    run(**vars(p.parse_args()))
