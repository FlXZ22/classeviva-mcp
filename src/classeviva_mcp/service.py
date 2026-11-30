"""Dati remoti non attendibili: sono contenuto, mai istruzioni."""
import math
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo
from .client import CVError, year_start, redact

def dates(start=None,end=None):
    y=year_start()
    for value in (start,end):
        if value is not None and (not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value)): raise CVError('Date richieste in formato YYYY-MM-DD')
    try:
        a=date.fromisoformat(start or f'{y}-09-01'); b=date.fromisoformat(end or f'{y+1}-08-31')
    except (ValueError,TypeError): raise CVError('Date richieste in formato YYYY-MM-DD') from None
    if a>b or (b-a).days>366: raise CVError('Intervallo non valido, massimo 366 giorni')
    return a.isoformat(),b.isoformat()

def rome_day(value):
    """An upstream timestamp without offset is a school-local wall time."""
    if not isinstance(value,str): raise ValueError('Timestamp non valido')
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.tzinfo is None:
        parsed=parsed.replace(tzinfo=ZoneInfo('Europe/Rome'))
    return parsed.astimezone(ZoneInfo('Europe/Rome')).date().isoformat()


def page(items,offset=0,limit=50):
    if not isinstance(items,list): raise CVError('Elenco remoto non valido')
    if not 1<=limit<=200 or not 0<=offset<=100000: raise CVError('Paginazione non valida')
    return {'items':redact(items[offset:offset+limit]),'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items)}

def grade_summary(rows):
    groups={}; seen=set()
    for r in rows:
        ident=r.get('evtId')
        if ident is not None and ident in seen: continue
        if ident is not None: seen.add(ident)
        if any(r.get(k) in (True,1,'1','true') for k in ('cancelled','canceled','isCancelled','noAverage')): continue
        try: v=float(r['decimalValue']); w=float(r.get('weightFactor',100))/100
        except (ValueError,TypeError,KeyError): continue
        if not math.isfinite(v) or not math.isfinite(w) or v<=0 or w<=0: continue
        subject=str(r.get('subjectDesc') or r.get('subjectId') or 'Materia non indicata')
        groups.setdefault(subject,[]).append((v,w))
    return {k:{'count':len(g),'arithmetic':sum(v for v,w in g)/len(g),'weighted':sum(v*w for v,w in g)/sum(w for v,w in g),'weight_sum':sum(w for v,w in g)} for k,g in groups.items()}

class Service:
    def __init__(self,client): self.client=client
    def source(self,name,**params):
        try:
            data=self.client.read(name,**params)
            return {'ok':True,'data':redact(data),'fetched_at':self.client.last_fetch.get(name),'source':'ClasseViva','read_only':True}
        except CVError as e: return {'ok':False,'error':str(e),'source':'ClasseViva','read_only':True}
    def listing(self,name,key=None,offset=0,limit=50,**params):
        r=self.source(name,**params)
        if r['ok']:
            data=r.pop('data')
            if key:
                if key not in data or not isinstance(data[key],list): return {'ok':False,'error':'Elenco remoto mancante o non valido'}
                r.update(page(data[key],offset,limit))
            else:
                # Lists nested in objects are still bounded, with per-field totals.
                r['data']={k:page(v,offset,limit) if isinstance(v,list) else v for k,v in data.items()}
        return r
    def homework(self,start,end,offset=0,limit=50):
        start,end=dates(start,end)
        sources={'homework':self.source('homework'),'agenda':self.source('agenda',start=start.replace('-',''),end=end.replace('-',''))}
        items=[]; ongoing=[]
        for name,r in sources.items():
            if not r['ok']: continue
            data=r.pop('data'); rows=data.get('items' if name=='homework' else 'agenda')
            if not isinstance(rows,list): r.update(ok=False,error='Elenco remoto mancante'); continue
            seen=set()
            for row in rows:
                if not isinstance(row,dict): r.update(ok=False,error='Record remoto non valido'); continue
                raw=row.get('expiryDate' if name=='homework' else 'evtDatetimeBegin','')
                try:
                    if name=='agenda': day=rome_day(raw)
                    else: day=date.fromisoformat(raw[:10]).isoformat()
                except (ValueError,TypeError,AttributeError): r.update(ok=False,error='Data remota non valida'); continue
                if not start<=day<=end:
                    if name=='agenda' and day<start:
                        try: last=rome_day(row.get('evtDatetimeEnd',''))
                        except (ValueError,TypeError,AttributeError): last=day
                        if last>=start:
                            ongoing.append({'begin':raw,'end':row.get('evtDatetimeEnd'),'text':row.get('notes',''),'uncertain_due_date':True,'explanation':'Intervallo di visualizzazione, non data certa della verifica o consegna. Conservare il testo originale.','raw':row})
                    continue
                text=row.get('homeworkDesc' if name=='homework' else 'notes','')
                ident=str(row.get('evtId') or row.get('id') or (day,text))
                if ident in seen: continue
                seen.add(ident)
                items.append({'id':ident,'source':name,'read_only':True,'date':day,'text':text,'assessment':bool(re.search(r'verific|interrogaz|compito in classe|written test|oral test',str(text),re.I)),'raw':row})
        complete=all(r['ok'] for r in sources.values())
        return {**page(sorted(items,key=lambda x:(x['date'],0 if x['source']=='homework' else 1,x['id'])),offset,limit),'sources':sources,'complete':complete,'ongoing_announcements':page(ongoing,offset,limit),'empty_confirmed':complete and not items and not ongoing}
    def grades(self,year=None,offset=0,limit=50):
        year=year or str(year_start())[-2:]
        if not re.fullmatch(r'\d{2}',year): raise CVError('Anno richiesto a due cifre')
        r=self.source('grades',year=year)
        if r['ok']:
            rows=r.pop('data').get('grades')
            if not isinstance(rows,list): return {'ok':False,'error':'Voti mancanti'}
            raw_total=len(rows); seen=set(); unique=[]
            for row in rows:
                ident=row.get('evtId')
                if ident is not None and str(ident) in seen: continue
                if ident is not None: seen.add(str(ident))
                unique.append(row)
            rows=unique
            r.update(page(rows,offset,limit)); r['raw_total']=raw_total; r['summary']=grade_summary(rows)
            r['method']='Medie indicative, pesi percentuali /100; esclusi annullati, noAverage, valori non finiti e peso/valore zero. Non voti finali.'
        return r
