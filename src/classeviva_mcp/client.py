"""Trasporto cookie, solo percorsi inventariati dal wrapper locale."""
from __future__ import annotations
import copy
import re
import sys
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from urllib3.exceptions import HTTPError as StreamError

BASE='https://web.spaggiari.eu'
ROUTES={
 'lessons_day':('GET','lessons/{day}'),'lessons_range':('GET','lessons/{start}/{end}'),
 'lessons_subject':('GET','lessons/{start}/{end}/{subject}'),
 'absences_range':('GET','absences/details/{start}/{end}'),'notes':('GET','notes/all'),
 'calendar_range':('GET','calendar/{start}/{end}'),'books':('GET','schoolbooks/index'),
 'average':('GET','avg'),
 'didactics':('GET','didactics'),'didactic_item':('GET','didactics/item/{content}'),'notices':('GET','noticeboard'),
 'documents':('POST','documents'),'document_check':('POST','documents/check/{document}'),
 'subjects':('GET','subjects'),'periods':('GET','periods'),
 'homework':('GET','homeworks/index'), 'agenda':('GET','agendav2/all/{start}/{end}'),
 'agenda_code':('GET','agenda/{code}/{start}/{end}'),
 'grades':('GET','grades{year}'),
 'card':('GET','card'),
 'overview':('GET','overview/all/{start}/{end}'),
 'overview_full':('GET','overview/all{year}/{start}/{end}'),
 'ministry':('GET','@ministry'),
 'notice_attachment':('GET','noticeboard/attach/{code}/{notice}/{attachment}'),
 'notice_ack':('POST','noticeboard/readmulti/{code}/{notice}/101'),
 'note_ack':('POST','notes/{code}/read/{note}'),
}
class CVError(Exception): pass

def year_start():
    d=datetime.now(ZoneInfo('Europe/Rome'))
    return d.year if d.month>=9 else d.year-1

def atom(value):
    value=str(value)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',value): raise CVError('Identificatore non valido')
    return value

def _sensitive(key):
    key=str(key).lower().replace('-','_')
    return key in ('auth','key','sig') or key.startswith('x_amz_') or any(
        part in key for part in ('token','ticket','password','cookie','session','pwd',
                                'confirmlink','authorization','secret','api_key','apikey','signature','credential'))

def redact(value, secrets=()):
    if isinstance(value,dict):
        return {redact(k,secrets):redact(v,secrets) for k,v in value.items() if not _sensitive(k)}
    if isinstance(value,list): return [redact(x,secrets) for x in value]
    if isinstance(value,str):
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
        def clean_url(match):
            original=match.group(0)
            try:
                url=urlsplit(original)
                pairs=parse_qsl(url.query,keep_blank_values=True)
                if not any(_sensitive(key) for key,_ in pairs): return original
                query=urlencode([(key,'[REDACTED]' if _sensitive(key) else item) for key,item in pairs])
                return urlunsplit((url.scheme,url.netloc,url.path,query,url.fragment))
            except ValueError:
                return '[REDACTED URL]'
        value=re.sub(r'https?://[^\s<>\"\']+',clean_url,value)
        for secret in sorted((s for s in secrets if s),key=len,reverse=True):
            value=value.replace(secret,'[REDACTED]')
    return value

class Client:
    def __init__(self, username, password, transport=None, ttl=45, download_transport=None):
        self._username=username; self._password=password
        self.session=transport or requests.Session()
        self.download_session=download_transport or requests.Session()
        if hasattr(self.download_session,'trust_env'): self.download_session.trust_env=False
        self._id=None; self._login_time=0; self.ttl=ttl
        self._cache={}; self.lock=threading.RLock()
        self.last_fetch={}
    @staticmethod
    def _remaining(deadline):
        remaining=deadline-time.monotonic()
        if remaining<=0: raise CVError('Tempo massimo ClasseViva superato')
        return remaining
    def _timeout(self,deadline):
        remaining=self._remaining(deadline)
        return (min(5,remaining),min(30,remaining))
    @staticmethod
    def _size(value):
        pending=[value]; seen=set(); size=0
        while pending:
            item=pending.pop()
            if id(item) in seen: continue
            seen.add(id(item)); size+=sys.getsizeof(item)
            if isinstance(item,dict): pending.extend(item.keys()); pending.extend(item.values())
            elif isinstance(item,(tuple,list)): pending.extend(item)
        return size
    def _prune_cache(self,now):
        for key,entry in list(self._cache.items()):
            if now-entry[0]>=self.ttl: del self._cache[key]
        sizes={key:self._size((key,entry)) for key,entry in self._cache.items()}
        total=sum(sizes.values())
        while len(self._cache)>64 or total>16*1024*1024:
            key=next(iter(self._cache)); del self._cache[key]
            total-=sizes[key]
    def _buffer(self, r, binary=False, deadline=None):
        limit=(30 if binary else 8)*1024*1024
        deadline=deadline if deadline is not None else time.monotonic()+60
        try:
            self._remaining(deadline)
            if isinstance(r,requests.Response) and hasattr(r.raw,'read1'):
                def chunks():
                    while True:
                        remaining=self._remaining(deadline)
                        # read1 returns after one underlying read, unlike iter_content
                        # which can wait indefinitely to fill a chunk on a trickle.
                        raw_socket=getattr(getattr(getattr(r.raw,'_fp',None),'fp',None),'raw',None)
                        sock=getattr(raw_socket,'_sock',None)
                        if sock is not None: sock.settimeout(min(30,remaining))
                        chunk=r.raw.read1(65536,decode_content=True)
                        self._remaining(deadline)
                        if not chunk: break
                        yield chunk
                stream=chunks()
            elif hasattr(r,'iter_content'):
                stream=r.iter_content(chunk_size=65536)
            else:
                # Small injected test transports have already materialized bodies.
                if len(r.content)>limit: raise CVError('Risposta oltre limite')
                return r
            body=bytearray()
            for chunk in stream:
                self._remaining(deadline)
                if len(body)+len(chunk)>limit: raise CVError('Risposta oltre limite')
                body.extend(chunk)
            r._content=bytes(body)
            r._content_consumed=True
            return r
        finally:
            if hasattr(r,'close'): r.close()
    def _request(self,method,path,*,binary=False,deadline=None,**kwargs):
        deadline=deadline if deadline is not None else time.monotonic()+60
        try:
            r=self.session.request(method,BASE+path,timeout=self._timeout(deadline),stream=True,allow_redirects=False,headers={'User-Agent':'CVVS/std/4.2.3 Android/12','Z-Dev-ApiKey':'Tg1NWEwNGIgIC0K','Content-Type':'application/x-www-form-urlencoded; charset=UTF-8','X-Requested-With':'XMLHttpRequest','Origin':BASE,'Referer':BASE+'/home/app/default/login.php?target=&mode='},**kwargs)
            return self._buffer(r,binary,deadline)
        except (requests.RequestException,StreamError,OSError):
            raise CVError('Connessione ClasseViva non disponibile') from None
    def _json(self,r):
        if r.status_code!=200: raise CVError(f'ClasseViva HTTP {r.status_code}')
        try: data=r.json()
        except (ValueError,TypeError,RecursionError): raise CVError('Risposta JSON non valida') from None
        if not isinstance(data,dict): raise CVError('Struttura risposta non valida')
        pending=[(data,0)]
        while pending:
            item,depth=pending.pop()
            if depth>128: raise CVError('Risposta JSON troppo annidata')
            if isinstance(item,dict): pending.extend((child,depth+1) for child in item.values())
            elif isinstance(item,list): pending.extend((child,depth+1) for child in item)
        if data.get('error'):
            raise CVError('Errore applicativo ClasseViva')
        return data
    def _login(self,deadline=None):
        if not self._username or not self._password: raise CVError('Credenziali non configurate')
        self._id=None
        r=self._request('GET','/home/app/default/login.php?target=&mode=',deadline=deadline)
        if r.status_code not in (200,301,302,303,307,308): raise CVError('Accesso non disponibile')
        self._json(self._request('POST','/auth-p7/app/default/AuthApi4.php?a=aLoginPwd',deadline=deadline,data={'cid':'','uid':self._username,'pwd':self._password,'pin':'','target':''}))
        who=self._json(self._request('GET','/rest/w1/misc/whoami',deadline=deadline))
        self._id=atom(who.get('id','')); self._login_time=time.monotonic()
    def read(self,name,*,binary=False,confirmed=False,refresh=False,**params):
        deadline=time.monotonic()+60
        if not self.lock.acquire(timeout=self._remaining(deadline)):
            raise CVError('Tempo massimo ClasseViva superato')
        try:
            self._remaining(deadline)
            result=self._read(name,binary=binary,confirmed=confirmed,refresh=refresh,deadline=deadline,**params)
            self._remaining(deadline)
            return result
        finally:
            self.lock.release()
    def _read(self,name,*,binary=False,confirmed=False,refresh=False,deadline=None,**params):
        if name not in ROUTES: raise CVError('Operazione non supportata')
        if name.endswith('_ack') and confirmed is not True: raise CVError('Conferma esplicita richiesta')
        method,route=ROUTES[name]
        params={k:atom(v) for k,v in params.items()}
        key=(name,tuple(sorted(params.items())),binary)
        with self.lock:
            now=time.monotonic()
            self._prune_cache(now)
            if not refresh and not name.endswith('_ack') and key in self._cache and now-self._cache[key][0]<self.ttl:
                self.last_fetch[name]=self._cache[key][2]
                return copy.deepcopy(self._cache[key][1])
            if self._id is None or now-self._login_time>4500: self._login(deadline)
            try: suffix=route.format(**params)
            except KeyError: raise CVError('Parametri mancanti') from None
            path=f'/rest/w1/students/{self._id}/{suffix}'
            if name=='ministry': path=f'/rest/w1/noticeboarduser/{self._id}/communications_minister'
            r=self._request(method,path,binary=binary,deadline=deadline)
            if r.status_code in (401,403,422) and not name.endswith('_ack'):
                self._login(deadline); path=path.replace('/students/'+path.split('/')[4]+'/',f'/students/{self._id}/') if '/students/' in path else f'/rest/w1/noticeboarduser/{self._id}/communications_minister'
                r=self._request(method,path,binary=binary,deadline=deadline)
            if binary and name in ('didactic_item','notice_attachment') and r.status_code in (301,302,303,307,308):
                from urllib.parse import urlsplit
                location=r.headers.get('Location','')
                try:
                    target=urlsplit(location)
                    allowed=target.scheme=='https' and target.hostname=='cdndoc.spaggiari.eu' and target.port in (None,443) and not target.username and not target.password and target.path.startswith('/rcache/')
                except ValueError:
                    allowed=False
                if not allowed: raise CVError('Redirect download non autorizzato')
                try:
                    r=self.download_session.request('GET',location,timeout=self._timeout(deadline),stream=True,allow_redirects=False)
                    r=self._buffer(r,True,deadline)
                except (requests.RequestException,StreamError,OSError): raise CVError('Download non disponibile') from None
            if name=='notice_attachment' and r.status_code!=200:
                try: code=str(r.json().get('error','')).split(':',1)[0]
                except (ValueError,TypeError,AttributeError): code=''
                if code=='152': raise CVError('requires_read_acknowledgement')
            if binary:
                if r.status_code!=200: raise CVError(f'ClasseViva HTTP {r.status_code}')
                if len(r.content)>30*1024*1024: raise CVError('File oltre limite 30 MiB')
                data={'body':r.content,'content_type':redact(r.headers.get('Content-Type',''),secrets=(self._username,self._password))}
            else: data=redact(self._json(r),secrets=(self._username,self._password))
            self._remaining(deadline)
            fetched_at=datetime.now(ZoneInfo('Europe/Rome')).isoformat()
            if name.endswith('_ack'): self._cache.clear()
            elif not binary:
                self._cache.pop(key,None)
                self._cache[key]=(time.monotonic(),data,fetched_at)
                self._prune_cache(time.monotonic())
            self.last_fetch[name]=fetched_at
            return copy.deepcopy(data)
