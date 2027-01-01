# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions use the date the change merged to `main` (YYYY-MM-DD).

---

## [Unreleased] — Helm chart for Kubernetes (2027-01-01)

- **Added: Helm chart for Kubernetes (GKE).** `charts/4thealth/` deploys 4tHealth with one `helm install`, using the same objects, names and settings as the GKE Terraform in gatecrest-labs/terraform-scripts (deploy with one or the other). Secrets stay in a Kubernetes Secret you create, the data disk is kept on `helm uninstall`, and the ingress is off by default (use `kubectl port-forward`). A new CI workflow, `helm.yml`, lints and renders the chart.

## [Unreleased] — Dependency updates (2026-12-31)

- **Changed: minimum versions raised from Dependabot.** APScheduler 3.11.4, pysnmp 7.1.38, PyYAML 6.0.5 and ruff 0.17.8 (dev), with `uv.lock` refreshed to match. No code changes; lint and the test suite pass

## [Unreleased] — Security fixes from code scanning (CodeQL)

- **Changed (action needed): SFTP/SCP backup transfers now check the server's SSH host key.** They used to accept any key (`AutoAddPolicy`), so a backup and the server password could be sent to an impostor server. Keys come from the system `known_hosts` and the app's `ssh_known_hosts` file (`BACKUP_SSH_KNOWN_HOSTS`); an unknown or changed key is refused and **Test connection** says how to add it. Add the key of each existing SFTP/SCP target after upgrading, or its transfers will fail. Steps in `docs/backup.md`. FTP is unchanged
- **Changed (action needed): backup passwords moved from `backup_config.json` to `.env`.** The ZIP encryption password and the FTP/SFTP/SCP server password were stored as plain text in `backup_config.json`. They are now `BACKUP_ZIP_PASSWORD` and `BACKUP_REMOTE_PASSWORD` in `.env`; Admin → Backup shows whether each is set and no longer shows or accepts the values. Existing installs keep working with the old saved values, but the Backup tab warns and won't save settings until they are moved: run `python scripts/migrate_backup_passwords.py` (try `--dry-run` first), then restart. Docker installs add the two lines to `.env` by hand. Steps in `docs/backup.md`
- **Fixed: error text no longer reaches the browser.** About 55 places returned an exception's own text (`str(exc)`) in a JSON response or stream event, and the app-wide error handler added it as `detail` to every unhandled `/api/` error; that text can show file paths, host names or library internals. They now use the new `app/errors.py`: messages this app writes on purpose (bad input, "Job … not found", SMTP not configured, FortiManager errors for one device) are still shown, now without the stray quotes `KeyError` added; anything unexpected is logged with its detail and the user sees a fixed sentence ending "Details are in the server log." Connection tests (SMTP, FTP/SFTP/SCP, Package Change Alert test email) say what kind of failure it was (name lookup, refused, timed out, TLS, sign-in) instead of the library's message
- **Fixed: open redirect after sign-in.** A `next` link such as `/\evil.example` passed the check and browsers treat the backslash as a slash, so sign-in could forward to another site. Backslashes are removed and the target is rebuilt as a path on this site
- **Fixed: Config-Delta preview task ids** from the URL are checked as UUIDs before a file path is built from them
- **Changed: `manage_users.py secret` prints the new key only to an interactive terminal**, once, so it can't end up in a pipe, a redirected file or a captured job log. Run non-interactively, it exits with an error and generates nothing. `docker compose exec` (which opens a terminal) works as before
- **Changed: the `CI` and `sensitive-string-check` workflows run with read-only repository access** (`permissions: contents: read`)
- **Not changed, by design:** RADIUS still uses MD5 because RFC 2865 requires it for password hiding, and a test that checks text with `in` is not URL handling

---

## [Unreleased] — Shared security checks

- `.github/workflows/security-checks.yml` runs the Gatecrest Labs shared security workflow (kept in `gatecrest-labs/.github`) on every pull request, on pushes to `main` and `development`, and every Monday: CodeQL for Python, JavaScript and the workflow files, a gitleaks secret scan, and dependency review on pull requests. The checks warn instead of failing for now, so they do not hold up a pull request.

---

## [2026-11] — Config-Delta scheduled jobs: batched emails & run visibility

- Config-Delta scheduled jobs gained a **Devices per email** setting (`batch_size`, default 100, range 1–500). ADOMs larger than that are split into `[Part N of M]` emails; Part 1 carries the full per-device summary and each part has its own attachment (`config-delta-<adom>-<date>-partNofM.<ext>`). Small ADOMs still send a single email exactly as before. Fixes very large ADOMs (850+ devices) producing one oversized message that could be dropped after the SMTP relay accepted it
- A run record is now written as `running` when a job starts (with `run_id` / `started_at`) and updated in place with device counts and `emails_sent`, then finalized to `ok` / `error`. Admin → Scheduled shows **RUNNING…** while a job is in progress
- Runs orphaned by an app restart are marked `interrupted` at startup (checked via the per-job lock, so a live run in another worker is untouched)
- `/admin/api/config-diff/jobs/<id>/status` now reports `running` from the persisted record as well as the in-process set, so it is correct with multiple gunicorn workers
- Existing jobs need no migration: a missing `batch_size` defaults to 100

---

## [2026-11] — Config-Delta preview reliability

- Fixed Config-Delta previews coming back empty ("No pending changes found") or failing with `Install preview finish and status=ERROR` for devices marked Pkg Pending. FortiManager allows only one staged install-preview at a time, and that holds across ADOMs: a click during another preview or a running scheduled job made **both** previews lose their diff
- All install-preview staging cycles (stage → preview → result → cancel) are now serialised through one cross-process file lock (`fmg_staging_lock()` in `app/fmg_client.py`, lock file `4thealth_fmg_staging.lock` in the system temp dir) shared by every gunicorn worker, the interactive route, scheduled Config-Delta jobs and Package Change Alerts. A click made during a running job now waits for the current device (about 30–60 s) instead of returning a wrong result; after 15 minutes it fails with "another preview is already in progress on FortiManager"
- Trade-off: previews in different ADOMs no longer run in parallel, so two simultaneous scheduled jobs take longer than before
- Scheduled Config-Delta digests and Package Change Alerts built from overlapping previews could previously be missing diffs; they are no longer affected
- Fixed the `install_preview SKIP` log line using level `WARNING`, which the app logger does not recognise, so it was always dropped. It is now `WARN`
- New `install_preview` log lines for paths that were silent: `NO_STAGE_TASK`, `PREVIEW_REJECTED`, `NO_PREVIEW_TASK`, `result_error`, `result_empty_message`, a per-entry `entry:` line with `result_len` and the start of the text FMG returned, and `task_failed` with the full FMG task line detail
- Restarting the service while a long Config-Delta job runs marks that run **Interrupted**; it does not resume and must be rerun from Admin → Scheduled

---

## [2026-11] — Firewalls detail tabs & neighbor health

- Firewalls device detail modal is now tabbed: **Overview** (FortiGuard, VDOMs), **Interfaces**, **Routing** (IPv4/IPv6 routes, BGP neighbors, BGP advertised prefixes, OSPF neighbors) and **Tunnels** (IPsec)
- Header, summary grid and tab bar stay pinned while the selected tab scrolls inside the window; dialog widened from 900px to 1100px
- BGP and OSPF neighbor state is shown as a badge with an icon: BGP `Established` and OSPF `Full` are green, OSPF `2-Way` is amber, every other state is red; unhealthy rows are tinted
- Each neighbor table has a summary line (e.g. "3 of 4 Established · 1 down"), lists unhealthy neighbors first, and has a **Problems only** filter
- The Routing tab shows a warning count when any BGP/OSPF neighbor is not healthy
- Front-end only: no API changes; neighbor state does not affect device health status on the list or map

---

## [2026-09] — Audit Review tab

- Renamed "Device Review" tab to "Audit Review"; internal key `device_review` → `audit_review`; URL `/device-review` → `/audit-review`
- Audit Review page now has two subsections: **Device Review** (CIS / interface audit) and **Hygiene Analysis** (policy package hygiene checks)
- Moved Hygiene Analysis section from the Rule Review tab into the new Audit Review tab
- Rule Review tab retains Policy Rules viewer only
- Admin → Scheduled: "Device Review Jobs" section renamed to "Audit Review Jobs"; API path `/admin/api/device-review/jobs*` → `/admin/api/audit-review/jobs*`
- Scheduled email subjects updated from "4THealth Device Review" to "4THealth Audit Review"
- `tab_required` decorator updated to accept multiple permission keys (shared package-list endpoints accept `rule_hygiene` or `audit_review`)
- **Migration:** groups with `device_review` in `allowed_tabs` must update the key to `audit_review`

---

## [Unreleased]

### Added
- **Device Review — Hardware Model charts:** New bar charts under the firmware-version charts, global (all ADOMs) and per-ADOM, counting online **physical units** by model (`platform_str`). HA clusters (active/passive, active/active) are expanded into individual member entries so each FortiGate unit is counted separately; Primary/Secondary badges appear in the device lists. VM-based FortiGates (AWS/Azure/GCP/KVM, etc.) are grouped into one "Virtual" bar; devices with no model are "Unknown". Global bars open a paginated unit list with CSV/JSON/PDF export; per-ADOM bars filter the unit list below (combinable with the version filter). The global versions cache and new `/api/adoms/<adom>/units` endpoint both use `expand_ha_members()` from `fmg_helpers.py`. The global versions cache now also stores `ip`, `serial` and `platform` per device (previously blank in the global version detail list).
- **Package Change Alerts:** New Admin → Scheduled section. Rules watch policy packages in an ADOM and, at the end of each Config-Delta job run, email one message per package with a new pending policy diff (attachment 1: policy-section diff; attachment 2: policy "as is" with groups). Identical diffs are not resent; failed sends retry on the next run; device-group package scopes are expanded. Includes "Send test email". Rules live in `package_change_alerts.json`; endpoints under `/admin/api/package-alerts/rules*`.
- Admin metrics: added Login Activity chart (successful vs. failed logins) with same 1h–14d range controls as CPU/Memory/Disk graphs
- **Rule Hygiene Scheduled Jobs** — admins can create recurring Rule Hygiene audit jobs: choose an ADOM, select any subset of the 8 hygiene checks, optionally include unused-object analysis, set a day-of-week + time schedule, and email per-package reports (HTML, CSV, or JSON) as zip attachments. Jobs are persisted in `rule_hygiene_jobs.json` and registered as APScheduler CronTriggers at startup, mirroring the existing Config-Delta and Device Review schedulers. For ADOMs with more packages than the configured batch size, the run splits into multiple `[Part N of M]` emails; email 1 carries the full per-package summary table. New `bulk_hygiene_adom()` entry point in `app/routes/hygiene_routes.py` runs checks across all packages in an ADOM via a thread pool, session-free.
- **Device Review — Device Filtering:** Devices flagged as `is_model` (pre-staged, not yet deployed to hardware) and devices with an unknown/offline `conn_status` are now automatically skipped. The device list shows a grey "Not Deployed" or "Offline" badge per device; running analysis on a skipped device returns a single `SKIPPED` result row instead of check findings. Checking in extra offline-device statuses requires only adding to `_OFFLINE_CONN_STATUSES` in `device_review_routes.py`.
- **Device Review — CIS Binary Checks (4 new):**
  - *Hostname Changed* — `FAIL` if hostname matches a factory default (`FortiGate`, `FortiGate-VM`, or `fgt<digits>` pattern)
  - *Non-Default Admin Port* — `WARN` if HTTPS admin port is still 443 or HTTP port is still 80; `CONFIG_MISSING` if port data is absent
  - *Pre-Login Banner Enabled* — `FAIL` if `pre-login-banner` is not set to `enable` in `system/global`
  - *Timezone Set* — `CONFIG_MISSING` if no timezone is configured (empty string)
- **Device Review — Admin MFA Check:** `FAIL` if any admin account has two-factor authentication disabled. A missing `two-factor` field is treated as disabled. Returns `CONFIG_MISSING` if admin data could not be retrieved.
- **Device Review — VPN/IPsec Security Checks (3 new, multi-VDOM):**
  - *VPN Weak Crypto* — `FAIL` if any phase1 or phase2 tunnel uses DES, 3DES, MD5, or weak DH groups (1, 2, 5); checks all VDOMs via `?vdom=*`
  - *VPN Perfect Forward Secrecy* — `WARN` if any phase2 tunnel has PFS disabled
  - *VPN IKE Version* — `FAIL` for IKEv1 aggressive mode; `WARN` for IKEv1 main mode; `PASS` for IKEv2
- **Hygiene — Security Profile Gap Check:** New hygiene analysis check that flags `accept` rules where UTM is disabled or no security profiles are attached. Profiles checked: `ips-sensor`, `av-profile`, `webfilter-profile`, `dnsfilter-profile`, `application-list`. Deny/ipsec actions and policy-block entries are skipped.
- **Hygiene — Unused Objects Detection:** New **Find Unused Objects** button in the Hygiene Analysis section. Scans the selected ADOM + policy package and identifies address objects, address groups, service objects, and service groups not referenced by any policy rule (BFS group-member expansion for indirect references; FortiGuard/built-in objects excluded). Results displayed in a sub-panel with CSV and JSON export.

### Added
- Rule Validation: firewall + VDOM selector in Step 2 (replaces policy-package picker); backend resolves device/VDOM → package server-side
- Rule Validation: Change Request Details block (change number, owner, justification) in Step 1; used for export file naming
- Rule Validation: FortiGate address and service group names accepted as flow src/dst/service — unresolved names return targeted ERROR results
- Rule Validation: HTML report export (`<change_number>-report.html`) — self-contained printable document with change header, verdicts, and CLI blocks
- Rule Validation: CLI config export (`<change_number>-config.txt`) — combined FortiOS CLI for all firewalls with actionable results
- Rule Validation: metadata banner in Step 3 results showing change number, owner, and justification
- Rule Validation: VDOM picker (multi-select checkboxes) shown when device has multiple VDOMs; hidden and auto-set to root for single-VDOM devices

### Changed
- Rule Validation: `rr_analyze` API now requires `selections` key (list of `{adom, device, vdoms}`) instead of `packages`; responds with `metadata` sibling alongside `results`
- Rule Validation: result cards and detail modal show device/VDOM instead of package path

### Added
- **Rule Validation — Object planning:** each flow result now includes `object_plans` — a list of proposed FortiGate address/service objects with `reuse` vs. `create` decisions, standards-based naming (from `app/planner/data/naming.yaml`), and ready-to-paste CLI blocks displayed below the verdict.
- **Rule Validation — Risk & approval chain:** each result includes an `approval` block: `risk_level` (critical / high / medium), required approvers, peer-review and security-review flags, change window, and SLA hours — derived from `app/planner/data/review_requirements.yaml` using zone-pair domain classification.
- **Rule Validation — GroupAppendAlternative:** when a new rule would otherwise be needed, the engine scans existing policy packages for near-miss rules (rules that match on all dimensions except one address side). When found, an `alternative` block is returned with CLI to append to an existing address group or directly to the rule's address list — a smaller, lower-risk change than creating a new policy. Blast-radius count (how many other rules reference the same group) is shown.
- **Rule Validation — Permissiveness warnings:** flows with broad source/destination CIDRs (wider than /24) or any-service requests generate advisory warnings surfaced below the verdict card.
- **`app/planner/` package** — self-contained deterministic analysis engine, no AI in the decision path:
  - `matching.py` — PolicyMatcher, AddressCatalog, ServiceCatalog, PortRange (set-semantics CIDR containment and port-range coverage)
  - `standards.py` — risk classification, naming conventions, review requirements
  - `insertion.py` — insertion-point analysis with first-match shadowing detection
  - `cli_gen.py` — FortiOS `config firewall ...` CLI block generation
  - `fetch.py` — DeviceSnapshot bridge (builds catalogs from pre-fetched FMG data, no new HTTP calls)
  - `engine.py` — `plan_flow()` main entry point returning a 31-key result dict
- `pyyaml>=6.0.3` added as the only new dependency (for YAML data files in `app/planner/data/`).

### Changed
- **Rule Validation — matching engine replaced:** `analyze_flows()` in `app/rule_review.py` now delegates to `plan_flow()` from `app/planner/engine.py`. Matching uses proper set-semantics (CIDR containment, PortRange coverage) instead of simple dict lookups. Result dict is backward-compatible — all existing keys are preserved; new keys (`object_plans`, `approval`, `permissiveness_warnings`, `alternative`) are additive.
- **Rule Validation — MODIFIABLE suggestion text** now correctly distinguishes address-dimension gaps ("Expand source or destination address to include the requested endpoint") from service-dimension gaps ("Add service '...' to this rule's service list").

### Fixed
- Dependencies: bumped flask 3.1.3, requests 2.34.2, bcrypt 5.0.0, gunicorn 26.0.0, cryptography 50.0.0, and other packages to latest Dependabot-recommended floors
- **Device Review — Interface Protocols:** Interfaces with only informational protocols (ping, fgfm, capwap, etc.) now report `INFO` instead of `WARN`. The `WARN` result is effectively unused for Interface Protocols — unknown protocols default to `None` (informational), making WARN unreachable in practice.
- **Device Review — CIS Host Checks (NTP, Syslog, FortiAnalyzer, DNS):** Checks that compare expected server addresses now return `WARN` (amber) when the service is active but servers do not match, instead of `FAIL`. `FAIL` is reserved for when the service is disabled or completely unconfigured. IP addresses and FQDNs are both handled via DNS resolution.
- **Admin tab renamed** — "Config-Diff" sub-tab renamed to "Scheduled" to reflect its role as the home for all recurring audit and report jobs.
- **Config-Diff scheduled jobs** — day-of-week selector replaced with a multi-checkbox day picker; jobs now store `days_of_week` (array) instead of `day_of_week` (string), allowing any combination of 1–7 days per job (e.g. Mon + Thu only). Job form panel dark mode rendering fixed by replacing hard-coded inline hex colours with CSS custom properties.
- **Zone Policy — Edit Database moved to Admin:** The Edit Database sub-tab has moved from the Zone Policy page to **Admin → Zone Policy**. All edit functionality (zone/subnet/policy-rule CRUD, policy_db.json backup) is identical. Only admins could ever access it; moving it to the Admin tab removes the absent-tab confusion for non-admin users.

### Added
- **Admin — Host resource graphs:** Three line charts (CPU %, Memory %, Disk %) appear above the Admin tab bar on every Admin page. A time-range selector (1H / 4H / 12H / 1D / 7D / 14D, default 1H) adjusts the visible window; charts auto-refresh every 60 seconds. Usage data is sampled via `psutil` every 60 seconds and retained in SQLite (`host_metrics.db`, project root, gitignored) for 90 days. In Docker environments, the Memory card shows an ⓘ tooltip noting that the value reflects host memory — the container memory limit may differ.
- **Backup — SCP transfer protocol:** Admin → Backup → Remote Transfer now supports SCP in addition to SFTP and FTP. SCP uses SSH (port 22 by default) and shares the same host/port/username/password configuration fields as SFTP.
- **Backup tab** — New **Admin → Backup** sub-tab for creating and scheduling encrypted configuration backups. One-time backups are saved to the server and downloaded directly to the admin's browser. Scheduled backups (daily/weekly/custom) use APScheduler CronTriggers and optionally transfer archives to a remote FTP or SFTP server. All archives are AES-256 encrypted ZIPs (`pyzipper`) named `SERVERNAME-BACKUP_YYYY-MM-DD_HHmm.zip`. The last 20 local archives are retained automatically; older ones are pruned. The backup password is shown once on first save (same UX as API tokens) and never again — store it offline. Replaces the manual shell-script workflow previously documented in `docs/backup.md`, which is now a restore-only runbook.
- **Firewalls tab — Export device list:** The Firewalls tab device list can now be exported as CSV, JSON, or PDF. Three export buttons appear in the device table toolbar after an ADOM is selected. Exports reflect the current search filter and include: Name, Comment, Management IP, Platform, Version, Serial, and HA Mode (standalone or cluster mode string). PDF opens as a styled HTML page in a new tab for print-to-PDF.
- **Object Lookup — Where Used:** Each object lookup result now has a **Where Used** button that opens a modal showing every address/service group that contains the object, and every policy rule across all packages in the ADOM that references it — directly by name or indirectly through a group. The modal's *Via* column identifies direct references vs. the specific group name for indirect ones.
- **Device Review — Protocol Severity Config:** Create `protocol_severity.json` at the project root to override default protocol classifications (secure/insecure/info) without code changes. See `protocol_severity.example.json` for all defaults. Changes take effect on app restart.
- **Device Review Scheduled Reports — Host Summary:** Scheduled email reports now include a per-host summary table (Device | PASS | FAIL | INSECURE | WARN | CONFIG_MISSING | INFO | Total) in both the email body and the attached report (HTML, CSV, and JSON formats).
- **Config-Delta navigation guard** — a `beforeunload` browser confirmation dialog now fires if the user tries to navigate away or close the tab while a bulk export is in progress.
- **Scheduled Config-Delta exports** — admin users can create weekly scheduled jobs (ADOM, day, time, format, email recipient) that run server-side and email the full diff report as an attachment with an HTML summary in the body.
- **Admin → Scheduled sub-tab** — new admin panel (renamed from Config-Diff) for managing SMTP settings (host, port, TLS, optional auth) with a test-send button, Config-Delta scheduled-jobs table, and Device Review scheduled-jobs table. Each table has add/edit/delete/run-now controls and per-job run history (30-day retention by default).
- **Device Review Scheduled Jobs** — admins can create recurring CIS hardening audit jobs: choose an ADOM, select any subset of the 18 checks, supply per-check parameters (e.g. expected NTP/syslog IPs, min firmware version), set a day-of-week + time schedule, and email results as PDF, CSV, or JSON. Jobs are persisted in `device_review_jobs.json` and registered as APScheduler CronTriggers at startup.

### Fixed
- **Zone policy `"allow only"` verdicts** — `evaluate()` in `app/zone_db.py` ignored the service restriction on `"allow only"` policies: a requested service that didn't match the policy's `services` list fell through to the default `ALLOWED` return, behaving identically to `"allow all"`. Non-matching services for a governed zone pair now correctly resolve to `BLOCKED` (affects `/api/zone/query` and `/external/api/zone/query`). `"allow all"`, `"block all"`, and `"block only"` behavior is unchanged.
- **Device Review scheduled email reports** — protocol names (PING, HTTPS, SSH, HTTP, Telnet, etc.) were missing from the Detail column for Interface Protocols findings. The HTML, CSV, and PDF attachment builders now fall back to the `protocols` list when `detail` is empty, showing e.g. `ping, https (insecure), ssh`.

### Added
- **NAT Report Scheduled Jobs** — Admin → Scheduled → NAT Report Jobs sub-tab. Recurring per-ADOM NAT object reports emailed on a schedule. Job fields: ADOM, days of week, time, format (CSV/JSON/HTML), email recipients. Each report lists every NATted address in the ADOM (VIPs and IP Pools) and the rules referencing them, per policy package. Run History tracks last run status per job. Admin API: `GET/POST /admin/api/nat-report/jobs`, `PUT/DELETE …/<id>`, `POST …/<id>/run`, `GET …/<id>/status`.
- **Rule Policy Scheduled Jobs** — Admin → Scheduled → Rule Policy Jobs sub-tab. Per-package policy export (group-expanded policy tables with hit counts) delivered by email as HTML, CSV, or JSON. APScheduler-based with job persistence in `rule_policy_jobs.json`. Admin CRUD and immediate-run endpoints mirror the other scheduler APIs.
- **Zone Policy — Segmentation Health sub-tab** — Fifth sub-tab on the Zone Policy page. Shows an effectiveness score, a list of open (allow-all) zone pairs, and a trust-boundary mismatch report based on `trust_level` per zone. Served by `GET /api/zone/segmentation-report`.
- **Zone Policy — Query Flow exports** — CSV, JSON, and HTML export of Query Flow results directly from the Zone Policy Query Flow sub-tab.
- **Zone Policy — Expandable child zones in Browse** — Browse tab zone accordion now shows child zones as expandable inline items beneath each parent zone entry.
- **Map — Firewall search** — Search box on the Map tab: type a device name to zoom to and highlight its pin, with "not found" feedback when no match exists.
- **Dashboard — ADOM Summary section** — Per-ADOM device breakdown shown below the trend charts on the main Dashboard.
- **NAT Lookup — CIDR/wildcard support** — NAT Lookup now accepts CIDR notation (`10.1.2.0/24`) and wildcard-octet shorthand (`10.1.2.*`) in addition to single IPs. Matching uses range overlap so broad queries return all VIPs and pools that touch the searched network.

### Changed
- **Dashboard — HA/standalone counts** — Managed Firewalls summary now shows HA cluster count and standalone device count below the total.
- **Package Change Alerts** — HTML email attachment now renders `+`/`-`/`~` diff lines in color (green/red/amber); the alert rule editor's package picker is now searchable and paginated.
- **NAT Report** — Output now includes a packages/rules-scanned count row; the job now fails explicitly (with a clear error) when no packages are found in the ADOM.

---

## [2026-07-23] — Config-Delta rename and bulk ADOM export

### Changed
- DIFF (BETA) tab renamed to **Config-Delta** across the nav bar, page title, heading, and export filenames. Internal tab key (`pending_changes`), URL (`/pending-changes`), and all API paths are unchanged — no permission migration required.

### Added
- **Export All Devices** control on the Config-Delta tab: a format selector (CSV / JSON / PDF) paired with an **Export All** button. Clicking the button sequentially fetches the pending diff for every device in the selected ADOM, shows a live progress indicator (`Fetching N of M — <device>…`), and downloads a single combined file when complete.
  - Devices with no pending changes are included in the export with a `no_changes` status rather than being silently omitted.
  - Devices that error during preview are included with their error message; the run continues to the next device.
  - A **× Cancel** link aborts the run mid-flight with no partial download.
  - The existing per-device export queue is unaffected and works alongside the new bulk export.

---

## [2026-07-17] — DIFF tab performance (Option D)

### Added
- `app/pending_status_cache.py` — background APScheduler job (30-minute interval) that pre-fetches device list + `pkg_status` for every ADOM. The DIFF tab device table now loads from this cache (sub-50 ms) instead of blocking on N parallel FMG API calls (previously 5–15 s on large ADOMs). Falls back to a live FMG fetch on cold start before the first cache cycle completes.
- Async task+poll pattern for per-device diff preview: `POST /api/pending-changes/adoms/<adom>/device/<device>/preview` now returns `{"task_id": "<uuid>"}` immediately instead of blocking. `GET /api/pending-changes/task/<task_id>` returns `{status, step, result, error}`. Task entries are evicted after 10 minutes.
- Step-label spinner in the DIFF panel: the browser polls every 2 s and shows the current step label ("Fetching device info…", "Staging policy package…", "Parsing diff…") so operators can see forward progress during the 15–60 s FMG chain instead of a silent spinner.

### Changed
- `pending_changes_routes.py`: devices endpoint reads from `pending_status_cache`; preview endpoint spawns a daemon thread and returns a task ID; new poll endpoint added.
- `pending_changes.js`: `loadPreview()` replaced with a two-step fetch (POST → task_id, then `setTimeout` poll loop); `showDiffSpinner()` now accepts and displays a step-label argument.

---

## [2026-07-15] — DIFF (Beta) fix for FortiManager 7.6.x

### Fixed
- `get_package_info()` didn't recognize FMG 7.6.x's `"conflict"` package status (previously only `"modified"`/`"installed"` were handled), so a device with a modified-but-conflicted package was treated as unassigned and its package was never staged for preview — the DIFF tab reported "No pending changes found" even when a real diff existed.
- `get_install_preview()` now links the staged package's task ID through to `install/preview` and `preview/result` via `preview_taskid`. FMG 7.6.7 requires this linkage to return diff content; without it, `install/preview` reports `status=OK` but `preview/result` always returns `"=== No preview result ==="` for the device.
- The result lookup tries the previously-working key first (the `install/preview` call's own task ID, confirmed against FMG 7.4.10 in production) and only falls back to the stage task's ID when that returns no diff, so 7.4.x behavior is unchanged.

---

## [2026-07-15] — DIFF (Beta) tab polish

### Changed
- Device table now shows a single compact badge per row (highest-priority state: Out of Sync → Pending → Pkg Pending → In Sync) so rows remain single-line at all viewport widths.
- Diff panel header reorganised: device name + IP + badges on one line; export button and help icon pushed right with `margin-left:auto`.
- CLI legend moved into the `?` tooltip — removes noisy inline text from the diff panel.
- VDOM section headers reduced in visual weight (uppercase muted small-caps) so CLI diff content has more visual prominence.

---

## [2026-07-15] — DIFF (Beta) performance

### Fixed
- `pkg_status` lookups now execute in parallel (10-worker `ThreadPoolExecutor`) so the device-list endpoint no longer times out (HTTP 504) on large ADOMs.

---

## [2026-07-15] — DIFF (Beta) bug fixes

### Fixed
- Staging an already-installed package clears the install-preview result; the route now only stages packages whose status is `modified`.
- `_package/status` field names corrected; multi-VDOM package staging now iterates all VDOMs.
- Install/package step is skipped entirely when no package name can be resolved for the device.
- Package name is passed correctly to `install/package` to resolve "Invalid package oid/name" errors from FMG.
- Devices that are in-sync with FMG are now handled gracefully instead of producing an error; raw FMG error text is surfaced in the UI for out-of-sync or unreachable devices.
- Install preview repaired for FMG 7.4.4+ by chaining trigger + task-poll workflow before reading diff output.

---

## [2026-07-14] — DIFF (Beta) tab — initial release

### Added
- **DIFF (Beta)** tab (`/pending-changes`) — per-device install-pending diff viewer.
  - Two-column layout: ADOM selector + device table on the left, diff panel on the right.
  - Device table shows `conf_status`, `db_status`, and `pkg_status` per device; full-text search and **Pending only** filter.
  - Diff panel renders colour-coded per-VDOM CLI diffs (`+` green additions, `-` red deletions, `~` amber modifications) with category summary tiles.
  - Export queue — stage multiple devices, then export as **CSV**, **JSON**, or **PDF** (each export includes ADOM, device list, timestamp, and username).
  - AbortController cancels in-flight preview requests when the user clicks a different device.
  - XSS-safe rendering via `esc()` helper on all interpolated values.
- `GET /api/pending-changes/adoms` — ADOM list (forti-prefix filtered, ADOM-access filtered).
- `GET /api/pending-changes/adoms/<adom>/devices` — device list with sync-status fields.
- `POST /api/pending-changes/adoms/<adom>/device/<device>/preview` — trigger + return parsed CLI diff.
- `parse_preview_diff()` in `app/fmg_client.py` — chains FMG trigger + task-poll and parses raw CLI text into structured `{type, line}` objects grouped by VDOM.
- `get_devices_with_sync_status()` and `get_install_preview()` added to `FMGClient`.
- `tests/test_pending_changes.py` — unit tests for parser and route behaviour.

---

## [2026-07] — CIS Hardening checks (Device Review)

### Added
- 15 CIS Level 1/2 hardening checks added to the Device Review tab (NTP, Syslog, Trusted Hosts, Default Admin, Idle Timeout, Lockout Threshold, Password Length, Disk Logging, Log Severity, FortiAnalyzer Logging, DNS Servers, SNMP Version, SNMP Read-Only, TLS Version, SSH Ciphers, Firmware Version, HA Sync).
- Parameterised checks display a **Check Parameters** panel before the run — operators enter expected IPs, timeouts, and thresholds without redeploying.
- Result values expanded: `PASS`, `FAIL`, `CONFIG_MISSING`, `INSECURE`, `WARN`, `INFO`.
- `device_data` dict pattern — only data blobs required by selected checks are fetched per device.

### Changed
- Device Review check registry (`CHECKS` list in `app/device_review.py`) generalised to support `data_keys` and `params_schema` — adding a new binary check requires no template or frontend changes.

---

## [2026-07] — Global policy block inlining (Rule Review)

### Added
- Global policy block rules (header and footer sections) are inlined into the Policy Rules viewer alongside local package rules.

### Fixed
- Policy package lookup no longer blocks the SSE `done` event.
- Per-package API calls eliminated from policy package lookup (single bulk call).

---

## [2026-07] — Security hardening

### Fixed
- XSS in `onclick` handlers and CSV quoting in the pending-changes frontend.
- CSRF token injection broken by explicit empty header — resolved.
- Open-redirect protection enforced on login `?next=` parameter.

---

## [2026-06] — SNMPv3 infrastructure polling

### Added
- Background SNMPv3 poller (`app/infra_health_cache.py`) for FortiManager, FortiAnalyzer, and FortiAuthenticator CPU/memory — replaces JSON-RPC polling for those device types.
- Per-device SNMP credential overrides in `infra_targets.json` (`snmp_user`, `snmp_auth_key`, `snmp_priv_key`, `snmp_auth_protocol`, `snmp_priv_protocol`).
- `SNMP_ENABLED`, `SNMP_PORT`, `SNMP_TIMEOUT`, `SNMP_RETRIES`, `SNMP_POLL_INTERVAL` env vars.

---

## [2026-06] — Map (Beta) tab

### Added
- **Map (Beta)** tab (`/map`) — interactive Leaflet map of all managed FortiGate devices, coloured by configurable US geographic region.
- Device markers clustered at low zoom; click a pin for a popup with device details.
- ADOM filter checkboxes — no server round-trip.
- Health status ledger overlay (bottom-right) showing fleet-wide green/yellow/red/offline counts.
- Map → Firewalls deep-link: device popups link to `/firewalls?device=…&adom=…`.
- Admin region editor (`Admin → Map Region Colors`) — add/rename/recolour regions, assign states; writes `map_regions.json`.
- `app/map_cache.py` — background daily refresh of device lat/lon from FortiManager.
- `app/map_regions.py` — region config load/save with state validation.

---

## [2026-05] — ADOM access control

### Added
- Per-group ADOM restriction (`adom_restrict`, `allowed_adoms` in `groups.json`).
- `check_adom_access()` decorator enforces ADOM access on every ADOM-scoped API route.
- ADOM list endpoints silently filter out inaccessible ADOMs for restricted users.
- Background ADOM cache (`app/adom_cache.py`) refreshed every 30 minutes.
- `GET /admin/api/adoms` — returns cached ADOM list for the Admin group editor.

---

## [2026-05] — External API

### Added
- Bearer-token External API (`/external/api/`) for programmatic zone-policy access (e.g. FW-Analyst integration).
- Feature-gated via `Admin → External API → External API enabled`.
- Token management in Admin UI — create, list, revoke; plaintext shown once, SHA-256 hash stored.
- Endpoints: `POST /external/api/zone/query`, `GET /external/api/zone/zones`, `GET /external/api/zone/policies`.
- `app/app_settings.py` — atomic read/write of `app_settings.json` feature flags.
- `app/api_tokens.py` — token CRUD; tokens stored as SHA-256 hashes in `api_tokens.json`.

---

## [2026-04] — RADIUS / AD authentication

### Added
- RADIUS/FortiAuthenticator authentication (`RADIUS_ENABLED=true` in `.env`).
- AD group membership via `Filter-Id` / `Class` RADIUS reply attributes for automatic group assignment.
- Local `users.json` accounts serve as emergency fallback when RADIUS is enabled.
- `docs/authentication.md` — RBAC, AD/LDAP setup, RADIUS setup, migration guide.

---

## [2026-04] — Zone Policy tab

### Added
- **Zone Policy** tab (`/zone-policy`) — self-contained network segmentation policy browser; no FortiManager connection required.
- Sub-tabs: Query Flow, Browse, Validate, Edit Database (admin only).
- `app/zone_db.py` — query engine, schema validation, and atomic CRUD mutations against `policy_db.json`.
- Zone evaluation precedence: block all → block only → allow only → allow all → implicit UNKNOWN.
- Zone hierarchy via `parents[]` and zone name expansion.

---

## [2026-03] — Rule Validation tab

### Added
- **Rule Validation** tab (`/rule-review`) — pre-change flow analysis with per-flow verdicts (PERMITTED / EXPLICITLY_DENIED / MODIFIABLE / NEW_RULE_NEEDED).
- CSV/XLSX flow import with case-insensitive column aliases.
- Path-relevance check using live routing and interface data from FortiManager proxy.
- Zone policy integration — independent segmentation-layer verdict alongside firewall policy verdict.
- FortiOS CLI snippet generation for new/modified rules.

---

## [2026-02] — Device Review tab

### Added
- **Device Review** tab (`/device-review`) — management-interface security audit.
- Interface protocol checks: INSECURE (cleartext HTTP/Telnet enabled), WARN (no secure alternative), INFO (PING).
- Extensible check registry in `app/device_review.py`.
- Per-ADOM device grid with search; export findings as CSV, JSON, or PDF.

---

## [2026-01] — Rule Review tab

### Added
- **Rule Review** tab (`/hygiene`) — two-section layout: Policy Rules viewer and Hygiene Analysis.
- Full-text regex search with field-scope filter; address/service group inline expansion; pagination.
- Hygiene checks: `unnamed`, `unlogged`, `shadow`, `disabled`, `expired`, `unhit`.
- Export findings as CSV, JSON, or PDF with filter-context header block.

---

## [2025] — Initial release

### Added
- Flask web dashboard for FortiManager, FortiAnalyzer, FortiAuthenticator, and managed FortiGate devices.
- Dashboard infrastructure health cards (CPU, memory, disk, HA mode, version) via `infra_targets.json`.
- Firewalls tab — per-ADOM device list with health indicator; Device Detail modal (interfaces, routing, BGP/OSPF, IPsec).
- Device Versions tab — per-ADOM firmware distribution chart; CSV and JSON export.
- Managed Network Summary bar — nightly background job counts total firewalls and policy rules.
- Group-based RBAC with per-tab permissions (`groups.json`).
- Local bcrypt authentication (`users.json`); `manage_users.py` CLI.
- Session-based auth with `SESSION_COOKIE_HTTPONLY`, `SESSION_COOKIE_SAMESITE=Lax`, automatic `SESSION_COOKIE_SECURE` when TLS active.
- HTTPS auto-enabled when `certs/cert.pem` + `certs/key.pem` exist.
- Docker + Docker Compose deployment support.
- Ansible health-check playbook with HTML email reports.
