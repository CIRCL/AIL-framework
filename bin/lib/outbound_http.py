"""Transport for HTTP destinations configured by AIL users."""

import logging
import socket
from dataclasses import dataclass
from functools import partial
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
PRIVATE_MISP_NETWORKS = tuple(ip_network(network) for network in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', 'fc00::/7',
))
logger = logging.getLogger(__name__)


class ExportDestinationError(NewConnectionError):
    pass


def _parse_http_url(url):
    if not isinstance(url, str) or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError('Invalid HTTP URL')
    parsed = urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None:
        raise ValueError('An HTTP(S) URL without user information is required')
    if '%' in parsed.hostname or '\\' in parsed.netloc or parsed.port == 0:
        raise ValueError('Invalid HTTP host or port')
    return parsed


def _normalize_http_url(url):
    _parse_http_url(url)
    return _parse_http_url(Request('GET', url).prepare().url)


def _origin(parsed):
    default_port = 443 if parsed.scheme == 'https' else 80
    return parsed.scheme, parsed.hostname, parsed.port or default_port


def _misp_base_url(url):
    parsed = _normalize_http_url(url)
    if parsed.query or parsed.fragment:
        raise ValueError('MISP base URLs cannot contain queries or fragments')
    return parsed._replace(path=parsed.path.rstrip('/') + '/')


@dataclass(frozen=True)
class PinnedMISPEndpoint:
    url: str
    address: str


def load_private_misp_endpoints(value):
    """Read one approved MISP base URL and optional numeric address per line."""
    endpoints = {}
    for line_number, line in enumerate(value.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            url, *addresses = line.split()
            parsed = _misp_base_url(url)
            address_text = addresses[0] if addresses else parsed.hostname
            if len(addresses) > 1 or '%' in address_text:
                raise ValueError('Expected a single numeric address')
            address = ip_address(address_text)
            if not (address.is_loopback or any(address in network for network in PRIVATE_MISP_NETWORKS)):
                raise ValueError('Expected a private MISP address')
            try:
                literal_host = ip_address(parsed.hostname)
            except ValueError:
                literal_host = None
            if literal_host is not None and literal_host != address:
                raise ValueError('The URL and configured address differ')
            endpoints[(*_origin(parsed), parsed.path)] = PinnedMISPEndpoint(parsed.geturl(), str(address))
        except (ValueError, RequestException):
            logger.warning('Ignoring invalid private MISP endpoint on entry line %s', line_number)
    return endpoints


def find_private_misp_endpoint(url, endpoints):
    if not endpoints:
        return None
    try:
        parsed = _misp_base_url(url)
    except (ValueError, RequestException):
        return None
    return endpoints.get((*_origin(parsed), parsed.path))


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
        parsed = _normalize_http_url(url)
        _resolve_public_addresses(parsed.hostname, parsed.port)
    except (OSError, ValueError, RequestException):
        return False
    return True


class _ExportConnection:
    def __init__(self, *args, pinned_address=None, **kwargs):
        self.pinned_address = pinned_address
        super().__init__(*args, **kwargs)

    def _new_conn(self):
        # Keep the original host for HTTP and TLS. Connect only to a numeric
        # address from the validated DNS results or the operator's MISP pin.
        try:
            addresses = (self.pinned_address,) if self.pinned_address else _resolve_public_addresses(self._dns_host, self.port)
        except (OSError, ValueError) as error:
            raise ExportDestinationError(self, 'Unable to resolve a public HTTP destination') from error

        for address in addresses:
            try:
                return create_connection((str(address), self.port), self.timeout, source_address=self.source_address,
                                         socket_options=self.socket_options)
            except OSError as error:
                last_error = error

        if isinstance(last_error, TimeoutError):
            raise ConnectTimeoutError(self, 'Export HTTP connection timed out') from last_error
        raise NewConnectionError(self, 'Unable to connect to export HTTP destination') from last_error


class _ExportHTTPConnection(_ExportConnection, HTTPConnection):
    pass


class _ExportHTTPSConnection(_ExportConnection, HTTPSConnection):
    pass


class _ExportHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _ExportHTTPConnection


class _ExportHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _ExportHTTPSConnection


class ExportHTTPAdapter(HTTPAdapter):
    """Connect to public addresses or the operator-pinned MISP endpoint."""

    def __init__(self, private_misp=None):
        self.private_misp_url = urlsplit(private_misp.url) if private_misp else None
        self.pinned_address = private_misp.address if private_misp else None
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            'http': partial(_ExportHTTPConnectionPool, pinned_address=self.pinned_address),
            'https': partial(_ExportHTTPSConnectionPool, pinned_address=self.pinned_address),
        }

    def send(self, request, **kwargs):
        try:
            parsed = _parse_http_url(request.url)
        except ValueError as error:
            raise InvalidURL(str(error)) from error
        approved = self.private_misp_url
        if approved and (_origin(parsed) != _origin(approved) or not parsed.path.startswith(approved.path)):
            raise InvalidURL('Request is outside the approved MISP base URL')
        if select_proxy(request.url, kwargs.get('proxies') or {}):
            raise ProxyError('User-configured exports require a direct HTTP connection')
        response = super().send(request, **kwargs)
        if response.is_redirect:
            response.close()
            raise TooManyRedirects('User-configured exports do not follow redirects')
        return response

    def mount(self, session):
        # Keep requests from applying the server account's netrc credentials.
        session.auth = lambda request: request
        session.mount('http://', self)
        session.mount('https://', self)
