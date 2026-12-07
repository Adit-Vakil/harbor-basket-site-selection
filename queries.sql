-- Harbor Basket Grocery: site comparison in SQL.
-- Same four formulas as analysis.py, one column per formula.
-- Money columns are annual $ millions. Margin is a fraction (0.25 = 25%).

SELECT
    site,
    reachable_households,
    overlapping_households,

    -- 1. Newly covered households
    reachable_households - overlapping_households AS newly_covered_households,

    -- 2. Overlap rate. Multiplying by 1.0 forces decimal division.
    --    Without it, SQLite would do integer division: 50000 / 80000 = 0.
    overlapping_households * 1.0 / reachable_households AS overlap_rate,

    -- 3. Incremental chain sales
    forecast_sales_m - transferred_sales_m AS incremental_sales_m,

    -- 4. Incremental annual operating contribution
    (forecast_sales_m - transferred_sales_m) * contribution_margin
        - annual_fixed_cost_m AS operating_contribution_m

FROM candidate_sites
ORDER BY operating_contribution_m DESC;
