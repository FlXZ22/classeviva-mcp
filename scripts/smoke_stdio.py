"""Client reale MCP stdio. --live aggiunge consultazioni, mai prese visione né archiviazione."""
import asyncio
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    params=StdioServerParameters(command=sys.executable,args=['-m','classeviva_mcp'])
    report={'transport':'stdio','tools':[],'checks':{}}
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=await session.list_tools()
            report['tools']=[t.name for t in tools.tools]
            async def call(name,args):
                r=await session.call_tool(name,args)
                assert not r.isError,(name,'MCP error')
                data=r.structuredContent
                if data is None: data=json.loads(r.content[0].text)
                return data
            state=await call('stato',{})
            assert state['transport']=='stdio' and not state['network_listener']
            report['checks']['stato']='ok'
            bad=await call('compiti_agenda',{'inizio':'2026-12-02','fine':'2026-12-01'})
            assert bad['ok'] is False
            report['checks']['invalid_range']='rejected'
            ack=await call('conferma_lettura_comunicazione',{'codice':'CF','notice_id':1})
            assert ack['ok'] is False
            report['checks']['ack_without_confirmation']='rejected_without_network_mutation'
            if '--live' in sys.argv:
                today=datetime.now(ZoneInfo('Europe/Rome')).date().isoformat()
                cases=[('materie',{'limit':2}),('periodi',{'limit':2}),('voti',{'limit':2}),('compiti_agenda',{'inizio':today,'fine':today,'limit':2}),('comunicazioni',{'limit':2}),('materiale_didattico',{'limit':2}),('lezioni_giorno',{'giorno':today,'limit':2}),('documenti',{'limit':2}),('assenze',{'inizio':today,'fine':today,'limit':2}),('note',{'limit':2}),('calendario',{'inizio':today,'fine':today,'limit':2}),('libri',{'limit':2}),('carta',{}),('panoramica',{'inizio':today,'fine':today,'limit':2}),('comunicazioni_ministero',{'limit':2}),('media_registro',{})]
                for i,(name,args) in enumerate(cases):
                    r=await call(name,args)
                    report['checks'][f'{i}:{name}']={k:r[k] for k in ('ok','complete','total','kind','bytes','error') if k in r}
                    if 'sources' in r: report['checks'][f'{i}:{name}']['sources']={k:v['ok'] for k,v in r['sources'].items()}
                    if name=='materiale_didattico' and r.get('items'):
                        first_id=r['items'][0].get('contentId')
                        if first_id is not None:
                            detail=await call('materiale_dettaglio',{'content_id':first_id})
                            report['checks']['materiale_dettaglio']={k:detail[k] for k in ('ok','kind','bytes','error') if k in detail}
    report['tool_count']=len(report['tools'])
    print(json.dumps(report,ensure_ascii=False,indent=2))

asyncio.run(main())
