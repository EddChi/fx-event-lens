# Seeds

Hand-written reference data loaded by `fxlens seed`. No vendor data lives here.

| File | Contents | Sources |
|---|---|---|
| `event_definitions.csv` | Event catalogue (spec section 5) with the usual local release time and timezone. `time_source` links to the page that confirms the time. US events also name their FRED release, series and headline transform. | BLS, BEA, Census, Federal Reserve, Bank of England, ONS; FRED release pages such as https://fred.stlouisfed.org/release?rid=10 |
| `fomc_dates.csv` | FOMC statement days (the second day of each meeting). | https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm |
| `fomc_minutes_dates.csv` | Days the minutes of each FOMC meeting come out, three weeks after the decision, at 14:00 New York. Every past date and time was checked on its own press release. The 2027 dates are worked out from the tentative meetings. | https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm, https://www.federalreserve.gov/newsevents/2026-december.htm |
| `boe_mpc_dates.csv` | Bank of England MPC announcement days. | https://www.bankofengland.co.uk/news/2024/september/monetary-policy-committee-dates-for-2025, https://www.bankofengland.co.uk/news/2025/september/monetary-policy-committee-dates-for-2026, https://www.bankofengland.co.uk/news/2025/december/monetary-policy-committee-dates-for-2027 |
| `ism_manufacturing_dates.csv`, `ism_services_dates.csv` | Days the two ISM reports come out, at 10:00 New York. The past days and times are those stamped on ISM's own press releases. ISM's figures are not kept here. | https://www.prnewswire.com/news/institute-for-supply-management/, https://www.ismworld.org/supply-management-news-and-reports/reports/rob-report-calendar/ for 2027 |
| `release_time_exceptions.csv` | US data releases that did not come out at the event's usual time. FRED gives only the day. `fxlens ingest consensus` lists releases whose time differs, so check those on the agency's page and add them here. | The release's own page, in the file |
| `us_release_dates.csv` | US data release days for 2027, used by `fxlens update` past the last date in FRED's release calendar. FRED adds a new year late. | https://www.whitehouse.gov/wp-content/uploads/2026/10/FY2027-PFEI.pdf, checked against https://www.bls.gov/schedule/2027/home.htm, https://www.bea.gov/news/schedule/next-year and https://census.gov/retail/release_schedule.html. JOLTS is on the BLS page only. ADP announces one date at a time, so its dates after January are from https://days.to/adp-jobs-report/years and https://algovex.ai/economic-calendar/us-adp-release-dates-2027/, which agree but are not official |

Once a year: add the next year's rows to `us_release_dates.csv` when the government's list of principal economic indicators comes out in the autumn. If they are missing and FRED has none either, the "schedule" step of `fxlens update` fails and names the events. Add the next year to the FOMC, BoE and ISM files too: nothing warns when those run out.

`time_local` in the FOMC, BoE and ISM date files is only filled in when a release did not happen at the usual time, for example the BoE decision on 8 May 2025 at 12:02. Unscheduled meetings (such as the FOMC notation vote on 22 August 2025) are left out because they had no scheduled release time. The FOMC meeting of 26 and 27 October 2027 is left out too: the Fed announced on 12 November 2026 that it is about strategy and has no policy decision (https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm).

When one of these dates is moved or cancelled, correct the file and run `fxlens seed`: it also removes future dates that are no longer in the file.

Dates and times checked on 14 Dec 2026, `us_release_dates.csv` on 24 Dec 2026 (PPI, JOLTS and ADP on 28 Dec), both FOMC files and both ISM files on 28 Dec 2026. Future dates marked tentative or provisional can still change: re-check them against the source before relying on them.
