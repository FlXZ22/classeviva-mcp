import os
import time
import pytest
from classeviva_mcp.service import Service
from classeviva_mcp.files import Files
from classeviva_mcp.archive import Archive


@pytest.mark.parametrize('host_timezone',['UTC','Europe/Rome','America/New_York'])
def test_naive_agenda_datetime_always_interpreted_in_rome(host_timezone):
    class Source:
        last_fetch={}
        def read(self,name,**kw):
            if name=='homework': return {'items':[]}
            return {'agenda':[{'evtId':1,'evtDatetimeBegin':'2026-11-23T23:30:00','evtDatetimeEnd':'2026-11-23T23:45:00','notes':'verifica'}]}
    old=os.environ.get('TZ')
    try:
        os.environ['TZ']=host_timezone; time.tzset()
        result=Service(Source()).homework('2026-11-23','2026-11-23')
        assert result['total']==1
        assert result['items'][0]['date']=='2026-11-23'
    finally:
        if old is None: os.environ.pop('TZ',None)
        else: os.environ['TZ']=old
        time.tzset()


@pytest.mark.parametrize('malformed',[{},'',0,False])
def test_falsy_malformed_attachment_metadata_is_not_complete(tmp_path,malformed):
    class Source:
        def read(self,name,**kw):
            return {'items':[{'pubId':1,'attachments':malformed}]}
    result=Files(Source(),Archive(tmp_path)).save_notice('1')
    assert result['ok'] is True
    assert result['complete'] is False
    assert result['attachment_errors']
