"""Transport for HTTP destinations configured by AIL users."""

import socket
from ipaddress import IPv6Address, ip_address, ip_network
from urllib.parse import urlsplit

from requests import Request, RequestException
from requests.adapters import HTTPAdapter
from requests.exceptions import InvalidURL, ProxyError, TooManyRedirects
from requests.utils import select_proxy
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
from urllib3.util.connection import create_connection


EXPORT_HTTP_TIMEOUT = (5, 30)
IPV6_GLOBAL_UNICAST = ip_network('2000::/3')


def _parse_http_url(url):
    if not isinstance(url, str) or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError('Invalid HTTP URL')
    parsed = urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None:
        raise ValueError('An HTTP(S) URL without user information is required')
    if '%' in parsed.hostname or '\\' in parsed.netloc or parsed.port == 0:
        raise ValueError('Invalid HTTP host or port')
    return parsed


def _is_public_address(address):
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        elif address not in IPV6_GLOBAL_UNICAST or address.sixtofour or address.teredo:
            return False
    return address.is_global and not address.is_multicast


def _resolve_public_addresses(hostname, port):
    records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    addresses = tuple(dict.fromkeys(ip_address(record[4][0]) for record in records))
    if not addresses or not all(_is_public_address(address) for address in addresses):
        raise ValueError('HTTP destination must resolve only to public IP addresses')
    return addresses


def is_public_http_url(url):
    """Validate a configured URL using the same host normalization as requests."""
    try:
        _parse_http_url(url)
        parsed = _parse_http_url(Request('GET', url).prepare().url)
        _resolve_public_addresses(parsed.hostname, parsed.port)
    except (OSError, ValueError, RequestException):
        return False
    return True


class _PublicConnection:
    def _new_conn(self):
        # Keep the original host for HTTP and TLS. Connect only to a numeric
        # address from this validated resolution, even when DNS changes.
        try:
            addresses = _resolve_public_addresses(self._dns_host, self.port)
        except (OSError, ValueError) as error:
            raise NewConnectionError(self, 'Unable to resolve a public HTTP destination') from error

        for address in addresses:
            try:
                return create_connection((str(address), self.port), self.timeout, source_address=self.source_address,
                                         socket_options=self.socket_options)
            except OSError as error:
                last_error = error

        if isinstance(last_error, TimeoutError):
            raise ConnectTimeoutError(self, 'Public HTTP connection timed out') from last_error
        raise NewConnectionError(self, 'Unable to connect to public HTTP destination') from last_error


class _PublicHTTPConnection(_PublicConnection, HTTPConnection):
    pass


class _PublicHTTPSConnection(_PublicConnection, HTTPSConnection):
    pass


class _PublicHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _PublicHTTPConnection


class _PublicHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection


class PublicHTTPAdapter(HTTPAdapter):
    """Enforce public destinations at connect time and reject redirects."""

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            'http': _PublicHTTPConnectionPool,
            'https': _PublicHTTPSConnectionPool,
        }

    def send(self, request, **kwargs):
        try:
            _parse_http_url(request.url)
        except ValueError as error:
            raise InvalidURL(str(error)) from error
        if select_proxy(request.url, kwargs.get('proxies') or {}):
            raise ProxyError('User-configured exports require a direct HTTP connection')
        response = super().send(request, **kwargs)
        if response.is_redirect:
            response.close()
            raise TooManyRedirects('User-configured exports do not follow redirects')
        return response

    def mount(self, session):
        session.mount('http://', self)
        session.mount('https://', self)
