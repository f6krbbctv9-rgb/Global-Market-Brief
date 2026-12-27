"""Rebuild the offline newspaper using only Python's standard library."""
from indicators import history, display
import json, hashlib, re, math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent
COUNTS=dict(macro=5,americas=3,europe=3,india=3,world=3,auto=4,electrification=4)
IDS=set('us_cpi us_rate us_gdp us_pmi eu_cpi eu_rate eu_gdp eu_pmi in_cpi in_rate in_gdp in_pmi sp500 nifty stoxx eu_reg de_reg eu_bev eu_phev cn_nev de_pmi'.split())

def check(ok, error):
    if not ok: raise ValueError(error)

def source(url):
    u=urlsplit(url)
    check(u.scheme=='https' and u.hostname and not u.username and not u.password and u.path.strip('/') and not re.search(r'[\s\\]',url), 'Invalid direct source '+str(url))

def validate(e):
    start,end=map(date.fromisoformat,[e['weekStart'],e['weekEnd']])
    check(e['schemaVersion'] in (2,3) and start.weekday()==0 and end-start==timedelta(days=6),'Invalid week')
    # Midnight on Monday in Berlin, with a conservative UTC fallback.
    try:
        from zoneinfo import ZoneInfo
        tz=ZoneInfo('Europe/Berlin')
    except (ImportError,KeyError): tz=timezone.utc
    check(end<datetime.now(tz).date(),'Incomplete week')
    for section in ['markets','automotive']:
        points=e['executive'][section]
        check(isinstance(points,list) and points and all(p.strip() for p in points),'Missing summary')
    check(len(e['categories'])==7 and {c['id']:len(c['stories']) for c in e['categories']}==COUNTS,'Section counts')
    seen=set()
    for c in e['categories']:
        for s in c['stories']:
            source(s['url'])
            url=s['url'].split('#')[0]
            check(url not in seen and start<=date.fromisoformat(s['date'])<=end,'Duplicate story or invalid story date')
            seen.add(url)
            check(s['source'].strip() and s['headline'].strip() and isinstance(s['summary'],list) and len(s['summary']) in (3,4) and all(t.strip() for t in s['summary']),'Incomplete story')
            if e['schemaVersion']==3:
                from press import valid
                limits=dict(impact=30,personal=20,scale=15,authority=15,longTerm=10,corroboration=5,novelty=5)
                scores=s.get('points',{})
                check(scores.keys()==limits.keys() and all(type(scores[k]) is int and 0<=scores[k]<=v for k,v in limits.items()) and sum(scores.values())==s['score'],'Invalid ranking')
                check(valid(url) and re.fullmatch('[a-f0-9]{64}',s.get('evidenceHash','')),'Missing article evidence')
                if scores['corroboration']:check(valid(s['corroboration']),'Missing corroboration')
    if e['schemaVersion']==3:
        check(not e.get('kpis') and datetime.fromisoformat(e['updatedAt']).date()>end,'Invalid news timestamp')
        return
    check(len(e['kpis'])==21 and {k['id'] for k in e['kpis']}==IDS,'Missing or duplicate indicator')
    for k in e['kpis']:
        check(k['period'].strip() and k['previousPeriod'].strip(),'Missing reference period')
        for field,url in [('value','url'),('previous','previousUrl')]:
            n=k[field]
            if n is None:
                check(re.sub(r'Previous (?:close|release) on [\d-]+\.','',k.get('note','')).strip(),'Missing explanation')
                continue
            check(type(n) in (float,int) and math.isfinite(n) and k['source'].strip(),'Invalid value or missing source')
            source(k[url])
            if field=='previous':
                prior=re.search(r'Previous (?:close|release) on (\d{4}-\d{2}-\d{2})\.',k['note'])
                check(prior and date.fromisoformat(prior[1])<=end and (not k['date'] or prior[1]<=k['date']),'Invalid prior release')
            else: check(date.fromisoformat(k['date'])<=end,'Future release')

def build():
    issues=[]
    files=sorted((ROOT/'archive').glob('*.json'),reverse=True)
    records={line.split()[1]:line.split()[0] for line in (ROOT/'archive.sha256').read_text().splitlines()}
    check(files and set(records)=={'archive/'+p.name for p in files},'Missing or unregistered edition')
    for path in files:
        raw=path.read_bytes()
        check(hashlib.sha256(raw).hexdigest()==records['archive/'+path.name],'Archive hash mismatch')
        e=json.loads(raw)
        check(path.stem==e['weekStart'],'Filename mismatch')
        validate(e)
        issues.append(e)
    data=json.dumps(issues,ensure_ascii=False,allow_nan=False).replace('<',r'\u003c')
    indicators=[dict(weekStart=s["weekStart"],weekEnd=s["weekEnd"],updatedAt=s["updatedAt"],
                     kpis=[display(r) for r in s["rows"]]) for s in history()]
    series=json.dumps(indicators,ensure_ascii=False,allow_nan=False).replace('<',r'\u003c')
    page=(ROOT/'template.html').read_text(encoding='utf-8').replace('__INITIAL_BRIEFING__',data).replace('__KPI_HISTORY__',series)
    temp=ROOT/'index.tmp'
    temp.write_bytes(page.encode())
    temp.replace(ROOT/'index.html')
    print('Validated and built',len(files),'edition(s).')
if __name__=='__main__': build()
