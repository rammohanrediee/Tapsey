"""Bounded HTTPS fetch for user-provided public job pages."""

import http.client
import ipaddress
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import urlsplit

MAX_JOB_BYTES = 1_000_000


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "nav", "footer"}:
            self.hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "nav", "footer"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def _fetch(url: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Use a public HTTPS job URL")
    host = parsed.hostname
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses or any(
            not ipaddress.ip_address(address[4][0]).is_global for address in addresses
        ):
            raise ValueError("Job URL must resolve to a public address")
        address = str(addresses[0][4][0])
        connection = http.client.HTTPSConnection(host, timeout=8)
        raw_socket = socket.create_connection((address, 443), timeout=8)
        connection.sock = ssl.create_default_context().wrap_socket(raw_socket, server_hostname=host)
        try:
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            connection.request(
                "GET",
                path,
                headers={"Accept": "text/html, text/plain", "User-Agent": "Tapsey/1.0"},
            )
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError("Job page is unavailable; paste its description")
            media_type = response.getheader("Content-Type", "").split(";", 1)[0].lower()
            if media_type not in {"text/html", "text/plain"}:
                raise ValueError("Job page is not readable text; paste its description")
            body = response.read(MAX_JOB_BYTES + 1)
            if len(body) > MAX_JOB_BYTES:
                raise ValueError("Job page is too large; paste its description")
        finally:
            connection.close()
    except (OSError, ssl.SSLError, http.client.HTTPException) as error:
        raise ValueError("Job page is unavailable; paste its description") from error
    content = body.decode("utf-8", errors="replace")
    if media_type == "text/html":
        parser = _Text()
        parser.feed(content)
        content = "\n".join(parser.parts)
    return content[:50_000].strip()
