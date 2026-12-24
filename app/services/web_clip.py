"""Een gesleepte weblink omzetten naar titel + tekst van de pagina."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

MAX_BYTES = 1_000_000
MAX_REDIRECTS = 5
MAX_TEXT = 6000
_SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "aside", "form"}
_BLOCKS = {"p", "li", "h1", "h2", "h3", "blockquote"}


@dataclass
class Page:
    title: str = ""
    description: str = ""
    text: str = ""


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.meta: dict[str, str] = {}
        self.blocks: list[str] = []
        self._skip = 0
        self._in_title = False
        self._block: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            values = dict(attrs)
            key = (values.get("property") or values.get("name") or "").lower()
            if key and values.get("content"):
                self.meta.setdefault(key, values["content"])
        elif tag == "title" and not self.title:
            self._in_title = True
        elif tag in _SKIP:
            self._skip += 1
        elif tag in _BLOCKS:
            self._flush()
            self._block = []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in _SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCKS:
            self._flush()

    def handle_data(self, data):
        if self._in_title:
            self.title.append(data)
        elif not self._skip and self._block is not None:
            self._block.append(data)

    def _flush(self) -> None:
        if self._block is not None:
            line = _squash("".join(self._block))
            if line:
                self.blocks.append(line)
        self._block = None


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse_page(html: str) -> Page:
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    parser._flush()
    meta = parser.meta
    return Page(
        title=_squash(meta.get("og:title") or "".join(parser.title)),
        description=_squash(meta.get("description") or meta.get("og:description") or ""),
        text="\n".join(parser.blocks)[:MAX_TEXT],
    )


async def _require_public_host(url: str) -> None:
    """De server haalt de pagina zelf op; adressen op het eigen netwerk of de eigen
    machine worden daarom geweigerd (bij elke doorverwijzing opnieuw)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Alleen http(s)-links")
    infos = await asyncio.to_thread(socket.getaddrinfo, parts.hostname, parts.port or 80)
    if not all(ipaddress.ip_address(info[4][0].split("%")[0]).is_global for info in infos):
        raise ValueError("Adres op het eigen netwerk")


async def fetch_page(url: str) -> Page:
    """Geeft titel/omschrijving/tekst van een openbare HTML-pagina, of gooit een fout."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; LinkPreview/1.0)", "Accept": "text/html"}
    async with httpx.AsyncClient(timeout=10, headers=headers, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await _require_public_host(url)
            async with client.stream("GET", url) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                response.raise_for_status()
                if "html" not in response.headers.get("content-type", ""):
                    raise ValueError("Geen webpagina")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) >= MAX_BYTES:
                        break
                declared = response.charset_encoding
            if not declared:
                found = re.search(rb"charset=[\"']?([\w-]+)", bytes(body[:4000]))
                declared = found.group(1).decode() if found else "utf-8"
            try:
                return parse_page(body.decode(declared, errors="replace"))
            except LookupError:
                return parse_page(body.decode("utf-8", errors="replace"))
    raise ValueError("Te veel doorverwijzingen")
