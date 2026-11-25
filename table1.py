"""Section 1.1. Real returns on innovations from a seven-variable monthly VAR."""

import pandas as pd

from data import ANNUAL, MONTHLY_NOTES, monthly, options, save
from estimate import LAGS, ROOT, fit_two_stage, markdown


def estimates(panel, windows):
    rows, display = [], []
    for sample, start, last in windows:
        for p in LAGS:
            fit, coefficients, _, _ = fit_two_stage(panel, start, last, p)
            info = dict(
                sample=sample,
                lags=p,
                start=fit["start"],
                end=fit["end"],
                n=fit["n"],
                adj_r2=fit["adj_r2"],
            )
            row = {**info, "adj_r2": round(fit["adj_r2"], 3)}
            for c in coefficients.itertuples():
                rows.append(
                    {
                        **info,
                        "variable": c.variable,
                        "coefficient": c.coefficient,
                        "se": c.se_ols,
                    }
                )
                row[c.variable] = f"{c.coefficient:.3f} ({c.se_ols:.3f})"
            display.append(row)

    return pd.DataFrame(rows), pd.DataFrame(display)


def main():
    mode, end = options(1)
    panel, windows = monthly(mode, end, dividend_column="dividends_all_sizes")
    if mode == "original":
        panel["inflation"] *= 12
        panel["dividends"] = panel.dividends_cash_proxy
        previous, _ = estimates(panel, windows)
        bills = pd.read_csv(
            ROOT / "references/table1_early_bills.csv", index_col="month"
        )
        bills.index = pd.PeriodIndex(bills.index, freq="M")
        panel.loc[bills.index, "short_rate"] = bills.auction_yield_percent / 100
        hi30, _ = estimates(panel, windows)
        panel["dividends"] = panel.dividends_all_sizes
    rows, display = estimates(panel, windows)
    target = None
    comparisons = ""
    if mode == "original":
        paper = pd.read_csv(ROOT / "references/table1_published.csv")
        paper["sample"] = paper["sample"].str.replace("-", "–")
        paper = paper.rename(columns={"p": "lags", "se_ols": "se"})
        target = paper.assign(
            estimate=[
                f"{c:.3f} ({se:.3f})" for c, se in zip(paper.coefficient, paper.se)
            ]
        ).pivot(
            index=["sample", "lags", "adj_r2"], columns="variable", values="estimate"
        )
        target = target[paper.variable.unique()].reset_index()
        # Annual panel, transcribed from the bottom panel of published Table 1.
        annual = [
            [
                1,
                0.168,
                0.207,
                0.076,
                0.299,
                0.060,
                1.098,
                0.384,
                1.819,
                2.554,
                -3.125,
                1.370,
                -0.234,
                0.323,
                0.026,
                0.028,
            ],
            [
                2,
                0.147,
                0.186,
                0.082,
                0.293,
                0.061,
                0.895,
                0.398,
                2.218,
                2.587,
                -2.340,
                1.435,
                -0.159,
                0.341,
                0.025,
                0.029,
            ],
            [
                3,
                0.153,
                0.181,
                0.083,
                0.287,
                0.062,
                0.963,
                0.408,
                1.257,
                2.571,
                -2.484,
                1.452,
                -0.169,
                0.368,
                0.036,
                0.029,
            ],
            [
                5,
                0.195,
                0.156,
                0.085,
                0.293,
                0.065,
                1.132,
                0.419,
                0.448,
                2.647,
                -3.813,
                1.641,
                -0.116,
                0.393,
                0.025,
                0.029,
            ],
        ]
        for lag, r2, *pairs in annual:
            target.loc[len(target)] = [
                "1871–1986 (annual)",
                lag,
                r2,
                *[f"{c:.3f} ({se:.3f})" for c, se in zip(pairs[::2], pairs[1::2])],
            ]
        keys = ["sample", "lags", "variable"]
        metrics = ["coefficient", "se", "adj_r2"]
        rows = rows.merge(
            paper[keys + metrics],
            on=keys,
            how="left",
            suffixes=("", "_paper"),
            validate="one_to_one",
        )
        for metric in metrics:
            delta = rows[metric] - rows[metric + "_paper"]
            if metric == "adj_r2":
                rows["adj_r2_delta_pp"] = 100 * delta
            else:
                rows[metric + "_delta"] = delta
        comparisons = "Differences are reproduction minus paper. Standard errors are conventional OLS.\n"
        for sample, group in rows.groupby("sample", sort=False):
            comparisons += f"\n## {sample}\n\n"
            fits = group.drop_duplicates("lags").copy()
            fits[["adj_r2", "adj_r2_paper"]] *= 100
            comparisons += markdown(
                fits[["lags", "adj_r2_paper", "adj_r2", "adj_r2_delta_pp"]]
                .rename(
                    columns={
                        "adj_r2_paper": "Paper R² (adjusted, %)",
                        "adj_r2": "Reproduced (%)",
                        "adj_r2_delta_pp": "Δ (pp)",
                    }
                )
                .round(2)
            )
            for lag, estimates_at_lag in group.groupby("lags"):
                comparisons += f"\n### {lag} lags\n\n" + markdown(
                    estimates_at_lag[
                        [
                            "variable",
                            "coefficient_paper",
                            "coefficient",
                            "coefficient_delta",
                            "se_paper",
                            "se",
                            "se_delta",
                        ]
                    ].round(3)
                )
    source_notes = MONTHLY_NOTES.replace(
        "Hi30 portfolio’s", "combined French size portfolios’"
    )
    notes = (
        "Coefficient (conventional second-stage OLS standard error). Each window has its own VAR "
        "with an intercept, trend and month indicators. Stage two includes an intercept and trend. "
        "Available presample lags precede the window. "
        + (
            "Inflation is 12 times the monthly CPI change in decimals. Annualization is an assumed reporting convention."
            if mode == "original"
            else "Inflation uses monthly decimals."
        )
        + "\n\n"
        + comparisons
        + "\n"
        + source_notes
        + "\n\n"
        + ANNUAL
    )
    if mode == "original":
        notes += (
            "\n\nThe short rate uses NBER three-month bill auction discounts from February 1931 "
            "through December 1933 (FRED M1329BUSM193NNBR), then secondary-market bills. "
            "proxy_checks.csv compares the prior splice and matched Hi30 returns on the same dates. "
            "Annualized inflation columns express the same estimate per unit of 12 × monthly inflation."
        )
        gaps = rows.assign(
            gap=rows.coefficient_delta.abs() / rows.se_paper
        ).pivot_table(
            index="variable", columns="sample", values="gap", aggfunc="mean", sort=False
        )
        notes += "\n\n## Mean `abs(coefficient_delta) / paper_standard_error` across lag specifications\n\n"
        notes += markdown(gaps.round(2).reset_index())
    save(1, mode, rows, display, notes, target=target)
    if mode == "original":
        matched = panel.assign(
            dividends=panel.dividends_cash_proxy,
            real_return=(1 + panel.large_stock_total_return)
            / (1 + panel.inflation_simple)
            - 1,
        )
        alternative, _ = estimates(matched, windows)
        diagnostics = pd.concat(
            [previous, hi30, alternative, rows[previous.columns]],
            keys=[
                "Prior notes splice",
                "Early bills",
                "Early bills + matched Hi30 return",
                "Early bills + all-size dividends",
            ],
            names=["specification", "row"],
        ).reset_index(level="specification")
        inflation = diagnostics.variable == "inflation"
        for col in ("coefficient", "se"):
            diagnostics.loc[inflation, col + "_annualized_inflation"] = diagnostics.loc[
                inflation, col
            ]
            diagnostics.loc[inflation, col + "_monthly_inflation"] = (
                diagnostics.loc[inflation, col] * 12
            )
        for sample, gap in gaps.loc["dividends"].items():
            print(f"{sample}: dividend gap = {gap:.3f} published SEs (target < 1)")
        diagnostics.to_csv(
            ROOT / "outputs/original/table1/proxy_checks.csv", index=False
        )


if __name__ == "__main__":
    main()
