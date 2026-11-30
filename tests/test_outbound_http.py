import socket
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from requests import Request, Response, Session
from requests.adapters import HTTPAdapter
from requests.exceptions import ConnectionError, ProxyError, TooManyRedirects

sys.path.append(str(Path(__file__).resolve().parents[1] / 'bin'))

from lib.outbound_http import PublicHTTPAdapter, is_public_http_url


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
        PublicHTTPAdapter().mount(session)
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
    adapter = PublicHTTPAdapter()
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
        PublicHTTPAdapter().mount(session)
        with patch.object(HTTPAdapter, 'send', return_value=response) as send:
            with pytest.raises(TooManyRedirects):
                session.post('https://export.example/', json={'event': 'test'})
    send.assert_called_once()
    response.raw.close.assert_called_once()


def test_adapter_rejects_unvalidated_proxy_connections():
    adapter = PublicHTTPAdapter()
    request = Request('GET', 'https://export.example/').prepare()
    with patch.object(HTTPAdapter, 'send') as send:
        with pytest.raises(ProxyError):
            adapter.send(request, proxies={'https': 'http://proxy.example/'})
    send.assert_not_called()
