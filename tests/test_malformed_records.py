import pytest
from classeviva_mcp.archive import Archive
from classeviva_mcp.client import CVError
from classeviva_mcp.files import Files


@pytest.mark.parametrize('bad',[None,False,'invalid'])
def test_malformed_didactics_record_is_not_successful_empty_batch(tmp_path,bad):
    class Source:
        def read(self,name,**kw):
            if name=='didactics': return {'didacticts':[bad]}
            return {'subjects':[]}
    with pytest.raises(CVError): Files(Source(),Archive(tmp_path)).sync('materiale',20)


@pytest.mark.parametrize('bad',[None,False,'invalid'])
def test_malformed_attachment_record_preserves_batch_and_metadata(tmp_path,bad):
    class Source:
        def read(self,name,**kw):
            assert name=='notices'
            return {'items':[{'pubId':1,'attachments':[bad]},{'pubId':2,'attachments':[]}]}
    result=Files(Source(),Archive(tmp_path)).sync('comunicazioni',20)
    assert result['processed']==2
    assert result['complete'] is False
    broken=next(x for x in result['results'] if x['id']==1)
    assert broken['metadata']
    assert broken['complete'] is False
    assert broken['attachment_errors']
    assert next(x for x in result['results'] if x['id']==2)['complete'] is True
