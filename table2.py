"""Section 1.2. Compare nested direct monthly return regressions."""

import pandas as pd
import statsmodels.api as sm

from data import ANNUAL, MONTHLY_NOTES, monthly, options, save
from estimate import VARIABLES, ROOT, markdown


def nested(panel, start, end, p):
    # Only observations through the endpoint may contribute leads.
    data = panel.loc[:end]
    x = data[VARIABLES]
    lagged = pd.concat(
        [x.shift(i).add_suffix(f"_lag{i}") for i in range(1, p + 1)], axis=1
    )
    leads = pd.concat([x.shift(-i).add_suffix(f"_lead{i}") for i in (1, 2)], axis=1)
    design = (
        pd.concat([data.real_return, lagged, x, leads], axis=1).loc[start:end].dropna()
    )
    y = design.pop("real_return")
    result = dict(lags=p, start=str(y.index.min()), end=str(y.index.max()), n=len(y))
    for label, cols in [
        ("lagged", lagged.columns),
        ("current", [*lagged, *x]),
        ("led", design.columns),
    ]:
        model = sm.OLS(y, sm.add_constant(design[cols])).fit()
        if model.model.rank != len(cols) + 1 or model.df_resid <= 0:
            raise ValueError("Insufficient data for full-rank Table 2 regression")
        result[label] = model.rsquared_adj
    return result


if __name__ == "__main__":
    mode, end = options(2)
    panel, windows = monthly(mode, end)
    rows = pd.DataFrame(
        [
            {"sample": sample, **nested(panel, start, last, p)}
            for sample, start, last in windows
            for p in (1, 3, 6, 12, 24)
        ]
    )
    notes = (
        "Adjusted R². Within each lag count, all three columns use identical dates. The last two "
        "return months are lost to leads. The columns successively add the current seven levels and "
        "two monthly leads. We include an intercept. Additional deterministic controls are unspecified "
        "in Table 2. Its footnote says six series while the surrounding text says seven; we use seven. "
        "Future realizations allow feedback from equity prices and cannot be used to forecast these returns.\n\n"
    )
    if mode == "original":
        paper = pd.read_csv(ROOT / "references/table2_published.csv")
        rows = rows.merge(
            paper,
            on=["sample", "lags"],
            how="left",
            suffixes=("", "_paper"),
            validate="one_to_one",
        )
        notes += "Adjusted R² in percent. Δ is reproduction minus paper in percentage points.\n"
        for metric in ("lagged", "current", "led"):
            rows[metric + "_delta_pp"] = 100 * (rows[metric] - rows[metric + "_paper"])
        for sample, group in rows.groupby("sample", sort=False):
            notes += f"\n## {sample}\n"
            for metric in ("lagged", "current", "led"):
                comparison = pd.DataFrame(
                    {
                        "Lags": group.lags,
                        "Paper (%)": 100 * group[metric + "_paper"],
                        "Reproduced (%)": 100 * group[metric],
                        "Δ (pp)": group[metric + "_delta_pp"],
                    }
                )
                notes += f"\n### {metric}\n\n" + markdown(comparison.round(2))
    save(
        2,
        mode,
        rows,
        rows[["sample", "lags", "start", "end", "n", "lagged", "current", "led"]].round(
            3
        ),
        notes + MONTHLY_NOTES + "\n\n" + ANNUAL,
        target=paper if mode == "original" else None,
    )
