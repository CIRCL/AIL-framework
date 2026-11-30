import socket
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from requests import Request, Response, Session
from requests.adapters import HTTPAdapter
from requests.exceptions import ConnectionError, InvalidURL, ProxyError, TooManyRedirects

sys.path.append(str(Path(__file__).resolve().parents[1] / 'bin'))

from lib.outbound_http import ExportHTTPAdapter, find_private_misp_endpoint, is_public_http_url, load_private_misp_endpoints


def dns_record(address, port=443):
    family = socket.AF_INET6 if ':' in address else socket.AF_INET
    socket_address = (address, port, 0, 0) if family == socket.AF_INET6 else (address, port)
    return family, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', socket_address


@pytest.mark.parametrize('url', (
    'file:///var/tmp/example',
    'ftp://export.example/',
    'https://user@export.example/',
    'https://export.example:wrong/',
    'https://[broken/',
))
def test_rejects_invalid_url_without_dns(url):
    with patch('lib.outbound_http.socket.getaddrinfo') as resolve:
        assert not is_public_http_url(url)
        resolve.assert_not_called()


@pytest.mark.parametrize('address', ('127.0.0.1', '10.0.0.1', '169.254.1.1', '::1', '::ffff:10.0.0.1', '224.0.0.1'))
def test_rejects_dns_answers_containing_a_non_public_address(address):
    answers = [dns_record('1.1.1.1'), dns_record(address)]
    with patch('lib.outbound_http.socket.getaddrinfo', return_value=answers):
        assert not is_public_http_url('https://export.example/')


def test_rejects_unresolvable_host():
    with patch('lib.outbound_http.socket.getaddrinfo', side_effect=socket.gaierror):
        assert not is_public_http_url('https://export.example/')


@pytest.mark.parametrize('scheme', ('http', 'https'))
def test_rechecks_stored_destination_before_opening_a_socket(scheme):
    with Session() as session:
        session.trust_env = False
        ExportHTTPAdapter().mount(session)
        url = f'{scheme}://export.example/'
        with patch('lib.outbound_http.socket.getaddrinfo', side_effect=[
            [dns_record('1.1.1.1')], [dns_record('10.0.0.1')],
        ]), patch('lib.outbound_http.create_connection') as connect:
            assert is_public_http_url(url)
            with pytest.raises(ConnectionError):
                session.get(url, timeout=1)
            connect.assert_not_called()


@pytest.mark.parametrize('scheme', ('http', 'https'))
def test_connects_to_the_checked_address_and_preserves_the_hostname(scheme):
    adapter = ExportHTTPAdapter()
    pool = adapter.poolmanager.connection_from_url(f'{scheme}://export.example:8443/')
    connection = pool.ConnectionCls(pool.host, pool.port, timeout=1)
    with patch('lib.outbound_http.socket.getaddrinfo', return_value=[dns_record('1.1.1.1')]) as resolve:
        with patch('lib.outbound_http.create_connection') as connect:
            assert connection._new_conn() is connect.return_value
            assert connect.call_args.args[0] == ('1.1.1.1', 8443)
    resolve.assert_called_once_with('export.example', 8443, type=socket.SOCK_STREAM)
    assert connection.host == 'export.example'


def test_adapter_blocks_redirects_before_requests_can_follow_them():
    response = Response()
    response.status_code = 307
    response.headers['Location'] = 'https://redirect.example/'
    response.raw = Mock()
    with Session() as session:
        session.trust_env = False
        ExportHTTPAdapter().mount(session)
        with patch.object(HTTPAdapter, 'send', return_value=response) as send:
            with pytest.raises(TooManyRedirects):
                session.post('https://export.example/', json={'event': 'test'})
    send.assert_called_once()
    response.raw.close.assert_called_once()


def test_adapter_rejects_unvalidated_proxy_connections():
    adapter = ExportHTTPAdapter()
    request = Request('GET', 'https://export.example/').prepare()
    with patch.object(HTTPAdapter, 'send') as send:
        with pytest.raises(ProxyError):
            adapter.send(request, proxies={'https': 'http://proxy.example/'})
    send.assert_not_called()


@pytest.mark.parametrize(('setting', 'url', 'address'), (
    ('https://10.0.0.3/', 'https://10.0.0.3', '10.0.0.3'),
    ('https://misp.internal/misp 192.168.1.20', 'https://misp.internal:443/misp/', '192.168.1.20'),
    ('http://[fd00::1]:8080/', 'http://[fd00::1]:8080', 'fd00::1'),
    ('http://127.0.0.1:8080/', 'http://127.0.0.1:8080', '127.0.0.1'),
))
def test_private_endpoint_matches_operator_configuration(setting, url, address):
    endpoint = find_private_misp_endpoint(url, load_private_misp_endpoints(setting))
    assert endpoint.address == address
    assert endpoint.url.endswith('/')


@pytest.mark.parametrize('setting', (
    'https://misp.internal/',
    'https://misp.internal/ 10.0.0.0/8',
    'https://misp.internal/ 169.254.1.1',
    'https://10.0.0.2/ 10.0.0.3',
))
def test_rejects_private_entries_without_a_valid_explicit_address(setting):
    assert not load_private_misp_endpoints(setting)


@pytest.mark.parametrize('url', (
    'http://misp.internal/misp/',
    'https://misp.internal:8443/misp/',
    'https://other.internal/misp/',
    'https://misp.internal/other/',
))
def test_private_endpoint_does_not_approve_another_base_url(url):
    endpoints = load_private_misp_endpoints('https://misp.internal/misp/ 10.0.0.3')
    assert find_private_misp_endpoint(url, endpoints) is None


@pytest.mark.parametrize('scheme', ('http', 'https'))
def test_private_connection_uses_operator_pin(scheme):
    base_url = f'{scheme}://misp.internal:8443/misp/'
    endpoints = load_private_misp_endpoints(f'{base_url} 10.0.0.3')
    endpoint = find_private_misp_endpoint(base_url, endpoints)
    with Session() as session:
        session.trust_env = False
        ExportHTTPAdapter(endpoint).mount(session)
        with patch('lib.outbound_http.socket.getaddrinfo') as resolve, patch('lib.outbound_http.create_connection', side_effect=OSError) as connect:
            with pytest.raises(ConnectionError):
                session.get(f'{base_url}servers/getVersion', timeout=1)
    resolve.assert_not_called()
    assert connect.call_args.args[0] == ('10.0.0.3', 8443)


@pytest.mark.parametrize('url', (
    'http://misp.internal/misp/servers/getVersion',
    'https://misp.internal:8443/misp/servers/getVersion',
    'https://other.internal/misp/servers/getVersion',
    'https://misp.internal/misp-other/servers/getVersion',
))
def test_pinned_adapter_rejects_requests_outside_the_approved_base_url(url):
    base_url = 'https://misp.internal/misp/'
    endpoints = load_private_misp_endpoints(f'{base_url} 10.0.0.3')
    adapter = ExportHTTPAdapter(find_private_misp_endpoint(base_url, endpoints))
    with patch.object(HTTPAdapter, 'send') as send:
        with pytest.raises(InvalidURL):
            adapter.send(Request('GET', url).prepare())
    send.assert_not_called()


def test_export_leaves_configured_authorization_header_in_place():
    with Session() as session:
        ExportHTTPAdapter().mount(session)
        with patch('requests.sessions.get_netrc_auth') as netrc:
            request = session.prepare_request(Request('GET', 'https://export.example/', headers={'Authorization': 'test'}))
    netrc.assert_not_called()
    assert request.headers['Authorization'] == 'test'
