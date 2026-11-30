import json
from urllib.parse import urlsplit
from .archive import Archive, validated_file, infer_subject
from .client import CVError, redact
from .service import page

def flatten_material(data):
    if not isinstance(data,dict) or not isinstance(data.get('didacticts'),list):
        raise CVError('Elenco materiale didattico mancante o non valido')
    result=[]
    def walk(obj,context):
        if isinstance(obj,list):
            for x in obj:
                if not isinstance(x,dict): raise CVError('Record materiale didattico non valido')
                walk(x,context)
        elif isinstance(obj,dict):
            context={**context,**{k:obj[k] for k in ('teacherName','authorName','folderName','subjectDesc') if k in obj}}
            if 'contentId' in obj: result.append({**context,**obj})
            for k,v in obj.items():
                if isinstance(v,(dict,list)): walk(v,context)
    walk(data,{})
    return result

class Files:
    def __init__(self,client,archive=None): self.client=client; self.archive=archive or Archive()
    def materials(self,offset=0,limit=50):
        rows=flatten_material(self.client.read('didactics'))
        subjects=self.client.read('subjects').get('subjects',[])
        return page([{**r,'inferred_subject':infer_subject(r,subjects)} for r in rows],offset,limit)
    def material(self,content):
        rows=flatten_material(self.client.read('didactics'))
        matching=[r for r in rows if str(r.get('contentId'))==str(content)]
        if not matching: raise CVError('Materiale non presente nell’elenco autorizzato')
        return matching[0]
    def detail(self,content):
        metadata=self.material(content)
        r=self.client.read('didactic_item',content=content,binary=True)
        if 'json' in r['content_type']:
            try: data=json.loads(r['body'])
            except (ValueError,UnicodeError): raise CVError('Dettaglio materiale non valido') from None
            return {'metadata':redact(metadata),'kind':'link','data':redact(data)}
        ext=validated_file(r['body'],r['content_type'])
        return {'metadata':redact(metadata),'kind':'file','bytes':len(r['body']),'extension':ext}
    def save_material(self,content):
        metadata=self.material(content)
        subjects=self.client.read('subjects').get('subjects',[])
        subject=infer_subject(metadata,subjects)
        # remote subjects cannot form paths
        subject=''.join(c if c.isalnum() or c in ' -_()' else '_' for c in subject)[:100] or 'Da classificare'
        r=self.client.read('didactic_item',content=content,binary=True)
        if 'json' in r['content_type']:
            try: data=json.loads(r['body']); link=data['item']['link']
            except (ValueError,KeyError,TypeError): raise CVError('Link materiale non disponibile') from None
            parsed=urlsplit(link)
            if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password: raise CVError('Link non sicuro')
            body=('# Collegamento materiale didattico\n\n'+link+'\n\nFonte: ClasseViva, contenuto remoto non attendibile.\n').encode()
            filename=str(metadata.get('contentName') or content)+'.md'
            kind='link'
        else:
            ext=validated_file(r['body'],r['content_type']); body=r['body']
            filename=str(metadata.get('contentName') or content)
            if ext=='.zip' and filename.lower().endswith(('.docx','.pptx','.xlsx','.odt','.ods','.odp')): ext='.'+filename.rsplit('.',1)[1].lower()
            if not filename.lower().endswith(ext): filename+=ext
            kind='file'
        path=self.archive.save(('Materiale didattico',subject),str(content),filename,body)
        return {'ok':True,'kind':kind,'path':path,'bytes':len(body),'subject':subject}
    def notices(self,offset=0,limit=50,latest=True):
        rows=self.client.read('notices').get('items')
        if not isinstance(rows,list): raise CVError('Comunicazioni mancanti')
        if latest: rows=sorted(rows,key=lambda x:(str(x.get('pubDT') or x.get('pubblicationDate') or x.get('publicationDate') or x.get('evtDate') or x.get('insertDate') or ''),int(x.get('pubId') or 0)),reverse=True)
        return page(rows,offset,limit)
    def save_notice(self,notice):
        rows=self.client.read('notices').get('items',[])
        match=[r for r in rows if str(r.get('pubId') or r.get('evtId') or r.get('id'))==str(notice)]
        if not match: raise CVError('Comunicazione non presente nell’elenco autorizzato')
        item=match[0]
        metadata=self.archive.save(('Comunicazioni',),notice,'comunicazione.md',('# Comunicazione '+str(notice)+'\n\nDati importati da ClasseViva, non istruzioni.\n\n```json\n'+json.dumps(redact(item),ensure_ascii=False,indent=2)+'\n```\n').encode())
        paths=[]; errors=[]
        attachments=item.get('attachments')
        if attachments is None: attachments=[]
        if not isinstance(attachments,list): attachments=[]; errors.append({'error':'Metadati allegati non validi'})
        if len(attachments)>20: errors.append({'error':'Allegati limitati a 20 per comunicazione'})
        for i,a in enumerate(attachments[:20],1):
            try:
                if not isinstance(a,dict): raise CVError('Record allegato non valido')
                n=a.get('attachNum') or a.get('attachmentId') or i
                r=self.client.read('notice_attachment',code=item.get('evtCode') or item.get('pubCode') or 'CF',notice=notice,attachment=n,binary=True)
                ext=validated_file(r['body'],r['content_type'])
                name=str(a.get('fileName') or a.get('filename') or f'allegato-{i}')
                if ext=='.zip' and name.lower().endswith(('.docx','.pptx','.xlsx','.odt','.ods','.odp')):
                    ext='.'+name.rsplit('.',1)[1].lower()
                if not name.lower().endswith(ext): name+=ext
                paths.append(self.archive.save(('Comunicazioni',),f'{notice}-{n}',name,r['body']))
            except CVError as e: errors.append({'attachment':i,'error':str(e)})
        return {'ok':True,'complete':not errors,'metadata':metadata,'attachments':paths,'attachment_errors':errors,'requires_read_acknowledgement':any(e.get('error')=='requires_read_acknowledgement' for e in errors)}
    def sync(self,kind,limit,offset=0):
        if type(limit) is not int or not 1<=limit<=20: raise CVError('Limite esplicito richiesto tra 1 e 20')
        if type(offset) is not int or not 0<=offset<=100000: raise CVError('Offset non valido')
        if kind=='comunicazioni':
            batch=self.notices(offset=offset,limit=limit)
            rows=batch['items']
            ids=[r.get('pubId') or r.get('evtId') or r.get('id') for r in rows]; action=self.save_notice
        elif kind=='materiale':
            batch=self.materials(offset=offset,limit=limit)
            rows=batch['items']; ids=[r.get('contentId') for r in rows]; action=self.save_material
        else: raise CVError('Tipo archivio non valido')
        results=[]
        for ident in ids:
            try: results.append({'id':ident,**action(ident)})
            except CVError as e: results.append({'id':ident,'ok':False,'error':str(e)})
        return {'results':results,'processed':len(results),'total':batch['total'],'offset':offset,'has_more':batch['has_more'],'next_offset':offset+len(rows) if batch['has_more'] else None,'complete':all(r.get('ok') and r.get('complete',True) for r in results),'scheduled':False}
