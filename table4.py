"""Section 2. Rank absolute one-day S&P price movements before reading coverage."""

import numpy as np
import pandas as pd

from data import daily_window, options, save
from estimate import ROOT, markdown


def ranked_sessions(returns):
    if len(returns) < 50:
        raise ValueError("Fewer than 50 daily observations")
    days = returns.abs().sort_values(ascending=False, kind="stable").head(50).index
    rows = returns.loc[days].rename("computed_pct").rename_axis("date").reset_index()
    rows.insert(0, "rank", range(1, len(rows) + 1))
    return rows


def main():
    mode, end = options(4)
    returns = daily_window(mode, end, 1946)
    rows = ranked_sessions(returns)
    published = pd.read_csv(
        ROOT / "references/table4_published.csv", parse_dates=["date"]
    )
    published["published_rank"] = np.arange(1, len(published) + 1)
    # One date occurs twice in print with different signed changes and accounts.
    # Resolve only that ambiguity using the signed return.
    matched_ranks = []
    accounts = []
    for row in rows.itertuples():
        matches = published[published.date == row.date]
        if len(matches) > 1:
            matches = matches[(matches.published_pct - row.computed_pct).abs() < 0.015]
        matched_ranks.append(
            matches.published_rank.iloc[0] if len(matches) == 1 else None
        )
        if len(matches) == 1:
            entry = matches.iloc[0]
            accounts.append(
                (
                    entry.account,
                    f"CPS Table 4, rank {entry.published_rank} (NYT summary)",
                )
            )
        else:
            accounts.append((None, "NYT account unverified"))
    rows[["reported_account", "source"]] = pd.DataFrame(accounts, index=rows.index)
    if mode == "contemporary":
        path = ROOT / "outputs/contemporary/table4/nyt_accounts.csv"
        if path.exists():
            reports = pd.read_csv(path, parse_dates=["date"]).set_index("date")
            headlines = rows.date.map(reports.headline)
            use = rows.reported_account.isna() & headlines.notna()
            if "coverage" in reports:
                rows["coverage"] = np.where(
                    rows.reported_account.notna(), "Published account", "Unmatched"
                )
                rows.loc[use, "coverage"] = rows.loc[use, "date"].map(reports.coverage)
            rows.loc[use, "reported_account"] = headlines[use]
            rows.loc[use, "source"] = rows.loc[use, "date"].map(reports.article_url)
    notes = (
        f"Ranked {len(returns):,} daily S&P index price returns from {returns.index[0]:%Y-%m-%d} "
        f"to {returns.index[-1]:%Y-%m-%d}. Source vintage 18 November 2026. "
        "Rank uses absolute unrounded close-to-close return; the displayed change retains its sign. "
        "Ties retain date order. Attributions are press accounts. A blank means the account has not been verified."
    )
    if mode == "original":
        rows["published_rank"] = pd.Series(matched_ranks, dtype="Int64")
        rows["published_pct"] = rows.published_rank.map(
            published.set_index("published_rank").published_pct
        )
        rows["return_delta_pp"] = rows.computed_pct - rows.published_pct
        rows["rank_delta"] = rows["rank"] - rows.published_rank
        notes += " Differences are reproduced minus published. A positive rank difference means a lower position."
        overlap = len(set(rows.date).intersection(published.date))
        notes += (
            f" The paper’s 50 entries include {published.date.nunique()} distinct dates, "
            f"of which {overlap} occur in this independent ranking. It prints 20 October 1987 "
            "twice with different returns. Its end date is unspecified; this run uses year-end 1987. "
            "See references/table4_published.csv for all printed dates and percentages."
        )
        unmatched = published[
            ~published.published_rank.isin(rows.published_rank.dropna())
        ]
        notes += "\n\n### Published entries without a matched rank\n\n" + markdown(
            unmatched[["published_rank", "date", "published_pct"]]
        )
    save(
        4,
        mode,
        rows,
        rows.assign(date=rows.date.dt.strftime("%Y-%m-%d")).round(2).astype(object),
        notes,
        target=published[["published_rank", "date", "published_pct", "account"]],
    )


if __name__ == "__main__":
    main()
