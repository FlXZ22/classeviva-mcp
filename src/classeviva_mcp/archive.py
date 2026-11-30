import hashlib
import os
import re
import secrets
from pathlib import Path
from .client import CVError

def default_archive_root():
    configured=os.environ.get('CLASSEVIVA_ARCHIVE_DIR','').strip()
    if configured:
        return Path(configured).expanduser().absolute()
    return (Path.home()/'ClasseViva').absolute()


ROOT=default_archive_root()

def safe_name(value):
    name=re.sub(r'[^\w. ()-]+','_',str(value)).strip(' ._') or 'file'
    match=re.search(r'\.[A-Za-z0-9]{1,10}$',name)
    suffix=match.group() if match else ''
    stem=name[:-len(suffix)] if suffix else name
    budget=100-len(suffix.encode('utf-8'))
    while len(stem.encode('utf-8'))>budget:
        stem=stem[:-1]
    return (stem.strip(' ._') or 'file')+suffix

def validated_file(body,ctype):
    if not body or len(body)>30*1024*1024: raise CVError('File vuoto o troppo grande')
    head=body[:512].lstrip().lower()
    if head.startswith((b'<',b'{',b'[')) or 'text/html' in ctype: raise CVError('Risposta non file, possibile pagina di accesso')
    if body.startswith(b'%PDF-'): return '.pdf'
    if body.startswith(b'PK\x03\x04'): return '.zip'
    if body.startswith(b'\x89PNG\r\n'): return '.png'
    if body.startswith(b'\xff\xd8\xff'): return '.jpg'
    # Do not call unknown bytes a PDF.
    if 'application/pdf' in ctype: raise CVError('Firma PDF non valida')
    if ctype.split(';')[0] in ('application/octet-stream','text/plain'): return '.bin' if 'octet' in ctype else '.txt'
    raise CVError('Tipo file non verificato')

def infer_subject(item,subjects):
    text=' '.join(str(item.get(k,'')) for k in ('name','title','contentName','folderName','description')).casefold()
    names=[str(s.get('description') or s.get('subjectDesc') or s.get('desc') or '') for s in subjects]
    if re.search(r'primo soccorso|first aid',text):
        for n in names:
            if n.upper()=='EDUCAZIONE CIVICA': return n
    explicit=item.get('subjectDesc')
    if explicit and explicit in names: return explicit
    hits=[n for n in names if n and n.casefold() in text]
    if len(hits)==1: return hits[0]
    teacher=set(re.findall(r'\w+',str(item.get('teacherName') or item.get('authorName') or '').upper()))
    matches=[]
    if teacher:
        for s,n in zip(subjects,names):
            for t in s.get('teachers',[]):
                candidate=t.get('teacherName') or t.get('name') or ' '.join(str(t.get(k,'')) for k in ('firstName','lastName'))
                if set(re.findall(r'\w+',candidate.upper()))==teacher:
                    if n.upper()!='EDUCAZIONE CIVICA': matches.append(n)
    return matches[0] if len(set(matches))==1 else 'Da classificare'

class Archive:
    """Confine fissato dal server all'avvio. Mai configurabile tramite parametri MCP."""
    def __init__(self,root=None):
        self.root=Path(root).expanduser().absolute() if root is not None else default_archive_root()
    def save(self,parts,stable_id,filename,body):
        parts=tuple(parts)
        if not (parts==('Comunicazioni',) or len(parts)==2 and parts[0]=='Materiale didattico'):
            raise CVError('Sottocartella archivio non autorizzata')
        if any(p in ('','.','..') or '/' in p or '\\' in p for p in parts): raise CVError('Percorso non valido')
        digest=hashlib.sha256(body).hexdigest()
        name=f'{safe_name(stable_id)}-{digest[:16]}-{safe_name(filename)}'
        fd=None; temporary=None
        try:
            fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
            for part in (*self.root.parts[1:],*parts):
                try: os.mkdir(part,mode=0o700,dir_fd=fd)
                except FileExistsError: pass
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                os.close(fd); fd=child
            os.fchmod(fd,0o700)
            try:
                old=os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd)
            except FileNotFoundError: old=None
            if old is not None:
                with os.fdopen(old,'rb') as f:
                    if hashlib.sha256(f.read()).hexdigest()!=digest: raise CVError('Conflitto archivio, nessuna sovrascrittura')
            else:
                temporary='.tmp-'+secrets.token_hex(12)
                out=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
                with os.fdopen(out,'wb') as f: f.write(body); f.flush(); os.fsync(f.fileno())
                try: os.link(temporary,name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False)
                except FileExistsError: raise CVError('Conflitto archivio concorrente') from None
                os.unlink(temporary,dir_fd=fd); temporary=None; os.fsync(fd)
            return str(self.root.joinpath(*parts,name))
        except OSError: raise CVError('Archivio non sicuro o non accessibile') from None
        finally:
            if temporary and fd is not None:
                try: os.unlink(temporary,dir_fd=fd)
                except OSError: pass
            if fd is not None: os.close(fd)
