import pytest
from classeviva_mcp.client import Client, CVError

class Response:
    def __init__(self, data=None, status=200, content=b'', ctype='application/json'):
        self.data=data; self.status_code=status; self.content=content
        self.headers={'Content-Type':ctype}
    def json(self):
        if isinstance(self.data, Exception): raise self.data
        return self.data
class Transport:
    def __init__(self, replies): self.replies=list(replies); self.calls=[]
    def request(self, method, url, **kw):
        self.calls.append((method,url,kw)); return self.replies.pop(0)

def test_cookie_login_cache_and_sanitized_errors():
    t=Transport([Response({}),Response({'time':'ok'}),Response({'id':42}),Response({'subjects':[{'id':1}]}),Response(status=500)])
    c=Client('secret-user','secret-password',transport=t)
    assert c.read('subjects')['subjects']==[{'id':1}]
    assert c.read('subjects')['subjects']==[{'id':1}]
    assert len(t.calls)==4
    assert t.calls[1][2]['data']['uid']=='secret-user'
    assert all(x[2]['timeout']==(5,30) for x in t.calls)
    with pytest.raises(CVError, match='HTTP 500'): c.read('periods')
    with pytest.raises(CVError): c.read('https://evil.invalid')
