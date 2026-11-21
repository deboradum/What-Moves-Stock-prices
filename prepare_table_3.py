"""Archive NYT metadata and automatically select events with front-page and business market-impact matches."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

import pandas as pd

from data import daily_window, sample_end
from table3_chronology import write_candidates

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "outputs/contemporary/table3"
RAW_CACHE = ROOT / "data/raw/nyt_archive"
DAY_CACHE = ROOT / "data/nyt"
REQUEST_LOG = DAY_CACHE / "api_request_log.jsonl"  # compatible with old script
SCHEMA_VERSION = 2
MAX_REQUESTS_24H = 500
MIN_REQUEST_INTERVAL_SECONDS = 13.0  # below five requests per minute

STOP = set(
    "the a an and in at of for on to as its is are was were from by with "
    "after first new during into over which his her their that two three "
    "people said says say about amid over under could would might made make "
    "more less this these those will have has had than not but out into "
    "they them he she it we you year years day days monday tuesday wednesday "
    "thursday friday saturday sunday major world important".split()
)

MARKET_PATTERN = re.compile(
    r"\b(stock|stocks|shares|equity|equities|market|markets|investors?|"
    r"traders?|wall street|s&p|dow jones|nasdaq|share prices?|bonds?|"
    r"trading|financial markets?|securities|portfolio)\b",
    re.I,
)
IMPACT_PATTERN = re.compile(
    r"\b(react(?:ed|ion|ing|s)?|fell|fall|fallen|rose|rise|rising|"
    r"plung(?:e|ed|es|ing)|slump(?:ed|s|ing)?|surge[ds]?|"
    r"tumbl(?:e|ed|ing)|rall(?:y|ied|ies)|sell[- ]?off|"
    r"sell(?:ing|s)?|drop(?:ped|s)?|jump(?:ed|s)?|"
    r"climb(?:ed|ing|s)?|fear(?:s|ed)?|worr(?:y|ies|ied)|"
    r"boost(?:ed|s)?|uncertainty|turmoil|panic|"
    r"because|due to|following|on news|amid)\b",
    re.I,
)
BUSINESS_LABEL_PATTERN = re.compile(
    r"\b(business|financial|finance|economy|economics|market|"
    r"dealbook|money|investing|your money|stock|industry|industries)\b",
    re.I,
)

A1_COLUMNS = [
    "event_date",
    "event",
    "rank",
    "headline_overlap",
    "shared_words",
    "article_date",
    "print_section",
    "headline",
    "article_url",
]
BUSINESS_COLUMNS = [
    "event_id",
    "event_date",
    "event",
    "rank",
    "match_score",
    "shared_terms",
    "article_date",
    "print_section",
    "print_page",
    "section_name",
    "news_desk",
    "business_classification",
    "headline",
    "abstract",
    "lead_paragraph",
    "market_terms",
    "impact_terms",
    "article_url",
]


class DownloadPaused(Exception):
    """Normal stop: quota exhausted, rate limited, or temporary network issue."""


def words(text: object) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(text or "").lower())) - STOP


def normalized_text(text: object) -> list[str]:
    """Basic normalization for lexical ranking; no external NLP dependency."""
    tokens = re.findall(r"[a-z0-9]+", str(text or "").lower())
    return [stem(token) for token in tokens if token not in STOP]


def stem(token: str) -> str:
    # Lightweight stemming for common verb/plural variants (not semantic NLP).
    for suffix in (
        "ations",
        "ation",
        "ments",
        "ment",
        "ingly",
        "edly",
        "ing",
        "ied",
        "ed",
        "es",
        "s",
    ):
        if token.endswith(suffix) and len(token) >= len(suffix) + 4:
            return token[: -len(suffix)] + ("y" if suffix == "ied" else "")
    return token


def json_atomic(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def gzip_json_atomic(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=6) as output:
        json.dump(value, output, ensure_ascii=False)
    temporary.replace(path)


def file_date(article: dict) -> str:
    # This is the API publication date, NOT guaranteed to be print issue date.
    return str(article.get("pub_date") or "")[:10]


def event_id(event_date: str, event_name: str) -> str:
    digest = hashlib.sha256(f"{event_date}\0{event_name}".encode("utf-8")).hexdigest()
    return digest[:16]


def day_dir(day: date) -> Path:
    return DAY_CACHE / f"{day.year:04d}" / f"{day.month:02d}" / f"{day.day:02d}"


def raw_month_path(year: int, month: int) -> Path:
    return RAW_CACHE / f"{year:04d}-{month:02d}.json.gz"


def day_is_complete(day: date) -> bool:
    folder = day_dir(day)
    marker = folder / "complete.json"
    if not all(
        (folder / name).exists()
        for name in ("a1.json", "business.json", "complete.json")
    ):
        return False
    try:
        info = json.loads(marker.read_text(encoding="utf-8"))
        return (
            info.get("schema_version") == SCHEMA_VERSION
            and info.get("date") == day.isoformat()
        )
    except (OSError, ValueError, AttributeError):
        return False


class RequestBudget:
    def __init__(self, max_downloads: int):
        self.max_downloads = max_downloads
        self.used_this_run = 0
        self.attempts: list[datetime] = []
        if REQUEST_LOG.exists():
            for line in REQUEST_LOG.read_text(encoding="utf-8").splitlines():
                try:
                    instant = datetime.fromisoformat(line)
                    if instant.tzinfo is not None:
                        self.attempts.append(instant.astimezone(timezone.utc))
                except ValueError:
                    pass
        self.attempts.sort()

    def before_request(self) -> None:
        if self.used_this_run >= self.max_downloads:
            raise DownloadPaused(
                f"Reached --max-downloads={self.max_downloads} for this run"
            )
        now = datetime.now(timezone.utc)
        last_day = [
            t for t in self.attempts if timedelta(0) <= now - t < timedelta(hours=24)
        ]
        if len(last_day) >= MAX_REQUESTS_24H:
            earliest = min(last_day) + timedelta(hours=24)
            raise DownloadPaused(
                f"Conservative {MAX_REQUESTS_24H}-request/24h limit reached; "
                f"earliest request slot: {earliest.isoformat(timespec='minutes')}"
            )
        if self.attempts:
            wait = (
                MIN_REQUEST_INTERVAL_SECONDS - (now - self.attempts[-1]).total_seconds()
            )
            if wait > 0:
                print(
                    f"    Waiting {wait:.1f}s to respect per-minute limit", flush=True
                )
                time.sleep(wait)

        # Log before attempting: failed requests may still count against quota.
        now = datetime.now(timezone.utc)
        REQUEST_LOG.parent.mkdir(parents=True, exist_ok=True)
        with REQUEST_LOG.open("a", encoding="utf-8") as handle:
            handle.write(now.isoformat() + "\n")
        self.attempts.append(now)
        self.used_this_run += 1


def download_month(year: int, month: int, budget: RequestBudget) -> dict:
    key = os.environ.get("NYT_API_KEY")
    if not key:
        raise DownloadPaused("NYT_API_KEY is not set (cached months remain usable)")
    budget.before_request()
    url = f"https://api.nytimes.com/svc/archive/v1/{year}/{month}.json?" + urlencode(
        {"api-key": key}
    )
    print(
        f"    GET NYT Archive {year:04d}-{month:02d} (FULL month, all sections)",
        flush=True,
    )
    try:
        with urlopen(url, timeout=120) as response:
            payload = json.load(response)
    except HTTPError as exc:
        if exc.code == 429:
            raise DownloadPaused(
                "NYT HTTP 429: stopped to preserve the remaining quota"
            ) from None
        if exc.code in (500, 502, 503, 504):
            raise DownloadPaused(
                f"NYT HTTP {exc.code}: temporary server error"
            ) from None
        if exc.code in (401, 403):
            raise SystemExit(
                f"NYT archive HTTP {exc.code}: check NYT_API_KEY and permissions"
            ) from None
        raise SystemExit(f"NYT archive {year}-{month:02d}: HTTP {exc.code}") from None
    except (URLError, TimeoutError) as exc:
        raise DownloadPaused(f"Temporary connection error: {exc}") from None

    docs = payload.get("response", {}).get("docs")
    if not isinstance(docs, list):
        raise DownloadPaused(
            "Malformed/empty response without response.docs: not caching"
        )
    return payload


def record(article: dict) -> dict:
    headline = article.get("headline") or {}
    if not isinstance(headline, dict):
        headline = {}
    keywords = article.get("keywords") or []
    values = [str(k.get("value") or "") for k in keywords if isinstance(k, dict)]
    return {
        "article_id": article.get("_id") or "",
        "date": file_date(article),
        "pub_date": article.get("pub_date") or "",
        "headline": headline.get("print_headline") or headline.get("main") or "",
        "print_headline": headline.get("print_headline") or "",
        "main_headline": headline.get("main") or "",
        "abstract": article.get("abstract") or "",
        "snippet": article.get("snippet") or "",
        "lead_paragraph": article.get("lead_paragraph") or "",
        "section_name": article.get("section_name") or "",
        "subsection_name": article.get("subsection_name") or "",
        "news_desk": article.get("news_desk") or "",
        "print_section": str(article.get("print_section") or "").strip().upper(),
        "print_page": str(article.get("print_page") or "").strip(),
        "type_of_material": article.get("type_of_material") or "",
        "keywords": values,
        "web_url": article.get("web_url") or "",
    }


def a1_classification(article: dict) -> str:
    if article["print_page"] != "1":
        return ""
    section = article["print_section"]
    if section == "A":
        return "A1_metadata"
    if section in ("", "1"):
        return "possible_A1_section_missing"
    return ""


def business_classification(article: dict) -> str:
    # Avoid inferring a 'business' article from a generic print section B/C.
    labels = " ".join(
        str(article.get(k) or "")
        for k in ("section_name", "subsection_name", "news_desk")
    )
    if BUSINESS_LABEL_PATTERN.search(labels):
        return "business_metadata"
    # If section tagging is missing/wrong, allow financially relevant articles
    # into the shortlist, but mark their business-section status as uncertain.
    text = " ".join(
        str(article.get(k) or "")
        for k in ("headline", "abstract", "snippet", "lead_paragraph")
    )
    if MARKET_PATTERN.search(text):
        return "possible_business_section_unverified"
    return ""


def build_day_files(
    year: int, month: int, raw_payload: dict, missing_days: list[date]
) -> int:
    wanted = {d.isoformat(): d for d in missing_days}
    grouped_a1: dict[str, list] = defaultdict(list)
    grouped_business: dict[str, list] = defaultdict(list)
    num_docs = 0
    for article in raw_payload["response"]["docs"]:
        if not isinstance(article, dict):
            continue
        day = file_date(article)
        if day not in wanted:
            continue
        num_docs += 1
        item = record(article)
        a1 = a1_classification(item)
        if a1:
            item_a1 = dict(item)
            item_a1["a1_classification"] = a1
            grouped_a1[day].append(item_a1)
        business = business_classification(item)
        if business:
            item_business = dict(item)
            item_business["business_classification"] = business
            grouped_business[day].append(item_business)

    # Marker written last. A failed write cannot make a partially written day
    # appear complete on the next run.
    for day in missing_days:
        folder = day_dir(day)
        a1 = grouped_a1[day.isoformat()]
        business = grouped_business[day.isoformat()]
        json_atomic(folder / "a1.json", a1)
        json_atomic(folder / "business.json", business)
        json_atomic(
            folder / "complete.json",
            {
                "schema_version": SCHEMA_VERSION,
                "date": day.isoformat(),
                "archive_month": f"{year:04d}-{month:02d}",
                "a1_count": len(a1),
                "business_or_possible_count": len(business),
                "date_caveat": "API pub_date, may differ from print issue date",
            },
        )
        print(
            f"    Cached {day.isoformat()}: A1={len(a1)}, "
            f"business/possible={len(business)} -> {folder.relative_to(ROOT)}",
            flush=True,
        )
    return num_docs


def acquire_days(
    required_days: set[date], budget: RequestBudget
) -> tuple[set[date], str | None]:
    by_month: dict[tuple[int, int], list[date]] = defaultdict(list)
    for day in sorted(required_days):
        by_month[(day.year, day.month)].append(day)
    stop_reason = None
    new_months = 0
    new_days = 0
    for count, ((year, month), days) in enumerate(sorted(by_month.items()), start=1):
        missing = [d for d in days if not day_is_complete(d)]
        print(
            f"[{count}/{len(by_month)}] {year:04d}-{month:02d}: "
            f"{len(days) - len(missing)}/{len(days)} days already cached",
            flush=True,
        )
        if not missing:
            continue
        path = raw_month_path(year, month)
        if path.exists():
            print(f"    Reading FULL raw cache: {path.relative_to(ROOT)}", flush=True)
            try:
                with gzip.open(path, "rt", encoding="utf-8") as handle:
                    payload = json.load(handle)
                if not isinstance(payload.get("response", {}).get("docs"), list):
                    raise ValueError("missing response.docs")
            except (OSError, ValueError, AttributeError) as exc:
                raise SystemExit(f"Corrupt month cache {path}: {exc}") from None
        elif stop_reason is not None:
            print("    Uncached month; API currently paused", flush=True)
            continue
        else:
            try:
                payload = download_month(year, month, budget)
            except DownloadPaused as exc:
                stop_reason = str(exc)
                print(f"    PAUSED: {stop_reason}", flush=True)
                continue
            gzip_json_atomic(path, payload)
            new_months += 1
            print(
                f"    Saved FULL month {path.relative_to(ROOT)} "
                f"({len(payload['response']['docs'])} articles)",
                flush=True,
            )
        docs_in_days = build_day_files(year, month, payload, missing)
        new_days += len(missing)
        print(
            f"    Indexed {docs_in_days} raw articles for requested dates", flush=True
        )

    completed = {day for day in required_days if day_is_complete(day)}
    print(
        f"\nCache: {len(completed)}/{len(required_days)} days complete; "
        f"{new_months} new archive months, {new_days} new daily caches, "
        f"{budget.used_this_run} HTTP attempt(s) this run.\n",
        flush=True,
    )
    return completed, stop_reason


def load_daily_index(days: set[date]) -> tuple[dict[str, list], dict[str, list]]:
    a1, business = {}, {}
    for day in sorted(days):
        directory = day_dir(day)
        a1[day.isoformat()] = json.loads(
            (directory / "a1.json").read_text(encoding="utf-8")
        )
        business[day.isoformat()] = json.loads(
            (directory / "business.json").read_text(encoding="utf-8")
        )
    return a1, business


def rank_a1(description: str, day_list: list[str], index: dict[str, list], top_n: int):
    event_terms = words(description)
    matches = []
    seen = set()
    for day in day_list:
        for article in index[day]:
            uid = (
                article.get("article_id")
                or article.get("web_url")
                or (day, article["headline"])
            )
            if uid in seen:
                continue
            seen.add(uid)
            if article["print_section"] not in ("A", "1"):
                continue
            terms = words(article["headline"])
            shared = event_terms & terms
            if not shared:
                continue
            matches.append(
                (len(shared) / max(1, len(terms)), len(shared), day, article)
            )
    matches.sort(key=lambda item: (-item[0], -item[1], item[2], item[3]["headline"]))
    return matches[:top_n]


def rank_business(
    description: str, day_list: list[str], index: dict[str, list], top_n: int
):
    query = set(normalized_text(description))
    articles = []
    seen = set()
    for day in day_list:
        for article in index[day]:
            uid = (
                article.get("article_id")
                or article.get("web_url")
                or (day, article["headline"])
            )
            if uid in seen:
                continue
            seen.add(uid)
            articles.append((day, article))
    if not articles or not query:
        return []

    # BM25-like IDF ranking with headline/abstract/keyword field weights.
    vectors = []
    doc_freq = Counter()
    lengths = []
    for _, article in articles:
        weighted = (
            normalized_text(article["headline"]) * 4
            + normalized_text(article["abstract"]) * 2
            + normalized_text(article["snippet"])
            + normalized_text(article["lead_paragraph"])
            + normalized_text(" ".join(article.get("keywords", []))) * 2
        )
        tf = Counter(weighted)
        vectors.append(tf)
        lengths.append(len(weighted))
        doc_freq.update(tf.keys())
    n_docs = len(articles)
    avg_len = max(1.0, sum(lengths) / n_docs)
    ranked = []
    for (day, article), tf, length in zip(articles, vectors, lengths):
        shared = query & tf.keys()
        if not shared:
            continue
        score = 0.0
        for term in shared:
            idf = math.log1p((n_docs - doc_freq[term] + 0.5) / (doc_freq[term] + 0.5))
            frequency = tf[term]
            score += (
                idf
                * frequency
                * 2.2
                / (frequency + 1.2 * (0.25 + 0.75 * length / avg_len))
            )
        if article["business_classification"] == "possible_business_section_unverified":
            score *= 0.75
        text = " ".join(
            str(article.get(k) or "")
            for k in ("headline", "abstract", "lead_paragraph")
        )
        market_terms = sorted(set(s.lower() for s in MARKET_PATTERN.findall(text)))
        impact_terms = sorted(set(s.lower() for s in IMPACT_PATTERN.findall(text)))
        if article["business_classification"] != "business_metadata" or not (
            market_terms and impact_terms
        ):
            continue
        ranked.append(
            (
                score,
                ", ".join(sorted(shared)),
                day,
                article,
                ", ".join(market_terms),
                ", ".join(impact_terms),
            )
        )
    ranked.sort(key=lambda item: (-item[0], item[2], item[3]["headline"]))
    return ranked[:top_n]


def save_output(
    rows: list[dict], columns: list[str], stem: str, complete: bool
) -> None:
    path = FOLDER / f"{stem}{'' if complete else '_partial'}.csv"
    pd.DataFrame(rows, columns=columns).to_csv(path, index=False)
    if complete:
        (FOLDER / f"{stem}_partial.csv").unlink(missing_ok=True)
    print(f"Saved {path.relative_to(ROOT)} ({len(rows)} article rows)", flush=True)


def select_pair(description, front_pages, business, min_shared_terms=1):
    """Require corroborating terms in the two articles covering the event."""
    terms = set(normalized_text(description))
    for overlap, shared, _, front in front_pages:
        if shared < 2 or overlap < 0.35:
            continue
        anchors = terms.intersection(normalized_text(front["headline"]))
        for _, shared_terms, _, article, _, _ in business:
            if len(shared_terms.split(", ")) < 3:
                continue
            summary = article["headline"] + " " + article["abstract"]
            if len(anchors.intersection(normalized_text(summary))) >= min_shared_terms:
                return front["web_url"], article["web_url"]
    return "", ""


def run(args: argparse.Namespace) -> None:
    returns = daily_window("contemporary", sample_end(args.end), 1941)
    events = write_candidates(returns, FOLDER, args.refresh_events)
    events["event_id"] = [
        event_id(day.strftime("%Y-%m-%d"), str(description))
        for day, description in zip(events["date"], events["event"])
    ]
    if events["event_id"].duplicated().any():
        raise SystemExit(
            "Duplicate event/date combinations found: please deduplicate candidates.csv"
        )

    # A1 date...date+2, Business date...date+(business_days-1).
    n_days = max(args.frontpage_days, args.business_days)
    required = {
        (date_value + timedelta(days=offset)).date()
        for date_value in events["date"]
        for offset in range(n_days)
    }
    print(
        f"{len(events)} events; {len(required)} unique dates over "
        f"{args.frontpage_days} A1 days and {args.business_days} business days "
        f"per event. A month requires exactly ONE API request.\n",
        flush=True,
    )
    completed, reason = acquire_days(required, RequestBudget(args.max_downloads))
    a1_index, business_index = load_daily_index(completed)
    a1_output, business_output, overview = [], [], []
    stricter_selections = {"strict": (2, {}), "very_strict": (3, {})}
    complete_events = 0

    for no, event in enumerate(events.itertuples(index=False), start=1):
        event_date = event.date.date().isoformat()
        description = str(event.event)
        uid = event.event_id
        a1_days = [
            (event.date + timedelta(days=i)).date().isoformat()
            for i in range(args.frontpage_days)
        ]
        biz_days = [
            (event.date + timedelta(days=i)).date().isoformat()
            for i in range(args.business_days)
        ]
        a1_ready = all(d in a1_index for d in a1_days)
        business_ready = all(d in business_index for d in biz_days)
        if a1_ready and business_ready:
            complete_events += 1
        a1_matches = (
            rank_a1(description, a1_days, a1_index, args.frontpage_top)
            if a1_ready
            else []
        )
        biz_matches = (
            rank_business(description, biz_days, business_index, args.business_top)
            if business_ready
            else []
        )
        if a1_ready:
            for rank, (ratio, shared, date_str, item) in enumerate(a1_matches, 1):
                a1_output.append(
                    {
                        "event_date": event_date,
                        "event": description,
                        "rank": rank,
                        "headline_overlap": ratio,
                        "shared_words": shared,
                        "article_date": date_str,
                        "print_section": item["print_section"],
                        "headline": item["headline"],
                        "article_url": item["web_url"],
                    }
                )
            if not a1_matches:
                a1_output.append({"event_date": event_date, "event": description})
        if business_ready:
            for rank, (
                score,
                shared,
                date_str,
                item,
                market_terms,
                impact_terms,
            ) in enumerate(biz_matches, 1):
                business_output.append(
                    {
                        "event_id": uid,
                        "event_date": event_date,
                        "event": description,
                        "rank": rank,
                        "match_score": round(score, 6),
                        "shared_terms": shared,
                        "article_date": date_str,
                        "print_section": item["print_section"],
                        "print_page": item["print_page"],
                        "section_name": item["section_name"],
                        "news_desk": item["news_desk"],
                        "business_classification": item["business_classification"],
                        "headline": item["headline"],
                        "abstract": item["abstract"],
                        "lead_paragraph": item["lead_paragraph"],
                        "market_terms": market_terms,
                        "impact_terms": impact_terms,
                        "article_url": item["web_url"],
                    }
                )
            if not biz_matches:
                business_output.append(
                    {"event_id": uid, "event_date": event_date, "event": description}
                )

        front_url, business_url = select_pair(description, a1_matches, biz_matches)
        if front_url and business_url:
            for threshold, pairs in stricter_selections.values():
                pair = select_pair(
                    description, a1_matches, biz_matches, min_shared_terms=threshold
                )
                if all(pair):
                    pairs[uid] = pair
        overview.append(
            {
                "event_id": uid,
                "a1_data_complete": a1_ready,
                "business_data_complete": business_ready,
                "frontpage_article_url": front_url,
                "business_article_url": business_url,
                "final_selected": bool(front_url and business_url)
                if a1_ready and business_ready
                else None,
            }
        )
        if no % 100 == 0 or no == len(events):
            print(f"Matched events: {no}/{len(events)}", flush=True)

    all_complete = complete_events == len(events)
    FOLDER.mkdir(parents=True, exist_ok=True)
    save_output(a1_output, A1_COLUMNS, "nyt_shortlist", all_complete)
    save_output(business_output, BUSINESS_COLUMNS, "nyt_business_matches", all_complete)
    status = events.merge(
        pd.DataFrame(
            overview,
            columns=[
                "event_id",
                "a1_data_complete",
                "business_data_complete",
                "frontpage_article_url",
                "business_article_url",
                "final_selected",
            ],
        ),
        on="event_id",
        validate="one_to_one",
    )
    status.to_csv(FOLDER / "nyt_event_status.csv", index=False)
    selected = status.loc[status.final_selected.eq(True)]
    save_output(
        selected.to_dict("records"), selected.columns, "table3_filtered", all_complete
    )
    for name, (_, pairs) in stricter_selections.items():
        subset = selected[selected.event_id.isin(pairs)].copy()
        for column, index in (
            ("frontpage_article_url", 0),
            ("business_article_url", 1),
        ):
            subset[column] = [pairs[uid][index] for uid in subset.event_id]
        save_output(
            subset.to_dict("records"),
            subset.columns,
            f"table3_filtered_{name}",
            all_complete,
        )
    if reason:
        print(f"Download paused: {reason}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--max-downloads",
        type=int,
        default=450,
        help="Maximum NEW monthly Archive requests this run (default: 450; 0=offline)",
    )
    parser.add_argument(
        "--frontpage-days",
        type=int,
        default=3,
        help="Check event date and subsequent days for A1 candidates (default: 3)",
    )
    parser.add_argument(
        "--business-days",
        type=int,
        default=5,
        help="Check event date and subsequent days for Business coverage (default: 5)",
    )
    parser.add_argument(
        "--frontpage-top", type=int, default=3, help="A1 matches per event (default: 3)"
    )
    parser.add_argument(
        "--business-top",
        type=int,
        default=5,
        help="Business matches per event (default: 5)",
    )
    parser.add_argument("--end", help="Contemporary sample ceiling (YYYY-MM)")
    parser.add_argument(
        "--refresh-events", action="store_true", help="Refresh Wikipedia chronologies"
    )
    args = parser.parse_args()
    if args.end and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", args.end):
        parser.error("--end requires YYYY-MM")
    for field in ("frontpage_days", "business_days", "frontpage_top", "business_top"):
        if getattr(args, field) < 1:
            parser.error(f"--{field.replace('_', '-')} must be >= 1")
    if args.max_downloads < 0:
        parser.error("--max-downloads must be >= 0")
    run(args)


if __name__ == "__main__":
    main()
