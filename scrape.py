"""Archive public civil-service job openings from selekcija.gov.hr."""
import json
import os
import re
import sys
import time
from datetime import date, datetime
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

LIST = "https://selekcija.gov.hr/natjecaji/objavljeni-natjecaji"
API = ("https://selekcija.gov.hr/MPUCSZ_Backend_Prod/Rest/"
       "Natjecaji/ObjavljeniNatjecajiList/RecordsAndTotalCount")
# Same filters as the public portal: Prijave u tijeku, Javni natječaj.
OPEN = "8e1d813d-b815-4207-9d2c-5c4fceb146a2"
PUBLIC = "f47ac10b-58cc-4372-a567-0e02b2c3d479"
OUT = Path("natjecaji.json")
ZONE = ZoneInfo("Europe/Zagreb")
PAGE_SIZE = 100
CITIES = {"zagreb", "šibenik", "sibenik"}


def matches_city(city):
    # Work location can differ from the institution's county.
    places = re.split(r"[,;/|\n]|\s+(?:i|ili)\s+", (city or "").casefold())
    return any(place.strip() in CITIES for place in places)


def fetch(skip):
    filters = [
        {"property": key, "operation": "Equals", "value": val}
        for key, val in [("StatusID", OPEN), ("VrstaNatjecajaID", PUBLIC)]
    ]
    params = dict(filters=json.dumps(filters, separators=(",", ":")),
                  sort="VrijemeObjaveNatjecaja desc,ID ASC", top=PAGE_SIZE, skip=skip)
    req = Request(API + "?" + urlencode(params, quote_via=quote),
                  headers={"Accept": "application/json"})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=40) as response:
                return json.load(response)
        except (OSError, HTTPException, ValueError) as error:
            print(f"Offset {skip}, attempt {attempt + 1}: {error}", file=sys.stderr)
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))


def normalize(row):
    if row["StatusID"] != OPEN or row["VrstaNatjecajaID"] != PUBLIC:
        raise ValueError("Unexpected portal filters")
    code = row["SifraNatjecaja"]
    if not code or not row["ID"] or not row["RadnoMjestoNaziv"] or not row["DrzavnoTijeloNaziv"]:
        raise ValueError("Missing job identity")
    stamp = re.fullmatch(r"/Date\((\d+)(?:[+-]\d{4})?\)/", row["DatumObjaveNatjecaja"])
    if not stamp:
        raise ValueError(f"Unknown date format for {code}")
    return dict(id=row["ID"], code=code, title=row["RadnoMjestoNaziv"],
                employer=row["DrzavnoTijeloNaziv"], city=row["MjestoRada"],
                county=row["ZupanijaNaziv"], education=row["StrucnaSprema"],
                contract=row["VrstaRadnogOdnosa"], openings=row["TrazeniBrojIzvrsitelja"],
                published=datetime.fromtimestamp(int(stamp[1]) / 1000, ZONE).date().isoformat(),
                deadline=date.fromisoformat(row["RokZaPrijavuISO8601"]).isoformat(),
                link=LIST + "/" + quote(code.replace("/", "-"), safe=""), active=True)


def collect():
    jobs = {}
    total = None
    while total is None or len(jobs) < total:
        data = fetch(len(jobs))
        if total is None:
            total = data["TotalCount"]
        if type(total) is not int or total <= 0 or data["TotalCount"] != total:
            raise ValueError("Empty or changing result count")
        rows = data["Records"]
        if not rows or len(jobs) + len(rows) > total:
            raise ValueError("Incomplete or inconsistent page")
        for row in rows:
            job = normalize(row)
            if job["id"] in jobs:
                raise ValueError("Duplicate record during pagination")
            jobs[job["id"]] = job
        print(f"Fetched {len(jobs)}/{total}", flush=True)
    # Apply the filter only after validating the national pagination totals.
    return {key: job for key, job in jobs.items() if matches_city(job["city"])}


def notify(title, message, priority="default"):
    topic = os.getenv("NTFY_TOPIC")
    if not topic:
        return
    req = Request("https://ntfy.sh/" + quote(topic, safe=""), data=message.encode(),
                  headers={"Title": title, "Click": LIST, "Priority": priority})
    try:
        with urlopen(req, timeout=25):
            pass
    except (OSError, HTTPException):
        raise RuntimeError("ntfy delivery failed") from None


def update(path):
    baseline = not path.exists()
    previous = [] if baseline else json.loads(path.read_text(encoding="utf-8"))
    archive = {job["id"]: dict(job, active=False) for job in previous if matches_city(job["city"])}
    current = collect()
    new = [] if baseline else [job for key, job in current.items() if key not in archive]
    archive.update(current)
    ordered = sorted(archive.values(), key=lambda job: (job["published"], job["code"]), reverse=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    print(f"Active: {len(current)}, archived: {len(archive)}, new: {len(new)}")
    if new:
        lines = [f"{i['title'][:95]} • {i['city'] or '—'} • {i['deadline']}\n"
                 f"{i['employer'][:90]}\n{i['link']}" for i in new[:5]]
        if len(new) > 5:
            lines.append(f"Još {len(new)-5} na portalu: {LIST}")
        notify(f"hr-natjecaji: {len(new)} novih", "\n\n".join(lines))


if __name__ == "__main__":
    try:
        update(OUT)
    except Exception as error:
        print(f"Scraper failed: {error}", file=sys.stderr)
        if not isinstance(error, RuntimeError):
            notify("hr-natjecaji: scraper error", f"{type(error).__name__}: {error}", "high")
        raise
