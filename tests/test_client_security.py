import io
import json
import time

import pytest
import requests
from urllib3.response import HTTPResponse

import classeviva_mcp.client as module
from classeviva_mcp.client import Client, CVError, redact


class Transport:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def response(body=b'{}', status=200, headers=None):
    r = requests.Response()
    r.status_code = status
    r.headers.update(headers or {})
    r.raw = HTTPResponse(body=io.BytesIO(body), preload_content=False)
    return r


def ready(replies, **kwargs):
    transport = Transport(replies)
    c = Client('private-user', 'private-pass', transport=transport, **kwargs)
    c._id = '42'
    c._login_time = time.monotonic()
    return c, transport


@pytest.mark.parametrize('binary,name,limit', [(False, 'subjects', 8*1024*1024), (True, 'didactic_item', 30*1024*1024)])
def test_response_budget_streams_and_closes(binary, name, limit):
    r = response(b' ' * (limit + 1))
    c, t = ready([r])
    with pytest.raises(CVError, match='limite'):
        c.read(name, binary=binary, **({'content': '1'} if binary else {}))
    assert t.calls[0][2]['stream'] is True
    assert r.raw.closed
    assert r.raw.tell() <= limit + 65536


@pytest.mark.parametrize('body', [b'file', b'x' * (30*1024*1024+1)])
def test_cdn_streaming_budget_closes_without_api_headers(body):
    redirect = response(status=302, headers={'Location': 'https://cdndoc.spaggiari.eu/rcache/file'})
    downloaded = response(body, headers={'Content-Type': 'application/pdf'})
    download = Transport([downloaded])
    c, _ = ready([redirect], download_transport=download)
    if len(body) > 30*1024*1024:
        with pytest.raises(CVError, match='limite'):
            c.read('didactic_item', content='1', binary=True)
    else:
        assert c.read('didactic_item', content='1', binary=True)['body'] == body
    assert download.calls[0][2]['stream'] is True
    assert not download.calls[0][2].get('headers', {}).get('Authorization')
    assert downloaded.raw.closed
    assert redirect.raw.closed


def test_continuous_chunks_obey_overall_deadline(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(module.time, 'monotonic', lambda: clock[0])
    r = response()

    def slow_read(*args, **kwargs):
        clock[0] += 31
        return b' '  # Continuous progress must not reset the overall deadline.

    r.raw.read1 = slow_read
    c, t = ready([r])
    with pytest.raises(CVError, match='[Tt]empo|deadline'):
        c.read('subjects')
    assert r.raw.closed
    assert clock[0] <= 193


def test_login_and_api_share_deadline(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(module.time, 'monotonic', lambda: clock[0])

    class SlowTransport(Transport):
        def request(self, *args, **kwargs):
            result = super().request(*args, **kwargs)
            clock[0] += 20
            return result

    transport = SlowTransport([response(), response(), response(b'{"id":42}'), response()])
    c = Client('u', 'p', transport=transport)
    with pytest.raises(CVError, match='[Tt]empo|deadline'):
        c.read('subjects')
    assert len(transport.calls) == 3
    assert transport.calls[-1][2]['timeout'][1] <= 20


def test_stream_network_error_closes_and_sanitizes():
    r = response()
    def broken(*args, **kwargs):
        raise requests.ConnectionError('private-user private-pass token=secret')
    r.raw.read1 = broken
    c, _ = ready([r])
    with pytest.raises(CVError) as exc:
        c.read('subjects')
    assert 'private-' not in str(exc.value)
    assert 'secret' not in str(exc.value)
    assert r.raw.closed


@pytest.mark.parametrize('case', ['binary', 'expiry', 'count', 'bytes'])
def test_cache_is_bounded_and_never_retains_binaries(case, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(module.time, 'monotonic', lambda: clock[0])
    if case == 'binary':
        c, t = ready([response(b'file'), response(b'new')])
        assert c.read('didactic_item', content='1', binary=True)['body'] == b'file'
        assert not c._cache
        assert c.read('didactic_item', content='1', binary=True)['body'] == b'new'
    elif case == 'expiry':
        c, _ = ready([response(), response()])
        c.read('subjects')
        clock[0] += c.ttl + 1
        c.read('periods')
        assert all(key[0] != 'subjects' for key in c._cache)
    elif case == 'count':
        c, _ = ready([response() for _ in range(70)])
        for n in range(70):
            c.read('didactic_item', content=str(n))
        assert len(c._cache) <= 64
    else:
        body = json.dumps({'blob': 'x' * (6*1024*1024)}).encode()
        c, _ = ready([response(body) for _ in range(4)])
        for n in range(4):
            c.read('didactic_item', content=str(n))
        assert sum(len(entry[1]['blob']) for entry in c._cache.values()) <= 16*1024*1024


@pytest.mark.parametrize('key', ['Authorization', 'client_secret', 'api_key', 'access_token', 'Cookie', 'password'])
def test_redacts_sensitive_fields_recursively(key):
    assert redact({'nested': [{key: 'private', 'title': 'Public'}]}) == {'nested': [{'title': 'Public'}]}


def test_redacts_url_query_secrets_and_preserves_public_links():
    public = 'https://example.org/resource?a=1%20two&file=x.pdf'
    result = redact({'text': 'Download https://example.org/file?token=abc&access_token=def&auth=ghi&signature=jkl&X-Amz-Credential=xyz&file=x.pdf', 'public': public})
    assert result['public'] == public
    from urllib.parse import parse_qs, urlsplit
    query = parse_qs(urlsplit(result['text'].split(' ', 1)[1]).query)
    assert query['file'] == ['x.pdf']
    for key in ('token', 'access_token', 'auth', 'signature', 'X-Amz-Credential'):
        assert query[key] == ['[REDACTED]']


def test_tool_read_redacts_configured_credentials_in_strings_and_keys():
    payload = {'description': 'private-user logged in using private-pass', 'private-user': 'private-pass', 'url': 'https://example.org/file?token=signsecret'}
    c, _ = ready([response(json.dumps(payload).encode())])
    result = c.read('subjects')
    output = json.dumps(result)
    assert 'private-user' not in output
    assert 'private-pass' not in output
    assert 'signsecret' not in output
    assert c.read('subjects') == result


@pytest.mark.parametrize('status', [401, 403, 422])
@pytest.mark.parametrize('name,params', [('notice_ack', {'code': '1', 'notice': '2'}), ('note_ack', {'code': '1', 'note': '2'})])
def test_acknowledgements_never_replay_on_auth_failure(status, name, params):
    c, t = ready([response(status=status)])
    with pytest.raises(CVError, match=f'HTTP {status}'):
        c.read(name, confirmed=True, **params)
    assert len(t.calls) == 1


@pytest.mark.parametrize('final', [200, 401])
def test_readonly_auth_retry_is_at_most_once(final):
    c, t = ready([response(status=401), response(), response(), response(b'{"id":43}'), response(status=final)])
    if final == 200:
        assert c.read('subjects') == {}
    else:
        with pytest.raises(CVError, match='HTTP 401'):
            c.read('subjects')
    assert len(t.calls) == 5
    assert '/students/43/subjects' in t.calls[-1][1]


@pytest.mark.parametrize('cdn', [False, True])
def test_urllib3_stream_failures_are_closed_and_sanitized(cdn):
    from urllib3.exceptions import ReadTimeoutError
    r = response()
    def broken(*args, **kwargs):
        raise ReadTimeoutError(None, 'https://example.org/?token=hidden', 'private-pass')
    r.raw.read1 = broken
    if cdn:
        c, _ = ready([response(status=302, headers={'Location': 'https://cdndoc.spaggiari.eu/rcache/file'})], download_transport=Transport([r]))
    else:
        c, _ = ready([r])
    with pytest.raises(CVError) as exc:
        c.read('didactic_item', content='1', binary=True)
    assert 'hidden' not in str(exc.value)
    assert 'private-pass' not in str(exc.value)
    assert r.raw.closed


def test_deep_json_fails_safely():
    c, _ = ready([response(b'{"a":' * 2000 + b'0' + b'}' * 2000)])
    with pytest.raises(CVError, match='JSON'):
        c.read('subjects')


@pytest.fixture
def local_http():
    import gzip
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.endswith('/subjects'):
                self.send_response(200)
                self.send_header('Transfer-Encoding', 'chunked')
                self.end_headers()
                for part in (b'{"subjects":', b'[1,2]}'):
                    self.wfile.write(f'{len(part):x}\r\n'.encode() + part + b'\r\n')
                self.wfile.write(b'0\r\n\r\n')
            else:
                body = gzip.compress(b'x' * (8*1024*1024+1))
                self.send_response(200)
                self.send_header('Content-Encoding', 'gzip')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_real_local_requests_chunked_and_compressed_budget(local_http, monkeypatch):
    monkeypatch.setattr(module, 'BASE', local_http)
    session = requests.Session()
    session.trust_env = False
    c = Client('not-live-user', 'not-live-pass', transport=session)
    c._id = '42'
    c._login_time = time.monotonic()
    try:
        assert c.read('subjects') == {'subjects': [1, 2]}
        with pytest.raises(CVError, match='limite'):
            c.read('periods')
    finally:
        session.close()
        c.download_session.close()


@pytest.mark.parametrize('location', ['https://cdndoc.spaggiari.eu:private-pass/rcache/file', 'https://[broken/rcache/file'])
def test_malformed_download_redirect_is_safe(location):
    c, _ = ready([response(status=302, headers={'Location': location})])
    with pytest.raises(CVError, match='Redirect download non autorizzato'):
        c.read('didactic_item', content='1', binary=True)


def test_binary_metadata_redacts_configured_credentials():
    c, _ = ready([response(b'file', headers={'Content-Type': 'private-user/private-pass'})])
    result = c.read('didactic_item', content='1', binary=True)
    assert 'private-' not in result['content_type']


def test_json_processing_is_included_in_overall_deadline(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(module.time, 'monotonic', lambda: clock[0])
    r = response()
    def slow_json():
        clock[0] += 61
        return {}
    r.json = slow_json
    c, _ = ready([r])
    with pytest.raises(CVError, match='Tempo massimo'):
        c.read('subjects')


def test_lock_wait_is_bounded_by_operation_budget():
    class BusyLock:
        def acquire(self, timeout):
            assert 0 < timeout <= 60
            return False
    c, t = ready([])
    c.lock = BusyLock()
    with pytest.raises(CVError, match='Tempo massimo'):
        c.read('subjects')
    assert not t.calls
