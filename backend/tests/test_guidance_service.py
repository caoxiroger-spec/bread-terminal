"""Offline regression tests for official IR navigation (no financial estimates)."""
import unittest
from urllib.parse import parse_qs, urlparse

from app.services.guidance_service import get_guidance


def items(payload):
    return [item for section in payload["sections"] for item in section["items"]]


def official(payload):
    return [item for item in items(payload) if urlparse(item["url"]).hostname != "www.youtube.com"]


class GuidanceResourcesTests(unittest.TestCase):
    def test_alphabet_share_classes_have_identical_official_resources(self):
        expected = {
            "https://abc.xyz/investor/events/",
            "https://abc.xyz/investor/earnings/",
        }
        goog = official(get_guidance("GOOG", "Alphabet"))
        googl = official(get_guidance("GOOGL", "Alphabet"))
        self.assertEqual(goog, googl)
        self.assertEqual({item["url"] for item in goog}, expected)

    def test_share_class_identity_and_search_query_are_preserved(self):
        for ticker in ("GOOG", "GOOGL", "goog", "googl"):
            with self.subTest(ticker=ticker):
                payload = get_guidance(ticker, "Alphabet")
                self.assertEqual(payload["ticker"], ticker.upper())
                self.assertEqual(payload["company_name"], "Alphabet")
                searches = [i for i in items(payload) if "youtube.com" in i["url"]]
                self.assertEqual(len(searches), 2)
                query = parse_qs(urlparse(searches[0]["url"]).query)["search_query"][0]
                self.assertIn(f"Alphabet {ticker.upper()} earnings call webcast", query)
                self.assertEqual(len(official(payload)), 2)

    def test_other_companies_keep_their_own_resources(self):
        expected = {
            "NVDA": "https://investor.nvidia.com/financial-info/quarterly-results/default.aspx",
            "AAPL": "https://investor.apple.com/investor-relations/earnings/default.aspx",
            "MSFT": "https://www.microsoft.com/en-us/investor/",
        }
        for ticker, results_url in expected.items():
            with self.subTest(ticker=ticker):
                links = {i["url"] for i in official(get_guidance(ticker, "Alphabet"))}
                self.assertIn(results_url, links)
                self.assertFalse(any("abc.xyz" in url for url in links))

    def test_unknown_or_unconfigured_share_classes_do_not_inherit_alphabet(self):
        for ticker in ("UNKNOWN", "GOOGX", "GOOGLX", "BRK.A", "BRK.B"):
            with self.subTest(ticker=ticker):
                payload = get_guidance(ticker, "Alphabet")
                self.assertEqual(official(payload), [])
                self.assertEqual(len(items(payload)), 2)

    def test_links_remain_navigation_without_guidance_numbers(self):
        for ticker in ("GOOG", "GOOGL"):
            with self.subTest(ticker=ticker):
                payload = get_guidance(ticker)
                self.assertEqual(payload["source"], "curated_ir_links")
                self.assertIs(payload["is_demo"], False)
                self.assertIn("不展示伪造的指引数字", payload["note"])
                for item in items(payload):
                    self.assertEqual(set(item), {"title", "url", "kind", "date"})
                    self.assertEqual(item["date"], "")

    def test_response_mutation_cannot_contaminate_other_share_class(self):
        payload = get_guidance("GOOG")
        official(payload)[0]["url"] = "https://example.com/"
        self.assertEqual(official(get_guidance("GOOGL"))[0]["url"],
                         "https://abc.xyz/investor/earnings/")


if __name__ == "__main__":
    unittest.main()
