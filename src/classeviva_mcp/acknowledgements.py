"""Explicit stateful operations, independently verified against the exact target."""
from .client import CVError, atom, redact


def _target(client, kind, code, ident):
    if kind == 'notice':
        data=client.read('notices',refresh=True)
        rows=data.get('items')
        if not isinstance(rows,list): raise CVError('Bacheca non verificabile')
        matches=[r for r in rows if isinstance(r,dict) and str(r.get('pubId'))==ident and r.get('evtCode')==code]
    else:
        if code not in ('NTTE','NTCL','NTWN','NTST'): raise CVError('Categoria nota non valida')
        rows=client.read('notes',refresh=True).get(code)
        if not isinstance(rows,list): raise CVError('Categoria note non verificabile')
        matches=[r for r in rows if isinstance(r,dict) and str(r.get('evtId'))==ident]
    if len(matches)!=1: raise CVError('Destinazione non presente o non univoca')
    return matches[0]


def acknowledge(client,kind,code,ident,confirmed=False):
    if confirmed is not True: raise CVError('Conferma esplicita richiesta')
    if kind not in ('notice','note'): raise CVError('Operazione non supportata')
    code=atom(code); ident=atom(ident)
    before=_target(client,kind,code,ident)
    if before.get('readStatus') is True:
        return {'ok':True,'changed_remote_state':False,'already_read':True,'verification':redact(before)}
    if before.get('readStatus') is not False:
        raise CVError('Stato lettura iniziale non verificabile')
    error=None; result=None
    try:
        params={'code':code,'confirmed':True,'refresh':True,kind:ident}
        result=client.read(kind+'_ack',**params)
        if not isinstance(result,dict) or result.get('error'):
            error='Conferma rifiutata dal registro'
    except CVError:
        error='Esito invio non confermato; nessun tentativo automatico ripetuto'
    try:
        after=_target(client,kind,code,ident)
    except CVError:
        return {'ok':False,'changed_remote_state':False,'outcome_uncertain':True,'error':error or 'Lettura di verifica non disponibile'}
    verified=after.get('readStatus') is True
    return {'ok':verified and error is None,'changed_remote_state':verified,'outcome_uncertain':not verified,'error':error if error else (None if verified else 'Presa visione non confermata sul destinatario richiesto'),'result':redact(result),'verification':redact(after)}
