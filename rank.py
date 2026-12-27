"""Deterministic headline ranking. No LLM selects stories or assigns points."""
from press import domain, words, re
from collections import Counter
PRIMARY={'Federal Reserve','ECB','Bank of Japan','European Commission','BLS','PIB','ACEA','NVIDIA'}
P1=[r'central bank|fed\b|ecb|bank of japan|rbi|interest rates?|inflation|gdp|monetary|tariff|export control|trade deal',
    r'german|eurozone|india|china\b|chinese|european union',
    r'nvidia|tsmc|broadcom|asml|amd\b|chips?|semiconductor|ai\b|hyperscaler|capex|data cent',
    r'cash flow|valuation|earnings|margins?|profits?|microsoft|amazon|alphabet|google|meta\b|sap\b',
    r'automaker|automotive|volkswagen|bmw|mercedes|bosch|audi|porsche|byd|tesla|oem|car sales|registration',
    r'suppl(y|ier)|sourcing|procurement|insolvenc|bankrupt|closures?|relocat|recall|layoffs?|shortage',
    r'wiring|harness|high.voltage|connectors?|busbar|cables?|800.v|800v|400v|electrification|phev|bev\b|evs?\b|hybrid|batter(y|ies)']
P2=r'cloud|cyber|enterprise|crude|oil|gas|currency|dollar|rupee|yen|charger|charging|power electronics|inverter|copper|lithium|automation|adas|autonomous|rare earth'
P3=r'robot|quantum|grid|private credit|defen[cs]e|demograph|nuclear'
BLOCK=r'\?|rumou?r|might |could |may |reportedly|sources say|in talks|likely to|predic|what to|how to|why |best |review:|test drive|first look|opinion|podcast|live updates|deals of|gift |coupon|discount code|watch:|sponsored|leaked|rumored|forecast|expect[s ]|outlook|roundup|top \d|this week in|things to know|buy now|price target'
ECON=r'market|oil|export|import|employment|policy|invest|debt|deficit|budget|bonds?|tax|bank|credit|yield|lending|takeover|merger|factory|capital|road link|labor|labour|workforce|trade|econom|production|growth|shares|prices|factory|manufactur|stocks|finance|merger|acquir|deal|jobs|sale|output|capital|spending|regulat|duties|demand|stocks|revenue|financ|power|industrial|retail|rate cut|rate hike'
GEO={'india':r'\bindia|rupee|\brbi\b|nifty|sensex|crore|mumbai|delhi|gst\b',
     'europe':r'commerzbank|unicredit|sap\b|europe|euro|britain|british|england|uk\b|german|italy|italian|france|french|spain|spanish|poland|london|stoxx|brussels|swiss|asml|eu\b|ecb|ftse|dax|bundesbank',
     'world':r'china\b|chinese|syria|japan|yen|beijing|taiwan|korea|hong kong|tokyo|australia|indonesia|africa|brazil|tsmc|nikkei|samsung|yuan|asean|singapore|asia',
     'americas':r'u\.s\.?|\bus\b|america|canada|mexico|wall street|nasdaq|fed\b|trump|washington|pentagon|s&p|dow jones|nvidia|tesla|amazon|google|meta\b|apple|microsoft|alphabet|openai|broadcom|amd\b'}
AUTO=r'cars?\b|vehicle|automotive|automaker|mercedes|vw\b|bmw|volkswagen|ford\b|stellantis|tesla|honda|byd|toyota|renault|hyundai|nissan|evs?\b|xpev|audi|porsche|motors\b|trucks?'
POWER=P1[-1]+r'charg(ing|er)|electric |solid.state|inverter|powertrain|fuel cell|electricity'
def has(pattern,t):
    return bool(re.search(r'\b(?:'+pattern+')',t,re.I))
def classify(x):
    t=x['headline']
    if has(BLOCK,t) or len(t)<24:return
    c=x['cat']
    if has(r'expected|five threats|richest|opinion|letters|interview tip|price target|stocks to|wealthiest|investor says|top play|uphill battle|viral|consider[s ]|could|sees|weighs negative|forecast|the year in|in review|black friday|most popular|viewpoint|rumor|spy shots|rumour|scoop|seen testing|rendering|hands.on',t):return
    if not has('|'.join(P1[:1]+P1[2:]+[P2,P3,ECON,POWER,AUTO]),t):return
    if has('eu|uk',t) and has('tariffs?',t) and has('export|import',t):return 'macro'
    if has('export.control|export ban|copper|trade truce|trade deal|road link',t):return 'macro'
    if has('car registrations|partnership|joint venture|plant closure|sales report',t) and (has(AUTO,t) or c=='auto'):return 'auto'
    if has('battery|batteries|harness|high.voltage|charger|charging|busbar|inverter|800v|phev',t) and has('ev|electric|car|battery|automotive|volkswagen|bmw|porsche|jaguar|tesla|byd|nio|bus|truck|wiring',t):return 'electrification'
    if c in ('auto','electrification') or has(AUTO,t):
        if has(POWER,t) and not has(r'car sales|market share|registrations|bankruptcy|layoffs?|profit|earnings',t):return 'electrification'
        if has(AUTO+'|'+P1[5],t):return 'auto'
        if c in ('auto','electrification'):return
    
    if has(r'global|worldwide|world economy|opec|brent|crude oil|imf|wto|world bank|international trade|strait of hormuz',t):return 'macro'
    regions=[k for k,p in GEO.items() if has(p,t)]
    if len(regions)>1 and has('trade|tariff|sanction|export|import|supply|currency|deal',t):return 'macro'
    if c in regions:return c
    if regions:return regions[0]
    if x['source'] in PRIMARY or x['source'] in ('Business Standard','Economic Times','Mint','The Hindu'):
        return {'ECB':'europe','Federal Reserve':'americas'}.get(x['source'],c)
    if c=='macro' and has('trade|oil|rates|inflation|currency|gold|copper|energy|bond|gas',t):return c
    if c=='americas' and has(P1[2]+'|'+P1[3],t):return c

def relevance(t):
    n=sum(has(p,t) for p in P1)
    return 20 if n>1 else 18 if n else 15 if has(P2,t) else 10 if has(P3,t) else 5 if has(ECON,t) else 0
def score(x,confirmed=False,novel=True):
    t=x['headline']
    big=has(P1[0]+'|bankrupt|insolven|ban[n ]|strike|war |sanction|oil price|export|recession|rates|merger|factory clos|recall',t)
    sector=has(ECON+'|'+P1[5]+'|'+P1[6],t)
    broad=has('global|world|national|central bank|china|india|u.s.|europe|japan|german|trillion|billion|tariff|fed|ecb|rbi',t)
    return dict(impact=30 if big else 23 if sector else 12,personal=relevance(t),
        scale=15 if broad else 10 if sector else 5,
        authority=15 if x['source'] in PRIMARY else 13 if x['source'].startswith(('CNBC','BBC','Guardian','DW','The Hindu','Euronews','SCMP')) else 11,
        longTerm=10 if big or has('plant|strategy|capacity|regulation|infrastructure|factory|investment|production|supply|technology|platform',t) else 6 if sector else 2,
        corroboration=5 if confirmed else 0,novelty=5 if novel else 0)

def same(a,b):
    if a['url'].split('?')[0]==b['url'].split('?')[0]:return True
    # Cluster recurring data releases and policy decisions across differently worded headlines.
    themes=['inflation|consumer prices|price pressures','bond yields?|government bonds?',
            'trade deals?|free trade agreement|fta','chip export|chip bill|export control','car registrations?|auto sales|car sales',
            'rate (cut|increase|decision|hike)|interest rates?','gdp|gross domestic product']
    markets=['china|chinese','india|rbi','us\b|united states|fed\b','uk\b|british','euro|ecb|eu\b','japan|boj','german']
    def shared(patterns):
        return any(all(has(p,x['headline']) for x in (a,b)) for p in patterns)
    if shared(themes) and shared(markets):return True
    x,y=[words(r['headline'])-set('news says stocks market latest report world week falls rises'.split()) for r in (a,b)]
    return len(x&y)>=3 and len(x&y)>=.55*min(len(x),len(y))
def company(t):
    return next((k.split('|')[0] for k in ['volkswagen|vw|audi|porsche','alphabet|google','stellantis|jeep','mercedes|daimler','nvidia','byd','tesla','bmw','amazon','apple','microsoft','tsmc','samsung','ford','toyota','honda','renault','hyundai|kia','meta','openai','asml','xiaomi'] if has(k+r'\b',t)),None)
def ranked(items,previous=()):
    pool=[]
    for x in items:
        cat=classify(x)
        if not cat:continue
        parts=score(x,novel=not any(same(x,p) for p in previous))
        if not parts['novelty'] or sum(parts.values())<50:continue
        pool.append(dict(x,section=cat,points=parts))
    return sorted(pool,key=lambda v:(sum(v['points'].values()),v['date'],v['url']),reverse=True)

