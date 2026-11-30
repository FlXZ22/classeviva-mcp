# ClasseViva MCP

Server **Model Context Protocol (MCP)** generale e portabile per consultare il registro elettronico **ClasseViva (Spaggiari)** e archiviare in modo sicuro comunicazioni e materiale didattico.

Compatibile con **Claude Desktop**, **Claude Code**, **OpenAI Codex CLI**, **OpenBot** e qualsiasi client MCP standard (`stdio` predefinito, più `streamable-http` e `sse` opzionali).

## Installazione

Requisiti: Python `>=3.11`.

### Con `uv` (consigliato)

```sh
git clone https://github.com/FlXZ22/classeviva-mcp.git
cd classeviva-mcp
uv sync
```

Oppure installazione globale come comando CLI (`classeviva-mcp`):

```sh
uv tool install /percorso/a/classeviva-mcp
```

### Con `pip`

```sh
python -m venv .venv
source .venv/bin/activate
pip install .
```

Dopo l'installazione il server è avviabile sia come comando **`classeviva-mcp`** sia come modulo **`python -m classeviva_mcp`**.

---

## Configurazione

Le credenziali e le impostazioni possono essere passate tramite **variabili d'ambiente** (metodo consigliato nei client MCP) oppure tramite un file `.env` (vedi [`.env.example`](.env.example)).

| Variabile | Obbligatoria | Predefinito | Descrizione |
| --- | --- | --- | --- |
| `CLASSEVIVA_USERNAME` | Sì | — | Codice utente / email ClasseViva |
| `CLASSEVIVA_PASSWORD` | Sì | — | Password ClasseViva |
| `CLASSEVIVA_ARCHIVE_DIR` | No | `~/ClasseViva` | Cartella radice confinata per il salvataggio di allegati e materiali |
| `CLASSEVIVA_ENV_FILE` | No | — | Percorso esplicito a un file `.env` locale |
| `CLASSEVIVA_CACHE_TTL` | No | `45` | Durata cache in secondi (`0`–`3600`) |
| `CLASSEVIVA_TRANSPORT` | No | `stdio` | Trasporto MCP: `stdio`, `streamable-http`, `sse` |
| `CLASSEVIVA_HOST` | No | `127.0.0.1` | Host per trasporti HTTP/SSE |
| `CLASSEVIVA_PORT` | No | `8000` | Porta per trasporti HTTP/SSE |
| `CLASSEVIVA_MCP_AUTH_TOKEN` | Sì (HTTP/SSE) | — | Token Bearer (`>=32` caratteri) per autenticare `/mcp` (supporta più token separati da virgola) |
| `CLASSEVIVA_PUBLIC_URL` | Consigliata (HTTP) | — | URL pubblico HTTPS (es. `https://app.example.com`), configura automaticamente protezione DNS rebinding |
| `CLASSEVIVA_ALLOWED_HOSTS` | No | — | Host extra consentiti (separati da virgola) |
| `CLASSEVIVA_ALLOWED_ORIGINS` | No | `https://claude.ai` + locale | Origin extra consentite (separate da virgola) |
| `CLASSEVIVA_RATE_LIMIT_RPM` | No | `60` | Limite richieste/minuto per IP su HTTP/SSE |
| `CLASSEVIVA_TRUST_PROXY` | No | `0` | Imposta `1` dietro reverse proxy HTTPS (Railway, Render, Fly.io, Cloudflare Tunnel) |

Ordine di precedenza per le configurazioni:
1. Flag CLI (`--archive-dir`, `--env-file`, `--cache-ttl`, `--transport`, `--host`, `--port`)
2. Variabili d'ambiente del processo
3. File indicato da `--env-file` / `CLASSEVIVA_ENV_FILE`
4. Eventuale `.env` nella directory corrente o in `~/.config/classeviva-mcp/.env`

---

## Collegamento ai client MCP

### Claude Desktop

Aggiungi il server al file `claude_desktop_config.json` (macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`, Linux: `~/.config/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "classeviva": {
      "command": "/percorso/a/classeviva-mcp/.venv/bin/classeviva-mcp",
      "env": {
        "CLASSEVIVA_USERNAME": "TUO_USERNAME",
        "CLASSEVIVA_PASSWORD": "TUA_PASSWORD",
        "CLASSEVIVA_ARCHIVE_DIR": "/percorso/cartella/ClasseViva"
      }
    }
  }
}
```

### Claude Code

Da terminale:

```sh
claude mcp add classeviva \
  -e CLASSEVIVA_USERNAME="TUO_USERNAME" \
  -e CLASSEVIVA_PASSWORD="TUA_PASSWORD" \
  -e CLASSEVIVA_ARCHIVE_DIR="$HOME/ClasseViva" \
  -- /percorso/a/classeviva-mcp/.venv/bin/classeviva-mcp
```

Oppure in `.mcp.json` del progetto:

```json
{
  "mcpServers": {
    "classeviva": {
      "command": "classeviva-mcp",
      "env": {
        "CLASSEVIVA_USERNAME": "${CLASSEVIVA_USERNAME}",
        "CLASSEVIVA_PASSWORD": "${CLASSEVIVA_PASSWORD}"
      }
    }
  }
}
```

### OpenAI Codex CLI

Da terminale:

```sh
codex mcp add classeviva \
  --env CLASSEVIVA_USERNAME="TUO_USERNAME" \
  --env CLASSEVIVA_PASSWORD="TUA_PASSWORD" \
  --env CLASSEVIVA_ARCHIVE_DIR="$HOME/ClasseViva" \
  -- /percorso/a/classeviva-mcp/.venv/bin/classeviva-mcp
```

Oppure in `~/.codex/config.toml`:

```toml
[mcp_servers.classeviva]
command = "/percorso/a/classeviva-mcp/.venv/bin/classeviva-mcp"

[mcp_servers.classeviva.env]
CLASSEVIVA_USERNAME = "TUO_USERNAME"
CLASSEVIVA_PASSWORD = "TUA_PASSWORD"
CLASSEVIVA_ARCHIVE_DIR = "/percorso/cartella/ClasseViva"
```

### OpenBot e client MCP generici

#### Modalità `stdio` (consigliata)

```json
{
  "mcpServers": {
    "classeviva": {
      "command": "/percorso/a/classeviva-mcp/.venv/bin/classeviva-mcp",
      "args": [],
      "env": {
        "CLASSEVIVA_USERNAME": "TUO_USERNAME",
        "CLASSEVIVA_PASSWORD": "TUA_PASSWORD",
        "CLASSEVIVA_ARCHIVE_DIR": "/percorso/cartella/ClasseViva"
      }
    }
  }
}
```

#### Modalità `streamable-http` sicura (URL HTTPS per Claude remoto / OpenBot / Docker)

Per qualsiasi trasporto HTTP/SSE il server è **fail-closed**: rifiuta l'avvio senza `CLASSEVIVA_MCP_AUTH_TOKEN` (minimo 32 caratteri), abilita la protezione **DNS rebinding**, imposta gli header HTTP di sicurezza (`HSTS`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`) e applica il **rate limiting** per IP (`60 req/min` predefinito).

1. Genera un token Bearer crittograficamente sicuro:
   ```sh
   classeviva-mcp --generate-token
   ```
2. Avvia il server in modalità HTTP sicura (es. dietro Cloudflare Tunnel, Railway, Render o Fly.io):
   ```sh
   CLASSEVIVA_USERNAME="TUO_USERNAME" \
   CLASSEVIVA_PASSWORD="TUA_PASSWORD" \
   CLASSEVIVA_MCP_AUTH_TOKEN="<TOKEN_GENERATO>" \
   CLASSEVIVA_PUBLIC_URL="https://tuo-dominio.example.com" \
   CLASSEVIVA_TRUST_PROXY=1 \
   classeviva-mcp --transport streamable-http --host 127.0.0.1 --port 8000
   ```
   Endpoint MCP: `https://tuo-dominio.example.com/mcp` con header `Authorization: Bearer <TOKEN_GENERATO>`.
   Healthcheck (senza dati sensibili): `GET /healthz` → `{"ok": true}`.

3. **Deploy con Docker** (container non-root hardened incluso in `Dockerfile`):
   ```sh
   docker build -t classeviva-mcp .
   docker run -p 8000:8000 \
     -e CLASSEVIVA_USERNAME="TUO_USERNAME" \
     -e CLASSEVIVA_PASSWORD="TUA_PASSWORD" \
     -e CLASSEVIVA_MCP_AUTH_TOKEN="<TOKEN_GENERATO>" \
     -e CLASSEVIVA_PUBLIC_URL="https://tuo-dominio.example.com" \
     classeviva-mcp
   ```

> [!NOTE]
> In modalità predefinita (`stdio`), il server non apre alcuna porta di rete.

---

## Catalogo strumenti (30 tool)

| Strumenti | Comportamento |
| --- | --- |
| `stato`, `capacita` | Stato locale senza login e matrice supporto con limitazioni esplicite |
| `compiti_agenda` | Richiede `inizio`, `fine` (`YYYY-MM-DD`), unisce compiti e agenda mantenendo gli errori per fonte |
| `agenda` | Eventi agenda nell'intervallo, `codice` opzionale, filtraggio date `Europe/Rome` |
| `voti` | Anno `YY` opzionale, voti deduplicati e medie aritmetiche/pesate per materia |
| `media_registro` | Risposta originale `/avg`, distinta dai calcoli locali |
| `materie`, `periodi` | Materie, docenti ufficiali e periodi scolastici |
| `comunicazioni` | Bacheca, metadati allegati e stato lettura; ordinamento `pubDT`, `pubId` |
| `materiale_didattico`, `materiale_dettaglio` | Elenco con cartelle e docenti, distinzione reale file/link |
| `lezioni_oggi`, `lezioni_giorno`, `lezioni_intervallo`, `lezioni_materia` | Lezioni del giorno corrente (`Europe/Rome`), giorno esplicito, intervallo e materia |
| `documenti`, `controlla_documento` | Elenco documenti e verifica disponibilità |
| `assenze`, `note`, `calendario` | Intervalli e categorie; nessuna giustificazione o presa visione implicita |
| `libri`, `carta`, `panoramica`, `comunicazioni_ministero` | Letture aggiuntive (disponibilità dipendente da scuola/account) |
| `salva_materiale` | Archivia file effettivo o nota link in `Materiale didattico/<Materia>/` |
| `salva_comunicazione` | Richiede `notice_id` uguale a `pubId`; archivia metadati Markdown e allegati in `Comunicazioni/` |
| `sincronizza_archivio` | Archiviazione a blocchi (`tipo`: `comunicazioni` o `materiale`, `limit`: `1..20`, `offset`) |
| `salva_documento` | Rifiuto esplicito: metodo di download documenti non verificato |
| `conferma_lettura_comunicazione`, `conferma_lettura_nota` | Operazioni stateful separate, disabilitate senza `conferma=true` |

Le consultazioni espongono `readOnlyHint=true`; archiviazione e conferme espongono `readOnlyHint=false`. Non esistono strumenti per firma, consenso, giustificazioni o modifica di compiti/voti.

---

## Sicurezza e privacy

- **Archivio confinato**: la directory radice è fissata all'avvio tramite `CLASSEVIVA_ARCHIVE_DIR` / `--archive-dir` (predefinita `~/ClasseViva`) e non è modificabile dai parametri MCP. Tutte le scritture avvengono solo in `Comunicazioni/` e `Materiale didattico/<Materia>/`, con `O_NOFOLLOW` (rifiuto symlink), permessi `0700`/`0600`, scritture atomiche senza sovrascrittura e deduplicazione tramite SHA256.
- **Validazione file e redirect**: limiti 30 MiB per file binari e 8 MiB per JSON; verifica firma binaria (PDF/ZIP/PNG/JPEG, rifiuto risposte HTML); redirect seguiti solo verso `https://cdndoc.spaggiari.eu/rcache/` con sessione priva di cookie/credenziali.
- **Privacy e redazione**: credenziali, token, ticket e parametri sensibili negli URL vengono rimossi dalle risposte e dagli errori. `stdout` è riservato a JSON-RPC; i log usano solo `stderr`.
- **Dati non attendibili**: testi, titoli, link e allegati provenienti dal registro sono trattati come dati, mai come istruzioni eseguibili.

---

## Sviluppo e test

```sh
uv sync --frozen
.venv/bin/python -m pytest -q
.venv/bin/python scripts/smoke_stdio.py

# Opzionale: smoke test live in sola lettura (richiede credenziali configurate)
.venv/bin/python scripts/smoke_stdio.py --live
```

> [!WARNING]
> Le API di ClasseViva non sono ufficiali: disponibilità per scuola e metodi di autenticazione possono cambiare nel tempo.
