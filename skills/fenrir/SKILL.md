---
name: fenrir
description: Hunt B2B leads for a business with the Fenrir engine. Use when someone wants a prospect list, a lead book, more leads in a city or industry, or to know which market to open next. Writes a business profile, runs saturation-aware hunts from free sources, and reports which lanes are hunted out with the numbers.
---

# Fenrir: lead hunter

Fenrir hunts in lanes: one kind of buyer in one area. It never stalls. When a lane stops producing new
businesses it logs "lane saturated" with the numbers and moves on to the next area, the next lane, the
next metro (ranked by public Census business density), then a wider radius.

## Steps

1. If there is no `business-profile.yaml`, write one: `python3 -m fenrir onboard` (or the `fenrir_onboard`
   MCP tool). Ask the user who buys, where, and which domains to never contact.
2. Hunt: `python3 -m fenrir hunt --profile business-profile.yaml`. Free sources run first (OpenStreetMap;
   Google Maps through the open-source gosom scraper when Docker is present). Paid sources need a key AND
   a `budget_per_run_usd` above zero in the profile.
3. Read the plan: `python3 -m fenrir plan --profile business-profile.yaml`. Report new leads, which lanes
   saturated and why (quote the numbers), and where the next hunt goes.
4. Optional: `python3 -m fenrir enrich` reads each lead's website for email addresses (free).

## Rules

- Never send email and never push a cold lead into a CRM. Adapters push only rows marked warm, and only
  when their key and enable flag are set.
- Suppression and role-address filtering always run: never-reply addresses (jobs@, noreply@, billing@)
  are dropped; generic inboxes (info@) are kept as a company line, never as a person.
- An address is not "verified" until a verifier says so. Do not call a found address verified.
- Report counts from the tool output, never from memory.
