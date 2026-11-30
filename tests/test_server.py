import asyncio
import pytest
from classeviva_mcp.server import create_server
from test_service import Source


def test_tool_catalog_annotations_and_read_operations():
    async def run():
        server=create_server(Source({'subjects':{'subjects':[]}}))
        tools=await server.list_tools()
        names={t.name for t in tools}
        assert {'stato','capacita','compiti_agenda','agenda','voti','materie','periodi','comunicazioni','materiale_didattico','materiale_dettaglio','salva_materiale','salva_comunicazione','sincronizza_archivio','lezioni_oggi','lezioni_giorno','lezioni_intervallo','lezioni_materia','documenti','controlla_documento','salva_documento','assenze','note','calendario','libri','carta','panoramica','comunicazioni_ministero','media_registro','conferma_lettura_comunicazione','conferma_lettura_nota'} <= names
        for t in tools:
            writes=t.name.startswith(('salva_','conferma_','sincronizza_'))
            assert t.annotations.readOnlyHint is (not writes)
        result=await server.call_tool('materie',{})
        assert result is not None
        return len(tools)
    assert asyncio.run(run())>=30
