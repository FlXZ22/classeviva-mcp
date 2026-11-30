import pytest
from classeviva_mcp.client import Client, CVError
from test_client import Response, Transport
from classeviva_mcp.files import Files
from classeviva_mcp.archive import Archive

def test_notice_publication_id_not_content_id_and_unread_error(tmp_path):
    class Notices:
        def read(self,name,**kw):
            if name=='notices': return {'items':[{'pubId':48148279,'evtId':22,'cntId':16171395,'evtCode':'CF','attachments':[{'attachNum':1}]}]}
            assert kw['notice']=='48148279'
            raise CVError('requires_read_acknowledgement')
    r=Files(Notices(),Archive(tmp_path)).save_notice('48148279')
    assert r['attachment_errors'][0]['error']=='requires_read_acknowledgement'
    assert r['requires_read_acknowledgement'] is True

def test_api_error152_is_sanitized_and_classified():
    t=Transport([Response({}),Response({}),Response({'id':42}),Response({'error':'152:CvvRestApi/item must first be read'},404)])
    with pytest.raises(CVError,match='requires_read_acknowledgement'):
        Client('u','p',transport=t).read('notice_attachment',code='CF',notice='9',attachment=1,binary=True)

def test_auth_refresh_at_most_once():
    t=Transport([Response({}),Response({}),Response({'id':42}),Response(status=401),Response({}),Response({}),Response({'id':42}),Response(status=401)])
    with pytest.raises(CVError,match='HTTP 401'):
        Client('u','p',transport=t).read('subjects')
    assert len(t.calls)==8

def test_ack_never_without_explicit_confirmation():
    t=Transport([])
    with pytest.raises(CVError,match='Conferma'):
        Client('u','p',transport=t).read('notice_ack',code='CF',notice=1)
    assert not t.calls
