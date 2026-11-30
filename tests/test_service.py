import pytest
from classeviva_mcp.service import Service, grade_summary
from classeviva_mcp.client import CVError
class Source:
    last_fetch={}
    def __init__(self,data): self.data=data; self.calls=[]
    def read(self,name,**params):
        self.calls.append((name,params)); d=self.data[name]
        if isinstance(d,Exception): raise d
        return d

def test_weighted_grades_real_percentages():
    rows=[{'evtId':1,'subjectDesc':'MAT','decimalValue':8,'weightFactor':100}, {'evtId':2,'subjectDesc':'MAT','decimalValue':6,'weightFactor':50}]
    rows += [rows[0], {'decimalValue':float('nan')}, {'decimalValue':9,'noAverage':True}, {'decimalValue':9,'cancelled':True}, {'decimalValue':10,'weightFactor':0}]
    r=grade_summary(rows)['MAT']
    assert r['count']==2 and r['arithmetic']==7
    assert r['weighted']==pytest.approx(22/3)

def test_merged_sources_never_empty_when_source_failed():
    s=Service(Source({'homework':CVError('HTTP 500'),'agenda':{'agenda':[]}}))
    r=s.homework('2026-11-23','2026-11-23')
    assert not r['complete'] and r['empty_confirmed'] is False
    assert r['sources']['homework']['ok'] is False

def test_agenda_filters_display_date_and_homework_preserves_text():
    s=Service(Source({'homework':{'items':[{'evtId':1,'expiryDate':'2026-11-23','homeworkDesc':'Es. 3? 4?'}]},'agenda':{'agenda':[{'evtId':2,'evtDatetimeBegin':'2026-11-22T00:00:00+01:00','notes':'verifica 23'},{'evtId':3,'evtDatetimeBegin':'2026-11-23T08:00:00+01:00','notes':'Verifica informatica'}]}}))
    r=s.homework('2026-11-23','2026-11-23')
    assert len(r['items'])==2 and r['items'][0]['text']=='Es. 3? 4?'
    assert r['items'][1]['assessment']
    with pytest.raises(CVError): s.homework('2026-12-01','2026-11-01')
