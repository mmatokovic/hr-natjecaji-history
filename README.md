# hr-natjecaji-history

Daily archive of Croatian civil-service vacancies in Zagreb and Šibenik from [selekcija.gov.hr](https://selekcija.gov.hr/natjecaji/objavljeni-natjecaji). No login, third-party packages or personal applicant data required.

The scraper uses the same public JSON endpoint and filters as the portal (Javni natječaj, Prijave u tijeku). It validates all pages against the national result count before filtering by work location (MjestoRada). Only Zagreb and Šibenik qualify for the site, archive and ntfy alerts. A multi-location listing qualifies if either city is listed. Earlier nationwide snapshots remain in Git. The scraper keeps previously seen matching jobs in natjecaji.json even after they leave the active list. Inactive means absent at the last successful check, which can include withdrawals. This is a snapshot history from the first run, not a complete historical register. Check deadlines on the official portal.

## Usage

Use Python 3.11+ with system time zone data (Europe/Zagreb).

    python3 -m unittest
    python3 scrape.py
    python3 -m http.server 8000 --bind 127.0.0.1

Open http://127.0.0.1:8000. Inspect changes with git log -p -- natjecaji.json.

## GitHub Actions

Push to main, use Run workflow, or wait for the daily check at 06:17 UTC (07:17 CET / 08:17 CEST). The workflow needs permission to push to main. It commits only changed JSON. The included snapshot is the baseline. Without an existing file the first run initializes the archive silently.

- Optional alerts: set repository Actions secret NTFY_TOPIC to a long random topic subscribed to in ntfy. Anyone knowing the topic on ntfy.sh can read messages. New IDs trigger one summary with up to five direct links. Fetch errors trigger a high-priority message. If a push fails after notification the next run may repeat it.
- Optional site: choose GitHub Actions as the Pages source, set repository Actions variable ENABLE_PAGES to true and run the workflow. Only index.html and natjecaji.json are deployed. Check site visibility before enabling.
- If the public API changes or returns zero, duplicate or incomplete records, the job fails without replacing the snapshot. Confirm the filters in scrape.py against the official list before changing them.
