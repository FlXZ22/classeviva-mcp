import time
import pytest
from classeviva_mcp.client import Client, CVError
from test_client import Response, Transport


def test_success_http_with_application_error_is_not_success():
    c = Client('u','p',transport=Transport([Response({'error':'123:private upstream error with token'})]))
    c._id='42'; c._login_time=time.monotonic()
    with pytest.raises(CVError,match='Errore applicativo') as error:
        c.read('average')
    assert 'private upstream' not in str(error.value)


def test_cached_range_uses_its_own_fetch_timestamp():
    c = Client('u','p',transport=Transport([Response({'lessons':[]}),Response({'lessons':[]})]))
    c._id='42'; c._login_time=time.monotonic()
    c.read('lessons_day',day='20261123')
    first_time=c.last_fetch['lessons_day']
    c.read('lessons_day',day='20261124')
    c.last_fetch['lessons_day']='different range timestamp'
    c.read('lessons_day',day='20261123')
    assert c.last_fetch['lessons_day']==first_time
