"""Find NYT market reports for the contemporary Table 4 trading sessions."""

import argparse
import gzip
import json
import re
from collections import defaultdict

import pandas as pd

from data import daily_window, sample_end
from estimate import ROOT
from prepare_table_3 import (
    DownloadPaused,
    RequestBudget,
    download_month,
    gzip_json_atomic,
    raw_month_path,
    record,
)
from table4 import ranked_sessions

MARKET = re.compile(
    r"\b(?:markets?\b|equities|nasdaq|stocks|stock market|wall street|dow jones|dow industrials|the dow|s\s*&\s*p|standard\s*(?:and|&)\s*poor)",
    re.I,
)
UP = re.compile(
    r"\b(?:rose|ris[ei]|gain|rall|soar|surg|jump|rebound|climb|leap|leapt|recov|shoot|higher|advance)",
    re.I,
)
DOWN = re.compile(
    r"\b(?:fell|fall|drop|plung|tumb|slid|slump|sink|sank|crash|declin|sell.off|lower|loss|lost|dive|dived|meltdown|shed|selloff|swoon|collapse|plummet)",
    re.I,
)


def best_report(day, change, articles):
    direction = UP if change > 0 else DOWN
    opposite = DOWN if change > 0 else UP
    weekday = day.day_name().lower()
    ranked = []
    for article in articles:
        titles = [article["headline"], article["main_headline"]]
        if not article["web_url"] or not any(titles):
            continue
        fields = titles + [article["abstract"], article["lead_paragraph"]]
        sentences = [
            part.strip()
            for field in fields
            for part in re.split(r"(?<=[!?])\s+|(?<=[a-z0-9])\.\s+(?=[A-Z])", field)
        ]
        same_day = article["date"] == day.date().isoformat()
        for sentence in sentences:
            if not MARKET.search(sentence) or not direction.search(sentence):
                continue
            if re.search(
                r"\b(?:housing|labor|bond|oil|job|real estate|currency) markets?\b",
                sentence,
                re.I,
            ) and not re.search(r"stocks|S&P|Dow", sentence, re.I):
                continue
            amounts = re.findall(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", sentence)
            magnitude = any(
                abs(float(v) - abs(change)) <= (0.51 if "." not in v else 0.15)
                for v in amounts
            )
            dated = weekday in sentence.lower() or (
                not same_day and "yesterday" in sentence.lower()
            )
            title_match = any(MARKET.search(t) and direction.search(t) for t in titles)
            if not (dated or magnitude or (same_day and title_match)):
                continue
            if opposite.search(titles[0]) and not direction.search(titles[0]):
                continue
            if re.search(
                r"Asia|Europe|overseas|futures|bonuses|digest|lost [\d,]+ jobs|gives? back|credit markets|debt issues|new.home sales|company news|key rates|oil falls|property markets?",
                titles[0],
                re.I,
            ):
                continue
            us_index = bool(
                re.search(
                    r"S\s*&\s*P|Dow|Standard & Poor|U\.S\. stocks", sentence, re.I
                )
            )
            if not any(MARKET.search(t) for t in titles) and not (
                same_day and us_index and magnitude
            ):
                continue
            if not same_day and not dated:
                continue
            if not (us_index or title_match or (dated and magnitude)):
                continue
            cause = bool(
                re.search(
                    r"\b(?:because|amid|on (?:hopes|fears|news)|as (?:investors|traders|concerns|fears|optimism|Trump|virus)|(?:tariffs|rescue plan) drive[s]?|on fear|on Fed rate cut|in response to|fueled by|driven by|after (?:the Fed|President|Congress))\b",
                    sentence,
                    re.I,
                )
            )
            score = (
                5 * magnitude
                + 3 * dated
                + 3 * us_index
                + 3 * title_match
                + 4 * same_day
                + cause
            )
            # Preserve attribution language in a relevant title even if another
            # sentence supplies better evidence of the session.
            for title in titles:
                if (
                    MARKET.search(title)
                    and direction.search(title)
                    and re.search(
                        r"\b(?:as investors fear|on Fed rate cut|on signals|on hopes|drives? markets)\b",
                        title,
                        re.I,
                    )
                ):
                    cause = True
                    if title not in sentence:
                        sentence = title + ". " + sentence
                    break
            ranked.append(
                (
                    score,
                    article["web_url"],
                    {
                        **article,
                        "evidence": sentence,
                        "coverage": "Possible attribution"
                        if cause
                        else "Market report",
                    },
                )
            )
    return max(ranked, key=lambda item: item[:2])[2] if ranked else {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end", help="Contemporary sample ceiling (YYYY-MM)")
    args = parser.parse_args()
    rows = ranked_sessions(daily_window("contemporary", sample_end(args.end), 1946))
    offset = pd.Timedelta(days=1)
    dates = set(rows.date) | set(rows.date + offset)
    articles = defaultdict(list)
    months = sorted({day.to_period("M") for day in dates})
    budget = RequestBudget(len(months))
    for month in months:
        path = raw_month_path(month.year, month.month)
        if path.exists():
            with gzip.open(path, "rt") as stream:
                payload = json.load(stream)
        else:
            try:
                payload = download_month(month.year, month.month, budget)
            except DownloadPaused as exc:
                raise SystemExit(str(exc)) from None
            gzip_json_atomic(path, payload)
        for doc in payload["response"]["docs"]:
            day = pd.Timestamp(doc["pub_date"][:10])
            if day in dates:
                articles[day].append(record(doc))
    results = []
    for row in rows.itertuples():
        report = best_report(
            row.date, row.computed_pct, articles[row.date] + articles[row.date + offset]
        )
        results.append(
            (
                row.date,
                report.get("date"),
                report.get("headline"),
                report.get("web_url"),
                report.get("coverage"),
                report.get("evidence"),
            )
        )
    frame = pd.DataFrame(
        results,
        columns=[
            "date",
            "article_date",
            "headline",
            "article_url",
            "coverage",
            "evidence",
        ],
    )
    path = ROOT / "outputs/contemporary/table4/nyt_accounts.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    print(f"Matched {frame.headline.count()}/{len(frame)} sessions. Saved {path}")


if __name__ == "__main__":
    main()
