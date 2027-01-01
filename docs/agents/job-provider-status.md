# Public job source status

Checked 2026-12-02. Tapsey collects complete public company boards without a paid feed.
The catalogue scans independently of individual searches. A failed or ambiguous scan
does not close previously live jobs.

| Source | Status | Public collection path |
| --- | --- | --- |
| Greenhouse, Lever, Ashby, Workable | Existing | Existing public feeds |
| SmartRecruiters | Enabled | Public postings API; paginate by `totalFound` and reject changed or incomplete pages |
| Recruitee | Enabled | Public `/api/feeds/offers.xml` feed; the observed feed uses `<offers><offer>` |
| JazzHR | Enabled | Public `/feeds/export/jobs/{tenant}` XML; reject unexpected XML content |
| Jobvite | Enabled | Public board exposes `companyEId`; public `CompanyJobs/Xml.aspx` returns the company jobs; use canonical HTTPS job URLs |
| Workday | Unsupported | Public CXS pagination can truncate large boards at an offset limit, and per-board indexing permissions must be verified |
| iCIMS | Unsupported | The checked public search page returned an iframe wrapper without verifiable job rows; the official Job Portal API requires authentication |

The four newly enabled catalogue boards are SmartRecruiters, Tellent, Foundation AI,
and Xperi. Their public feeds were checked in a browser on the date above. They
cover more than one country. Company watch URLs for Workday and iCIMS are rejected
until a complete and permitted public path is established.

Jobvite's paid Job Feed API is not used. No feed subscription or data service is
required by these adapters.

Sources: [SmartRecruiters API](https://developers.smartrecruiters.com/docs/endpoints),
[Recruitee feed](https://docs.recruitee.com/docs/feed),
[iCIMS Job Portal API](https://developer-community.icims.com/applications/applicant-tracking/job-portal),
[Jobvite Job Feed API](https://careers.jobvite.com/careersite/job_feed_api.html),
[Jobvite source tracking](https://careers.jobvite.com/careersite/source_tracking.html).
