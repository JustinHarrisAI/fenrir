# Changelog

Release notes for each tag are also generated from commits on the GitHub release page.

## 0.6.1 (2026-12-08)

- `fenrir hunt` exits 2 and prints the first errors when every query failed, instead of reporting an empty
  success, so a scheduler or CI retries. The fresh-clone CI job retries up to three times.

## 0.6.0 (2026-12-08)

- `fenrir demo`: two simulated nights on sample data showing a saturated lane, its numbers and the move to
  the next metros. No keys, no network.
- Tagged releases: evals, a smoke-tested `fenrir.pyz` attached, notes generated from commits.

## 0.5.0 (2026-12-08)

- The lead book is written as soon as the first new leads are found, then at most once a minute, instead of
  only when the hunt ends.
- Progress prints one line per lane and per query, line-buffered so it shows through a pipe or a log file.
- README states the Python 3.10+ requirement and that a running query may finish past the time budget.

## 0.4.0 (2026-12-08)

- `server.json` for MCP registries.
- CI: evals on Python 3.10 to 3.13; one smoke test per way to run Fenrir (CLI, single file, MCP server,
  plugin and registry manifests); gitleaks over the full history.

## 0.3.0 (2026-12-08)

- Map labels that are only category words ("Chiropractic", "Dental Office") are dropped as not a business.
- Enrich trusts the business's own site over map data: a website whose domain no longer resolves is cleared
  (kept as `website_rejected`), and when the map phone is not on the site, the site's phone replaces it
  (`phone_source: website`, old value kept as `phone_map`).
- The strategist skips an area whose center sits within half the radius of an area the lane already hunted,
  and logs "area covered" with the distance.
- Migration: `leads.csv` gains `phone_source`.

## 0.2.0 (2026-12-08)

- Free email check on every found address (`email_status`, `generic_status`): syntax, throwaway domain, MX.
  Addresses at domains that take no mail are cleared. Plug in a paid verifier with `FENRIR_VERIFIER_MODULE`.
- The plan reports how many leads carry a person address, a company inbox and a domain that takes mail.
- `INSTALL_FOR_AGENTS.md`: the install written for an AI agent.
- Migration: `leads.csv` gains `email_status` and `generic_status` columns after `email` and `generic_email`.

## 0.1.0 (2026-12-08)

- First public release.
- Lanes with saturation: new-unique rate, duplicate rate and cost per new lead over the last runs; a
  hunted-out lane is logged with its numbers and the hunt moves on (next area, next lane, next metro,
  wider radius).
- Metro ranking from Census County Business Patterns and the CBSA gazetteer, no key.
- Sources: OpenStreetMap (free, default), Google Maps via gosom (free, Docker), Apify (paid, budget-gated).
- Four forms from one source: Python CLI, Claude Code plugin and skill, single-file bundle, MCP server.
- Suppression and role-address filtering always on. Optional HighLevel, HubSpot, Instantly and Smartlead
  adapters, off unless configured, warm leads only.
- Keyless fixture evals and a fresh-clone CI job.
