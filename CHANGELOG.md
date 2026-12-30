# Changelog

## 2.0.6 — 2026-12-29

- Fetch each source once daily at 18:00 Europe/Warsaw; remove hourly polling and automatic short retries.
- Restore cached prices and saved attempt outcomes on startup without fetching; midnight only recomputes legal validity locally.
- Preserve the daily local time across DST and defer to a later daily slot when required by HTTP Retry-After.
- Keep cached data for at most 27 hours to cover a 25-hour day and the alert grace period; government validity dates remain strict.
- Add daily scheduling, restart, DST and failure-persistence regression tests.

## 2.0.5 — 2026-12-29

- Exclude expired government notices before price validation and detail downloads so unavailable archived articles cannot block current prices.
- Use the Polish calendar day for current/future notice filtering, including the UTC midnight boundary.
- Track last observed source-data change separately from the last successful fetch, preserving the change timestamp across repeated checks and restarts.
- Expose the next planned check and the diagnostic age measurement time; clarify live freshness and unchanged prices in the dashboard.
- Add regression tests for archive failures, change tracking and retry scheduling.

## 2.0.4 — 2026-12-11

- Support AutoCentrum's redesigned fuel cards and regional table using fuel URLs and semantic headers.
- Treat explicit missing prices as unavailable only for the affected fuel; keep updating the remaining fuels.
- Recognize official government announcements by title regardless of URL naming changes.
- Fetch the linked official article when a teaser lacks complete prices/units, checking validity dates and rejecting conflicting values.
- Add regression tests for both source changes, partial data and full-article recovery.

## 2.0.3 — 2026-11-01

- Fix parsing of official validity ranges spanning two months, including the 31 October–2 November announcement.
- Support explicitly stated start/end years for year-boundary ranges, and retain rejection of invalid or ambiguous dates.
- Validate the complete validity clause so an unsupported range cannot silently become a single-day limit.
- Add month/year boundary and government announcement regression tests.

## 2.0.2 — 2026-10-21

- Retry transient network/DNS failures, recover every five minutes after outages and respect HTTP Retry-After during source maintenance.
- Show cached prices for at most 24 hours, explicitly marked stale, without advancing the successful-fetch timestamp; government validity dates still apply.
- Fetch both sources concurrently at startup and midnight; one source's outage does not suppress the other source's data.
- Report actual polling interval and cached-data age; add outage regression tests.

## 2.0.1 — 2026-10-12

- HACS custom repository packaging, installation instructions and English setup translations.
- Public dashboard example and automated parser/freshness tests.
- Keeps the integration domain and existing entity IDs from 2.0.0.

## 2.0.0 — 2026-10-12

- Native Home Assistant config flow with independent hourly polling for each source.
- National and regional fuel price averages from AutoCentrum.
- Official current and announced government limits with explicit validity dates.
- Successful fetch and attempt timestamps, source status, cached last successful data, and manual refresh.
