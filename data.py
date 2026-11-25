"""Offline inputs shared by the four paper tables."""

import argparse
import json
import re
import zipfile

import numpy as np
import pandas as pd

from estimate import ROOT, VARIABLES, load_panel, markdown

ANNUAL = (
    "Annual panel unavailable. The 1871–1986 specification uses January-to-January "
    "Cowles/S&P returns, annual payouts, historical output (GNP in the text, NNP "
    "in the table note), real M1, long yields, six-month commercial paper, NNP "
    "deflator inflation and summed squared monthly returns. The matching annual "
    "panel is absent. Aggregating the monthly proxies would change the experiment."
)


def options(number):
    parser = argparse.ArgumentParser(description=f"Generate paper Table {number}")
    group = parser.add_mutually_exclusive_group(required=True)
    for mode in ("original", "contemporary"):
        group.add_argument("--" + mode, dest="mode", action="store_const", const=mode)
    parser.add_argument("--end", help="Contemporary sample ceiling (YYYY-MM)")
    if number == 3:
        parser.add_argument(
            "--refresh-events",
            action="store_true",
            help="Fetch fresh contemporary event chronologies",
        )
    args = parser.parse_args()

    if number == 3 and args.refresh_events and args.mode == "original":
        parser.error("--refresh-events requires --contemporary")

    if args.end and (
        args.mode == "original" or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", args.end)
    ):
        parser.error("--end requires --contemporary and YYYY-MM")

    end = sample_end(args.end)
    if number == 3:
        return args.mode, end, args.refresh_events

    return args.mode, end


def sample_end(end=None):
    # Bound default runs to the last completed month of the saved vintage.
    stamp = json.loads((ROOT / "data/provenance.json").read_text())
    vintage = pd.Timestamp(
        (stamp.get("SP500.csv") or stamp["sp500_recent.json"])["retrieved_utc"]
    )
    last_month = pd.Period(vintage.date(), "M") - 1

    return min(pd.Period(end, "M"), last_month) if end else last_month


def index_returns():
    raw = ROOT / "data/raw"
    old = pd.read_csv(
        raw / "sp500_history.csv", index_col="Date", parse_dates=True
    ).Close

    if (raw / "SP500.csv").exists():
        # FRED includes holidays with missing closes. Compute returns across trading days.
        new = pd.read_csv(
            raw / "SP500.csv", index_col=0, parse_dates=True, na_values=["."]
        )["SP500"].dropna()
    else:
        # Support offline snapshots downloaded before the switch to FRED.
        chart = json.loads((raw / "sp500_recent.json").read_bytes())["chart"]["result"][
            0
        ]
        dates = pd.to_datetime(chart["timestamp"], unit="s", utc=True).tz_convert(
            "America/New_York"
        )
        new = pd.Series(
            chart["indicators"]["quote"][0]["close"],
            index=dates.tz_localize(None).normalize(),
        )
    for series in (old, new):
        if (
            not series.index.is_unique
            or not series.index.is_monotonic_increasing
            or not (series > 0).all()
        ):
            raise ValueError("Invalid daily index observations")

    # Validate the last ten trading sessions at the handoff. Earlier vintage revisions
    # in the overlap do not enter the appended returns.
    overlap = old.index[-10:]
    if (
        len(overlap) < 10
        or not overlap.isin(new.index).all()
        or not np.allclose(old.loc[overlap], new.loc[overlap], atol=0.011, rtol=0)
    ):
        raise ValueError("Historical and recent closes do not agree at the splice")

    close = pd.concat([old, new.loc[new.index > old.index[-1]]])
    later = close.pct_change(fill_method=None).dropna()

    with zipfile.ZipFile(raw / "stkdatd.zip") as archive:
        with archive.open("STKDATD.DAT") as handle:
            early = pd.read_fwf(
                handle,
                widths=[8, 10, 10, 10],
                names=["date", "total", "price", "dividend"],
            )
    early.index = pd.to_datetime(early.date.astype(str), format="%Y%m%d")

    # The earlier segment is Dow Jones. Use only the documented S&P segment.
    early = early.price.loc["1928-01-04":"1962-07-02"]
    if (
        not early.index.is_unique
        or early.isna().any()
        or later.index[later.index > early.index[-1]][0] != pd.Timestamp("1962-07-03")
    ):
        raise ValueError("Invalid Schwert/Yahoo splice")

    return pd.concat(
        [later.loc[:"1928-01-03"], early, later.loc["1962-07-03":]]
    ).rename("return")


def monthly(mode, end, dividend_column="dividends_cash_proxy"):
    panel = load_panel(ROOT / "data/processed/monthly_panel.csv")
    daily = index_returns()
    vol = daily.pow(2).groupby(daily.index.to_period("M")).mean()
    panel["volatility"] = np.log(vol)
    panel["dividends"] = panel[dividend_column]

    if mode == "original":
        return panel, [
            ("1926–1985", pd.Period("1926-01", "M"), pd.Period("1985-12", "M")),
            ("1946–1985", pd.Period("1946-01", "M"), pd.Period("1985-12", "M")),
        ]

    complete = panel.loc[:end, VARIABLES + ["real_return"]].dropna()
    if complete.empty:
        raise ValueError("No complete monthly observations through requested endpoint")

    last = complete.index[-1]
    if len(complete.loc[last - 599 : last]) != 600:
        raise ValueError("The requested window lacks 600 consecutive complete months")

    return panel, [("Contemporary", last - 599, last)]


def save(number, mode, frame, display, notes, *, target=None):
    folder = ROOT / "outputs" / mode / f"table{number}"
    folder.mkdir(parents=True, exist_ok=True)
    frame.to_csv(folder / "table.csv", index=False)
    sections = [f"# Table {number} · {mode}"]

    if mode == "original":
        sections.extend(["## Published target", markdown(target), "## Reproduction"])
    sections.append(markdown(display))

    if mode == "original":
        sections.append("## Comparisons and notes")
    sections.append(notes)
    (folder / "table.md").write_text("\n\n".join(sections) + "\n")

    print(folder / "table.md")


MONTHLY_NOTES = (
    "Public-data approximation, 18 November 2026 vintage. Monthly real returns use the Kenneth French "
    "market total return and simple CPI deflation. Monthly payouts are implied by the Hi30 portfolio’s "
    "total and ex-dividend returns, scaled by its prior ex-dividend index and deflated by CPI. "
    "These universes differ from each other and the paper’s NYSE portfolio. Volatility uses the log "
    "mean squared daily S&P price change (fractional returns). Schwert includes historical Saturday "
    "sessions through the 1962 splice. October 2025 CPI is interpolated and flagged. M1 retains its May 2020 definition break. "
    "See DATA_SOURCES.md and METHODS.md for the macro splices, vintage and units. "
    "All fits use revised data and measure retrospective association."
)


def daily_window(mode, end, first_year):
    daily = index_returns() * 100
    if mode == "original":
        return daily.loc[str(first_year) : "1987"]

    # Exclude the current partial month even if the raw file contains quotes.
    latest = daily.index[-1]
    month = latest.to_period("M")

    if (
        latest < month.end_time.normalize()
        and (latest + pd.offsets.BDay()).to_period("M") == month
    ):
        month -= 1

    last = min(end, month)
    start = (last - 599).start_time
    if start < daily.index[0]:
        raise ValueError("Daily file lacks the requested 50-year history")

    return daily.loc[start : last.end_time]
