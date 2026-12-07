# Harbor Basket Grocery: New Store Site Selection

Harbor Basket is a **fictional** grocery chain, and every number in this project is synthetic.
The project doesn't use any real companies, locations, APIs, or downloaded data.

**Business question:** Harbor Basket can open one store. Should it investigate Site A or Site B first?

**Short answer:** Investigate **Site B** first. Under the base assumptions, B adds **$4.25M** a year in
operating contribution versus **$2.50M** for A, so B leads by **$1.75M**. B also reaches 15,000 more new
households. The recommendation flips to A only if A's transferred sales turn out to be **below $13M**
(the base assumption is $20M).

---

## 1. Setup and run

```bash
cd harbor-basket-site-selection
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt     # only matplotlib; everything else is standard library
python analysis.py
```

The script:

1. loads `data/candidate_sites.csv`
2. calculates the comparison in Python and prints it, sorted by operating contribution
3. loads the same rows into an in-memory SQLite table, runs `queries.sql`, and checks that SQL and Python agree
4. checks the results against the expected values with `assert`
5. runs the sensitivity test on Site A's transferred sales
6. writes `outputs/site_comparison.csv` and `outputs/sensitivity.png`

If any check fails, the script stops with an `AssertionError` that says which number was wrong.

### Files

| File | What it is |
|---|---|
| `data/candidate_sites.csv` | The input data: two sites, annual figures in $ millions |
| `analysis.py` | All the Python: loading, formulas, SQL run, checks, chart |
| `queries.sql` | The same comparison as one SQL `SELECT` |
| `outputs/site_comparison.csv` | The comparison table (created when you run the script) |
| `outputs/sensitivity.png` | Chart of A's contribution as its transferred sales change |

### Input data

| site | reachable HH | overlapping HH | forecast sales | transferred sales | margin | fixed cost |
|---|---|---|---|---|---|---|
| A | 80,000 | 50,000 | $50M | $20M | 0.25 | $5.0M |
| B | 55,000 | 10,000 | $40M | $5M | 0.25 | $4.5M |

- **Reachable households:** within a hypothetical 15-minute drive. These are given inputs. We didn't compute drive times.
- **Overlapping households:** also within 15 minutes of an existing Harbor Basket store.
- **Transferred sales:** sales expected to move from existing Harbor Basket stores to the new one.
  This is a scenario assumption and isn't calculated from the overlap.
- **Contribution margin:** the share of each sales dollar left after variable costs such as product cost and hourly labor.
- Opening costs and taxes aren't part of this annual operating comparison.

---

## 2. Site B by hand

**Step 1: Newly covered households.** These are households that no Harbor Basket store reaches today.

    55,000 reachable − 10,000 overlapping = 45,000 newly covered households

**Step 2: Overlap rate.** This is the share of the site's reach that the chain already serves.

    10,000 ÷ 55,000 = 0.1818…  ≈ 18.2%

**Step 3: Incremental chain sales.** The new store is forecast to sell $40M, but $5M of that is money
customers already spend at other Harbor Basket stores. It just moves from one register to another.

    $40M forecast − $5M transferred = $35M of sales that are new to the chain

**Step 4: Incremental annual operating contribution.** Each new sales dollar keeps 25 cents after variable
costs. The new store's fixed costs, such as rent and salaried staff, are then paid out of that.

    $35M × 0.25 = $8.75M left after variable costs
    $8.75M − $4.5M fixed costs = $4.25M per year

Site A, done the same way: 30,000 new households, 62.5% overlap, $30M incremental sales,
$30M × 0.25 − $5.0M = **$2.50M**.

### Where each step lives in the code

| Step | Python (`analysis.py`) | SQL (`queries.sql`) |
|---|---|---|
| 1. Newly covered | [analysis.py:84](analysis.py#L84) `site["reachable_households"] - site["overlapping_households"]` | [queries.sql:11](queries.sql#L11) `reachable_households - overlapping_households AS newly_covered_households` |
| 2. Overlap rate | [analysis.py:87](analysis.py#L87) `site["overlapping_households"] / site["reachable_households"]` | [queries.sql:15](queries.sql#L15) `overlapping_households * 1.0 / reachable_households AS overlap_rate` |
| 3. Incremental sales | [analysis.py:90](analysis.py#L90) `site["forecast_sales_m"] - site["transferred_sales_m"]` | [queries.sql:18](queries.sql#L18) `forecast_sales_m - transferred_sales_m AS incremental_sales_m` |
| 4. Operating contribution | [analysis.py:69](analysis.py#L69) `operating_contribution(...)`, called at line 93 | [queries.sql:21-22](queries.sql#L21-L22) `(forecast_sales_m - transferred_sales_m) * contribution_margin - annual_fixed_cost_m` |

**Why `* 1.0` in SQL?** Both household columns are integers. In SQLite, integer ÷ integer gives an integer,
so `10000 / 55000` returns `0`. Multiplying by `1.0` first makes the division return a decimal. Python's `/`
always returns a decimal, so the Python version doesn't need this.

---

## 3. Why A wins on new-store sales but B wins on contribution

**Site A's store is bigger.** It's forecast to ring up $50M versus B's $40M. If you only looked at the new
store's own sales, A would look like the better site.

**Much of A's volume comes from Harbor Basket's own stores.** 62.5% of A's reachable households can already
drive to an existing store within 15 minutes, and $20M of A's $50M forecast is expected to move over from
those stores. That money isn't new to the chain. The company would pay a second set of fixed costs to collect
sales it already has. This effect is called *cannibalization*.

Subtract the transfers and the ranking flips:

| | Site A | Site B |
|---|---|---|
| New-store sales | **$50M** | $40M |
| minus transferred sales | −$20M | −$5M |
| **Incremental chain sales** | $30M | **$35M** |
| × 25% margin | $7.50M | $8.75M |
| minus fixed costs | −$5.0M | −$4.5M |
| **Operating contribution** | $2.50M | **$4.25M** |

B adds $5M more truly new sales, worth $5M × 0.25 = $1.25M of margin. B also costs $0.5M less to run each year.
Together that's $1.25M + $0.5M = **$1.75M**, which is B's lead.

Coverage tells the same story. B reaches fewer households in total (55,000 vs 80,000), but more of them are new
to the chain (45,000 vs 30,000).

### What would change the recommendation: the $13M tie vs the $15M tie

The chart in `outputs/sensitivity.png` changes only Site A's transferred sales, from $0M to $25M, and keeps B fixed.
Each $1M less in transfers adds $0.25M to A's contribution.

- **Sales tie at $15M.** A's incremental sales are $50M − T and B's are $35M, so they're equal when T = $15M.
- **Contribution tie at $13M.** A's contribution is ($50M − T) × 0.25 − $5.0M. Setting that equal to $4.25M gives T = $13M.

The two ties differ because **A's fixed costs are $0.5M higher**. At a 25% margin, A needs
$0.5M ÷ 0.25 = **$2M** of extra incremental sales just to cover that gap. Matching B on sales isn't enough
for A to match B on profit. A has to beat B on sales by $2M, so its transfers must fall $2M further:
$15M − $2M = **$13M**.

In plain English, A becomes the better choice only if field research shows that **less than $13M** of its
sales would come from Harbor Basket's own stores. At $13M exactly, the two sites tie.

---

## 4. Five-slide outline for an 8-minute talk

**Slide 1: The decision (about 1 min)**
- Harbor Basket can open one store. Which site should we investigate first, A or B?
- We compare three things: new household coverage, incremental chain sales, and incremental annual operating contribution.
- Headline: start with Site B.

**Slide 2: The inputs (about 1.5 min)**
- Show the input table.
- Define "transferred sales": sales the new store takes from our existing stores.
- Define "contribution margin": 25 cents kept per sales dollar after variable costs.
- Scope: annual operations only. Opening costs, taxes, and real drive-time analysis are out of scope.

**Slide 3: The comparison (about 2 min)**
- Walk down the table in Section 3, from $50M vs $40M of sales to $2.50M vs $4.25M of contribution.
- Key point: A's store sells more, but $20M of that already belongs to the chain.
- Coverage: B adds 45,000 new households vs A's 30,000, with 18% overlap vs 63%.

**Slide 4: The sensitivity chart (about 2 min)**
- Show `outputs/sensitivity.png`.
- A beats B only if its transfers fall below $13M. The base case is $20M.
- Explain why the tie is $13M rather than $15M: A's $0.5M higher fixed costs need $2M of extra sales to cover.

**Slide 5: Recommendation and limitations (about 1.5 min)**
- Recommendation: investigate Site B first. B leads by $1.75M a year under the base assumptions.
- What would change it: evidence that A's transfers are below $13M, or B's fixed costs above $6.25M.
- Limitations: synthetic data, assumed drive-time coverage, transfers that are assumptions rather than estimates,
  the same 25% margin for every store, and no opening costs, taxes, competitor response, or multi-year view.
- Next step: field research on Site A's sales transfer and Site B's lease costs.

---

## 5. Exercises

Try each one before reading the answer. You can check your work by editing `data/candidate_sites.csv` and
re-running `python analysis.py`.

> **Heads-up:** `analysis.py` asserts the base-case numbers, so after you change the CSV the script will stop
> with an `AssertionError`. That's expected. The asserts are doing their job. Change the CSV back when you're done.

### Exercise 1
Change Site A's transferred sales from $20M to **$12M**. What are A's incremental sales and operating
contribution? Which site leads, and by how much?

### Exercise 2
Raise Site B's annual fixed costs from $4.5M to **$6.5M**, with A back at its base case. What is B's operating
contribution now? Which site leads? *Bonus:* at what fixed cost would B exactly tie A?

### Exercise 3
Write a SQL query against `candidate_sites` that returns only the sites whose operating contribution is
**above $3M**. Which sites does it return with the base data?

---

### Answers

**Exercise 1**

    Incremental sales  = $50M − $12M = $38M
    Contribution       = $38M × 0.25 − $5.0M = $9.5M − $5.0M = $4.50M

A ($4.50M) now leads B ($4.25M) by **$0.25M**. That fits the chart: $12M is below the $13M tie,
and each $1M below the tie is worth $0.25M to A.

**Exercise 2**

    B contribution = $35M × 0.25 − $6.5M = $8.75M − $6.5M = $2.25M

A ($2.50M) now leads B ($2.25M) by **$0.25M**.
*Bonus:* B ties A when $8.75M − F = $2.50M, so F = **$6.25M**. Any fixed cost above $6.25M makes A the better site.

**Exercise 3**

```sql
SELECT
    site,
    (forecast_sales_m - transferred_sales_m) * contribution_margin
        - annual_fixed_cost_m AS operating_contribution_m
FROM candidate_sites
WHERE (forecast_sales_m - transferred_sales_m) * contribution_margin
        - annual_fixed_cost_m > 3
ORDER BY operating_contribution_m DESC;
```

The query returns only **Site B** ($4.25M). Site A ($2.50M) is filtered out.

The formula is repeated in `WHERE` because standard SQL evaluates `WHERE` before `SELECT`, so the alias
doesn't exist yet. (SQLite happens to accept `WHERE operating_contribution_m > 3`, but many databases don't.)
Another option is to use the full comparison query as a subquery:
`SELECT * FROM ( ...queries.sql without the semicolon... ) WHERE operating_contribution_m > 3;`
