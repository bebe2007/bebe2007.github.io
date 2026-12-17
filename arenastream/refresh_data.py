"""Refresh ArenaStream's public catalog, retaining the last successful response.
Only public Matchora endpoints are used. No video files are fetched.
"""
import json, re, html, datetime as dt, sys, gzip
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor
DATA = Path(__file__).with_name('data')
ORIGIN = 'https://matchora.st'
GENRES = ['entertainment','movies','documentary','news','kids','music']
def read(key):return json.loads(gzip.decompress((DATA/(key+'.json.gz')).read_bytes()))
def fetch(path):
    req=Request(ORIGIN+path,headers={'Accept':'application/json, text/html;q=0.9','User-Agent':'ArenaStream/1.0'})
    with urlopen(req, timeout=20) as r:
        if urlparse(r.url).hostname!='matchora.st':raise ValueError('Unexpected redirect')
        b=r.read(12_000_001)
        if len(b)>12_000_000:raise ValueError('Response too large')
        return b.decode('utf-8')
def save(key,data):
    if read(key).get('data')==data:return
    target=DATA/(key+'.json.gz');tmp=target.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps({'updated':dt.datetime.now(dt.timezone.utc).isoformat(),'data':data},ensure_ascii=False,separators=(',',':')).encode(),compresslevel=9,mtime=0))
    tmp.replace(target)
def safe_logo(url):
    if url.startswith('/img?'):url=ORIGIN+url
    u=urlparse(url)
    return url if u.scheme=='https' and u.hostname in ('matchora.st','matchora.pro','matchora.link','matchora.cyou') and u.path=='/img' else None
def attr(attrs,key):
    m=re.search(r'(?:^|\s)'+re.escape(key)+r'''=["']([^"']*)["']''',attrs,re.I)
    return html.unescape(m.group(1)) if m else ''
def tv_rows(markup,genre):
    rows=[]
    for a,b in re.findall(r'''<a\b([^>]*\bclass=["']tvc["'][^>]*)>(.*?)</a>''',markup,re.I|re.S):
        id=attr(a,'data-ch')
        if not id.isdigit():continue
        name=attr(a,'data-label');img=re.search(r'<img\b([^>]*)>',b,re.I)
        q=re.search(r'<span class="q">([^<]*)</span>',b)
        rows.append(dict(id=id,name=name,group=name,country=attr(a,'data-cc'),quality=html.unescape(q.group(1)) if q else '',category=genre,logo=safe_logo(attr(img.group(1),'src')) if img else None,embed_url=ORIGIN+'/embed/channel/'+id))
    return rows
def sports_rows(raw,markup,prior):
    if not isinstance(raw.get('channels'),list):raise ValueError('Invalid sports catalog')
    logos={str(c['id']):c['logo'] for c in prior if c.get('logo')}
    for id,body in re.findall(r'<a\b[^>]*href="/channel/(\d+)"[^>]*>(.*?)</a>',markup,re.I|re.S):
        m=re.search(r'<img\b([^>]*)>',body,re.I)
        logo=safe_logo(attr(m.group(1),'src')) if m else None
        if logo:logos[id]=logo
    rows=[]
    for c in raw['channels']:
        for f in c.get('feeds',[]):
            url=f.get('embed_url','');u=urlparse(url);id=u.path.rstrip('/').split('/')[-1]
            if u.scheme!='https' or u.hostname not in ('matchora.st','matchora.pro','matchora.link','matchora.cyou') or not re.fullmatch(r'[A-Za-z0-9_-]+',id):continue
            rows.append(dict(id=id,name=f.get('label') or c.get('name'),group=c.get('name'),country=f.get('country'),quality=f.get('quality'),featured=c.get('featured'),category='sports',logo=logos.get(id),embed_url=url))
    return rows
def update(key):
    try:
        data=json.loads(fetch('/api/v1/'+key)); listkey='replays' if key=='replays' else 'events'
        if not isinstance(data.get(listkey),list):raise ValueError('Invalid data')
        if key=='schedule':data[listkey]=[v for v in data[listkey] if isinstance(v,dict) and v.get('channels')]
        save(key,data)
        print(key,len(data[listkey]),'OK')
        return True
    except Exception as e:print(key,'retained:',type(e).__name__);return False
def catalog():
    old=read('channels');prior=old['data']['channels'];bygenre={g:[x for x in prior if x.get('category')==g] for g in ['sports',*GENRES]}
    changed=False
    try:
        raw=json.loads(fetch('/api/v1/channels'))
        try:markup=fetch('/channels')
        except Exception:markup=''
        rows=sports_rows(raw,markup,bygenre['sports'])
        if rows:bygenre['sports']=rows;changed=True
    except Exception as e:print('sports retained:',type(e).__name__)
    for g in GENRES:
        try:
            rows=tv_rows(fetch('/tv/'+g),g)
            if rows:bygenre[g]=rows;changed=True
        except Exception as e:print(g,'retained:',type(e).__name__)
    if changed:
        merged={str(c['id']):c for rows in bygenre.values() for c in rows}
        save('channels',{'count':len(merged),'channels':list(merged.values())})
def main():
    with ThreadPoolExecutor(max_workers=4) as pool:success=list(pool.map(update,['schedule','live','scores','replays']))
    old=read('channels')
    if dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(old['updated'].replace('Z','+00:00'))>dt.timedelta(hours=2) or '--catalog' in sys.argv:catalog()
    if not any(success):print('All event endpoints unavailable; preserved snapshots.')
if __name__=='__main__':main()
