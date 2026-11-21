"""Build monthly proxy panel; explicitly flag the single unavailable CPI month."""

import io
import re
import json
import hashlib
import zipfile
import argparse
import numpy as np
import pandas as pd
from pathlib import Path

from data import index_returns
from download import SOURCES

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data/raw"


def fred(sid):
    x = pd.read_csv(RAW / (sid + ".csv"), na_values=["."])
    idx = pd.PeriodIndex(pd.to_datetime(x.iloc[:, 0]), freq="M")
    assert idx.is_unique, sid

    return pd.Series(
        pd.to_numeric(x.iloc[:, 1], errors="raise").to_numpy(), index=idx, name=sid
    )


def french(name, digits=6, section=None):
    with zipfile.ZipFile(RAW / name) as z:
        s = z.read(z.namelist()[0]).decode("utf-8-sig")

    if section:
        assert section in s
        s = s.split(section, 1)[1]

    lines = s.splitlines()
    rows = []
    header = None

    for i, line in enumerate(lines):
        if re.match(r"^\s*\d{" + str(digits) + r"},", line):
            if header is None:
                header = lines[i - 1]
            rows.append(line)
        elif rows:
            break

    assert rows, name

    out = pd.read_csv(io.StringIO(header + "\n" + "\n".join(rows)), index_col=0)
    out.columns = out.columns.str.strip()
    out = out.replace([-99.99, -999], np.nan)
    dt = pd.to_datetime(
        out.index.astype(str), format="%Y%m" if digits == 6 else "%Y%m%d"
    )
    out.index = dt.to_period("M") if digits == 6 else dt

    assert out.index.is_unique

    return out


def nber(name):
    x = pd.read_csv(
        RAW / (name + ".dat"),
        sep=r"\s+",
        names=["year", "month", "value"],
        na_values=["."],
    )
    idx = pd.PeriodIndex.from_fields(year=x.year, month=x.month, freq="M")

    return pd.Series(x.value.to_numpy(), index=idx).dropna()


def size_portfolio_payout(total_file, price_file):
    section = "Value Weight Returns -- Monthly"
    groups = ["Lo 30", "Med 40", "Hi 30"]
    totals = french(total_file, section=section)[groups] / 100
    prices = french(price_file, section=section)[groups] / 100
    counts = french(total_file, section="Number of Firms in Portfolios")[groups]
    sizes = french(total_file, section="Average Firm Size")[groups]
    # French reports beginning-of-period capitalization for each return month.
    caps = counts * sizes
    weights = caps.div(caps.sum(axis=1, min_count=3), axis=0)
    broad_price = (prices * weights).sum(axis=1, min_count=3)
    broad_yield = ((totals - prices) * weights).sum(axis=1, min_count=3)
    if broad_price.isna().any() or not broad_yield.gt(0).all():
        raise ValueError("Incomplete size portfolios or nonpositive aggregate payout")
    broad_payout = broad_yield * (1 + broad_price).cumprod().shift(1, fill_value=1)
    return broad_payout, totals["Hi 30"], prices["Hi 30"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target-end", default="2026-10")
    args = ap.parse_args()
    provenance = json.loads((ROOT / "data/provenance.json").read_text())

    for name in SOURCES:
        rec = provenance.get(name, {})
        if (
            rec.get("status") != "ok"
            or hashlib.sha256((RAW / name).read_bytes()).hexdigest() != rec["sha256"]
        ):
            raise ValueError(f"Missing or unverified required input: {name}")

    out = ROOT / "data/processed"
    out.mkdir(exist_ok=True)
    idx = pd.period_range("1919-01", args.target_end, freq="M")
    panel = pd.DataFrame(index=idx)
    panel.index.name = "month"

    for sid in [
        "CPIAUCNS",
        "INDPRO",
        "M1SL",
        "AAA",
        "TB3MS",
        "M1329AUSM193NNBR",
    ]:
        panel[sid] = fred(sid)

    panel["CPI_observed"] = panel.CPIAUCNS
    panel["CPI_imputed"] = False

    # October 2025 CPI was not collected during the federal shutdown.
    # Use a labeled geometric interpolation only for the continuous-panel analysis.
    # The estimation script also excludes all affected current/lag rows as a sensitivity.
    gap = pd.Period("2025-10", "M")
    if gap in panel.index and pd.isna(panel.loc[gap, "CPIAUCNS"]):
        neighbors = panel.loc[[gap - 1, gap + 1], "CPIAUCNS"]
        assert neighbors.notna().all()
        panel.loc[gap, "CPIAUCNS"] = np.exp(np.log(neighbors).mean())
        panel.loc[gap, "CPI_imputed"] = True

    # Link historical narrow money to modern M1 at the first overlap, Jan 1959.
    hist = pd.concat([nber("m14174a"), nber("m14174c")]).sort_index()

    assert hist.index.is_unique

    anchor = pd.Period("1959-01", "M")
    factor = panel.loc[anchor, "M1SL"] / hist.loc[anchor]
    panel["historical_narrow_money"] = hist
    panel["money_linked"] = panel.M1SL.combine_first(hist * factor)

    # 1920-1933 Treasury notes/certificates, then TB3MS. No interpolated gap.
    panel["short_percent"] = panel.TB3MS.combine_first(panel.M1329AUSM193NNBR)
    ff = french("french_monthly.zip")
    panel["nominal_return"] = (ff["Mkt-RF"] + ff.RF) / 100
    rd = index_returns()
    panel["mean_daily_squared_return"] = (
        rd.pow(2).groupby(rd.index.to_period("M")).mean()
    )

    broad_payout, total, exdiv = size_portfolio_payout(
        "size_total.zip", "size_exdiv.zip"
    )
    panel["dividends_all_sizes"] = np.log(broad_payout / panel.CPIAUCNS)

    assert total.index.equals(exdiv.index)

    price_start = (1 + exdiv).cumprod().shift(1, fill_value=1)
    implied = (total - exdiv) * price_start

    if (implied <= 0).any():
        raise ValueError(
            "Nonpositive implied cash distributions: rounding or construction issue"
        )

    panel["large_stock_dividend_proxy"] = implied
    panel["large_stock_total_return"] = total
    panel["inflation_simple"] = panel.CPIAUCNS.pct_change(fill_method=None)
    panel["inflation_log"] = np.log(panel.CPIAUCNS).diff()
    panel["real_return"] = (1 + panel.nominal_return) / (1 + panel.inflation_simple) - 1
    panel["real_log_return"] = np.log1p(panel.nominal_return) - panel.inflation_log
    positive = [
        "CPIAUCNS",
        "INDPRO",
        "money_linked",
        "mean_daily_squared_return",
    ]

    for c in positive:
        assert (panel[c].dropna() > 0).all(), c

    panel["dividends_cash_proxy"] = np.log(
        panel.large_stock_dividend_proxy / panel.CPIAUCNS
    )
    panel["dividends"] = panel.dividends_all_sizes
    panel["production"] = np.log(panel.INDPRO)
    panel["money"] = np.log(panel.money_linked / panel.CPIAUCNS)
    panel["long_rate"] = panel.AAA / 100
    panel["short_rate"] = panel.short_percent / 100
    panel["inflation"] = panel.inflation_simple
    panel["volatility"] = np.log(panel.mean_daily_squared_return)

    assert not np.isinf(panel.select_dtypes("number").to_numpy()).any()

    panel.to_csv(out / "monthly_panel.csv", float_format="%.12g")
    coverage = []

    for col in panel:
        v = panel[col].dropna()
        coverage.append(
            dict(
                variable=col,
                first=str(v.index.min()),
                last=str(v.index.max()),
                n=len(v),
                internal_missing=int(
                    panel.loc[v.index.min() : v.index.max(), col].isna().sum()
                ),
            )
        )

    pd.DataFrame(coverage).to_csv(out / "coverage.csv", index=False)
    (out / "construction.json").write_text(
        json.dumps(
            {
                "snapshot_as_of": "2026-11-18",
                "target_end": args.target_end,
                "money_link_date": str(anchor),
                "historical_money_multiplier": float(factor),
                "stock_universe": "French market: eligible NYSE/AMEX/NASDAQ common stocks, not NYSE only",
                "dividend_primary": "All-size implied payouts for historical Table 1",
                "dividend_sensitivity": "Hi30 total minus ex-dividend monthly return times lagged synthetic price index",
                "volatility_proxy": "log mean squared daily S&P price returns",
                "CPI_imputation": "2025-10 only: geometric mean of observed 2025-09 and 2025-11; flagged; exclusion sensitivity",
                "nominal_return_formula": "(Mkt-RF + RF) / 100",
                "real_return_formula": "(1+nominal_return)/(CPI_t/CPI_t-1)-1",
                "rate_units": "annual decimal yields; inflation is simple monthly decimal change",
                "M1_break": "As-published series includes May 2020 redefinition",
            },
            indent=2,
        )
        + "\n"
    )

    print(pd.DataFrame(coverage).tail(8).to_string(index=False))


if __name__ == "__main__":
    main()
