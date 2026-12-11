# What Moves Stock Prices? - A reproduction

A reproduction of [What moves stock prices?](https://www.nber.org/system/files/working_papers/w2538/w2538.pdf). I reproduce both the original results and I apply the same techniques to a contemporary market snapshot.

## Reproduce from scratch

From the project directory, start with the supplied CSVs in `references/`. Install the dependencies, download the financial data, and build the monthly panel in this order:

```sh
python -m pip install -r requirements.txt
python download.py
python prepare.py --target-end 2026-10
```

Generate the four original tables from the prepared market data and supplied references. These runs do not require an NYT API key.

```sh
python table1.py --original
python table2.py --original
python table3.py --original
python table4.py --original
```

For the contemporary tables, use the same endpoint throughout. Set an NYT Archive API key in your shell for missing archive months. Run each news preparation command before its corresponding table command.

```sh
export NYT_API_KEY="your-nyt-api-key"

python table1.py --contemporary --end 2026-10

python table2.py --contemporary --end 2026-10

python prepare_table_3.py --end 2026-10 &&
python table3.py --contemporary --end 2026-10

python prepare_table_4.py --end 2026-10 &&
python table4.py --contemporary --end 2026-10
```

Table 3 preparation builds the candidate list and writes three event selections requiring one, two, or three shared event terms. Table 4 preparation independently ranks the largest moves and writes NYT matches to `outputs/contemporary/table4/nyt_accounts.csv`. Both preparation scripts reuse cached archive months. If a download pauses, rerun that preparation command before continuing. If the inputs are already prepared for your endpoint, you can run the corresponding table command directly. Running Table 4 alone without its prepared CSV still produces the ranking but skips archive matches.

Each table command writes a Markdown table with notes and a CSV under `outputs/{original,contemporary}/tableN/`. Contemporary runs use a 50-year window bounded by the latest complete inputs. A different endpoint replaces that table’s output. Run `python download.py --refresh` separately to obtain a new vintage, then `python prepare.py --target-end YYYY-MM` to rebuild the monthly panel. Keep a copy before refreshing.

| Table | Coverage |
| --- | --- |
| 1 | Two historical monthly VAR panels and the contemporary monthly extension. Annual panel unavailable. |
| 2 | Direct monthly regressions with lags, current observations and leads. Annual panel unavailable. |
| 3 | Published events and, for the contemporary extension, prepared NYT matches with trading-session returns. On closed dates, Table 3 uses the larger absolute move from the adjacent sessions and records the chosen date. |
| 4 | Independently ranked 50 historical and 50 contemporary sessions. News accounts have partial coverage. |

Both Table 1 modes use monthly implied cash distributions from all three French size portfolios. Table 2 uses the Hi30 dividend proxy. The original NYSE dividend construction and vintage inputs remain unresolved. ICPSR offered the deposit through its ordinary download menu and required sign-in.
