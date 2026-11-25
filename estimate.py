"""CPS Table 1 two-stage OLS, with explicit calendar lags and diagnostics.

The VAR forecasts X (seven macro/financial variables), NOT stock returns.
Stage two explains same-month real returns using the seven reduced-form
innovations. No Cholesky rotation and no lagged returns enter the VAR.
"""

import numpy as np
import pandas as pd
from pathlib import Path
import statsmodels.api as sm
from scipy import stats as scipy_stats
from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch

ROOT = Path(__file__).resolve().parent
VARIABLES = [
    "dividends",
    "production",
    "money",
    "long_rate",
    "short_rate",
    "inflation",
    "volatility",
]
LAGS = [3, 6, 12, 24]


def markdown(df):
    """Small dependency-free Markdown writer."""
    rows = [list(df.columns)] + df.fillna("NA").astype(str).values.tolist()
    return (
        "\n".join(
            [
                "| " + " | ".join(rows[0]) + " |",
                "| " + " | ".join(["---"] * len(rows[0])) + " |",
            ]
            + ["| " + " | ".join(row) + " |" for row in rows[1:]]
        )
        + "\n"
    )


def load_panel(path):
    d = pd.read_csv(path, index_col=0)
    d.index = pd.PeriodIndex(d.index, freq="M")

    if not d.index.is_unique or not d.index.is_monotonic_increasing:
        raise ValueError("Monthly dates must be unique and sorted")

    # Never compress calendar gaps before constructing lags.
    d = d.reindex(pd.period_range(d.index.min(), d.index.max(), freq="M"))
    d.index.name = "month"

    if np.isinf(d.select_dtypes("number").to_numpy()).any():
        raise ValueError("Infinite values in panel")

    return d


def calendar_hac(model, dates, maxlags=12):
    """Newey-West/Bartlett covariance with calendar-month distances across gaps."""
    scores = pd.DataFrame(
        model.model.exog * np.asarray(model.resid)[:, None], index=dates
    )
    full = scores.reindex(
        pd.period_range(dates.min(), dates.max(), freq="M"), fill_value=0
    ).to_numpy()
    meat = full.T @ full

    for lag in range(1, maxlags + 1):
        gamma = full[lag:].T @ full[:-lag]
        meat += (1 - lag / (maxlags + 1)) * (gamma + gamma.T)

    bread = model.normalized_cov_params.to_numpy()

    return bread @ meat @ bread * model.nobs / model.df_resid


def fit_two_stage(
    d,
    start,
    end,
    p,
    variables=VARIABLES,
    common_lags=None,
    second_seasonal=False,
    diagnostics=False,
    omit_volatility=False,
):
    x = d[variables].astype(float)
    lagged = pd.concat(
        [x.shift(j).add_suffix(f"_L{j}") for j in range(1, p + 1)], axis=1
    )
    valid = x.notna().all(axis=1) & lagged.notna().all(axis=1) & d.real_return.notna()

    if common_lags:
        for j in range(1, common_lags + 1):
            valid &= x.shift(j).notna().all(axis=1)

    window = (d.index >= pd.Period(start, "M")) & (d.index <= pd.Period(end, "M"))
    valid &= window
    dates = d.index[valid]
    n = len(dates)
    trend = np.arange(len(d), dtype=float)[valid]
    trend = (trend - trend.mean()) / trend.std()
    deterministic = pd.DataFrame({"const": 1.0, "trend": trend}, index=dates)
    for m in range(2, 13):
        deterministic[f"month_{m}"] = (dates.month == m).astype(float)
    raw_z = pd.concat([deterministic, lagged.loc[dates]], axis=1)
    # Standardizing regressors prevents arbitrary units/levels driving conditioning.
    means = raw_z.mean()
    scales = raw_z.std(ddof=0)
    means["const"] = 0
    scales["const"] = 1
    if (scales == 0).any():
        raise ValueError("Constant regressor other than intercept")
    z = (raw_z - means) / scales
    yx = x.loc[dates]
    rank = np.linalg.matrix_rank(z.to_numpy())
    if rank != z.shape[1] or n <= rank + 10:
        raise ValueError("Rank-deficient or underidentified VAR")
    b = np.linalg.lstsq(z.to_numpy(), yx.to_numpy(), rcond=None)[0]
    u = pd.DataFrame(yx.to_numpy() - z.to_numpy() @ b, index=dates, columns=variables)
    orth = float(np.max(np.abs(z.to_numpy().T @ u.to_numpy())) / n)
    if orth > 1e-8:
        raise AssertionError(f"VAR residual orthogonality failed: {orth}")
    return_variables = [
        v for v in variables if not (omit_volatility and v == "volatility")
    ]
    rhs = pd.concat(
        [
            deterministic if second_seasonal else deterministic[["const", "trend"]],
            u[return_variables],
        ],
        axis=1,
    )
    model = sm.OLS(d.loc[dates, "real_return"], rhs).fit()
    hac_cov = calendar_hac(model, dates)
    hac_se = np.sqrt(np.diag(hac_cov))
    news_indices = [rhs.columns.get_loc(v) for v in return_variables]
    news_b = model.params.iloc[news_indices].to_numpy()
    news_cov = hac_cov[np.ix_(news_indices, news_indices)]
    joint_stat = float(news_b @ np.linalg.solve(news_cov, news_b))
    result = dict(
        start=str(dates.min()),
        end=str(dates.max()),
        n=n,
        p=p,
        stage1_parameters=rank,
        stage1_residual_df=n - rank,
        stage2_parameters=rhs.shape[1],
        r2=float(model.rsquared),
        adj_r2=float(model.rsquared_adj),
        trend_only_adj_r2=float(
            sm.OLS(d.loc[dates, "real_return"], deterministic[["const", "trend"]])
            .fit()
            .rsquared_adj
        ),
        var_orthogonality_max=orth,
        condition_standardized=float(np.linalg.cond(z)),
        joint_news_hac_p=float(scipy_stats.chi2.sf(joint_stat, len(news_indices))),
        dropped_window_rows=int(window.sum() - n),
    )
    coefficients = []
    for v in return_variables:
        j = rhs.columns.get_loc(v)
        coefficients.append(
            dict(
                variable=v,
                coefficient=float(model.params[v]),
                se_ols=float(model.bse[v]),
                se_hac12=float(hac_se[j]),
                p_hac12=float(
                    2
                    * scipy_stats.t.sf(abs(model.params[v] / hac_se[j]), model.df_resid)
                ),
            )
        )
    if diagnostics:
        # Coefficients on raw lagged X, with equations in rows, for companion roots.
        k = len(variables)
        raw_b = b / scales.to_numpy()[:, None]
        companion = np.zeros((k * p, k * p))
        companion[:k, :] = raw_b[len(deterministic.columns) :, :].T
        if p > 1:
            companion[k:, :-k] = np.eye(k * (p - 1))
        result["var_companion_spectral_radius"] = float(
            np.abs(np.linalg.eigvals(companion)).max()
        )
        result["return_residual_lb12_p"] = float(
            acorr_ljungbox(model.resid, lags=[12], return_df=True).lb_pvalue.iloc[0]
        )
        result["return_residual_arch12_p"] = float(
            het_arch(model.resid, nlags=12, result_object=False)[1]
        )
        result["largest_abs_return_residual"] = str(model.resid.abs().idxmax())
        result["max_cooks_distance"] = float(
            model.get_influence().cooks_distance[0].max()
        )
        result["max_abs_innovation_correlation"] = float(
            np.max(np.abs(np.corrcoef(u.T) - np.eye(k)))
        )
        uu = u.to_numpy()
        inv = np.linalg.inv(uu.T @ uu / n)
        h = max(36, p + 12)
        q = 0.0
        for j in range(1, h + 1):
            cj = uu[j:].T @ uu[:-j] / n
            q += np.trace(cj.T @ inv @ cj @ inv) / (n - j)
        result["var_portmanteau_h"] = h
        result["var_portmanteau_approx_p"] = float(
            scipy_stats.chi2.sf(n * n * q, k * k * (h - p))
        )
    return result, pd.DataFrame(coefficients), u, model
