# Task: graphical download site (GitHub Pages)

## Goal
A Persian (RTL) landing page listing my programs/files. Download buttons point to
GitHub Release assets. Base files `index.html` and `.github/workflows/site.yml`
already work with mock data: extend them, do not rewrite the data flow.

## Hard rules
- 100% free. No paid service, no backend, no build framework, no npm.
- No external CDN, web fonts or analytics (users may be on filtered networks).
- All in one `index.html` (inline CSS/JS/SVG). Target under 100 KB.
- Data comes only from `releases.json` (built by the workflow). Never call
  api.github.com from the browser (60 requests/hour per IP).
- Render release text with textContent only, never innerHTML.
- Do not change the workflow unless a real run fails; explain why if you do.
- Never commit tokens, keys or private source code.

## Design
- Distinctive graphical hero, app cards with an inline SVG icon, dark and light.
- Mobile first (360px). No horizontal scroll. Respect prefers-reduced-motion.
- One card per app: tags are `<app>-v<version>`; show the newest version,
  older ones collapsed. Tags without this pattern get their own card.
- Primary button = best asset for the visitor's OS (.exe/.msi/.zip Windows,
  .apk Android); other assets listed below it.
- Show version, date, size, download count, SHA-256 with a copy button.
- Search box, empty state, error state with a link to the Releases page.
- Ignore GitHub's auto "Source code" archives.

## Done when (report each as tested / not tested)
1. Works with a mock releases.json: several apps, several versions, no assets, empty list.
2. HTML in a release title or body shows as plain text.
3. Screenshots at 360px and 1280px, dark and light.
4. Deliver as a pull request. Do not merge it.

## Visual direction
Classy and modern: generous whitespace, one accent colour, large headline,
subtle motion. Original design; do not copy any company's brand.
While there are no releases, the empty state is a polished "coming soon".
