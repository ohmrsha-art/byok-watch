"""Optional public GitHub search. Reranking can change. Private cache is not needed to score."""
import hashlib, json, pathlib, sys, time, urllib.parse, urllib.request
from pathlib import Path
cache=Path('cache')
phrases=['BYOK','OpenAI compatible','Azure OpenAI','custom provider','API key']
def search(index,page=1,older=False):
    window='2025-01-01..2026-08-31' if older else '2026-11-01..2026-12-12'
    query=f'is:issue is:closed label:bug comments:>=1 created:{window} "{phrases[index-1]}" in:title'
    url='https://api.github.com/search/issues?'+urllib.parse.urlencode(dict(q=query,per_page=100,sort='created',order='desc',page=page))
    cache.mkdir(exist_ok=True,mode=0o700)
    dest=cache/f"{index}{'b' if older else 'a'}{page}.json"
    if not dest.exists():
        req=urllib.request.Request(url,headers={'User-Agent':'byok-holdout','Accept':'application/vnd.github+json'})
        with urllib.request.urlopen(req, timeout=45) as stream:
            data=json.load(stream)
        if data['incomplete_results']:raise ValueError("Incomplete page")
        dest.write_text(json.dumps(data))
        dest.chmod(0o600)
        time.sleep(.45)
    data=json.loads(dest.read_text())
    print(dest,data['total_count'],len(data['items']),flush=True)
if __name__=='__main__':
    for group in sys.argv[1:] or ['1','2','3','4','5']:
        search(int(group[0]),int(group[2:] or '1'),group[1:2]=='b')

