import json
from pathlib import Path
from classeviva_mcp.files import Files
from classeviva_mcp.archive import Archive
from classeviva_mcp.client import CVError

class Data:
    def __init__(self): self.calls=[]
    def read(self,name,**kw):
        self.calls.append((name,kw))
        if name=='subjects': return {'subjects':[{'description':'INFORMATICA','teachers':[{'teacherName':'MARIO ROSSI'}]}]}
        if name=='didactics': return {'didacticts':[{'teacherName':'ROSSI MARIO','folders':[{'folderName':'Python','contents':[{'contentId':7,'contentName':'intro.pdf'},{'contentId':8,'contentName':'link'}]}]}]}
        if name=='didactic_item':
            if kw['content']==7: return {'body':b'%PDF-1.4\nactual-file','content_type':'application/pdf'}
            return {'body':json.dumps({'item':{'link':'https://example.org/safe'}}).encode(),'content_type':'application/json'}
        if name=='notices': return {'items':[{'evtId':99,'evtCode':'CF','subject':'Avviso','attachments':[{'attachNum':1,'fileName':'avviso.pdf'}]}]}
        if name=='notice_attachment': raise CVError('ClasseViva HTTP 404')
        raise CVError('non supportato')

def test_actual_pdf_and_link_saved_under_inferred_subject(tmp_path):
    f=Files(Data(),Archive(tmp_path))
    r=f.save_material(7)
    assert r['ok'] and Path(r['path']).read_bytes().startswith(b'%PDF-')
    assert Path(r['path']).parent==tmp_path/'Materiale didattico'/'INFORMATICA'
    r=f.save_material(8)
    assert 'https://example.org/safe' in Path(r['path']).read_text()

def test_notice_partial_failure_keeps_metadata(tmp_path):
    f=Files(Data(),Archive(tmp_path))
    r=f.save_notice('99')
    assert not r['complete'] and Path(r['metadata']).is_file()
    assert r['attachment_errors'][0]['error']=='ClasseViva HTTP 404'
