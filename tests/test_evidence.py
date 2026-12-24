"""Source checks exercised without DNS or external HTTP requests."""

import io
import socket
import ssl
import unittest
from unittest.mock import patch

import urllib3

from shorts import evidence


QUOTE = "Blue particles scatter sunlight in the planet's dusty atmosphere."
SOURCE = {
    "title": "Where color comes from", "publisher": "Example Science",
    "url": "https://news.example.org/page?lang=en#heading", "excerpt": QUOTE,
}


def page(text=QUOTE, status=200, **headers):
    return urllib3.HTTPResponse(
        body=io.BytesIO(text.encode()), preload_content=False, decode_content=False,
        status=status, headers={"Content-Type": "text/html; charset=utf-8", **headers},
    )


def addresses(*values):
    return [(None, None, None, "", (value, 443)) for value in values]


class EvidenceTests(unittest.TestCase):
    def test_indexed_article_must_match_exact_id(self):
        import json
        url = "https://pubmed.ncbi.nlm.nih.gov/12345/"
        for code in ("12345", "99999"):
            body = json.dumps({"resultList": {"result": [
                {"id": code, "source": "MED", "abstractText": QUOTE}]}})
            self.get.return_value = page(body, **{"Content-Type": "application/json"})
            if code == "12345":
                evidence.check_sources([{**SOURCE, "url": url}])
            else:
                with self.assertRaises(ValueError):
                    evidence.check_sources([{**SOURCE, "url": url}])

    def setUp(self):
        self.dns = self.enterContext(patch.object(socket, "getaddrinfo"))
        self.dns.return_value = addresses("93.184.216.34")
        self.pool = self.enterContext(patch.object(urllib3, "HTTPSConnectionPool"))
        self.get = self.pool.return_value.__enter__.return_value.urlopen

    def test_pins_ip_and_preserves_tls_domain_while_normalizing_excerpt(self):
        self.get.return_value = page("<p>Blue <em>particles</em> scatter&nbsp;sunlight, in\n"
                                     "the planet’s dusty ATMOSPHERE!</p>")
        evidence.check_sources([SOURCE])
        self.dns.assert_called_once()
        self.assertEqual(self.pool.call_args.args, ("93.184.216.34",))
        tls = self.pool.call_args.kwargs
        self.assertEqual(tls["server_hostname"], "news.example.org")
        self.assertEqual(tls["assert_hostname"], "news.example.org")
        self.assertEqual(tls["cert_reqs"], ssl.CERT_REQUIRED)
        self.assertEqual(self.get.call_args.args, ("GET", "/page?lang=en"))
        options = self.get.call_args.kwargs
        self.assertFalse(options["redirect"])
        self.assertFalse(options["retries"])
        self.assertFalse(options["preload_content"])
        self.assertEqual(options["headers"]["Host"], "news.example.org")
        self.assertFalse({"Cookie", "Authorization", "Proxy-Authorization"} & options["headers"].keys())

    def test_checks_every_page_and_rejects_inexact_word_boundaries(self):
        self.get.side_effect = [page(), page("deep" + QUOTE)]
        with self.assertRaisesRegex(ValueError, "Source 2"):
            evidence.check_sources([SOURCE, {**SOURCE, "url": "https://www.example.net/"}])
        self.assertEqual(self.get.call_count, 2)

    def test_rejects_hidden_excerpts(self):
        for tag in ("head", "script", "template", "noscript", "style", "div hidden",
                    'div style="display: none;"', 'div style="opacity:0"', 'div aria-hidden="true"'):
            with self.subTest(tag=tag):
                self.get.return_value = page(f"<{tag}><span>{QUOTE}</span></{tag.split()[0]}>")
                with self.assertRaisesRegex(ValueError, "absent"):
                    evidence.check_sources([SOURCE])

    def test_rejects_bad_page_responses_even_when_excerpt_present(self):
        for response in [
            page(status=302, Location="https://example.com/"), page(status=403),
            page(**{"Content-Type": "application/pdf"}), page(**{"Content-Encoding": "gzip"}),
            page(**{"Content-Length": "9000000"}),
            page(**{"cf-mitigated": "challenge"}), page("<title>Just a moment...</title>" + QUOTE),
            page('<meta http-equiv="refresh" content="0">' + QUOTE), page("Verify you are human " + QUOTE),
        ]:
            self.get.return_value = response
            with self.assertRaises(ValueError):
                evidence.check_sources([SOURCE])

    def test_rejects_oversize_and_timeouts(self):
        with patch.object(evidence, "_LIMIT", 32):
            self.get.return_value = page()
            with self.assertRaises(ValueError):
                evidence.check_sources([SOURCE])
        self.get.side_effect = urllib3.exceptions.TimeoutError("network")
        with self.assertRaises(ValueError):
            evidence.check_sources([SOURCE])
        self.dns.side_effect = socket.gaierror("no address")
        with self.assertRaises(ValueError):
            evidence.check_sources([SOURCE])

    def test_rejects_mixed_private_and_public_dns(self):
        for bad in ("127.0.0.1", "10.0.0.2", "169.254.169.254", "::1", "::ffff:192.168.1.1",
                    "224.0.0.1", "fc00::1", "64:ff9b::a00:1"):
            with self.subTest(ip=bad):
                self.dns.return_value = addresses("93.184.216.34", bad)
                with self.assertRaises(ValueError):
                    evidence.check_sources([SOURCE])
        self.pool.assert_not_called()

    def test_rejects_unsafe_urls_and_invalid_evidence_locally(self):
        for url in ("http://example.org", "https://user:pass@example.org/", "https://localhost/",
                    "https://example.org:8443/", "https://127.0.0.1/", "https://example.org//test"):
            with self.assertRaises(ValueError):
                evidence.check_sources([{**SOURCE, "url": url}])
        for excerpt in (None, 5, "", "word " * 7, "word " * 25, "- " * 8):
            with self.assertRaises(ValueError):
                evidence.check_sources([{**SOURCE, "excerpt": excerpt}])
        self.dns.assert_not_called()
