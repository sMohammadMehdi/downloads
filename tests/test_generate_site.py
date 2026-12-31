import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from generate_site import build, safe_asset_url


class GenerateSiteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.releases = self.root / "releases.json"
        self.output = self.root / "site"

    def tearDown(self):
        self.temp.cleanup()

    def write_releases(self, data):
        self.releases.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def test_builds_app_page_sitemap_and_atom_feed(self):
        self.write_releases([
            {
                "tag_name": "Voice-v1.2.0",
                "name": "Voice 1.2",
                "body": "نسخه جدید",
                "published_at": "2026-12-30T12:00:00Z",
                "assets": [{
                    "name": "voice.apk",
                    "browser_download_url": "https://github.com/example/app/releases/download/v1/voice.apk",
                    "size": 123,
                    "download_count": 9,
                    "digest": "sha256:abc"
                }]
            },
            {
                "tag_name": "Voice-v1.1.0",
                "name": "Voice 1.1",
                "body": "",
                "published_at": "2026-12-20T12:00:00Z",
                "assets": []
            },
            {
                "tag_name": "Other-v2.0",
                "name": "Other",
                "published_at": "2026-12-29T12:00:00Z",
                "assets": []
            }
        ])
        result = build(self.releases, self.output, "https://example.test/downloads/", "https://github.com/example/downloads")

        self.assertEqual(result["apps"], 2)
        self.assertTrue((self.output / "apps" / "voice" / "index.html").exists())
        self.assertTrue((self.output / "apps" / "other" / "index.html").exists())
        self.assertTrue((self.output / "sitemap.xml").exists())
        self.assertTrue((self.output / "atom.xml").exists())

        page = (self.output / "apps" / "voice" / "index.html").read_text(encoding="utf-8")
        self.assertIn("SoftwareApplication", page)
        self.assertIn("نسخه جدید", page)
        self.assertIn("voice.apk", page)
        self.assertIn("نسخه‌های پیشین", page)

        sitemap = ET.parse(self.output / "sitemap.xml")
        self.assertEqual(len(sitemap.getroot()), 3)
        feed = ET.parse(self.output / "atom.xml")
        self.assertEqual(len(list(feed.getroot())), 7)

    def test_untrusted_release_text_is_escaped_in_html_and_jsonld(self):
        payload = '<img src=x onerror=alert(1)>& "quote"'
        self.write_releases([{
            "tag_name": "Unsafe-v1",
            "name": payload,
            "body": payload,
            "published_at": "2026-12-30T12:00:00Z",
            "assets": [{
                "name": payload + ".apk",
                "browser_download_url": "https://github.com/example/app/releases/download/v1/app.apk"
            }]
        }])
        build(self.releases, self.output, "https://example.test/", "https://github.com/example/app")
        page = (self.output / "apps" / "unsafe" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<img", page)
        self.assertIn("&lt;img", page)
        self.assertIn("\\u003cimg", page)

    def test_rejects_non_github_or_non_https_asset_urls(self):
        self.assertIsNone(safe_asset_url("http://github.com/example/file.apk"))
        self.assertIsNone(safe_asset_url("https://evil.example/file.apk"))
        self.assertIsNone(safe_asset_url("https://github.com.evil.example/file.apk"))
        self.assertIsNone(safe_asset_url("https://github.com:444/example/file.apk"))
        self.assertIsNone(safe_asset_url("https://user@github.com/example/file.apk"))
        self.assertIsNone(safe_asset_url("javascript:alert(1)"))
        self.assertEqual(
            safe_asset_url("https://github.com/example/app/releases/download/v1/app.apk"),
            "https://github.com/example/app/releases/download/v1/app.apk"
        )

    def test_empty_and_malformed_release_collections(self):
        self.write_releases([])
        result = build(self.releases, self.output, "https://example.test/", "https://github.com/example/app")
        self.assertEqual(result["apps"], 0)
        self.assertTrue((self.output / "sitemap.xml").exists())
        self.assertTrue((self.output / "atom.xml").exists())

        self.write_releases({"not": "an array"})
        with self.assertRaises(ValueError):
            build(self.releases, self.output, "https://example.test/", "https://github.com/example/app")

    def test_ignores_drafts_missing_tags_and_source_archives(self):
        self.write_releases([
            {"tag_name": "Draft-v1", "draft": True, "assets": []},
            {"name": "Missing tag", "assets": []},
            {
                "tag_name": "App-v1",
                "name": "App",
                "assets": [
                    {"name": "Source code (zip)", "browser_download_url": "https://github.com/example/app/archive/refs/tags/v1.zip"},
                    {"name": "app.apk", "browser_download_url": "https://github.com/example/app/releases/download/v1/app.apk"}
                ]
            }
        ])
        build(self.releases, self.output, "https://example.test/", "https://github.com/example/app")
        page = (self.output / "apps" / "app" / "index.html").read_text(encoding="utf-8")
        self.assertIn("app.apk", page)
        self.assertNotIn("Source code", page)


if __name__ == "__main__":
    unittest.main()
