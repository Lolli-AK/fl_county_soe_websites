# County attributes: Florida

`county_attributes.csv` has one row for each of Florida's 67 counties. The
columns are the same in the Texas and Florida repos.

| column | what it is | source |
|---|---|---|
| `fips` | five-digit county FIPS code; use this to match other data | U.S. Census Bureau |
| `state`, `county` | state abbreviation and county name | |
| `snapshot_folder` | the county's folder under `snapshots/` | this repo |
| `population_2020` | 2020 Census population | USDA ERS Rural-Urban Continuum Codes file |
| `population_2025` | estimated population, July 1, 2025 | Census Bureau, `co-est2025-alldata.csv` |
| `registered_voters_2026` | active registered voters, July 20, 2026 | Florida Division of Elections |
| `rucc_2023` | Rural-Urban Continuum Code, 1 (most urban) to 9 (most rural) | USDA ERS, 2023 |
| `metro` | `yes` when `rucc_2023` is 1 to 3 | USDA ERS definition |
| `platform` | what the Supervisor of Elections' site is built on, as of September 30, 2026 | detected from the site's HTML |
| `election_spending_fy2022` to `_fy2025` | election spending that fiscal year, in dollars | county audits posted by the Florida Auditor General |
| `election_spending_fy2022_basis` to `_fy2025_basis` | always `audited` in Florida | |
| `election_spending_avg` | average over the years with full-year actual spending | calculated |
| `election_spending_avg_years` | how many years are in that average | calculated |
| `election_spending_measure` | what the spending figure covers | |

Dollars are not adjusted for inflation. An empty cell means no figure was found,
not zero.

## Read this before using the spending columns

- **The figure is the whole Supervisor of Elections office**: staff, overhead,
  running elections and voter registration together. The audits don't separate
  them.
- **It is the office's general fund only.** Separate grant funds are not included.
- **7 of 268 county-years are missing** because the audit wasn't posted.
- **Duval's FY2025 figure ($7.1 million) is unconfirmed.** It is what the audit
  says, but it is well below the $11 to $12 million of earlier years. It is included in
  Duval's average.
- **Not comparable with Texas**, where the figure is a line in the county's
  report that covers different things in different counties.
- Fiscal years run October 1 to September 30, so FY2025 contains the November
  2024 election and FY2023 the November 2022 election.

