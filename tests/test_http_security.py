import asyncio
import httpx
import pytest
from classeviva_mcp.security import (
    MIN_TOKEN_LENGTH,
    StaticBearerTokenVerifier,
    build_http_security,
    generate_auth_token,
)
from classeviva_mcp.server import build_http_asgi_app, create_server, main
from test_service import Source


def _make_secured_app(tmp_path, *, tokens, public_url='https://mcp.example.com', rate_limit_rpm=60, trust_proxy=False):
    verifier, auth, transport_security = build_http_security(
        host='0.0.0.0',
        port=8000,
        auth_tokens_raw=tokens,
        public_url=public_url,
    )
    server = create_server(
        client=Source({}),
        archive_root=tmp_path,
        transport='streamable-http',
        host='0.0.0.0',
        port=8000,
        token_verifier=verifier,
        auth=auth,
        transport_security=transport_security,
    )
    app = build_http_asgi_app(
        server,
        transport='streamable-http',
        rate_limit_rpm=rate_limit_rpm,
        trust_proxy_headers=trust_proxy,
    )
    return server, app


def test_fail_closed_startup_validation():
    with pytest.raises(ValueError, match='CLASSEVIVA_MCP_AUTH_TOKEN'):
        build_http_security(host='127.0.0.1', port=8000)

    with pytest.raises(ValueError, match='almeno 32'):
        build_http_security(host='127.0.0.1', port=8000, auth_tokens_raw='too-short-token')

    with pytest.raises(ValueError, match='loopback'):
        build_http_security(host='0.0.0.0', port=8000, allow_insecure_no_auth=True)

    with pytest.raises(ValueError, match='URL'):
        build_http_security(
            host='127.0.0.1',
            port=8000,
            auth_tokens_raw=generate_auth_token(),
            public_url='ftp://bad.example.com',
        )

    verifier, auth, ts = build_http_security(host='127.0.0.1', port=8000, allow_insecure_no_auth=True)
    assert verifier is None and auth is None and ts.enable_dns_rebinding_protection is True


def test_generate_token_meets_security_requirements(capsys):
    main(['--generate-token'])
    token = capsys.readouterr().out.strip()
    assert len(token) >= MIN_TOKEN_LENGTH
    verifier = StaticBearerTokenVerifier([token], resource='https://mcp.example.com/mcp')
    result = asyncio.run(verifier.verify_token(token))
    assert result is not None and result.scopes == ['mcp']
    assert asyncio.run(verifier.verify_token('wrong-' + token)) is None


def test_bearer_auth_headers_healthz_and_dns_rebinding(tmp_path):
    token1 = generate_auth_token()
    token2 = generate_auth_token()
    server, app = _make_secured_app(tmp_path, tokens=f'{token1},{token2}', trust_proxy=True)

    init_payload = {
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'initialize',
        'params': {
            'protocolVersion': '2025-03-26',
            'capabilities': {},
            'clientInfo': {'name': 'pytest', 'version': '1.0'},
        },
    }
    base_headers = {
        'Host': 'mcp.example.com',
        'Accept': 'application/json, text/event-stream',
        'Content-Type': 'application/json',
        'X-Forwarded-Proto': 'https',
    }

    async def run():
        async with server.session_manager.run():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url='http://mcp.example.com',
            ) as client:
                # 1. Healthcheck works without auth and sets security headers
                h = await client.get('/healthz', headers={'Host': '127.0.0.1:8000', 'X-Forwarded-Proto': 'https'})
                assert h.status_code == 200
                assert h.json() == {'ok': True}
                assert h.headers['x-content-type-options'] == 'nosniff'
                assert h.headers['x-frame-options'] == 'DENY'
                assert h.headers['cache-control'] == 'no-store'
                assert h.headers['referrer-policy'] == 'no-referrer'
                assert 'max-age=31536000' in h.headers['strict-transport-security']

                # 2. Missing auth -> 401
                r_no_auth = await client.post('/mcp', json=init_payload, headers=base_headers)
                assert r_no_auth.status_code == 401

                # 3. Wrong bearer token -> 401
                r_bad = await client.post(
                    '/mcp',
                    json=init_payload,
                    headers={**base_headers, 'Authorization': 'Bearer wrong-token-value'},
                )
                assert r_bad.status_code == 401

                # 4. Valid primary token -> 200
                r_ok1 = await client.post(
                    '/mcp',
                    json=init_payload,
                    headers={**base_headers, 'Authorization': f'Bearer {token1}'},
                )
                assert r_ok1.status_code == 200
                assert r_ok1.headers['x-frame-options'] == 'DENY'

                # 5. Valid rotated secondary token -> 200
                r_ok2 = await client.post(
                    '/mcp',
                    json=init_payload,
                    headers={**base_headers, 'Authorization': f'Bearer {token2}'},
                )
                assert r_ok2.status_code == 200

                # 6. DNS rebinding: forged Host header -> 421
                r_rebind = await client.post(
                    '/mcp',
                    json=init_payload,
                    headers={**base_headers, 'Host': 'evil.attacker.com', 'Authorization': f'Bearer {token1}'},
                )
                assert r_rebind.status_code in (400, 421)

    asyncio.run(run())


def test_rate_limiting_and_untrusted_forwarded_for(tmp_path):
    token = generate_auth_token()
    server, app = _make_secured_app(tmp_path, tokens=token, rate_limit_rpm=2, trust_proxy=False)

    async def run():
        async with server.session_manager.run():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url='http://mcp.example.com',
            ) as client:
                # Spoofing X-Forwarded-For must NOT bypass rate limit when trust_proxy=False
                for i in range(2):
                    r = await client.post(
                        '/mcp',
                        json={},
                        headers={'Host': 'mcp.example.com', 'X-Forwarded-For': f'198.51.100.{i}'},
                    )
                    assert r.status_code == 401
                r_limited = await client.post(
                    '/mcp',
                    json={},
                    headers={'Host': 'mcp.example.com', 'X-Forwarded-For': '198.51.100.99'},
                )
                assert r_limited.status_code == 429
                assert 'retry-after' in r_limited.headers
                assert 'strict-transport-security' not in r_limited.headers

    asyncio.run(run())
