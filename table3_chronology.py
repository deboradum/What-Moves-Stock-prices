"""Retrieve public year chronologies for the contemporary Table 3 review queue."""

import calendar
import concurrent.futures
import datetime
import re
import subprocess
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup
import pandas as pd

from estimate import ROOT


def read_year(year, refresh=False):
    url = f"https://en.wikipedia.org/wiki/{year}"
    path = ROOT / "data/raw/table3_chronology" / f"{year}.html"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as staging:
            tmp = Path(staging) / path.name
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "2",
                    "--max-time",
                    "60",
                    url,
                    "-o",
                    str(tmp),
                ],
                check=True,
            )
            html = tmp.read_bytes()
            rows = parse_year(html, year, url)
            # Publish only a validated, complete response.
            tmp.replace(path)
            return rows
    return parse_year(path.read_bytes(), year, url)


def parse_year(html, year, url):
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find(id="Events")
    if heading is None:
        raise ValueError(f"No Events section in {url}")
    records = []
    month = None
    for tag in heading.find_all_next(["h2", "h3", "li"]):
        if tag.name == "h2":
            break
        if tag.name == "h3":
            month = tag.get_text(strip=True).replace("[edit]", "").strip()
            continue
        if month not in calendar.month_name[1:] or tag.find_parent("li"):
            continue
        for ref in tag.select("sup.reference"):
            ref.decompose()
        children = tag.find("ul", recursive=False)
        details = (
            []
            if children is None
            else [
                li.get_text(" ", strip=True)
                for li in children.find_all("li", recursive=False)
            ]
        )
        if children:
            children.extract()
        text = tag.get_text(" ", strip=True)
        # Only assign a return to explicitly single-dated entries.
        match = re.fullmatch(
            re.escape(month) + r"\s+(\d{1,2})(?:\s+[–—-]\s+(.+))?\s*:?", text
        )
        if not match:
            continue
        day, label = match.groups()
        if label and re.match(r"(?:[A-Za-z]+\s+)?\d{1,2}\s+[–—-]\s", label):
            continue
        date = datetime.date(year, list(calendar.month_name).index(month), int(day))
        for event in details or [label]:
            if event:
                records.append(
                    (pd.Timestamp(date), event.replace("|", "/"), url + "#" + month)
                )
    if not records:
        raise ValueError(f"No single-dated events parsed from {url}")
    return records


def candidates(start, end, refresh=False):
    years = range(start.year, end.year + 1)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        batches = pool.map(lambda year: read_year(year, refresh), years)
        rows = [row for batch in batches for row in batch if start <= row[0] <= end]
    return pd.DataFrame(
        rows, columns=["date", "event", "selection_source"]
    ).drop_duplicates()


def write_candidates(returns, folder, refresh=False):
    start = max(returns.index[0].to_period("M").start_time, pd.Timestamp("1987-06-03"))
    last = returns.index[-1].to_period("M").end_time.normalize()
    queue = (
        candidates(start, last, refresh=refresh)
        if start <= last
        else pd.DataFrame(columns=["date", "event", "selection_source"])
    )
    leads = pd.read_csv(ROOT / "references/table3_nyt_leads.csv", parse_dates=["date"])
    queue["date"] = pd.to_datetime(queue.date)
    queue = queue.merge(leads, on=["date", "event"], how="left", validate="one_to_one")
    queue["nyt_lead_status"] = queue.issue_date.notna().map(
        {True: "Verified lead", False: "Unreviewed"}
    )
    folder.mkdir(parents=True, exist_ok=True)
    queue.to_csv(folder / "candidates.csv", index=False)
    return queue
