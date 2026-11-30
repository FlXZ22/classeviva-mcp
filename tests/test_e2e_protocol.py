"""Real MCP protocol regression coverage; never uses real credentials or vault."""
import asyncio
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('e2e_all_tools',Path(__file__).resolve().parents[1]/'scripts/e2e_all_tools.py')
e2e = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(e2e)


def test_all_30_tools_through_real_stdio_subprocess():
    result = asyncio.run(e2e.exercise_stdio(False))
    assert set(result['covered_tools']) == e2e.TOOLS
    assert result['issues'] == []


def test_real_client_ack_guard_and_confirmed_writes_over_memory_protocol():
    result = asyncio.run(e2e.offline_acknowledgements())
    assert result['guard_zero_network'] and result['verification_readback']


def test_partial_source_failure_does_not_claim_empty_over_protocol():
    result = asyncio.run(e2e.offline_source_failure())
    assert result['partial_status'] and result['false_empty_prevented']


def test_actual_login_empty_error_list_is_success():
    """Live AuthApi4 HTTP200 has error:[], not a scalar error code."""
    from classeviva_mcp.client import Client
    client = Client('unused','unused',transport=e2e.FixtureTransport())
    actual_shape = {'time':0,'data':{},'error':[],'api':'fixture'}
    assert client._json(e2e.Reply(actual_shape)) == actual_shape


def test_invalid_dates_and_ids_reject_without_network(tmp_path):
    from mcp.shared.memory import create_connected_server_and_client_session
    async def run():
        server, transport, _ = e2e.fixture_server(tmp_path)
        async with create_connected_server_and_client_session(server) as session:
            for name,args in [
                ('agenda',{'inizio':'2026-02-30','fine':'2026-03-01'}),
                ('lezioni_giorno',{'giorno':'20261123'}),
                ('lezioni_intervallo',{'inizio':'2026-11-24','fine':'2026-11-23'}),
                ('lezioni_intervallo',{'inizio':'2020-01-01','fine':'2026-01-01'}),
                ('lezioni_materia',{'inizio':'2026-11-23','fine':'2026-11-23','materia_id':'../escape'}),
                ('controlla_documento',{'documento_id':'../escape'}),
                ('voti',{'anno':'2026'}),
                ('sincronizza_archivio',{'tipo':'materiale','limit':0}),
                ('salva_documento',{'documento_id':'doc1'}),
                ('conferma_lettura_comunicazione',{'codice':'CF','notice_id':1}),
                ('conferma_lettura_nota',{'tipo':'NTTE','note_id':1,'conferma':False}),
            ]:
                result = await e2e.protocol_call(session,name,args)
                assert result['ok'] is False, (name,args,result)
                assert not transport.calls, (name,transport.calls)
    asyncio.run(run())


def test_rome_midnight_and_ongoing_announcement_protocol(tmp_path):
    from mcp.shared.memory import create_connected_server_and_client_session
    rows = [
        {'evtId':1,'evtDatetimeBegin':'2026-11-22T23:30:00Z','evtDatetimeEnd':'2026-11-23T01:00:00Z','notes':'Starts today in Rome'},
        {'evtId':2,'evtDatetimeBegin':'2026-11-23T23:30:00Z','evtDatetimeEnd':'2026-11-24T01:00:00Z','notes':'Tomorrow in Rome, exclude'},
        {'evtId':3,'evtDatetimeBegin':'2026-11-21T00:00:00Z','evtDatetimeEnd':'2026-11-23T18:00:00Z','notes':'Unresolved notice: verifica 25/11'},
    ]
    async def run():
        server, _, _ = e2e.fixture_server(tmp_path,payloads={'homeworks/index':{'items':[]},'agendav2/all/20261123/20261123':{'agenda':rows}})
        async with create_connected_server_and_client_session(server) as session:
            for name in ('agenda','compiti_agenda'):
                result = await e2e.protocol_call(session,name,{'inizio':'2026-11-23','fine':'2026-11-23','limit':1})
                assert result['total']==1
                row = result['items'][0]
                assert (row.get('raw') or row)['evtId']==1
                assert result['ongoing_announcements']['total']==1
                assert result['ongoing_announcements']['items'][0]['text']==rows[2]['notes']
                if name=='compiti_agenda': assert result['complete'] and not result['empty_confirmed']
                e2e.check_pages(result)
    asyncio.run(run())


def test_sync_pagination_beyond_first_twenty_and_idempotency(tmp_path):
    from mcp.shared.memory import create_connected_server_and_client_session
    materials = {'didacticts':[{'subjectDesc':'MATEMATICA','contents':[{'contentId':n,'contentName':f'fixture-{n}.pdf'} for n in range(1,24)]}]}
    payloads = {'didactics':materials}
    # Use link JSON responses for all except the binary PDF fixture item7.
    for n in range(1,24):
        if n != 7: payloads[f'didactics/item/{n}']={'item':{'link':f'https://example.org/fixture/{n}'}}
    async def run():
        server, transport, _ = e2e.fixture_server(tmp_path,payloads=payloads)
        async with create_connected_server_and_client_session(server) as session:
            first = await e2e.protocol_call(session,'sincronizza_archivio',{'tipo':'materiale','limit':20,'offset':0})
            assert first['complete'] and first['total']==23 and first['has_more'] and first['next_offset']==20
            second = await e2e.protocol_call(session,'sincronizza_archivio',{'tipo':'materiale','limit':20,'offset':20})
            assert second['processed']==3 and second['complete'] and not second['has_more']
            assert {r['id'] for r in first['results']+second['results']}==set(range(1,24))
            files_before = {p.relative_to(tmp_path):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
            repeat = await e2e.protocol_call(session,'sincronizza_archivio',{'tipo':'materiale','limit':20,'offset':20})
            assert [r['path'] for r in repeat['results']]==[r['path'] for r in second['results']]
            assert files_before=={p.relative_to(tmp_path):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
            assert not any('/readmulti/' in path or '/read/' in path for _,path in transport.calls)
    asyncio.run(run())


def test_archive_unread_attachment_reports_partial_without_ack(tmp_path):
    from mcp.shared.memory import create_connected_server_and_client_session
    async def run():
        server, transport, _ = e2e.fixture_server(tmp_path,payloads={'noticeboard/attach/CF/3/1':e2e.Reply({'error':'152: must read first'},status=400)})
        async with create_connected_server_and_client_session(server) as session:
            result = await e2e.protocol_call(session,'salva_comunicazione',{'notice_id':'3'})
            assert result['ok'] and not result['complete'] and result['attachment_errors']
            assert result['requires_read_acknowledgement'] is True
            assert Path(result['metadata']).is_relative_to(tmp_path)
            assert Path(result['metadata']).read_text()
            assert not transport.read_notice and not transport.read_note
    asyncio.run(run())
