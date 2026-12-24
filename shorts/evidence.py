"""Check that cited words appear in public HTML. Reviewers still assess claims."""

import ipaddress
import json
import re
import socket
import ssl
import time
import unicodedata
from concurrent.futures import Future
from html.parser import HTMLParser
from threading import Thread
from urllib.parse import urlsplit

import certifi
import urllib3

from .editorial import _domain, _text


_LIMIT = 4 * 1024 * 1024
_HIDDEN = {"script", "style", "head", "title", "template", "noscript", "svg", "canvas",
           "textarea", "iframe", "object", "audio", "video"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
         "param", "source", "track", "wbr"}
_CHALLENGE = re.compile(
    r"<title\b[^>]{0,256}>\s*(?:just a moment|access denied|security check|attention required|error \d+)"
    r"|verify you(?: are|'re) (?:a )?human|checking your browser|enable javascript and cookies"
    r"|checking if the site connection is secure"
    r"|id=[\"']challenge-form[\"']", re.IGNORECASE
)


class _Page(HTMLParser):
    """Static HTML only. Never execute page scripts or load embedded resources."""

    def __init__(self):
        super().__init__()
        self.blocks = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and (attrs.get("http-equiv") or "").lower() == "refresh":
            raise ValueError("Source page redirects")
        if tag in _VOID:
            return
        style = re.sub(r"\s+", "", (attrs.get("style") or "").lower())
        if (tag in _HIDDEN or "hidden" in attrs or (attrs.get("aria-hidden") or "").lower() == "true"
                or "display:none" in style or "visibility:hidden" in style or "visibility:collapse" in style
                or re.search(r"(?:^|;)opacity:0(?:\.0+)?(?:!important)?(?:;|$)", style)
                or (self.hidden and tag == self.hidden[-1])):
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()

    def handle_data(self, data):
        if not self.hidden:
            self.blocks.append(data)


def _words(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("’", "'").replace("−", "-")
    # Keep significant number punctuation, including negative signs and decimals.
    return " ".join(re.findall(r"[+-]?\d+(?:[.,]\d+)*%?|[^\W_]+(?:'[^\W_]+)*", normalized))


def _address(host: str) -> str:
    # getaddrinfo has no portable timeout. Limit the wait independently of TLS.
    answer = Future()

    def resolve():
        try:
            answer.set_result(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError as error:
            answer.set_exception(error)

    Thread(target=resolve, daemon=True).start()
    ips = [ipaddress.ip_address(info[4][0]) for info in answer.result(timeout=5)]
    # Some managed networks resolve public hostnames to synthetic addresses
    # in the benchmarking range. Still pin the IP and verify TLS for the host.
    if ips and all(ip in ipaddress.ip_network("198.18.0.0/15") for ip in ips):
        return str(ips[0])
    if not ips or any(not ip.is_global or ip.is_reserved or ip.is_multicast
                      or (ip.version == 6 and (ip.is_site_local or ip.sixtofour)) for ip in ips):
        raise ValueError("Source must resolve only to public internet addresses")
    return str(min(ips, key=lambda ip: ip.version))


def _fetch(url: str, *, abstract=False) -> str:
    _domain(url)
    parsed = urlsplit(url)
    host = parsed.hostname
    path = parsed.path or "/"
    if path.startswith("//"):
        raise ValueError("Ambiguous source path")
    if parsed.query:
        path += "?" + parsed.query
    # Pin the checked address, retaining the original hostname for TLS and Host.
    with urllib3.HTTPSConnectionPool(
        _address(host), server_hostname=host, assert_hostname=host,
        cert_reqs=ssl.CERT_REQUIRED, ca_certs=certifi.where(),
        timeout=urllib3.Timeout(connect=5, read=8, total=15),
    ) as pool:
        deadline = time.monotonic() + 20
        with pool.urlopen(
            "GET", path, redirect=False, retries=False, preload_content=False, decode_content=False,
            headers={"Host": host, "Accept": "application/json" if abstract else "text/html", "Accept-Encoding": "identity",
                     "User-Agent": "ShortsSourceCheck/1.0"},
        ) as response:
            headers = response.headers
            mime = headers.get("Content-Type", "").split(";")[0].strip().lower()
            types = {"application/json"} if abstract else {"text/html", "application/xhtml+xml"}
            if (response.status != 200 or mime not in types
                    or headers.get("Content-Encoding", "identity").lower() != "identity"
                    or "Refresh" in headers or "CF-Mitigated" in headers
                    or int(headers.get("Content-Length", 0)) > _LIMIT):
                raise ValueError("Expected a direct, accessible HTML source")
            body = bytearray()
            while chunk := response.read1(65536):
                body.extend(chunk)
                if len(body) > _LIMIT or time.monotonic() > deadline:
                    raise ValueError("Source exceeds size or time limit")
    return body.decode("utf-8", errors="replace")


def _source_text(url):
    """Read the indexed abstract of a PubMed citation by its exact article ID."""
    pmid = re.fullmatch(r"https://pubmed\.ncbi\.nlm\.nih\.gov/([0-9]+)/?", url)
    if not pmid:
        return _fetch(url)
    endpoint = ("https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
                f"query=EXT_ID:{pmid[1]}%20AND%20SRC:MED&resultType=core&format=json")
    data = json.loads(_fetch(endpoint, abstract=True))
    records = data["resultList"]["result"]
    if len(records) != 1 or records[0]["id"] != pmid[1] or records[0]["source"] != "MED":
        raise ValueError("No matching article")
    return records[0]["abstractText"]


def check_sources(sources: list[dict]) -> None:
    """Require a contiguous 8–24 word excerpt on every cited source page."""
    if not isinstance(sources, list) or not sources:
        raise ValueError("No source evidence supplied")
    for i, source in enumerate(sources, start=1):
        if not isinstance(source, dict):
            raise ValueError(f"Source {i} must be an object")
        url = _text(source.get("url"), "source.url", 2048)
        _text(source.get("publisher"), "source.publisher", 200)
        _text(source.get("title"), "source.title", 500)
        excerpt = source.get("excerpt")
        quote = _words(excerpt) if isinstance(excerpt, str) and len(excerpt) <= 800 else ""
        if not 8 <= len(quote.split()) <= 24:
            raise ValueError(f"Source {i} requires an 8–24 word excerpt")
        try:
            html = _source_text(url)
            page = _Page()
            page.feed(html)
            page.close()
        except (OSError, urllib3.exceptions.HTTPError, ValueError, KeyError, TypeError, AssertionError):
            raise ValueError(f"Source {i} could not be verified as a direct public HTML page") from None
        visible = " ".join(page.blocks)
        if _CHALLENGE.search(html) or _CHALLENGE.search(visible):
            raise ValueError(f"Source {i} returned a challenge page")
        if f" {quote} " not in f" {_words(visible)} ":
            raise ValueError(f"Source {i} excerpt is absent from visible page text")
