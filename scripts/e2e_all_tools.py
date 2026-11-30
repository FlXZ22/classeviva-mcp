"""Protocol E2E runner. No live acknowledgements or production-vault writes.

Run: .venv/bin/python scripts/e2e_all_tools.py --live
Artifacts are private; fixture mode uses the REAL Client/Service/Files/FastMCP.
"""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path(os.environ.get('CLASSEVIVA_E2E_ARTIFACTS', str(Path(tempfile.gettempdir()) / 'classeviva-mcp-e2e')))
TOOLS = set('stato capacita compiti_agenda agenda voti materie periodi comunicazioni materiale_didattico materiale_dettaglio salva_materiale salva_comunicazione sincronizza_archivio lezioni_oggi lezioni_giorno lezioni_intervallo lezioni_materia documenti controlla_documento salva_documento assenze note calendario libri carta panoramica comunicazioni_ministero media_registro conferma_lettura_comunicazione conferma_lettura_nota'.split())


def private_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, default=str)
    os.chmod(path, 0o600)


def fixture_pdf():
    # Small valid, independently parsable PDF; never presented as live data.
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>', b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>', b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    text = b'BT /F1 12 Tf 30 200 Td (OFFLINE PROTOCOL FIXTURE) Tj ET'
    objects.append(b'<< /Length ' + str(len(text)).encode() + b' >>\nstream\n' + text + b'\nendstream')
    body = b'%PDF-1.4\n'; positions = [0]
    for i, obj in enumerate(objects, 1):
        positions.append(len(body)); body += f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n'
    start = len(body)
    body += b'xref\n0 6\n0000000000 65535 f \n'
    body += b''.join(f'{p:010d} 00000 n \n'.encode() for p in positions[1:])
    return body + f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode()


class Reply:
    def __init__(self, data=None, status=200, body=None, mime='application/json'):
        self.status_code = status; self.headers = {'Content-Type': mime}
        self.content = body if body is not None else json.dumps(data).encode()
    def json(self): return json.loads(self.content)


class FixtureTransport:
    """HTTP boundary only is fake: real client validation/auth/cache stays intact."""
    def __init__(self, fail=()):
        self.calls = []; self.fail = set(fail); self.read_notice = False; self.read_note = False; self.payloads = {}
    def request(self, method, url, **kwargs):
        from urllib.parse import urlsplit
        path = urlsplit(url).path
        self.calls.append((method, path))  # Do NOT record login bodies.
        if path.endswith('login.php'): return Reply({})
        # Empty success object isolates other protocol tests from the separately
        # asserted live AuthApi4 error:[] regression in test_e2e_protocol.py.
        if path.endswith('AuthApi4.php'): return Reply({})
        if path.endswith('/whoami'): return Reply({'id': 'fixture'})
        route = path.split('/students/fixture/', 1)[-1]
        if route in self.fail: return Reply({'error':'fixture unavailable'}, status=503)
        if route in self.payloads:
            payload = self.payloads[route]
            return payload if isinstance(payload, Reply) else Reply(payload)
        day = datetime.now(ZoneInfo('Europe/Rome')).date().isoformat()
        lesson = {'evtId': 11, 'evtDate': day, 'subjectId': 1, 'subjectDesc':'MATEMATICA', 'lessonArg':'Fixture'}
        if route.startswith('noticeboard/readmulti/'):
            self.read_notice = True; return Reply({'ok':True})
        if route.startswith('notes/NTTE/read/'):
            self.read_note = True; return Reply({'ok':True})
        if route == 'noticeboard':
            return Reply({'items':[{'pubId':1,'pubDT':'2026-11-20','evtCode':'CF','readStatus':self.read_notice,'attachments':[]}, {'pubId':3,'pubDT':'2026-11-23','evtCode':'CF','readStatus':True,'attachments':[{'attachNum':1,'fileName':'fixture.pdf'}]}, {'pubId':2,'pubDT':'2026-11-23','evtCode':'CF','readStatus':False,'attachments':[]}]})
        if route == 'subjects': return Reply({'subjects':[{'id':1,'description':'MATEMATICA'}, {'id':2,'description':'ITALIANO'}]})
        if route == 'didactics': return Reply({'didacticts':[{'teacherName':'Fixture','subjectDesc':'MATEMATICA','folders':[{'folderName':'Fixture','contents':[{'contentId':7,'contentName':'fixture.pdf'},{'contentId':8,'contentName':'link'}]}]}]})
        if route == 'didactics/item/7' or route.startswith('noticeboard/attach/'):
            return Reply(body=fixture_pdf(),mime='application/pdf')
        if route == 'didactics/item/8': return Reply({'item':{'link':'https://example.org/fixture'}})
        if route.startswith('grades'):
            rows = [{'evtId':1,'subjectDesc':'MATEMATICA','decimalValue':8,'weightFactor':100}, {'evtId':2,'subjectDesc':'MATEMATICA','decimalValue':4,'weightFactor':50}, {'evtId':3,'subjectDesc':'MATEMATICA','decimalValue':10,'weightFactor':0}, {'evtId':4,'subjectDesc':'MATEMATICA','decimalValue':1,'weightFactor':100,'noAverage':True}]
            return Reply({'grades':rows+[rows[0]]})
        if route.startswith('agendav2/') or route.startswith('agenda/'):
            return Reply({'agenda':[{'evtId':1,'evtDatetimeBegin': day+'T12:00:00+01:00','evtDatetimeEnd':day+'T13:00:00+01:00','notes':'Verifica fixture'}, {'evtId':2,'evtDatetimeBegin':(datetime.fromisoformat(day)-timedelta(days=2)).date().isoformat()+'T00:00:00+01:00','evtDatetimeEnd':day+'T23:59:00+01:00','notes':'Avviso ongoing fixture'}]})
        if route == 'homeworks/index': return Reply({'items':[{'id':1,'expiryDate':day,'homeworkDesc':'Fixture homework'}]})
        if route.startswith('lessons/'): return Reply({'lessons':[lesson, {**lesson,'evtId':12,'support':True}]})
        if route.startswith('documents/check/'): return Reply({'available':True})
        if route == 'documents': return Reply({'documents':[{'id':'doc1','description':'Fixture'}]})
        if route == 'notes/all': return Reply({'NTTE':[{'evtId':1,'readStatus':self.read_note}]})
        if route == 'periods': return Reply({'periods':[{'id':1,'description':'Primo'}]})
        if route.startswith('absences/'): return Reply({'events':[]})
        if route.startswith('calendar/'): return Reply({'calendar':[{'date':day}]})
        if route == 'schoolbooks/index': return Reply({'schoolbooks':[]})
        if route.startswith('overview/'): return Reply({'lessons':[lesson], 'events':[]})
        if route == 'card': return Reply({'card':{'name':'Fixture','token':'REDACT_ME'}})
        if route == 'avg': return Reply({'average':6.5})
        if path.endswith('communications_minister'): return Reply({'communications':[]})
        raise AssertionError(f'Unhandled fixture route: {method} {path}')


def fixture_server(archive_root, fail=(), payloads=None):
    from unittest.mock import patch
    from classeviva_mcp.archive import Archive
    from classeviva_mcp.client import Client
    from classeviva_mcp.server import create_server
    transport = FixtureTransport(fail)
    transport.payloads = payloads or {}
    client = Client('fixture-user','fixture-password', transport=transport)
    with patch('classeviva_mcp.files.Archive', lambda: Archive(Path(archive_root))):
        server = create_server(client)
    return server, transport, client


def unwrap(result):
    assert not result.isError, f'MCP isError: {result.content}'
    value = result.structuredContent
    if value is None: value = json.loads(result.content[0].text)
    assert isinstance(value, dict)
    return value


async def protocol_call(session, name, args):
    return unwrap(await session.call_tool(name,args))


def check_pages(value):
    if isinstance(value, dict):
        if {'items','total','offset','limit','has_more'} <= value.keys():
            total, offset, limit = value['total'], value['offset'], value['limit']
            assert len(value['items']) == max(0,min(limit,total-offset)), value
            assert value['has_more'] is (offset+limit < total), value
        for child in value.values(): check_pages(child)
    elif isinstance(value,list):
        for child in value: check_pages(child)


def independent_grades(rows):
    groups = {}; seen = set()
    for row in rows:
        ident = row.get('evtId')
        if ident is not None:
            if str(ident) in seen: continue
            seen.add(str(ident))
        if any(row.get(key) in (True,1,'1','true') for key in ('cancelled','canceled','isCancelled','noAverage')): continue
        try: mark = float(row['decimalValue']); percentage = float(row.get('weightFactor',100))
        except (ValueError,TypeError,KeyError): continue
        if not all(math.isfinite(x) and x>0 for x in (mark,percentage)): continue
        subject = str(row.get('subjectDesc') or row.get('subjectId') or 'Materia non indicata')
        groups.setdefault(subject,[]).append((mark,percentage))
    return {k:{'count':len(v),'arithmetic':sum(x for x,w in v)/len(v),'weighted':sum(x*w for x,w in v)/sum(w for x,w in v),'weight_sum':sum(w for x,w in v)/100} for k,v in groups.items()}


def assert_grade_summary(result):
    expected = independent_grades(result['items'])
    assert set(expected) == set(result['summary'])
    for subject, values in expected.items():
        for key, val in values.items(): assert math.isclose(result['summary'][subject][key],val,rel_tol=1e-12), (subject,key)


async def exercise_stdio(live=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    day = datetime.now(ZoneInfo('Europe/Rome')).date().isoformat()
    report = {'mode':'live-read-only' if live else 'offline-real-stdio', 'rome_date':day,'cases':[], 'checks':[], 'issues':[], 'not_exercisable':[]}
    results = {}; seen = set()
    async def call(session, name, args, expect_error=False, label=None):
        response = await session.call_tool(name,args)
        data = response.structuredContent
        if data is None:
            try: data = json.loads(response.content[0].text)
            except (ValueError,IndexError): data = {'text':str(response.content)}
        entry = {'tool':name,'label':label,'args':args,'mcp_is_error':response.isError,'result':data}
        report['cases'].append(entry); seen.add(name)
        if live: private_json(ARTIFACTS/'live-progress.json',report)
        if not expect_error:
            if response.isError or data.get('ok') is False or data.get('complete') is False:
                report['issues'].append({'tool':name,'args':args,'error':data})
            check_pages(data)
        else:
            assert response.isError or data.get('ok') is False, (name,args,data)
        results[name] = data
        return data
    with tempfile.TemporaryDirectory(prefix='cv-e2e-') as temporary:
        args = ['-m','classeviva_mcp'] if live else [str(Path(__file__).resolve()),'--fixture-server',temporary]
        env = dict(os.environ)
        if not live:
            env.pop('CLASSEVIVA_USERNAME',None); env.pop('CLASSEVIVA_PASSWORD',None)
        params = StdioServerParameters(command=sys.executable,args=args,env=env)
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                catalog = (await session.list_tools()).tools
                assert {t.name for t in catalog} == TOOLS
                report['catalog'] = [t.model_dump(mode='json') for t in catalog]
                for tool in catalog:
                    assert tool.annotations.readOnlyHint is (not tool.name.startswith(('salva_','sincronizza_','conferma_')))
                state = await call(session,'stato',{})
                now = datetime.now(ZoneInfo('Europe/Rome'))
                assert state['timezone']=='Europe/Rome' and state['school_year_start']==now.year-(now.month<9)
                await call(session,'capacita',{})
                dateargs = {'inizio':day,'fine':day,'limit':200}
                for name,args0 in [('materie',{'limit':200}),('periodi',{'limit':200}),('voti',{'limit':200}),('compiti_agenda',dateargs),('agenda',dateargs),('comunicazioni',{'limit':200}),('materiale_didattico',{'limit':200}),('lezioni_oggi',{'limit':200}),('lezioni_giorno',{'giorno':day,'limit':200}),('lezioni_intervallo',dateargs),('documenti',{'limit':200}),('assenze',dateargs),('note',{'limit':200}),('calendario',dateargs),('libri',{'limit':200}),('carta',{}),('panoramica',dateargs),('comunicazioni_ministero',{'limit':200}),('media_registro',{})]:
                    await call(session,name,args0)
                homework = results['compiti_agenda']
                assert set(homework['sources']) == {'homework','agenda'}
                assert homework['complete'] is all(s['ok'] for s in homework['sources'].values())
                assert homework['empty_confirmed'] is (homework['complete'] and homework['total']==0 and homework['ongoing_announcements']['total']==0)
                if not live:
                    assert homework['ongoing_announcements']['total']==1
                    assert results['voti']['summary']['MATEMATICA']['weighted']==20/3
                if results['voti'].get('ok') and not results['voti']['has_more']: assert_grade_summary(results['voti'])
                for row in homework['items']: assert row['date']==day
                lessons = [results[n] for n in ('lezioni_oggi','lezioni_giorno','lezioni_intervallo')]
                if all(r.get('ok') for r in lessons):
                    fingerprints = [sorted(json.dumps(x,sort_keys=True) for x in r['items']) for r in lessons]
                    if fingerprints[0] != fingerprints[1] or fingerprints[1] != fingerprints[2]:
                        report['issues'].append({'check':'daily_vs_range_lessons','date':day,'counts':[r['total'] for r in lessons]})
                    else: report['checks'].append('today/day/range lesson rows match')
                subjects = results['materie'].get('items',[])
                subject = next((s.get('id',s.get('subjectId')) for s in subjects if s.get('id',s.get('subjectId')) is not None),'1')
                subject_lessons = await call(session,'lezioni_materia',{**dateargs,'materia_id':str(subject)})
                if subject_lessons.get('ok'):
                    assert all(str(row['subjectId'])==str(subject) for row in subject_lessons['items'] if row.get('subjectId') is not None)
                await call(session,'agenda',{**dateargs,'codice':'AGNT'},label='code-specific supported endpoint')
                await call(session,'panoramica',{**dateargs,'completa':True},label='full-year supported endpoint')
                notices = results['comunicazioni'].get('items',[])
                keys = [(str(x.get('pubDT') or x.get('pubblicationDate') or x.get('publicationDate') or x.get('evtDate') or x.get('insertDate') or ''),int(x.get('pubId') or 0)) for x in notices]
                assert keys == sorted(keys,reverse=True)
                report['checks'].append('notices latest ordering pubDT/pubId')
                materials = results['materiale_didattico'].get('items',[])
                material_details = []
                for row in materials[:8 if live else 3]:
                    detail = await call(session,'materiale_dettaglio',{'content_id':int(row['contentId'])})
                    material_details.append((row, detail))
                if not materials:
                    report['not_exercisable'].append('valid material detail: source failed' if results['materiale_didattico'].get('ok') is False else 'valid material detail: empty material list')
                    await call(session,'materiale_dettaglio',{'content_id':-1},True)
                documents = results['documenti']
                document_rows = []
                for value in documents.get('data',{}).values():
                    if isinstance(value,dict) and 'items' in value: document_rows.extend(value['items'])
                if document_rows:
                    docid = next((str(row[k]) for row in document_rows for k in ('id','documentId','docId') if row.get(k) is not None),None)
                    if docid: await call(session,'controlla_documento',{'documento_id':docid})
                    else: report['not_exercisable'].append('document id field not recognized')
                else: report['not_exercisable'].append('valid document check: source failed' if documents.get('ok') is False else 'valid document check: document list empty')
                if 'controlla_documento' not in seen:
                    await call(session,'controlla_documento',{'documento_id':'../INVALID'},True)
                # Live calls cover every tool without writes: reject before archive/network mutation.
                await call(session,'salva_documento',{'documento_id':'doc1'},True)
                await call(session,'salva_materiale',{'content_id':-1} if live else {'content_id':7},live)
                await call(session,'salva_comunicazione',{'notice_id':'../INVALID'} if live else {'notice_id':'3'},live)
                await call(session,'sincronizza_archivio',{'tipo':'INVALID' if live else 'materiale','limit':1},live)
                for name,arguments in [('conferma_lettura_comunicazione',{'codice':'CF','notice_id':1}),('conferma_lettura_nota',{'tipo':'NTTE','note_id':1})]:
                    await call(session,name,arguments,True)
                # Consistency against true API pages, cache prevents repeat upstream loads.
                for name in ('materie','voti','comunicazioni','materiale_didattico','lezioni_giorno'):
                    original = results[name]
                    if 'total' not in original: continue
                    base = {'giorno':day} if name=='lezioni_giorno' else {}
                    first = await call(session,name,{**base,'offset':0,'limit':1})
                    assert first['total']==original['total'] and first['items']==original['items'][:1]
                    end = await call(session,name,{**base,'offset':first['total'],'limit':1})
                    assert end['items']==[] and not end['has_more'] and end['total']==first['total']
                    if first['total']>1:
                        second = await call(session,name,{**base,'offset':1,'limit':1})
                        assert second['items']==original['items'][1:2]
                invalid_cases = [('agenda',{'inizio':'2026-02-30','fine':day}),('compiti_agenda',{'inizio':'2026-12-02','fine':'2026-12-01'}),('lezioni_giorno',{'giorno':'20261123'}),('lezioni_intervallo',{'inizio':'2020-01-01','fine':'2026-01-01'}),('lezioni_materia',{**dateargs,'materia_id':'../bad'}),('voti',{'anno':'2026'}),('materie',{'limit':0}),('materie',{'limit':201}),('materie',{'offset':-1}),('materiale_dettaglio',{'content_id':-1}),('salva_comunicazione',{'notice_id':'../bad'}),('sincronizza_archivio',{'tipo':'materiale','limit':0})]
                for name,args0 in invalid_cases: await call(session,name,args0,True,label='invalid input')
                # Explicit schema-level rejection (not merely business-error dict).
                malformed = await session.call_tool('materiale_dettaglio',{'content_id':'not-an-int'})
                assert malformed.isError
                report['checks'].append('schema rejects malformed integer')
                assert seen == TOOLS
                report['covered_tools'] = sorted(seen)
                if live:
                    # No save tool: raw read-only fetch to TEMP directory proves actual PDF content.
                    from classeviva_mcp.server import make_client
                    client = make_client()
                    try:
                        for row, detail in material_details:
                            if detail.get('kind')!='file' or detail.get('extension')!='.pdf': continue
                            raw = client.read('didactic_item',content=row['contentId'],binary=True)
                            assert raw['body'].startswith(b'%PDF-') and detail['bytes']==len(raw['body'])
                            path = Path(temporary)/'actual-material.pdf'; path.write_bytes(raw['body']); path.chmod(0o600)
                            from pypdf import PdfReader
                            parsed = PdfReader(path,strict=True)
                            text = '\n'.join(page.extract_text() or '' for page in parsed.pages)
                            assert parsed.pages and text.strip(), 'PDF extraction failed or empty'
                            report['pdf'] = {'content_id':row['contentId'],'bytes':len(raw['body']),'sha256':hashlib.sha256(raw['body']).hexdigest(),'extracted_characters':len(text),'parser':'pypdf','temp_only':True}
                            break
                        else: report['not_exercisable'].append('no PDF in bounded material sample')
                    finally:
                        client.session.close(); client.download_session.close()
                else:
                    paths = list(Path(temporary).rglob('*'))
                    assert any(p.suffix=='.pdf' for p in paths)
                    report['checks'].append('offline archive writes confined to temporary root')
    return report


async def offline_acknowledgements():
    from mcp.shared.memory import create_connected_server_and_client_session
    with tempfile.TemporaryDirectory(prefix='cv-ack-') as temporary:
        server, transport, client = fixture_server(temporary)
        async with create_connected_server_and_client_session(server) as session:
            for name, arguments in [('conferma_lettura_comunicazione',{'codice':'CF','notice_id':1}),('conferma_lettura_nota',{'tipo':'NTTE','note_id':1})]:
                before = list(transport.calls)
                denied = await protocol_call(session,name,arguments)
                assert denied['ok'] is False and transport.calls==before, 'no-confirm MUST issue zero HTTP requests'
                confirmed = await protocol_call(session,name,{**arguments,'conferma':True})
                assert confirmed['ok'] and confirmed['changed_remote_state']
                assert 'verification' in confirmed
                assert transport.calls[-1][0]=='GET', 'must read back exact collection after write'
            assert transport.read_notice and transport.read_note
            assert sum(method=='POST' and ('/readmulti/' in path or '/read/' in path) for method,path in transport.calls)==2
    return {'transport':'SDK in-memory','real_Client':True,'guard_zero_network':True,'confirmed_writes':2,'verification_readback':True}


async def offline_source_failure():
    from mcp.shared.memory import create_connected_server_and_client_session
    with tempfile.TemporaryDirectory(prefix='cv-source-') as temporary:
        server, _, _ = fixture_server(temporary,fail=('homeworks/index',))
        day = datetime.now(ZoneInfo('Europe/Rome')).date().isoformat()
        async with create_connected_server_and_client_session(server) as session:
            result = await protocol_call(session,'compiti_agenda',{'inizio':day,'fine':day})
            assert not result['complete'] and not result['empty_confirmed']
            assert not result['sources']['homework']['ok'] and result['sources']['agenda']['ok']
            assert result['items'] and result['ongoing_announcements']['items']
    return {'partial_status':True,'false_empty_prevented':True}


async def main(live=False):
    report = await exercise_stdio(False)
    report['acknowledgements'] = await offline_acknowledgements()
    report['source_failure'] = await offline_source_failure()
    private_json(ARTIFACTS/'offline.json',report)
    print(json.dumps({'mode':report['mode'],'tools':len(report['covered_tools']),'issues':report['issues']}))
    if live:
        report = await exercise_stdio(True)
        private_json(ARTIFACTS/'live.json',report)
        print(json.dumps({'mode':report['mode'],'tools':len(report['covered_tools']),'issues':report['issues'],'not_exercisable':report['not_exercisable'],'pdf':report.get('pdf')},ensure_ascii=False))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--fixture-server')
    arguments = parser.parse_args()
    if arguments.fixture_server:
        fixture_server(arguments.fixture_server)[0].run(transport='stdio')
    else:
        report = asyncio.run(main(arguments.live))
        raise SystemExit(1 if report['issues'] else 0)
