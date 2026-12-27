"""One portable weekly edition, stored only after the entire edition passes."""
from press import article, discover, domain, valid, FEEDS, ROOT, BERLIN, cutoff, require, datetime, timedelta, Path, json, os, hashlib, ThreadPoolExecutor
from indicators import history,day
from rank import company, ranked, same, score, Counter
from build import COUNTS,build,validate
from editor import summarize
import argparse
CACHE=Path('.discovery/items.json')
def gather(end):
    items=json.loads(CACHE.read_text()) if CACHE.exists() else []
    recent=discover(end)
    sources={(c,n) for c,n,u in FEEDS}
    pool={x['url']:x for x in items+recent if (x['cat'],x['source']) in sources and valid(x['url']) and 0<=(end-day(x['date'])).days<7}
    require(recent,'Feed outage')
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(list(pool.values())))
    return list(pool.values())
def get(x):
    try:return article(x)
    except Exception as e:
        print('Rejected link',x['source'],type(e).__name__,flush=True)
def pack(x,summary,confirmation=None):
    points=dict(x['points'])
    if confirmation:points['corroboration']=5
    return dict(headline=x['headline'],date=x['date'],source=x['source'],url=x['url'],
                summary=summary,points=points,score=sum(points.values()),evidenceHash=x['digest'],
                corroboration=confirmation)
def edition(end,groups,mode):
    for k in groups:groups[k].sort(key=lambda s:(s['score'],s['date']),reverse=True)
    def leads(keys):
        return [groups[k][0]['summary'][0] for k in keys]
    market=leads(['macro','americas','india'])
    auto=leads(['auto','electrification'])
    s=next((x for x in history() if x['weekEnd']==str(end)),None)
    if s:
        rows={r['id']:r for r in s['rows']}
        def current(k):
            a=rows[k]['latest']
            return a and a.get('checkedThisRun') and 0<=(end-day(a['date'])).days<7
        closes=[name+' '+format(float(rows[k]['change']),'+.2f')+'%' for k,name in [('sp500','S&P 500'),('stoxx','STOXX Europe 600'),('nifty','Nifty 50')] if current(k) and rows[k]['change'] is not None]
        if closes:market.append('Weekly index changes — '+', '.join(closes)+'.')
        for k,title in [('eu_reg','EU registrations, year on year'),('de_reg','German registrations, year on year'),('eu_bev','EU battery-electric share, year to date'),('cn_nev','China NEV retail share')]:
            if current(k):
                obs=rows[k]['latest']
                auto.append(f"{title} ({obs['period']}) — {obs['value']}%.")
                break
    return dict(schemaVersion=3,weekStart=str(end-timedelta(days=6)),weekEnd=str(end),
        updatedAt=datetime.now(BERLIN).isoformat(timespec='seconds'),method=mode,
        categories=[dict(id=k,stories=groups[k]) for k in COUNTS],
        executive=dict(markets=market,automotive=auto))
def publish(e):
    validate(e)
    target=ROOT/'archive'/(e['weekStart']+'.json')
    ledger=ROOT/'archive.sha256'
    before=ledger.read_bytes()
    raw=(json.dumps(e,ensure_ascii=False,indent=2)+'\n').encode()
    with target.open('xb') as f:f.write(raw)
    try:
        ledger.write_bytes(before+(hashlib.sha256(raw).hexdigest()+'  archive/'+target.name+'\n').encode())
        build()
    except Exception:
        ledger.write_bytes(before)
        target.unlink()
        raise
def select(pool,writer=summarize):
    groups={k:[] for k in COUNTS}
    publishers=Counter()
    companies=Counter()
    selected=[]
    available=[]
    def eligible(x):
        return (publishers[domain(x['url'])]<5 and (not company(x['headline']) or companies[company(x['headline'])]<2) and
                not any(same(x,p) for p in selected))
    # Bound publisher traffic and model time. Process thin sections first.
    sections=sorted(COUNTS,key=lambda c:sum(x['section']==c for x in pool)/COUNTS[c])
    with ThreadPoolExecutor(max_workers=6) as workers:
        for c in sections:
            choices=[x for x in pool if x['section']==c][:30]
            verified=[]
            for j in range(0,len(choices),10):
                for x in workers.map(get,choices[j:j+10]):
                    if x:verified.append(x)
                if len(verified)>=COUNTS[c]*3:break
            for x in verified:
                # Duplicate headlines are not independent confirmation. Require shared material facts.
                x['confirm']=next((p['url'] for p in verified if independent(x,p)),None)
                x['points']=score(x,bool(x['confirm']))
            verified.sort(key=lambda x:sum(x['points'].values()),reverse=True)
            # Reserve discovery slots for material developments beyond the core interests.
            if c in ('macro','world','europe','auto','americas') and sum(x['points']['personal']<18 for x in selected)<3:
                alt=next((x for x in verified if x['points']['personal']<18 and sum(x['points'].values())>=65),None)
                if alt:verified.remove(alt);verified.insert(0,alt)
            for x in verified:
                if not eligible(x):continue
                try:lines=writer(x)
                except (ValueError,TypeError,KeyError,IndexError) as e:
                    print('Rejected copy',x['source'],type(e).__name__,flush=True)
                    continue
                groups[c].append(pack(x,lines,x['confirm']))
                selected.append(x)
                publishers[domain(x['url'])]+=1
                companies[company(x['headline'])]+=1
                print(c,len(groups[c]),x['source'],flush=True)
                if len(groups[c])==COUNTS[c]:break
            require(len(groups[c])==COUNTS[c],'Insufficient verified reporting for '+c)
    require(len(publishers)>=7,'Insufficient publisher diversity')
    return groups
def independent(x,p):
    import re
    from rank import PRIMARY
    if not same(x,p) or domain(x['url'])==domain(p['url']):return False
    if x['source'] not in PRIMARY and p['source'] not in PRIMARY:return False
    numbers=lambda r:set(re.findall(r'\b\d+(?:[.,]\d+)?(?:%| billion| million| basis points)'," ".join(r['body'][:4])))
    return bool(numbers(x)&numbers(p))
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--gather',action='store_true')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    if args.gather:
        print(len(gather(datetime.now(BERLIN).date())),'feed items')
        return
    end=cutoff()
    if not args.check and (ROOT/'archive'/(str(end-timedelta(days=6))+'.json')).exists():
        print('Already archived',end)
        return
    old=ROOT/'archive'/(str(end-timedelta(days=13))+'.json')
    previous=[s for c in json.loads(old.read_bytes())['categories'] for s in c['stories']] if old.exists() else []
    pool=ranked(gather(end),previous)
    print(Counter(x['section'] for x in pool),flush=True)
    e=edition(end,select(pool),'Local AI · automated source checks')
    validate(e)
    if not args.check:publish(e)
if __name__=='__main__':main()
