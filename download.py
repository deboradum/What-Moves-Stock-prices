import json
import hashlib
import argparse
import datetime
import subprocess
import concurrent.futures
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCES = {
    "stkdatd.zip": "https://www.billschwert.com/stkdatd.zip",
    "sp500_history.csv": "https://raw.githubusercontent.com/fja05680/dow-sp500-100-years/52a1ddd481fc947e511f709896d4f2b3fb49fb0e/SP500.csv",
    "SP500.csv": "https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500",
    "french_monthly.zip": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_CSV.zip",
    "size_total.zip": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Portfolios_Formed_on_ME_CSV.zip",
    "size_exdiv.zip": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Portfolios_Formed_on_ME_Wout_Div_CSV.zip",
}

for sid in [
    "CPIAUCNS",
    "INDPRO",
    "M1SL",
    "AAA",
    "TB3MS",
    "M1329AUSM193NNBR",
]:
    SOURCES[sid + ".csv"] = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + sid

for sid in ["m14174a", "m14174c"]:
    SOURCES[sid + ".dat"] = (
        f"https://data.nber.org/databases/macrohistory/rectdata/14/{sid}.dat"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()

    raw = ROOT / "data/raw"
    raw.mkdir(parents=True, exist_ok=True)
    manifest = ROOT / "data/provenance.json"
    old = json.loads(manifest.read_text()) if manifest.exists() else {}

    def fetch(item):
        name, url = item
        path = raw / name

        if (
            path.exists()
            and name in old
            and old[name].get("status") == "ok"
            and not args.refresh
        ):
            return name, old[name]

        rec = {
            "url": url,
            "retrieved_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        tmp = path.with_suffix(path.suffix + ".part")
        result = subprocess.run(
            [
                "curl",
                "-L",
                "--fail",
                "--silent",
                "--show-error",
                "--retry",
                "2",
                "--max-time",
                "90",
                url,
                "-o",
                str(tmp),
            ],
            capture_output=True,
            text=True,
        )

        if result.returncode:
            rec.update(status="failed", error=result.stderr.strip())
            tmp.unlink(missing_ok=True)
            if path.exists() and old.get(name, {}).get("status") == "ok":
                print(
                    name,
                    "refresh failed; retained previous verified source",
                    flush=True,
                )
                return name, old[name]
        else:
            tmp.replace(path)
            b = path.read_bytes()
            rec.update(status="ok", bytes=len(b), sha256=hashlib.sha256(b).hexdigest())

        print(name, rec["status"], flush=True)

        return name, rec

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        records = dict(pool.map(fetch, SOURCES.items()))

    manifest.write_text(json.dumps(records, indent=2) + "\n")
    failed = [name for name, rec in records.items() if rec["status"] != "ok"]
    if failed:
        raise SystemExit("Required downloads failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
