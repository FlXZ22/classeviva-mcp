"""Security controls for remote MCP HTTP/SSE transports.

Provides:
- Constant-time Bearer token verification (RFC 6750 / MCP TokenVerifier)
- Fail-closed startup validation for HTTP/SSE listeners
- DNS rebinding protection settings (Host / Origin allowlists)
- Pure-ASGI security headers & bounded sliding-window rate limiting
"""
from __future__ import annotations

import hmac
import secrets
import threading
import time
from collections import deque
from urllib.parse import urlsplit

from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings

MIN_TOKEN_LENGTH = 32
LOOPBACK_HOSTS = frozenset({'127.0.0.1', 'localhost', '::1'})


def generate_auth_token() -> str:
    """Generate a 256-bit URL-safe bearer token."""
    return secrets.token_urlsafe(32)


def parse_tokens(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(',') if item.strip()]


def parse_csv(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(',') if item.strip()]


class StaticBearerTokenVerifier(TokenVerifier):
    """Constant-time verifier for one or more configured Bearer tokens."""

    def __init__(self, tokens: list[str], resource: str | None = None):
        if not tokens:
            raise ValueError('Almeno un token di autenticazione è richiesto')
        for token in tokens:
            if len(token) < MIN_TOKEN_LENGTH:
                raise ValueError(f'Token troppo corto: richiesti almeno {MIN_TOKEN_LENGTH} caratteri')
        self._tokens = tuple(tokens)
        self._resource = resource

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token:
            return None
        matched_index = None
        for idx, candidate in enumerate(self._tokens):
            if hmac.compare_digest(token, candidate):
                matched_index = idx
        if matched_index is None:
            return None
        return AccessToken(
            token=token,
            client_id=f'token-{matched_index + 1}',
            scopes=['mcp'],
            resource=self._resource,
        )


def build_http_security(
    *,
    host: str,
    port: int,
    auth_tokens_raw: str | None = None,
    public_url: str | None = None,
    allowed_hosts_raw: str | None = None,
    allowed_origins_raw: str | None = None,
    allow_insecure_no_auth: bool = False,
) -> tuple[TokenVerifier | None, AuthSettings | None, TransportSecuritySettings]:
    """Validate and build MCP auth + DNS rebinding settings for HTTP/SSE transports."""
    tokens = parse_tokens(auth_tokens_raw)
    if not tokens:
        if not allow_insecure_no_auth:
            raise ValueError(
                'CLASSEVIVA_MCP_AUTH_TOKEN è obbligatorio per i trasporti HTTP/SSE. '
                'Genera un token con `classeviva-mcp --generate-token`.'
            )
        if host not in LOOPBACK_HOSTS:
            raise ValueError(
                '--allow-insecure-no-auth è consentito solo su loopback (127.0.0.1, localhost, ::1), '
                f'mai su {host!r}.'
            )

    base_url = (public_url or f'http://127.0.0.1:{port}').rstrip('/')
    parsed = urlsplit(base_url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('CLASSEVIVA_PUBLIC_URL deve essere un URL http(s) valido')

    # Build allowed Host header values (for DNS rebinding protection)
    allowed_hosts: list[str] = [f'127.0.0.1:{port}', f'localhost:{port}', '[::1]:' + str(port)]
    if parsed.netloc and parsed.netloc not in allowed_hosts:
        allowed_hosts.append(parsed.netloc)
    if parsed.hostname and parsed.hostname not in allowed_hosts:
        allowed_hosts.append(parsed.hostname)
    for extra in parse_csv(allowed_hosts_raw):
        if extra not in allowed_hosts:
            allowed_hosts.append(extra)

    # Build allowed Origin header values
    allowed_origins: list[str] = [
        f'http://127.0.0.1:{port}',
        f'http://localhost:{port}',
        'https://claude.ai',
    ]
    public_origin = f'{parsed.scheme}://{parsed.netloc}'
    if public_origin not in allowed_origins:
        allowed_origins.append(public_origin)
    for extra in parse_csv(allowed_origins_raw):
        if extra not in allowed_origins:
            allowed_origins.append(extra)

    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )

    if not tokens:
        return None, None, transport_security

    resource_url = f'{base_url}/mcp'
    verifier = StaticBearerTokenVerifier(tokens, resource=resource_url)
    auth_settings = AuthSettings(
        issuer_url=base_url,
        resource_server_url=resource_url,
        required_scopes=['mcp'],
        validate_token_resource=True,
    )
    return verifier, auth_settings, transport_security


class SlidingWindowRateLimiter:
    """Thread-safe, memory-bounded per-key sliding-window rate limiter."""

    def __init__(self, max_requests: int = 60, window_seconds: float = 60.0, max_keys: int = 10000):
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = float(window_seconds)
        self.max_keys = max(100, int(max_keys))
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                if len(self._buckets) >= self.max_keys:
                    # Evict oldest inserted key to keep memory bounded
                    self._buckets.pop(next(iter(self._buckets)))
                bucket = deque()
                self._buckets[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0


class SecurityMiddleware:
    """Pure ASGI middleware adding security headers and per-IP rate limiting.

    Does not buffer streaming/SSE bodies.
    """

    def __init__(
        self,
        app,
        *,
        rate_limit_rpm: int = 60,
        trust_proxy_headers: bool = False,
    ):
        self.app = app
        self.limiter = SlidingWindowRateLimiter(max_requests=rate_limit_rpm, window_seconds=60.0) if rate_limit_rpm > 0 else None
        self.trust_proxy_headers = trust_proxy_headers

    def _client_ip(self, scope) -> str:
        if self.trust_proxy_headers:
            for name, value in scope.get('headers', ()):
                if name == b'x-forwarded-for':
                    first = value.decode('latin-1').split(',', 1)[0].strip()
                    if first:
                        return first
        client = scope.get('client')
        return client[0] if client else 'unknown'

    def _is_https(self, scope) -> bool:
        if scope.get('scheme') == 'https':
            return True
        if self.trust_proxy_headers:
            for name, value in scope.get('headers', ()):
                if name == b'x-forwarded-proto' and value.decode('latin-1').strip().lower() == 'https':
                    return True
        return False

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        path = scope.get('path', '')
        is_https = self._is_https(scope)

        if self.limiter is not None and path != '/healthz':
            allowed, retry_after = self.limiter.allow(self._client_ip(scope))
            if not allowed:
                body = b'{"error":"rate_limit_exceeded"}'
                headers = [
                    (b'content-type', b'application/json'),
                    (b'retry-after', str(retry_after).encode('ascii')),
                    (b'x-content-type-options', b'nosniff'),
                    (b'x-frame-options', b'DENY'),
                    (b'cache-control', b'no-store'),
                    (b'referrer-policy', b'no-referrer'),
                ]
                if is_https:
                    headers.append((b'strict-transport-security', b'max-age=31536000; includeSubDomains'))
                await send({'type': 'http.response.start', 'status': 429, 'headers': headers})
                await send({'type': 'http.response.body', 'body': body})
                return

        async def send_with_headers(message):
            if message['type'] == 'http.response.start':
                headers = list(message.get('headers', ()))
                existing = {k.lower() for k, _ in headers}
                additions = [
                    (b'x-content-type-options', b'nosniff'),
                    (b'x-frame-options', b'DENY'),
                    (b'cache-control', b'no-store'),
                    (b'referrer-policy', b'no-referrer'),
                    (b'permissions-policy', b'geolocation=(), microphone=(), camera=()'),
                ]
                if is_https:
                    additions.append((b'strict-transport-security', b'max-age=31536000; includeSubDomains'))
                for key, val in additions:
                    if key not in existing:
                        headers.append((key, val))
                message = {**message, 'headers': headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
