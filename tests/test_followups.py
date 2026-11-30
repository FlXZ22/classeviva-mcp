from classeviva_mcp.service import Service
from classeviva_mcp.files import Files
from test_service import Source

def test_ongoing_announcement_separate_not_false_empty():
    row={'evtId':8,'evtDatetimeBegin':'2026-11-18T00:00:00+01:00','evtDatetimeEnd':'2026-11-26T23:59:00+01:00','isFullDay':True,'notes':'Verifica TPS 25/11. Leggere entro 30/11'}
    s=Service(Source({'homework':{'items':[]},'agenda':{'agenda':[row]}}))
    r=s.homework('2026-11-23','2026-11-23')
    assert r['items']==[] and not r['empty_confirmed']
    assert r['ongoing_announcements']['items'][0]['raw']==row
    assert r['ongoing_announcements']['items'][0]['uncertain_due_date'] is True

def test_latest_notices_use_pubdt_and_pubid():
    rows=[{'pubId':2,'pubDT':'2026-11-20'},{'pubId':4,'pubDT':'2026-11-23'},{'pubId':3,'pubDT':'2026-11-23'}]
    assert [r['pubId'] for r in Files(Source({'notices':{'items':rows}})).notices()['items']]==[4,3,2]

def test_grade_total_deduplicated():
    row={'evtId':1,'decimalValue':8,'weightFactor':100,'subjectDesc':'MAT'}
    r=Service(Source({'grades':{'grades':[row,row]}})).grades('26')
    assert r['total']==1 and r['raw_total']==2
