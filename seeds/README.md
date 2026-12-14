# Seeds

Hand-written reference data loaded by `fxlens seed`. No vendor data lives here.

| File | Contents | Sources |
|---|---|---|
| `event_definitions.csv` | Event catalogue (spec section 5) with the usual local release time and timezone. `time_source` links to the page that confirms the time. US events also name their FRED release, series and headline transform. | BLS, BEA, Census, Federal Reserve, Bank of England, ONS; FRED release pages such as https://fred.stlouisfed.org/release?rid=10 |
| `fomc_dates.csv` | FOMC statement days (the second day of each meeting). | https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm |
| `boe_mpc_dates.csv` | Bank of England MPC announcement days. | https://www.bankofengland.co.uk/news/2024/september/monetary-policy-committee-dates-for-2025, https://www.bankofengland.co.uk/news/2025/september/monetary-policy-committee-dates-for-2026, https://www.bankofengland.co.uk/news/2025/december/monetary-policy-committee-dates-for-2027 |

`time_local` in the date files is only filled in when a release did not happen at the usual time, for example the BoE decision on 8 May 2025 at 12:02. Unscheduled meetings (such as the FOMC notation vote on 22 August 2025) are left out because they had no scheduled release time.

Dates and times checked on 14 Dec 2026. Future dates marked tentative or provisional can still change: re-check them against the source before relying on them.
