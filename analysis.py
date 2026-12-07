"""Harbor Basket Grocery: New Store Site Selection.

Harbor Basket (a fictional grocer) can open one store. This script compares
Site A and Site B on:
  - geographic coverage (newly covered households, overlap rate)
  - incremental chain sales
  - incremental annual operating contribution

It does the math twice, once in Python and once in SQL (queries.sql), checks
that both agree, checks the expected answers, and runs a sensitivity test on
Site A's transferred sales.

Run it with:  python analysis.py
"""

import csv
import math
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to a file, no window needed
import matplotlib.pyplot as plt

PROJECT_DIR = Path(__file__).parent
INPUT_CSV = PROJECT_DIR / "data" / "candidate_sites.csv"
QUERY_FILE = PROJECT_DIR / "queries.sql"
OUTPUT_DIR = PROJECT_DIR / "outputs"
COMPARISON_CSV = OUTPUT_DIR / "site_comparison.csv"
CHART_PNG = OUTPUT_DIR / "sensitivity.png"

RESULT_COLUMNS = [
    "site",
    "reachable_households",
    "overlapping_households",
    "newly_covered_households",
    "overlap_rate",
    "incremental_sales_m",
    "operating_contribution_m",
]


# ---------------------------------------------------------------------------
# 1. Load the input data
# ---------------------------------------------------------------------------
def load_sites(csv_path):
    """Read the candidate sites CSV and convert each column to a number."""
    sites = []
    with open(csv_path, newline="") as f:
        for row in csv.DictReader(f):
            sites.append(
                {
                    "site": row["site"],
                    "reachable_households": int(row["reachable_households"]),
                    "overlapping_households": int(row["overlapping_households"]),
                    "forecast_sales_m": float(row["forecast_sales_m"]),
                    "transferred_sales_m": float(row["transferred_sales_m"]),
                    "contribution_margin": float(row["contribution_margin"]),
                    "annual_fixed_cost_m": float(row["annual_fixed_cost_m"]),
                }
            )
    return sites


# ---------------------------------------------------------------------------
# 2. The business math, in Python
# ---------------------------------------------------------------------------
def operating_contribution(forecast_sales_m, transferred_sales_m, margin, fixed_cost_m):
    """Incremental annual operating contribution in $ millions.

    Plain English: only the sales that are truly new to the chain count.
    Each new dollar of sales keeps `margin` cents after variable costs.
    The store's fixed costs are then paid out of that.
    """
    incremental_sales_m = forecast_sales_m - transferred_sales_m
    incremental_margin_dollars_m = incremental_sales_m * margin
    return incremental_margin_dollars_m - fixed_cost_m


def compare_site(site):
    """Apply the four formulas to one site and return a result row."""
    # Formula 1: households this store reaches that no existing store reaches
    newly_covered_households = site["reachable_households"] - site["overlapping_households"]

    # Formula 2: share of the reachable households we already serve
    overlap_rate = site["overlapping_households"] / site["reachable_households"]

    # Formula 3: sales that are new to the chain (not moved from our own stores)
    incremental_sales_m = site["forecast_sales_m"] - site["transferred_sales_m"]

    # Formula 4: what those new sales add to annual operating profit
    operating_contribution_m = operating_contribution(
        site["forecast_sales_m"],
        site["transferred_sales_m"],
        site["contribution_margin"],
        site["annual_fixed_cost_m"],
    )

    return {
        "site": site["site"],
        "reachable_households": site["reachable_households"],
        "overlapping_households": site["overlapping_households"],
        "newly_covered_households": newly_covered_households,
        "overlap_rate": overlap_rate,
        "incremental_sales_m": incremental_sales_m,
        "operating_contribution_m": operating_contribution_m,
    }


# ---------------------------------------------------------------------------
# 3. The same math, in SQL
# ---------------------------------------------------------------------------
def run_sql_comparison(sites, query_path):
    """Load the input rows into an in-memory SQLite table and run queries.sql."""
    connection = sqlite3.connect(":memory:")
    connection.execute(
        """
        CREATE TABLE candidate_sites (
            site TEXT PRIMARY KEY,
            reachable_households INTEGER,
            overlapping_households INTEGER,
            forecast_sales_m REAL,
            transferred_sales_m REAL,
            contribution_margin REAL,
            annual_fixed_cost_m REAL
        )
        """
    )
    connection.executemany(
        """
        INSERT INTO candidate_sites VALUES (
            :site, :reachable_households, :overlapping_households,
            :forecast_sales_m, :transferred_sales_m,
            :contribution_margin, :annual_fixed_cost_m
        )
        """,
        sites,
    )
    connection.row_factory = sqlite3.Row
    query = query_path.read_text()
    rows = [dict(row) for row in connection.execute(query)]
    connection.close()
    return rows


def check_python_matches_sql(python_rows, sql_rows):
    """Assert both implementations give the same numbers in the same order."""
    assert len(python_rows) == len(sql_rows), "Different number of rows"
    for py_row, sql_row in zip(python_rows, sql_rows):
        for column in RESULT_COLUMNS:
            py_value, sql_value = py_row[column], sql_row[column]
            if isinstance(py_value, str):
                assert py_value == sql_value, f"{column}: {py_value} != {sql_value}"
            else:
                assert math.isclose(py_value, sql_value, abs_tol=1e-9), (
                    f"Site {py_row['site']} {column}: Python {py_value} vs SQL {sql_value}"
                )


# ---------------------------------------------------------------------------
# 4. Checks against the expected answers
# ---------------------------------------------------------------------------
def check_expected_results(results_by_site):
    """Assert the base-case numbers match the hand calculations."""
    a, b = results_by_site["A"], results_by_site["B"]

    assert a["newly_covered_households"] == 30_000
    assert math.isclose(a["overlap_rate"], 0.625)
    assert math.isclose(a["incremental_sales_m"], 30.0)
    assert math.isclose(a["operating_contribution_m"], 2.50)

    assert b["newly_covered_households"] == 45_000
    assert round(b["overlap_rate"], 3) == 0.182  # 10,000 / 55,000 = 0.1818...
    assert math.isclose(b["incremental_sales_m"], 35.0)
    assert math.isclose(b["operating_contribution_m"], 4.25)

    b_lead_m = b["operating_contribution_m"] - a["operating_contribution_m"]
    assert math.isclose(b_lead_m, 1.75)


# ---------------------------------------------------------------------------
# 5. Sensitivity: vary Site A's transferred sales, keep Site B fixed
# ---------------------------------------------------------------------------
def sensitivity_on_a_transfers(site_a, transfer_values_m):
    """Return Site A's operating contribution for each transferred-sales value."""
    a_contributions_m = []
    for transferred_m in transfer_values_m:
        a_contributions_m.append(
            operating_contribution(
                site_a["forecast_sales_m"],
                transferred_m,
                site_a["contribution_margin"],
                site_a["annual_fixed_cost_m"],
            )
        )
    return a_contributions_m


def contribution_tie_point(site_a, b_contribution_m):
    """Solve for A's transferred sales where A's contribution equals B's.

    Start from:  (forecast_A - T) * margin_A - fixed_A = contribution_B
    Rearrange:   T = forecast_A - (contribution_B + fixed_A) / margin_A
    In words: A must keep enough new sales to cover its own fixed costs AND
    match B's profit. Whatever forecast is left over can be transferred.
    """
    sales_a_must_keep_m = (b_contribution_m + site_a["annual_fixed_cost_m"]) / site_a[
        "contribution_margin"
    ]
    return site_a["forecast_sales_m"] - sales_a_must_keep_m


def sales_tie_point(site_a, b_incremental_sales_m):
    """A's transferred sales where A's incremental sales equal B's."""
    return site_a["forecast_sales_m"] - b_incremental_sales_m


def check_sensitivity(site_a, b_contribution_m, tie_m):
    """Assert the tie is at $13M, A leads below it, and B leads above it."""
    assert math.isclose(tie_m, 13.0)
    below = operating_contribution(
        site_a["forecast_sales_m"], 12.0, site_a["contribution_margin"], site_a["annual_fixed_cost_m"]
    )
    at_tie = operating_contribution(
        site_a["forecast_sales_m"], 13.0, site_a["contribution_margin"], site_a["annual_fixed_cost_m"]
    )
    above = operating_contribution(
        site_a["forecast_sales_m"], 14.0, site_a["contribution_margin"], site_a["annual_fixed_cost_m"]
    )
    assert below > b_contribution_m, "A should lead when its transfers are below $13M"
    assert math.isclose(at_tie, b_contribution_m), "Sites should tie at $13M"
    assert above < b_contribution_m, "B should lead when A's transfers are above $13M"


def draw_sensitivity_chart(site_a, transfer_values_m, a_contributions_m, b_contribution_m, tie_m):
    """Save a line chart of A's contribution vs. its transferred sales."""
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(transfer_values_m, a_contributions_m, color="#1f77b4", linewidth=2.5,
            label="Site A (transferred sales varies)")
    ax.axhline(b_contribution_m, color="#ff7f0e", linewidth=2.5, linestyle="--",
               label=f"Site B (fixed at ${b_contribution_m:.2f}M)")

    # Mark the tie point
    ax.axvline(tie_m, color="gray", linewidth=1, linestyle=":")
    ax.plot([tie_m], [b_contribution_m], "o", color="black", zorder=5)
    ax.annotate(f"Tie at ${tie_m:.0f}M transferred\n(both ${b_contribution_m:.2f}M)",
                xy=(tie_m, b_contribution_m), xytext=(tie_m + 1.5, b_contribution_m + 1.4),
                arrowprops={"arrowstyle": "->", "color": "black"})

    # Mark today's base assumption for Site A
    base_a_transfer_m = site_a["transferred_sales_m"]
    base_a_value = operating_contribution(
        site_a["forecast_sales_m"], base_a_transfer_m,
        site_a["contribution_margin"], site_a["annual_fixed_cost_m"],
    )
    ax.plot([base_a_transfer_m], [base_a_value], "s", color="#1f77b4", zorder=5)
    ax.annotate(f"Base case: A = ${base_a_value:.2f}M",
                xy=(base_a_transfer_m, base_a_value), xytext=(base_a_transfer_m - 7, base_a_value - 1.0),
                arrowprops={"arrowstyle": "->", "color": "#1f77b4"})

    ax.text(1, 3.6, "A leads here (left of $13M)", fontsize=10, color="#1f77b4")
    ax.text(16, 4.5, "B leads here (right of $13M)", fontsize=10, color="#ff7f0e")

    ax.set_title("Harbor Basket: Which site earns more if A's sales transfer changes?")
    ax.set_xlabel("Site A transferred sales ($M per year, moved from existing stores)")
    ax.set_ylabel("Incremental annual operating contribution ($M)")
    ax.set_xlim(min(transfer_values_m), max(transfer_values_m))
    ax.grid(alpha=0.3)
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(CHART_PNG, dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 6. Output helpers
# ---------------------------------------------------------------------------
def print_table(rows):
    """Print a readable comparison table."""
    header = f"{'Site':<5}{'Reachable':>11}{'Overlap HH':>12}{'New HH':>9}{'Overlap %':>11}{'Incr. sales':>13}{'Op. contrib.':>14}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(
            f"{r['site']:<5}"
            f"{r['reachable_households']:>11,}"
            f"{r['overlapping_households']:>12,}"
            f"{r['newly_covered_households']:>9,}"
            f"{r['overlap_rate']:>11.1%}"
            f"{'$' + format(r['incremental_sales_m'], '.2f') + 'M':>13}"
            f"{'$' + format(r['operating_contribution_m'], '.2f') + 'M':>14}"
        )


def save_comparison_csv(rows):
    """Write the comparison table to outputs/site_comparison.csv."""
    with open(COMPARISON_CSV, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=RESULT_COLUMNS)
        writer.writeheader()
        for r in rows:
            writer.writerow({**r, "overlap_rate": round(r["overlap_rate"], 4)})


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    sites = load_sites(INPUT_CSV)
    sites_by_name = {s["site"]: s for s in sites}

    # Python version, sorted best-first by operating contribution
    python_rows = sorted(
        (compare_site(s) for s in sites),
        key=lambda r: r["operating_contribution_m"],
        reverse=True,
    )
    results_by_site = {r["site"]: r for r in python_rows}

    print("\nHarbor Basket Grocery: site comparison (sorted by operating contribution)\n")
    print_table(python_rows)

    # SQL version, then compare
    sql_rows = run_sql_comparison(sites, QUERY_FILE)
    check_python_matches_sql(python_rows, sql_rows)
    print("\n[check] Python and SQL results agree.")

    check_expected_results(results_by_site)
    print("[check] Base-case results match the expected values.")

    a_row, b_row = results_by_site["A"], results_by_site["B"]
    b_lead_m = b_row["operating_contribution_m"] - a_row["operating_contribution_m"]
    print(f"\nSite A wins on forecast new-store sales: ${sites_by_name['A']['forecast_sales_m']:.0f}M vs "
          f"${sites_by_name['B']['forecast_sales_m']:.0f}M.")
    print(f"Site B leads on incremental annual operating contribution by ${b_lead_m:.2f}M.")

    # Sensitivity analysis
    site_a = sites_by_name["A"]
    b_contribution_m = b_row["operating_contribution_m"]
    transfer_values_m = [t * 0.5 for t in range(0, 51)]  # $0M to $25M in $0.5M steps
    a_contributions_m = sensitivity_on_a_transfers(site_a, transfer_values_m)

    contribution_tie_m = contribution_tie_point(site_a, b_contribution_m)
    sales_tie_m = sales_tie_point(site_a, b_row["incremental_sales_m"])
    check_sensitivity(site_a, b_contribution_m, contribution_tie_m)
    assert math.isclose(sales_tie_m, 15.0)
    print("[check] Sensitivity: tie at $13M; A leads below, B leads above.")

    print("\nSensitivity (vary only Site A's transferred sales):")
    print(f"  Operating contribution tie: A transfers ${contribution_tie_m:.0f}M")
    print(f"  Incremental sales tie:      A transfers ${sales_tie_m:.0f}M")
    fixed_cost_gap_m = site_a["annual_fixed_cost_m"] - sites_by_name["B"]["annual_fixed_cost_m"]
    extra_sales_needed_m = fixed_cost_gap_m / site_a["contribution_margin"]
    print(f"  Why they differ: A's fixed costs are ${fixed_cost_gap_m:.2f}M higher. At a "
          f"{site_a['contribution_margin']:.0%} margin, A needs ${extra_sales_needed_m:.0f}M more\n"
          f"  incremental sales than B just to cover that gap, so the profit tie comes "
          f"${extra_sales_needed_m:.0f}M earlier (15 - 2 = 13).")

    save_comparison_csv(python_rows)
    draw_sensitivity_chart(site_a, transfer_values_m, a_contributions_m,
                           b_contribution_m, contribution_tie_m)

    for path in (COMPARISON_CSV, CHART_PNG):
        assert path.exists(), f"Missing output: {path}"
    print(f"\nSaved {COMPARISON_CSV.relative_to(PROJECT_DIR)}")
    print(f"Saved {CHART_PNG.relative_to(PROJECT_DIR)}")
    print("\nAll checks passed.\n")


if __name__ == "__main__":
    main()
