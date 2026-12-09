# Installing Fenrir (for an AI agent)

Follow these steps exactly. Every command runs from the repository root. No key is needed.

1. Check Python: `python3 --version` must print 3.10 or newer. If not, stop and tell your human.
2. Install: `python3 -m venv .venv && . .venv/bin/activate && pip install -e .`
3. Prove it works offline: `python3 -m unittest discover -s tests`. Every test must pass.
4. Optional, to see how it decides: `fenrir demo` (sample data, about a second).
5. Make the profile. Ask your human three things: what kind of business buys from them, which city they
   serve, and any domains never to contact. Then run `fenrir onboard` and answer with those, or start from a
   sample: `fenrir onboard --from profiles/dental-agency.yaml --out business-profile.yaml` and edit the
   lanes' `terms`, `osm` tags and `areas`.
6. Hunt: `fenrir hunt --profile business-profile.yaml`. It prints one line per query and ends with a JSON
   summary. Success is `"new"` above 0 and a file at `fenrir-out/<business>/leads.csv`.
7. Report from `fenrir plan --profile business-profile.yaml`: new leads, any lane marked saturated (quote its
   numbers), and where the next hunt goes.
8. Optional: `fenrir enrich --profile business-profile.yaml` reads each lead's website for addresses and runs
   the free MX check. Call an address "mail domain checked", never "verified".

Do not: send email, turn on an adapter (`FENRIR_<TOOL>_ENABLE`), or set `budget_per_run_usd` above 0 without
your human saying so in words. If a step fails twice, stop and report the exact error.
