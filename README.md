# Fenrir

A lead hunter that never stalls.

Most lead tools run the same search until it returns the same 200 businesses. Fenrir hunts in **lanes**
(one kind of buyer in one area) and measures every lane on every run: how many businesses it found, how
many were new, how many it already had, what each new one cost. When a lane stops paying, Fenrir writes
down "lane saturated" with those numbers and moves on by itself: the next area, the next lane, the next
US metro ranked by public Census business density, then a wider circle. You get a growing, deduplicated
lead book and a plan that says why the hunt went where it went.

It runs with **no keys**. OpenStreetMap is the default source. Google Maps joins through the open-source
[gosom scraper](https://github.com/gosom/google-maps-scraper) when Docker is present. Paid sources
(Apify) switch on only when you set a key and give the profile a budget above zero.

Built by JHAI, custom work and installs: [justinharris.ai](https://justinharris.ai)

## Five-minute install

An AI agent doing the install: follow `INSTALL_FOR_AGENTS.md`.

Needs Python 3.10 or newer and nothing else.

```bash
git clone https://github.com/JustinHarrisAI/fenrir.git && cd fenrir
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
fenrir onboard --from profiles/dental-agency.yaml --out business-profile.yaml   # or plain `fenrir onboard` to answer a few questions
fenrir hunt --profile business-profile.yaml
```

The hunt prints one line per query. Your lead book is in `fenrir-out/<business>/leads.csv` (and `leads.json`):
it appears as soon as the first new leads are found and is rewritten at most once a minute while the hunt runs.
A query already running when the time budget ends is allowed to finish. See what the strategist
decided:

```bash
fenrir plan --profile business-profile.yaml
```

Want to see the strategist work before a real run? `fenrir demo` plays two nights on the bundled sample data
in about a second: a lane hunted out, logged with its numbers, and the hunt opening the next metros.

Run `fenrir hunt` again tomorrow (cron, a scheduler, anything). Each run picks up where the last stopped.

## The business profile

`business-profile.yaml` is the only file that knows your business. Two samples ship in `profiles/`:
a dental marketing agency in Denver and a commercial cleaning company in Phoenix.

```yaml
business: my-business
geography: {home: "Austin, TX", radius_mi: 25}
budget_per_run_usd: 0          # paid sources stay off at 0
suppress_domains: ["mycompany.com"]
lanes:
  - id: law_firm
    priority: 1
    scope: local                 # or national: the strategist picks the metro
    terms: ["law firm", "attorney"]          # for Google Maps sources
    osm: [{"office": "lawyer"}]              # OpenStreetMap tags, free
    areas: ["Austin, TX"]
    naics: ["5411"]                          # national lanes: used to rank metros
    fit_tag: law_firm
    audience: buyer
    exclude_name_regex: "legal aid|county"
    saturation: {window_runs: 3, min_new_unique_rate: 0.10, max_dupe_rate: 0.85}
```

A lane is **saturated** when, over its last `window_runs` runs, fewer than `min_new_unique_rate` of the
businesses it found were new, or more than `max_dupe_rate` were already in the book, or every query for
that lane in that area has already run.

## Four ways to run it, one source

| Form | How |
|---|---|
| Python CLI | `pip install -e .` then `fenrir onboard / hunt / enrich / plan / export` |
| Claude Code plugin and skill | `/plugin marketplace add JustinHarrisAI/fenrir` then `/plugin install fenrir@fenrir` |
| Single file | download `fenrir.pyz` from the latest GitHub release, or `python3 scripts/bundle.py` builds `dist/fenrir.pyz`; copy it anywhere and run `python3 fenrir.pyz hunt ...` |
| MCP server (registry manifest: `server.json`) | `claude mcp add fenrir -- sh scripts/mcp.sh` (makes its own venv on first run) (tools: `fenrir_hunt`, `fenrir_plan`, `fenrir_leads`, `fenrir_onboard`) |

## What always runs

- **Suppression**: domains in `suppress_domains` never enter the book.
- **Role addresses**: never-reply inboxes (jobs@, careers@, noreply@, billing@) are dropped; generic
  inboxes (info@, hello@) are kept as a company line, never as a person.
- **Dedupe**: by map place id, source id, website domain, and normalised name plus phone.
- **No sending**: Fenrir never emails anyone. The optional HighLevel, HubSpot, Instantly and Smartlead
  adapters (`fenrir/adapters`) are off unless their key AND `FENRIR_<TOOL>_ENABLE=1` are set, and they
  push only rows you marked `warm`. See `.env.example`.

`fenrir enrich` reads each lead's homepage and contact page for addresses, then runs a free check on each:
well-formed, not a throwaway domain, and the domain takes mail (MX over DNS-over-HTTPS). That is a domain
check, not a mailbox check: plug in the verifier you trust (`FENRIR_VERIFIER_MODULE`) before you send.

## Where the metro ranking comes from

Census [County Business Patterns](https://www.census.gov/programs-surveys/cbp.html) (metro file) and the
CBSA gazetteer, downloaded once and cached, no key. Fit establishments are employer establishments in
the lane's NAICS codes with 5 or more staff; density is fit establishments per 100 square miles. Metros
under 100 fit establishments are not ranked.

## Evals

```bash
python3 -m unittest discover -s tests
```

No keys, no network: fixture sources stand in for the live ones. CI runs them on Python 3.10 to 3.13, smoke-tests
each of the four forms, and scans the whole history for secrets. CI also runs a **fresh-clone** job that
clones this repo the way a stranger would, onboards both sample profiles and hunts live OpenStreetMap
with no keys, failing if either lead file is empty.

## Data and licences

OpenStreetMap data is © OpenStreetMap contributors, ODbL. Census data is public domain. Respect each
source's terms and the laws on contacting businesses where you operate.

MIT licence. See `LICENSE` and `CHANGELOG.md`.
