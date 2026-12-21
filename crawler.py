"""Public board, read-only monitoring. Standard library only."""
import argparse, datetime as dt, hashlib, json, re, time, unicodedata
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, parse_qs, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

ROOT = Path(__file__).resolve().parent
AGENT = 'MungyeongBoardMonitor/1.0 (public board review)'
SOURCES = json.loads((ROOT/'sources.json').read_text(encoding='utf-8'))
KST = dt.timezone(dt.timedelta(hours=9))
RULES = {
 '도박·사행성': (5, ['불법토토','사설토토','카지노사이트','바카라','메이저사이트','먹튀보장','첫충','배팅사이트','도박사이트']),
 '불법·사기 의심': (5, ['대포통장','명의대여','보이스피싱','고수익보장','원금보장','작업대출','통장매입','선입금','수익률보장']),
 '성인·불건전': (5, ['성인사이트','조건만남','성매매알선','출장마사지','성인채팅','야동사이트']),
 '상업성 광고': (2, ['최저가','최저할인','특별할인','무료상담','할인혜택','선착순할인','수강료할인','구매문의','판매합니다','광고문의','홍보대행','자격증취득','수강생모집','장학생모집','상담문의','가입혜택']),
 '개인정보 노출 가능성': (4, []),
 '욕설·위협 의심': (3, ['죽여버리','꺼져버려','개새끼','씨발','병신'])
}
def norm(s): return re.sub(r'\s+', ' ', s or '').strip()
def compact(s): return re.sub(r'[\s\W_]+','',unicodedata.normalize('NFKC',s).lower())
PHONE = re.compile(r'(?<!\d)01[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)')
IDNUM = re.compile(r'(?<!\d)\d{6}[- ]?[1-8]\d{6}(?!\d)')
EMAIL = re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}')
def mask(s):
 for pattern in (PHONE,IDNUM,EMAIL): s=pattern.sub('[가림]',s)
 return re.sub(r'https?://\S+', '[링크 가림]', s)
def classify(title, body='', promotion=False):
 text = compact(title+' '+body)
 hits=[]
 for label,(weight,terms) in RULES.items():
  matches=[t for t in terms if compact(t) in text]
  if label=='개인정보 노출 가능성':
   matches=[n for n,p in [('주민번호 형식',IDNUM),('휴대전화 형식',PHONE),('이메일 형식',EMAIL)] if p.search(title+' '+body)]
   if matches and '주민번호 형식' not in matches: weight=2
  if not matches: continue
  if promotion and label=='상업성 광고': weight=1
  hits.append({'category':label,'score':weight+min(len(matches)-1,2),'matches':matches})
 score=max([h['score'] for h in hits],default=0)
 return {'risk':'높음' if score>=5 else '검토' if score>=2 else '참고' if score else '미탐지','score':score,'hits':hits}
class Node:
 def __init__(self,tag='',attrs=(),parent=None):
  self.tag=tag; self.a=dict(attrs); self.children=[]; self.parent=parent
 def text(self):
  if self.tag in ('script','style','noscript'): return ''
  return norm(' '.join(x if isinstance(x,str) else x.text() for x in self.children))
 def walk(self,tag=None):
  for x in self.children:
   if isinstance(x,Node):
    if tag is None or x.tag==tag: yield x
    yield from x.walk(tag)
class Parser(HTMLParser):
 def __init__(self):
  super().__init__(convert_charrefs=True); self.root=Node(); self.cur=self.root
 def handle_starttag(self,tag,attrs):
  n=Node(tag,attrs,self.cur); self.cur.children.append(n)
  if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}: self.cur=n
 def handle_startendtag(self,tag,attrs): self.handle_starttag(tag,attrs); self.handle_endtag(tag)
 def handle_endtag(self,tag):
  p=self.cur
  while p.parent:
   if p.tag==tag: self.cur=p.parent; return
   p=p.parent
 def handle_data(self,s): self.cur.children.append(s)
def parse(html):
 p=Parser(); p.feed(html); return p.root
def same_origin(a,b):
 x,y=urlsplit(a),urlsplit(b)
 return x.scheme==y.scheme=='https' and x.netloc==y.netloc
def post_url(source,a):
 base=source['url']; href=a.a.get('href') or ''; u=urljoin(base,href); p=urlsplit(u); q=parse_qs(p.query); b=urlsplit(base)
 if same_origin(base,u):
  if source['type']=='portal' and p.path==b.path.replace('/list.do','/view.do') and re.fullmatch(r'\d+',q.get('bIdx',[''])[0]):
   qs=parse_qs(b.query); return p._replace(query=urlencode({'bIdx':q['bIdx'][0],'mId':qs['mId'][0],'ptIdx':qs['ptIdx'][0]}),fragment='').geturl()
  if source['type']=='council' and p.path=='/kr/freeBBSview.do' and re.fullmatch(r'[A-Fa-f0-9]{32}',q.get('uid',[''])[0]): return p._replace(query=urlencode({'uid':q['uid'][0],'flag':'all','page':'1'}),fragment='').geturl()
 # Portal list can use a JavaScript view function instead of a real href.
 if source['type']=='portal':
  js=href+' '+(a.a.get('onclick') or '')
  m=re.search(r'(?:fn_?view|go_?view|viewBbs|bbsView|fn_?detail)\s*\(\s*[\'"]?(\d+)[\'"]?\s*[,)]',js,re.I)
  if m:
   qs=parse_qs(b.query); return b._replace(path=b.path.replace('/list.do','/view.do'),query=urlencode({'bIdx':m[1],'mId':qs['mId'][0],'ptIdx':qs['ptIdx'][0]})).geturl()
 return None
def extract(source,html):
 root=parse(html); found={}
 for tr in root.walk('tr'):
  date=re.search(r'\b(20\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})\b',tr.text())
  if not date: continue
  date='-'.join([date[1],date[2].zfill(2),date[3].zfill(2)])
  for a in tr.walk('a'):
   url=post_url(source,a); title=a.text()
   if url and title and len(title)>1:
    found[url]={'title':title,'url':url,'date':date}; break
 if found: return list(found.values())
 if re.search(r'등록된\s*(?:게시물|글)이?\s*없습니다|게시물이\s*없습니다|등록된\s*게시글이\s*없습니다',root.text()): return []
 raise ValueError('목록 구조 미확인 또는 접근 제한')
def body_text(html):
 root=parse(html)
 selectors={'boardviewcontent','boardviewcont','boardviewcon','viewcontent','viewcontents','viewcont','viewcon','bbscontent','bbsviewcontent','bbsviewcont','boardcontent','boardcon','boardcontents','bbscontents','viewtxt','viewtext','boardviewtext','bbsviewtext','boardviewbody','viewbody','bbsviewbody'}
 for n in root.walk():
  vals=((n.a.get('class') or '')+' '+(n.a.get('id') or '')).split()
  if any(compact(v) in selectors for v in vals) and n.text(): return n.text()[:15000]
 return ''
class NoRedirect(HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs): return None
class Fetcher:
 def __init__(self): self.robots={}; self.last={}; self.opener=build_opener(NoRedirect())
 def raw(self,url):
  host=urlsplit(url).netloc
  time.sleep(max(0,2-(time.monotonic()-self.last.get(host,0))))
  self.last[host]=time.monotonic()
  with self.opener.open(Request(url,headers={'User-Agent':AGENT,'Accept':'text/html,text/plain'}),timeout=15) as res:
   if res.headers.get_content_type() not in ('text/html','text/plain','application/xhtml+xml'): raise ValueError('지원하지 않는 응답 형식')
   data=res.read(2_000_001)
   if len(data)>2_000_000: raise ValueError('응답 크기 초과')
   enc=res.headers.get_content_charset()
   if not enc:
    m=re.search(br'charset\s*=\s*["\']?([\w-]+)',data[:4000],re.I); enc=m[1].decode() if m else 'utf-8'
   try: return data.decode(enc)
   except (UnicodeError,LookupError): return data.decode('cp949',errors='replace')
 def get(self,url):
  p=urlsplit(url); origin=p.scheme+'://'+p.netloc
  if origin not in self.robots:
   rp=RobotFileParser(); rp.set_url(origin+'/robots.txt')
   try: rp.parse(self.raw(rp.url).splitlines())
   except HTTPError as e:
    if e.code==404: rp.parse([])
    else: raise ValueError('robots.txt 확인 불가')
   self.robots[origin]=rp
  if not self.robots[origin].can_fetch(AGENT,url): raise ValueError('robots.txt 수집 제한')
  return self.raw(url)
def run(details=True):
 fetch=Fetcher(); statuses=[]; posts=[]; stamp=dt.datetime.now(KST).isoformat(timespec='seconds')
 for s in SOURCES:
  status={**s,'status':'보류','count':0,'body_count':0,'flagged':0}
  if s.get('enabled'):
   try:
    rows=extract(s,fetch.get(s['url']))[:20]
    status['status']='완료' if rows else '게시물 없음'
    for row in rows:
     body=''
     if details:
      try: body=body_text(fetch.get(row['url']))
      except Exception: pass
     if body: status['body_count']+=1
     risk=classify(row['title'],body,s.get('promotion',False))
     status['count']+=1
     if risk['score']>=2: status['flagged']+=1
     posts.append({**risk,'id':hashlib.sha256(row['url'].encode()).hexdigest()[:20],'source_id':s['id'],'source':s['name']+' · '+s['board'],'date':row['date'],'title':mask(row['title']),'url':row['url'],'coverage':'제목+본문' if body else '제목'})
    if details and rows and status['body_count']<len(rows): status['note']='일부 또는 전체 본문 추출 불가 · 제목 기반 탐지 포함'
   except Exception as e:
    status['status']='실패/제한'; status['note']=str(e)[:200]
  statuses.append(status)
 return {'mode':'local','updated_at':stamp,'sources':statuses,'posts':posts,'total':len(posts),'flagged':sum(p['score']>=2 for p in posts)}
def save(result,out,aggregate=False):
 if aggregate:
  result={**result,'mode':'aggregate','posts':[],'categories':{c:sum(any(h['category']==c for h in p['hits']) for p in result['posts']) for c in RULES}}
 p=Path(out); p.parent.mkdir(parents=True,exist_ok=True)
 tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(p)
if __name__=='__main__':
 ap=argparse.ArgumentParser(); ap.add_argument('--output',default='local-data.json'); ap.add_argument('--aggregate',action='store_true'); ap.add_argument('--titles-only',action='store_true'); args=ap.parse_args()
 save(run(not args.titles_only),args.output,args.aggregate)
