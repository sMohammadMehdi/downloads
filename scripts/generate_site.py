#!/usr/bin/env python3
"""Build static app landing pages, sitemap.xml and an Atom feed from releases.json.

Uses only the Python standard library. All release-provided text is treated as
untrusted input and escaped for its output context.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse


ATOM_NS = "http://www.w3.org/2005/Atom"
ET.register_namespace("", ATOM_NS)
DEFAULT_OWNER = "sMohammadMehdi"
DEFAULT_REPOSITORY = "downloads"


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def parse_date(value: object) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)
    except ValueError:
        return None


def iso_date(value: dt.datetime | None) -> str:
    return (value or utc_now()).isoformat(timespec="seconds").replace("+00:00", "Z")


def safe_asset_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.hostname != "github.com" or port not in (None, 443):
        return None
    if parsed.username or parsed.password or not parsed.path.startswith("/"):
        return None
    return value


def app_key(tag_name: str) -> str:
    match = re.match(r"^(.+)-v\d[\w.+-]*$", tag_name, re.IGNORECASE)
    return match.group(1) if match else tag_name


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    if slug:
        return slug[:64].rstrip("-")
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return "app-" + digest


def visible_assets(release: dict) -> list[dict]:
    assets = release.get("assets", [])
    if not isinstance(assets, list):
        return []
    result = []
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name")
        url = safe_asset_url(asset.get("browser_download_url"))
        if not isinstance(name, str) or not name.strip() or not url:
            continue
        if name.lower().startswith("source code ("):
            continue
        result.append({
            "name": name,
            "url": url,
            "size": asset.get("size") if isinstance(asset.get("size"), int) else None,
            "downloads": asset.get("download_count") if isinstance(asset.get("download_count"), int) else None,
            "digest": asset.get("digest") if isinstance(asset.get("digest"), str) else None,
        })
    return result


def group_releases(releases: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag = release.get("tag_name")
        if not isinstance(tag, str) or not tag.strip():
            continue
        key = app_key(tag.strip())
        groups.setdefault(key, []).append(release)

    apps = []
    used_slugs: set[str] = set()
    for key, items in groups.items():
        items.sort(
            key=lambda item: parse_date(item.get("published_at")) or dt.datetime.min.replace(tzinfo=dt.timezone.utc),
            reverse=True,
        )
        latest = items[0]
        title = latest.get("name") if isinstance(latest.get("name"), str) and latest.get("name").strip() else key
        slug = slugify(key)
        if slug in used_slugs:
            slug = slug + "-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]
        used_slugs.add(slug)
        apps.append({
            "key": key,
            "slug": slug,
            "title": title,
            "latest": latest,
            "releases": items,
        })
    apps.sort(key=lambda app: (parse_date(app["latest"].get("published_at")) or dt.datetime.min.replace(tzinfo=dt.timezone.utc)), reverse=True)
    return apps


def html_page(app: dict, canonical: str, repository_url: str) -> str:
    latest = app["latest"]
    title = app["title"]
    description_raw = latest.get("body") if isinstance(latest.get("body"), str) else ""
    description = description_raw.strip() or f"دانلود {title}؛ فایل‌ها و نسخه‌های منتشرشده."
    assets = visible_assets(latest)
    tag = latest.get("tag_name", "")
    published = parse_date(latest.get("published_at"))
    published_text = iso_date(published)
    version = tag
    operating_systems = []
    for asset in assets:
        suffix = Path(asset["name"]).suffix.lower()
        if suffix in {".exe", ".msi"}:
            operating_systems.append("Windows")
        elif suffix == ".apk":
            operating_systems.append("Android")
        elif suffix in {".dmg", ".pkg"}:
            operating_systems.append("macOS")
        elif suffix in {".appimage", ".deb"}:
            operating_systems.append("Linux")
    operating_systems = sorted(set(operating_systems))
    download_links = "\n".join(
        '<li><a href="{url}" rel="nofollow noopener">{name}</a>{meta}</li>'.format(
            url=html.escape(asset["url"], quote=True),
            name=html.escape(asset["name"]),
            meta=(" — " + html.escape(str(asset["size"])) + " bytes") if asset["size"] is not None else "",
        )
        for asset in assets
    ) or "<li>برای این نسخه فایلی ثبت نشده است.</li>"

    software = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": title,
        "description": description,
        "applicationCategory": "UtilitiesApplication",
        "operatingSystem": ", ".join(operating_systems) if operating_systems else "Any",
        "softwareVersion": version,
        "datePublished": published_text,
        "url": canonical,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
    }
    if assets:
        software["downloadUrl"] = [asset["url"] for asset in assets]
    json_ld = json.dumps(software, ensure_ascii=False, separators=(",", ":"))
    json_ld = json_ld.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")

    older = app["releases"][1:]
    older_html = ""
    if older:
        entries = []
        for release in older:
            old_tag = release.get("tag_name", "")
            old_name = release.get("name") if isinstance(release.get("name"), str) else old_tag
            entries.append("<li>{} — {}</li>".format(html.escape(str(old_name)), html.escape(str(old_tag))))
        older_html = "<h2>نسخه‌های پیشین</h2><ul>" + "".join(entries) + "</ul>"

    return """<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} | دانلود رایگان</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website">
<meta property="og:title" content="{title} | دانلود رایگان">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{canonical}">
<script type="application/ld+json">{json_ld}</script>
<style>
:root{{color-scheme:dark;--bg:#10151d;--panel:#192230;--ink:#f1f5f9;--muted:#a9b5c5;--accent:#70d6b3}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.9 system-ui,"Segoe UI",Tahoma,sans-serif}}
main{{width:min(760px,calc(100% - 32px));margin:8vh auto;padding:clamp(22px,5vw,44px);background:var(--panel);border:1px solid #344255;border-radius:24px}}
a{{color:var(--accent);overflow-wrap:anywhere}}h1{{line-height:1.4;margin-top:0}}.muted{{color:var(--muted)}}li{{margin:.55em 0}}footer{{margin-top:32px;color:var(--muted);font-size:.85rem}}
</style>
</head>
<body><main>
<p class="muted">نسخه منتشرشده: {version} · {published}</p>
<h1>{title}</h1>
<p>{description}</p>
<h2>فایل‌های دانلود</h2>
<ul>{download_links}</ul>
{older_html}
<footer><a href="{repository_url}/releases">همه نسخه‌ها در GitHub</a></footer>
</main></body></html>
""".format(
        title=html.escape(str(title)),
        description=html.escape(str(description)),
        canonical=html.escape(canonical, quote=True),
        json_ld=json_ld,
        version=html.escape(str(version)),
        published=html.escape(published_text),
        download_links=download_links,
        older_html=older_html,
        repository_url=html.escape(repository_url, quote=True),
    )


def build(releases_path: Path, output_dir: Path, base_url: str, repository_url: str) -> dict:
    raw = json.loads(releases_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("releases.json must contain a JSON array")

    base_url = base_url.rstrip("/") + "/"
    output_dir.mkdir(parents=True, exist_ok=True)
    apps = group_releases(raw)
    urls = [base_url]
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    root_url = ET.SubElement(sitemap, "url")
    ET.SubElement(root_url, "loc").text = base_url

    feed = ET.Element(f"{{{ATOM_NS}}}feed")
    ET.SubElement(feed, f"{{{ATOM_NS}}}id").text = base_url
    ET.SubElement(feed, f"{{{ATOM_NS}}}title").text = "به‌روزرسانی برنامه‌ها"
    ET.SubElement(feed, f"{{{ATOM_NS}}}updated").text = iso_date(max(
        (parse_date(app["latest"].get("published_at")) for app in apps if parse_date(app["latest"].get("published_at"))),
        default=utc_now(),
    ))
    ET.SubElement(feed, f"{{{ATOM_NS}}}link", {"href": base_url, "rel": "self", "type": "application/atom+xml"})
    ET.SubElement(feed, f"{{{ATOM_NS}}}link", {"href": base_url, "rel": "alternate", "type": "text/html"})

    for app in apps:
        canonical = base_url + "apps/" + app["slug"] + "/"
        app_dir = output_dir / "apps" / app["slug"]
        app_dir.mkdir(parents=True, exist_ok=True)
        (app_dir / "index.html").write_text(html_page(app, canonical, repository_url), encoding="utf-8")
        urls.append(canonical)

        entry = ET.SubElement(feed, f"{{{ATOM_NS}}}entry")
        ET.SubElement(entry, f"{{{ATOM_NS}}}id").text = canonical + app["latest"].get("tag_name", "")
        ET.SubElement(entry, f"{{{ATOM_NS}}}title").text = str(app["title"])
        published = parse_date(app["latest"].get("published_at")) or utc_now()
        ET.SubElement(entry, f"{{{ATOM_NS}}}updated").text = iso_date(published)
        ET.SubElement(entry, f"{{{ATOM_NS}}}link", {"href": canonical, "rel": "alternate"})
        summary = app["latest"].get("body") if isinstance(app["latest"].get("body"), str) else ""
        ET.SubElement(entry, f"{{{ATOM_NS}}}summary", {"type": "text"}).text = summary

        sitemap_url = ET.SubElement(sitemap, "url")
        ET.SubElement(sitemap_url, "loc").text = canonical
        ET.SubElement(sitemap_url, "lastmod").text = iso_date(parse_date(app["latest"].get("published_at")))

    (output_dir / "sitemap.xml").write_bytes(ET.tostring(sitemap, encoding="utf-8", xml_declaration=True))
    (output_dir / "atom.xml").write_bytes(ET.tostring(feed, encoding="utf-8", xml_declaration=True))
    return {"apps": len(apps), "urls": urls}


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("Usage: generate_site.py releases.json output_dir", file=sys.stderr)
        return 2
    repository = os.environ.get("GITHUB_REPOSITORY", f"{DEFAULT_OWNER}/{DEFAULT_REPOSITORY}")
    owner, _, name = repository.partition("/")
    repository_url = f"https://github.com/{owner}/{name}"
    base_url = os.environ.get("SITE_BASE_URL", f"https://{owner}.github.io/{name}/")
    result = build(Path(argv[1]), Path(argv[2]), base_url, repository_url)
    print(f"Generated {result['apps']} app pages and {len(result['urls'])} sitemap URLs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
