import pytest
from classeviva_mcp.client import Client, CVError
from test_client import Response, Transport

def test_material_redirect_only_allowlisted_cdn_without_credentials():
    class Redirect(Response):
        def __init__(self,url):
            super().__init__(status=302); self.headers['Location']=url
    t=Transport([Response({}),Response({}),Response({'id':42}),Redirect('https://cdndoc.spaggiari.eu/rcache/abc/file.pdf')])
    cdn=Transport([Response(content=b'%PDF-1.4\n',ctype='application/pdf')])
    c=Client('u','p',transport=t,download_transport=cdn)
    assert c.read('didactic_item',content=7,binary=True)['body'].startswith(b'%PDF-')
    method,url,kw=cdn.calls[0]
    assert kw.get('headers',{})=={} and 'data' not in kw and 'cookies' not in kw
    t=Transport([Response({}),Response({}),Response({'id':42}),Redirect('http://127.0.0.1/private')])
    with pytest.raises(CVError,match='Redirect'):
        Client('u','p',transport=t,download_transport=cdn).read('didactic_item',content=7,binary=True)
