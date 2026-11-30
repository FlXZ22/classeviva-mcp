import asyncio
import json
from pathlib import Path
from classeviva_mcp import __version__
from classeviva_mcp.archive import Archive, default_archive_root
from classeviva_mcp.server import build_parser, create_server, load_config, make_client
from test_service import Source


def test_default_archive_root_uses_env_or_home(monkeypatch, tmp_path):
    monkeypatch.delenv('CLASSEVIVA_ARCHIVE_DIR', raising=False)
    assert default_archive_root() == (Path.home() / 'ClasseViva').absolute()

    custom = tmp_path / 'my-school'
    monkeypatch.setenv('CLASSEVIVA_ARCHIVE_DIR', str(custom))
    assert default_archive_root() == custom.absolute()
    assert Archive().root == custom.absolute()


def test_load_config_precedence_env_over_dotenv(monkeypatch, tmp_path):
    env_file = tmp_path / 'custom.env'
    env_file.write_text(
        'CLASSEVIVA_USERNAME=from-file\n'
        'CLASSEVIVA_PASSWORD=secret-file\n'
        'CLASSEVIVA_CACHE_TTL=90\n'
        f'CLASSEVIVA_ARCHIVE_DIR={tmp_path / "arch"}\n',
        encoding='utf-8',
    )
    for key in (
        'CLASSEVIVA_USERNAME',
        'CLASSEVIVA_PASSWORD',
        'CLASSEVIVA_CACHE_TTL',
        'CLASSEVIVA_ARCHIVE_DIR',
        'CLASSEVIVA_ENV_FILE',
    ):
        monkeypatch.delenv(key, raising=False)

    cfg = load_config(env_file=str(env_file))
    assert cfg['CLASSEVIVA_USERNAME'] == 'from-file'
    assert cfg['CLASSEVIVA_PASSWORD'] == 'secret-file'
    assert cfg['CLASSEVIVA_CACHE_TTL'] == '90'

    monkeypatch.setenv('CLASSEVIVA_USERNAME', 'from-env')
    client = make_client(env_file=str(env_file))
    assert client._username == 'from-env'
    assert client._password == 'secret-file'
    assert client.ttl == 90


def test_stato_reports_dynamic_archive_root_and_transport(tmp_path):
    async def run():
        archive_dir = tmp_path / 'custom-archive'
        server = create_server(
            client=Source({}),
            archive_root=archive_dir,
            transport='streamable-http',
            host='127.0.0.1',
            port=8765,
        )
        result = await server.call_tool('stato', {})
        if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
            return result[1]
        return json.loads(result[0].text)

    state = asyncio.run(run())
    assert state['ok'] is True
    assert state['version'] == __version__
    assert state['transport'] == 'streamable-http'
    assert state['network_listener'] is True
    assert state['archive_root'] == str((tmp_path / 'custom-archive').absolute())


def test_cli_parser_options():
    args = build_parser().parse_args([
        '--transport', 'streamable-http',
        '--host', '127.0.0.1',
        '--port', '9001',
        '--env-file', '/tmp/test.env',
        '--archive-dir', '/tmp/archive',
        '--cache-ttl', '120',
    ])
    assert args.transport == 'streamable-http'
    assert args.host == '127.0.0.1'
    assert args.port == 9001
    assert args.env_file == '/tmp/test.env'
    assert args.archive_dir == '/tmp/archive'
    assert args.cache_ttl == 120
