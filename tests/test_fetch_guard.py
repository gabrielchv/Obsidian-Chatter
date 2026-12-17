"""The outbound guard for `fetch_page`.

`fetch_page` takes a URL from the model (steerable by a prompt injection on any
page it reads) and fetches it from inside the container. It must not reach the
metadata service or loopback, and must not read an unbounded body.
"""
import socket

import pytest

from chatter.web.guard import UnsafeUrlError, validate_url


def test_refuses_non_http_schemes():
    for url in ("file:///etc/passwd", "ftp://example.com/x", "gopher://x"):
        with pytest.raises(UnsafeUrlError):
            validate_url(url)


def test_refuses_a_loopback_literal():
    with pytest.raises(UnsafeUrlError):
        validate_url("http://127.0.0.1:8080/health")


def test_refuses_the_metadata_address():
    with pytest.raises(UnsafeUrlError):
        validate_url("http://169.254.169.254/latest/meta-data/")


def test_refuses_a_private_literal():
    with pytest.raises(UnsafeUrlError):
        validate_url("http://10.0.0.5/")


def test_allows_a_public_literal():
    assert validate_url("http://93.184.216.34/") == "http://93.184.216.34/"


def test_refuses_a_hostname_that_resolves_to_loopback():
    def resolver(host, port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))]

    with pytest.raises(UnsafeUrlError):
        validate_url("http://rebind.example/", resolver)


def test_allows_a_hostname_that_resolves_to_a_public_address():
    def resolver(host, port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    assert validate_url("https://example.com/", resolver) == "https://example.com/"


def test_fetch_page_refuses_loopback_without_making_a_request():
    from chatter.web.fetch import fetch_page

    result = fetch_page("http://127.0.0.1:8080/health")
    assert "error" in result
