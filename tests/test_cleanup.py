import ast
from pathlib import Path
from classeviva_mcp.client import ROUTES
from classeviva_mcp.files import Files
from classeviva_mcp.archive import Archive
from test_files import Data

def test_routes_only_supported_no_duplicates():
    from classeviva_mcp import client
    tree=ast.parse(Path(client.__file__).read_text())
    d=next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='ROUTES' for t in n.targets))
    keys=[ast.literal_eval(k) for k in d.keys]
    assert len(keys)==len(set(keys))
    assert not {'document_read','item','lessons','absences','calendar'} & ROUTES.keys()

def test_office_extensions_preserved_after_zip_signature_validation(tmp_path):
    class Office(Data):
        def read(self,name,**kw):
            if name=='didactics': return {'didacticts':[{'contentId':7,'contentName':'intro.docx'}]}
            if name=='didactic_item': return {'body':b'PK\x03\x04office','content_type':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
            return super().read(name,**kw)
    r=Files(Office(),Archive(tmp_path)).save_material(7)
    assert r['path'].endswith('.docx') and not r['path'].endswith('.docx.zip')
