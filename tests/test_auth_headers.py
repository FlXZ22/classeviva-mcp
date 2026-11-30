from classeviva_mcp.client import Client
from test_client import Response, Transport

def test_auth_uses_authoritative_wrapper_headers():
    t=Transport([Response({}),Response({}),Response({'id':42}),Response({'subjects':[]})])
    Client('u','p',transport=t).read('subjects')
    assert t.calls[0][2]['headers']['User-Agent']=='CVVS/std/4.2.3 Android/12'
    assert t.calls[1][2]['headers']['Content-Type'].startswith('application/x-www-form-urlencoded')
