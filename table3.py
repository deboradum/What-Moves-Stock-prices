"""Section 2. Measure price changes on independently selected event dates."""

import pandas as pd

from data import daily_window, index_returns, options, save
from estimate import ROOT, markdown


CLOSED_DATE_NOTE = (
    "For a date without a quoted session, the return comes from the preceding or "
    "following trading session with the larger absolute return. Ties use the earlier session. "
    "The return_date column identifies the session used."
)


def match_returns(events, daily):
    dates = events.date
    previous = daily.reindex(dates, method="ffill")
    following = daily.reindex(dates, method="bfill")
    take_next = following.abs().gt(previous.abs()) | previous.isna()
    sessions = daily.index.to_series()
    matched = sessions.reindex(dates, method="ffill").where(
        ~take_next, sessions.reindex(dates, method="bfill")
    )
    return events.assign(
        return_date=matched.to_numpy(),
        computed_pct=previous.where(~take_next, following).to_numpy(),
    )


def absolute_summary(samples):
    rows = []
    for label, series in samples:
        moves = series.dropna().abs()
        rows.append((label, len(moves), moves.mean(), moves.std(ddof=1)))
    return pd.DataFrame(
        rows,
        columns=[
            "Sample",
            "Observations",
            "Mean absolute return (%)",
            "Sample SD of absolute returns (%)",
        ],
    )


def main():
    mode, end, refresh = options(3)
    returns = daily_window(mode, end, 1941)
    events = pd.read_csv(ROOT / "references/table3_published.csv", parse_dates=["date"])
    published = events
    events = events[events.date.between(returns.index[0], returns.index[-1])].copy()
    events["selection_source"] = "CPS Table 3, PDF pp. 17–18"
    daily = index_returns().dropna() * 100
    events = match_returns(events, daily)
    observed = events.computed_pct.dropna()
    notes = (
        f"Index window {returns.index[0]:%Y-%m-%d} to {returns.index[-1]:%Y-%m-%d}. "
        f"{CLOSED_DATE_NOTE} The authors’ electoral, political and military "
        "event dates can differ from the date the event first occurred. Repeated dates for developing "
        "stories are retained. Source for prices: Schwert capital-gain returns through 2 July 1962 and S&P price index closes thereafter (historical Yahoo series extended with FRED SP500 in current downloads), November 2026 vintage.\n\n"
    )
    if mode == "original":
        events["delta_pp"] = events.computed_pct - events.published_pct
        summary = pd.DataFrame(
            [
                ("Event days", "Mean absolute return", 1.46, observed.abs().mean()),
                ("Event days", "Sample SD of signed returns", 2.08, observed.std()),
                (
                    "All trading days",
                    "Mean absolute return",
                    0.56,
                    returns.abs().mean(),
                ),
                (
                    "All trading days",
                    "Sample SD of signed returns",
                    0.82,
                    returns.std(),
                ),
            ],
            columns=["Sample", "Metric", "Paper (%)", "Reproduced (%)"],
        )
        summary["Δ (pp)"] = summary["Reproduced (%)"] - summary["Paper (%)"]
        notes += (
            "Return differences are reproduction minus paper in percentage points.\n\n"
            + markdown(summary.round(2))
        )
        absolute = absolute_summary(
            [("Event rows", observed), ("All trading days", returns)]
        )
        notes += "\n\n## Absolute returns\n\n" + markdown(absolute.round(3))
    else:
        folder = ROOT / "outputs/contemporary/table3"
        events["review_status"] = "Screened by CPS"
        sections = [
            "# Table 3 · contemporary",
            f"Each selection includes the same {len(events)} published events. "
            "NYT matches use front-page headlines and business coverage with market-impact terms. "
            f"{CLOSED_DATE_NOTE} "
            "Chronology text by Wikipedia contributors ([CC BY-SA](https://creativecommons.org/licenses/by-sa/4.0/)).",
        ]
        frames = []
        labels = []
        for label, suffix, threshold in (
            ("Very strict", "_very_strict", 3),
            ("Strict", "_strict", 2),
            ("Standard", "", 1),
        ):
            stem = f"table3_filtered{suffix}"
            path = folder / f"{stem}.csv"
            if (
                refresh
                or not path.exists()
                or (folder / f"{stem}_partial.csv").exists()
            ):
                extra = " --refresh-events" if refresh else ""
                raise SystemExit(
                    f"Complete preparation first: python prepare_table_3.py --end {end}{extra}"
                )
            selected = pd.read_csv(path, parse_dates=["date"])
            selected = selected[
                selected.date.between(
                    returns.index[0].to_period("M").start_time,
                    returns.index[-1].to_period("M").end_time,
                )
            ].copy()
            selected = match_returns(selected, daily)
            selected["review_status"] = "Automatic NYT match"
            frame = pd.concat(
                [
                    events,
                    selected.reindex(
                        columns=[
                            *events.columns,
                            "frontpage_article_url",
                            "business_article_url",
                        ]
                    ),
                ],
                ignore_index=True,
            ).sort_values("date", kind="stable")
            display = frame.assign(date=frame.date.dt.strftime("%Y-%m-%d")).round(2)
            sections.extend(
                [
                    f"## {label} · {len(frame)} events",
                    f"Minimum shared terms across the event and both articles: {threshold}.",
                    markdown(display),
                ]
            )
            labels.append(label)
            frames.append(frame.assign(selection=label))
        samples = [(label, frame.computed_pct) for label, frame in zip(labels, frames)]
        absolute = absolute_summary(samples + [("All trading days", returns)])
        sections[2:2] = [
            "## Absolute returns",
            f"Window {returns.index[0]:%Y-%m-%d} through {returns.index[-1]:%Y-%m-%d}. "
            "Each event counts once within its selection, including events matched to the same session. "
            "The baseline counts each trading session once.",
            markdown(absolute.round(3)),
        ]
        (folder / "table.md").write_text("\n\n".join(sections) + "\n")
        pd.concat(frames, ignore_index=True).to_csv(folder / "table.csv", index=False)
        print(folder / "table.md")
        return
    save(
        3,
        mode,
        events,
        events.assign(date=events.date.dt.strftime("%Y-%m-%d")).round(2),
        notes,
        target=published,
    )


if __name__ == "__main__":
    main()
