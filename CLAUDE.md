# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

Read-only web dashboard for monitoring FortiGate firewalls via FortiManager. All integrations are strictly read-only — nothing in this project pushes configuration to Fortinet devices.

## Running the Flask web app

```bash
# Install dependencies
uv sync

# Development
python wsgi.py            # https://localhost:5443

# Production (gthread worker required for background summary job)
gunicorn --workers 2 --threads 4 --worker-class gthread --bind 0.0.0.0:5443 wsgi:app
```

The app auto-enables HTTPS if `certs/cert.pem` and `certs/key.pem` exist (self-signed is fine; generate with `openssl req -x509 ...`). Both cert files are gitignored.

Configuration is read from `.env` (gitignored). Key variables:

```
SECRET_KEY=              # Flask session signing key
FMG_PRIMARY_HOST=<your-fortimanager-ip>   # Used for ADOM/device/policy queries
FMG_API_TOKEN=your-bearer-token-here   # preferred
# FMG_USERNAME=your-api-username         # fallback if no token
# FMG_PASSWORD=your-api-password
FMG_VERIFY_SSL=false
CPU_WARN=70  CPU_CRIT=90
MEM_WARN=75  MEM_CRIT=90
RULE_LOOKUP_CACHE_INTERVAL_MIN=60  # Rule Lookup cache refresh interval
SUMMARY_REFRESH_HOUR=1   # nightly summary recalculation hour (default 01:00)
SUMMARY_REFRESH_MINUTE=0
SNMP_ENABLED=false       # enable SNMPv3 polling for FortiManager/FortiAnalyzer/FortiAuthenticator CPU/mem
SNMP_PORT=161
SNMP_TIMEOUT=5
SNMP_RETRIES=1
SNMP_POLL_INTERVAL=60    # seconds between background poll cycles
SNMP_USER=
SNMP_AUTH_PROTOCOL=SHA   # SHA | SHA256 | SHA512
SNMP_AUTH_KEY=
SNMP_PRIV_PROTOCOL=AES   # AES | AES192 | AES256
SNMP_PRIV_KEY=
```

Infrastructure dashboard targets (FortiManager, FortiAnalyzer, FortiCollector, FortiAuthenticator, etc.)
are defined in `infra_targets.json` (gitignored). Copy `infra_targets.example.json` to get started.
Each entry is `{ "label": "...", "host": "...", "type": "..." }`. Add or remove entries freely.
An optional `"token"` field on any entry sets a per-device bearer token (each Fortinet appliance
type generates its own token). Token priority: per-device `"token"` → `FMG_API_TOKEN` → username/password.

CPU/memory for `FortiManager`, `FortiAnalyzer`, and `FortiAuthenticator` entries is sourced via
SNMPv3 polling (see `app/infra_health_cache.py`), not FMG JSON-RPC — FortiAuthenticator in
particular has no JSON-RPC status/resource API. A background poller
(`app/infra_health_cache.py`, `SNMP_POLL_INTERVAL` seconds, default 60) queries each target and
caches `{cpu, mem, snmp_status}`; `/api/infrastructure` reads instantly from this cache. Optional
per-device `"snmp_user"` / `"snmp_auth_key"` / `"snmp_priv_key"` / `"snmp_auth_protocol"` /
`"snmp_priv_protocol"` fields override the global `SNMP_*` `.env` defaults, following the same
override-over-default pattern as `"token"`. `FortiCollector` entries (and any other type) continue
to use the legacy FMG JSON-RPC CPU/mem path unchanged.

CPU/mem OIDs live in `OID_MAP` in `app/infra_health_cache.py`. FortiManager's OIDs are confirmed
against a real FMG-VM64-KVM (v7.6.7), cross-checked against the FMG GUI's System Resources widget
— CPU is a direct percentage OID (`fmSystem` group, `1.3.6.1.4.1.12356.103.2.1.1.0`), but memory
has no native percentage OID and is derived from used-KB/total-KB. FortiAnalyzer and
FortiAuthenticator OIDs are still NOT confirmed against real hardware — verify both with
`snmpwalk` or Fortinet's official MIBs before enabling `SNMP_ENABLED=true` for those types in any
production environment.

SNMPv3 privacy (AES) requires the `cryptography` package — without it, `pysnmp` fails silently
with `Ciphering services not available` on every request needing `authPriv`.

## User management

```bash
python manage_users.py add <username> [--password <pw>] [--role admin|viewer]
python manage_users.py list
python manage_users.py delete <username>
python manage_users.py secret   # show a new SECRET_KEY (interactive terminal only)
```

`secret` prints the key only when stdout is a terminal, so it never lands in a pipe, a
redirected file or a captured log; otherwise it exits 1 without generating one.

User accounts are stored in `users.json` (committed). Passwords are bcrypt-hashed.

## Flask app architecture

```
app/
  __init__.py          # Flask app factory, registers blueprints, starts background schedulers
  config.py            # Reads .env into a Config object
  auth.py              # Session-based login; bcrypt password verify against users.json
  fmg_client.py        # FortiManager JSON-RPC client (context manager: auto login/logout)
  rule_lookup.py       # Rule Lookup matching engine (IP/port/name labels, no Flask)
  rule_lookup_cache.py # Background cache of all ADOM rules for Rule Lookup
  network_lookup.py    # Network Lookup classification engine (pure; interface/route data vs one network, no Flask)
  hygiene.py           # Rule hygiene check engine (7 checks: unnamed, unlogged, shadow, disabled, expired, unhit, redundant rules)
  device_review.py     # Audit Review check engine — interface protocol checks; add new checks here
  rule_review.py       # Policy analysis + route-tracing engine; delegates matching to app/planner/
  planner/             # Deterministic set-semantics analysis engine (matching, CLI gen, risk, insertion)
  zone_db.py           # Zone policy DB engine — loads policy_db.json, runs queries, validates, handles CRUD
  summary_job.py       # Background job: managed firewall + rule counts; nightly APScheduler
  adom_cache.py        # Background cache: ADOM list from FortiManager, refreshed every 30 min
  groups.py            # Group management: tab permissions + ADOM access control (groups.json)
  decorators.py        # login_required, tab_required, admin_required, check_adom_access
  app_settings.py      # Persistent app settings (app_settings.json); used for external_api_enabled toggle
  api_tokens.py        # Bearer token CRUD for the external API; SHA-256 hashes stored in api_tokens.json
  package_change_alerts.py  # Package Change Alerts: rules, policy-diff filter, dedupe, email; invoked by config_diff_scheduler
  routes/
    auth_routes.py            # /login, /logout
    dashboard_routes.py       # /, /firewalls, /versions (Jinja2 pages)
    api_routes.py             # /api/* JSON endpoints consumed by frontend JS
    hygiene_routes.py         # /hygiene page + /api/hygiene/* endpoints
    rule_review_routes.py     # /rule-review page + /api/rule-review/* endpoints
    zone_routes.py            # /zone-policy page + /api/zone/* endpoints
    audit_review_routes.py    # /audit-review page + /api/audit-review/* endpoints
    admin_routes.py           # /admin page + /admin/api/* group/user/log/ADOM/settings/token endpoints
    pending_changes_routes.py # /pending-changes page + /api/pending-changes/* endpoints
    external_api_routes.py    # /external/api/* bearer-token endpoints for FW-Analyst integration
wsgi.py                # Entry point; SSL context wiring
policy_db.json         # Network segmentation policy database (gitignored — runtime data)
groups.json            # Group definitions (gitignored — copy from groups.example.json); includes tab and ADOM permissions
app_settings.json      # App feature flags (gitignored — copy from app_settings.example.json)
api_tokens.json        # Hashed bearer tokens (gitignored — copy from api_tokens.example.json)
package_change_alerts.json  # Package Change Alert rules + dedupe state (gitignored — copy from package_change_alerts.example.json)
backup_config.json     # Backup settings, FTP/SFTP/SCP config, scheduled jobs + run history (gitignored; no passwords)
ssh_known_hosts        # Trusted SSH host keys of SFTP/SCP backup servers (gitignored; BACKUP_SSH_KNOWN_HOSTS)
```

### Security conventions (code scanning)

CodeQL runs on every pull request (`.github/workflows/security-checks.yml`). Keep these rules:

- **Error messages in responses** (`app/errors.py`): never put `str(exc)`, `f"...{exc}"` or a
  traceback into a JSON response, page or SSE event. Use `public_message(exc)` for errors this app
  raises on purpose (validators' `ValueError`, `KeyError("Job ... not found")`, `RuntimeError`
  from config checks), `internal_error(component, "Fixed sentence", exc)` for anything unexpected
  (logs the detail, returns the sentence), `connection_error()` for SMTP/FTP/SFTP/SCP connection
  tests and `device_error()` for one device or package in a bulk run (shows `FMGError` text only).
- **Backups:** the ZIP password and the remote server password come only from `.env`
  (`BACKUP_ZIP_PASSWORD`, `BACKUP_REMOTE_PASSWORD`) via `backup_engine.load_config()` /
  `with_secrets()`; `save_config()` strips them and the config API never returns or accepts them.
  Values an older version left in `backup_config.json` are a read-only fallback until
  `scripts/migrate_backup_passwords.py` moves them. Never write a password back to that file.
- **SFTP/SCP** connect through `backup_scheduler._ssh_client()` / `_ssh_connect()`, which load the
  system `known_hosts` plus `BACKUP_SSH_KNOWN_HOSTS` (default `ssh_known_hosts`) and use
  `RejectPolicy`: never switch back to `AutoAddPolicy`/`WarningPolicy`.
- **Redirects and paths from the request:** the login `next` link goes through `_clean_next()` /
  `_safe_redirect()`; Config-Delta preview task ids must parse as UUIDs before a file path is built.
- RADIUS uses MD5 because RFC 2865 requires it; that CodeQL alert is expected.

### ADOM filtering convention

All ADOM list endpoints filter out names that start with `"forti"` (case-insensitive) — these are FortiManager system ADOMs (FortiManager_Managed_Devices, etc.) that don't contain real firewall policy packages. Both `/api/adoms` and `/api/rule-review/adoms` apply this filter. Any new ADOM-returning endpoint should do the same.

### ADOM access control

Groups have two layers of access control:

1. **Tab access** — which navigation tabs a non-admin user can see (existing).
2. **ADOM access** — which FortiManager ADOMs a non-admin user can interact with (added).

Each group in `groups.json` may include:
```json
{
  "adom_restrict": true,
  "allowed_adoms": ["Enterprise Services", "Enterprise Dev", "Enterprise SDWAN"]
}
```

**Access rules:**
- Admin users → always unrestricted (all ADOMs, all tabs).
- Non-admin users with at least one group where `adom_restrict=false` → unrestricted ADOM access.
- Non-admin users where every group has `adom_restrict=true` → union of their `allowed_adoms` lists.
- User in no group → no ADOM access.

**Enforcement** (`app/decorators.py → check_adom_access(adom)`): called at the top of every ADOM-scoped API route. Returns a 403 JSON response if the user cannot access the ADOM. ADOM list endpoints (`/api/adoms`, `/api/rule-review/adoms`) silently filter out inaccessible ADOMs.

**ADOM cache** (`app/adom_cache.py`): queries FortiManager at startup and every 30 minutes. The admin UI uses this list to populate the ADOM checkbox picker in the group editor. New ADOMs are discovered automatically but are **never automatically added** to any group's `allowed_adoms` list — restricted groups must be explicitly updated by an admin.

**Admin API endpoint** `GET /admin/api/adoms` returns `{ adoms: [...], last_updated, status }` from the cache.

### FortiManager client design

`FMGClient` in `app/fmg_client.py` authenticates to FortiManager's JSON-RPC API (`/jsonrpc`) and queries managed FortiGate devices through FortiManager's proxy endpoint (`/sys/proxy/json`). This means the app never connects directly to individual firewalls — all firewall data flows through FortiManager.

Health status uses a three-tier model: green (healthy), yellow (warn threshold crossed), red (crit threshold crossed or unreachable). Thresholds are the `CPU_WARN/CRIT` and `MEM_WARN/CRIT` env vars.

Sessions expire after 1 hour. `COOKIE_SECURE` is automatically set when SSL is active.

### Background summary job

`app/summary_job.py` runs a background thread at startup and on a nightly schedule (APScheduler). It enumerates all ADOMs, counts managed devices and policy rules (only in ADOMs that have devices — empty system ADOMs are skipped). Results live in an in-memory dict; `/api/summary` reads from it instantly.

**Critical production requirement:** Gunicorn must use `--worker-class gthread`. The default `sync` worker forks child processes — background threads from the parent do not transfer, so the scheduler would never fire. Use `--workers 2 --threads 4 --worker-class gthread`.

### Rule Review tab

`GET /hygiene` → `hygiene.html` + `hygiene.js`

Single-section layout (tab displays as "Rule Review" in the nav; internal key remains `rule_hygiene`):
1. **Policy Rules** — select ADOM + package, rule table loads automatically. Features:
   - Full-text regex search across name, ID, comment, source, destination, service, interfaces
   - Field-scoped filter dropdown (search within a single column)
   - Address groups and service groups expand inline (click the triangle) to show member objects
   - Address objects show subnet detail when available
   - Interface badges (source = blue, destination = green)
   - Page size 10/25/50/100 with `<< < … > >>` pagination
   - Export (CSV/JSON/PDF) — each export includes a filter header block at the top (package, ADOM, timestamp, search terms, total/filtered counts)

Backend: `POST /api/hygiene/policies` returns `srcaddr_exp`, `dstaddr_exp`, `service_exp` arrays with `{name, type, members?, detail?}` objects alongside the flat name lists. Also returns `srcintf`/`dstintf`.

#### Rule Lookup (section on the Rule Review page)

Searches every policy rule of an ADOM by source, destination and port without live FMG calls. Files: `app/rule_lookup.py` (pure matching engine), `app/rule_lookup_cache.py` (cache), `app/static/js/rule_lookup.js` (UI), route `POST /api/hygiene/adoms/<adom>/rule-lookup` (+ `/refresh`) in `hygiene_routes.py`, tab key `rule_hygiene`.

- **Cache:** `rule_lookup_cache` mirrors `license_cache` — rebuilds all non-"forti" ADOMs at startup and every `RULE_LOOKUP_CACHE_INTERVAL_MIN` minutes (default 60); the first search before an ADOM is built returns 202 "warming". Policy-block rules are expanded (`policy_block` field). A failed refresh keeps the previous data and reports `status: error`; a package that fails is listed in `package_errors`.
- **Inputs:** source/destination accept IP, CIDR, dotted netmask, trailing-octet wildcard (`10.1.*.*`) or an address/group name pattern (`grp-App*`); port accepts `tcp/443`, a bare port (tcp or udp), a range, or a service name.
- **Labels per field:** `exact`, `broader` (rule contains the search), `narrower` (rule inside the search), `overlap`, `name`. A rule is listed if source or destination matches; rules matching only on port are counted and shown on request (`include_port_only`). When only a port is searched, port matches are listed directly.
- **Not matched:** fields that are `all`/`any` or negated (`srcaddr-negate`/`dstaddr-negate`); they are counted in `skipped_count`. FQDN/geography objects can only match by name.

#### Network Lookup (section on the Rule Review page)

Answers "is this network on a firewall, or just somewhere in the environment?" for one exact IPv4 network (`x.x.x.x/x`) in an ADOM. **Live** — queries every firewall on each search (20 workers, no cache), with the same indeterminate progress bar as the other lookups. Files: `app/network_lookup.py` (pure classification), `FMGClient.get_device_interfaces_strict()` / `get_device_routes_strict()` (raise on failure and tag each entry with its VDOM; the older `*_all_vdoms` helpers swallow errors and are unchanged), `app/static/js/network_lookup.js` (UI, element IDs prefixed `nw`), route `POST /api/hygiene/adoms/<adom>/network/lookup` in `hygiene_routes.py`, tab key `rule_hygiene`.

- **Ranking per firewall/VDOM:** *Directly attached (owner)* = an interface subnet (primary or secondary IP) equals the network (connected routes merge into it) > *Has route (transit/remote)* = exact non-connected route > *Broader route* (longest only) > *More specific inside*. A route only proves reachability, so output never says "behind"; only an interface subnet marks the owner.
- **Never rows:** the default route (counted in `default_route_only_count`), null/blackhole routes, unnumbered interfaces. `/32` entries inside a larger query are excluded and counted.
- **Caps:** more-specific rows are limited to `MAX_PER_DEVICE = 5` per firewall and `MAX_MORE_SPECIFIC_TOTAL = 200` overall (constants in `network_lookup.py`); exact and broader rows are never capped. Hidden counts are reported.
- **Unknown devices:** a firewall FMG reports offline (`conn_status` present and != 1) is not queried; one whose queries fail is unknown (or partial if only one call failed). These are listed and counted in "checked N of M" — never reported as "no match".
- **Not yet confirmed against real hardware:** the route `type` strings for connected routes (`CONNECTED_ROUTE_TYPES`) and the blackhole markers (`BLACKHOLE_INTERFACES`) — verify with a real payload and adjust the constants.
- Input is normalised (`10.1.2.5/24` → `10.1.2.0/24` with a warning); `/0` and IPv6 are rejected. HA clusters are queried once via the cluster name and tagged in the output.

### Audit Review tab

`GET /audit-review` → `audit_review.html` + `audit_review.js`

Two-section layout with unified tab access (internal key: `audit_review`):

1. **Audit Review** (top) — runs configurable security checks against every device in a selected ADOM. Combines interface-protocol analysis with CIS hardening checks in a single unified results table.
   - **Workflow:** Select ADOM → device list loads automatically. Choose which checks to run (all checked by default). For parameterised CIS checks, a **Check Parameters** panel appears — enter expected IPs before running. Click **Run Analysis** — per-device progress loop fires, findings appear in a filterable, paginated table. Export results as CSV, JSON, or PDF.
   - **Result values:**
     - `INSECURE` — red: cleartext protocols (HTTP, Telnet) are enabled
     - `FAIL` — red: CIS check failed (server missing, sync disabled, etc.)
     - `WARN` — yellow: CIS host check — service is active but configured servers do not match expected (NTP, Syslog, FortiAnalyzer, DNS); effectively unreachable for Interface Protocols (unknown protocols default to informational)
     - `CONFIG_MISSING` — yellow: CIS check ran but no expected values were supplied; device value shown for information
     - `PASS` — green: CIS check passed
     - `INFO` — blue: informational finding (e.g. PING enabled; interfaces with only informational protocols)
   - **Protocol severity configuration:** Create `protocol_severity.json` at the project root (gitignored) to override default protocol classifications. See `protocol_severity.example.json` for all defaults and valid values (`secure`, `insecure`, `info`, `null`). Overrides take effect on app restart.

2. **Hygiene Analysis** (below) — select ADOM + package, run hygiene checks, filter/export findings (CSV/JSON/PDF). Find Unused Objects per package.

Both sections are gated by the `audit_review` tab permission key.

**Adding a new CIS check (binary example):**
1. Add a proxy method to `fmg_client.py` if new device data is needed.
2. Add a fetch branch in `_fetch_device_data()` in `audit_review_routes.py` for the new `data_key`.
3. Write `_run_my_check(device_name, device_data, params) -> list[Row]` in `device_review.py`.
4. Append an entry to `CHECKS` with the appropriate `data_keys` and empty `params_schema`.
No template or frontend JS changes are needed for binary checks.

### Device Review tab

`GET /versions` → `versions.html` + `versions.js`

Two-section layout (permission key: `versions`):

1. **Device Version** (top) — global all-ADOM firmware version bar chart (pre-warmed cache, `app/versions_cache.py`) + per-ADOM version bar chart. Select ADOM from dropdown; click a bar to list devices on that version.

   **Hardware Model charts** sit beneath each version chart (global and per-ADOM): same bar style, online **physical units** only. HA clusters are expanded into individual member entries via `expand_ha_members()` in `fmg_helpers.py` — so an active/passive 201G pair counts as 2 units, each showing a Primary/Secondary badge. Model bucketing via `modelBucket()` in `versions.js`: any model containing `VM` (FortiGate-VM64-AWS/-AZURE/-GCP/-KVM…) lands in one **Virtual** bar; blank/`n/a` is **Unknown**. Global bars open a unit list (CSV/JSON/PDF); per-ADOM bars filter the unit list below, combinable with the version filter. `versions_cache.py` records `ip`, `serial` and `platform` per device. The per-ADOM chart uses `/api/adoms/<adom>/units` (tab_required "versions"), not the firewalls `/devices` endpoint.

2. **License Status** (below) — SVG donut chart showing Licensed / Expired / Unknown device counts for the selected ADOM. Data sourced from `app/license_cache.py` (background cache, default 60-minute refresh, configurable via `LICENSE_CACHE_INTERVAL_MIN` env var). Click a donut slice or legend item to expand a paginated device list (Device, Status, Expires, Firmware, ADOM). Export the list as CSV, JSON, or PDF. A **Refresh** button triggers an immediate cache rebuild via `POST /api/devices/all/license/refresh`.

**License API endpoints** (all `@tab_required("versions")`):
- `GET /api/devices/all/license` — cached all-ADOM license data (ADOM-access filtered)
- `POST /api/devices/all/license/refresh` — trigger background cache rebuild
- `GET /api/adoms/<adom>/license` — cached license data for one ADOM

**`app/license_cache.py`** — mirrors `versions_cache.py`. Calls `client._proxy(adom, device, "/api/v2/monitor/license/status")` per device and parses via `parse_license_payload()` (in `fmg_helpers.py`). Stores `{name, adom, status, expires, firmware}` per device.

### Rule Validation tab

`GET /rule-review` → `rule_review.html` + `rule_review.js`

Three-step workflow: define flows → select firewalls + VDOMs → review results.
- Resolves address and service objects for each ADOM to match flows against policies using set-semantics matching (CIDR containment, PortRange coverage) via `app/planner/`
- Performs path-relevance checks using live device routing + interface data via FMG proxy
- Integrates zone policy (via `app.zone_db`) for segmentation policy verdicts
- Generates FortiOS CLI snippets for new/modified rules and proposed address/service objects
- Verdict categories: PERMITTED / MODIFIABLE / NEW_RULE_NEEDED / EXPLICITLY_DENIED / ERROR

**Step 1 — Define Flows:**
- Source and destination accept IPs, CIDRs, or FortiGate address group names; service accepts port specs or FortiGate service group names
- Group names are resolved against ADOM address/service objects; unresolved names produce an ERROR result: `Source group "NAME" not found in ADOM "X" — check the Rule Review tab for valid address group names`
- Optional **Change Request Details** block (collapsed by default): change number, owner, business justification. Change number is used for export file naming.

**Step 2 — Select Firewalls:**
- ADOM dropdown → firewall dropdown → VDOM checkboxes (hidden when device has only root VDOM)
- Multiple firewalls can be queued; each device+VDOM pair resolves to its installed policy package server-side via `get_policy_packages()` scope member lookup
- If no package is found for a device/VDOM, every flow for that selection returns an ERROR result

**Step 3 — Review Results:**
- Result cards show device/VDOM instead of package path
- Metadata banner (change number, owner, justification) shown at top when populated
- **HTML Report export** (`<change_number>-report.html`): self-contained printable report with change header, per-flow verdicts, and CLI blocks for each option
- **CLI Config export** (`<change_number>-config.txt`): combined FortiOS CLI for all firewalls with actionable results (MODIFIABLE / NEW_RULE_NEEDED only)
- Export filename falls back to `rule-analysis-<YYYYMMDD-HHMMSS>` prefix when change number is blank

Each result dict carries these fields beyond the core verdict:

| Field | Description |
|---|---|
| `device` | Firewall hostname |
| `vdom` | VDOM name |
| `object_plans` | List of `{role, action, name, obj_type, value, cli}` — proposed or reused address/service objects |
| `approval` | `{risk_level, approvers, peer_review, security_review, change_window, sla_hours}` — derived from zone-pair domain classification |
| `alternative` | GroupAppendAlternative or `null` — a smaller change (extend existing rule/group) instead of creating a new policy |
| `permissiveness_warnings` | List of advisory strings for broad CIDRs or any-service flows |

**`app/planner/` package** — deterministic analysis engine (no AI). All computation is pure Python; no extra FMG calls beyond what `analyze_flows()` already fetches.

```
app/planner/
  __init__.py       # package marker
  matching.py       # PolicyMatcher, AddressCatalog, ServiceCatalog, PortRange — set-semantics core
  standards.py      # risk_level(), object_name(), policy_name(), review_requirements()
  insertion.py      # plan_insertion() — first-match shadowing analysis
  cli_gen.py        # FortiOS config firewall ... CLI block generators
  fetch.py          # build_snapshot() — builds DeviceSnapshot from pre-fetched FMG dicts
  engine.py         # plan_flow() — main entry point; returns 31-key result dict
  data/
    naming.yaml             # FortiGate object naming conventions
    review_requirements.yaml  # approval chains and SLAs by risk level
```

`analyze_flows()` in `app/rule_review.py` calls `build_snapshot()` + `plan_flow()` per package. Result dict is backward-compatible — all pre-existing keys preserved; new keys are additive. Adding a new check or changing risk thresholds: edit the YAML data files and/or `standards.py`.

### Zone Policy tab

`GET /zone-policy` → `zone_policy.html` + `zone_policy.js`

Self-contained network segmentation policy browser. No FortiManager connection required — all data comes from `policy_db.json` in the project root.

Five sub-tab panels:
1. **Query Flow** — enter source/destination IPs (multi-line or comma-separated), optional service, get ALLOWED/BLOCKED/UNKNOWN verdict with governing rules
2. **Browse** — zone accordion list (searchable, filterable) + full policy table (filterable by access type/severity)
3. **Validate** — schema validation report with error/warning counts
4. **Edit Database** (admin only) — add/remove/modify zones, subnets, and policy rules in-place
5. **Segmentation Health** — effectiveness score, open zone-pair list, and trust-boundary mismatch report

Backend: `app/zone_db.py` is the single source of truth — query engine, validation, and all CRUD mutations. It writes back to `policy_db.json` atomically. Routes in `app/routes/zone_routes.py`:
- `POST /api/zone/query` — flow query (tab_required)
- `GET /api/zone/zones`, `GET /api/zone/policies`, `GET /api/zone/validate` — read-only (tab_required)
- `GET /api/zone/segmentation-report` — segmentation effectiveness report (tab_required)
- Zone/subnet/policy mutation routes — admin_required

Zone evaluation logic: block all > block only (service match) > allow only (service match) > allow all > implicit UNKNOWN. Zone hierarchy is supported via `parents[]` and zone name expansion.

**Access types:**
- `allow all` — permits all traffic between zones regardless of service
- `allow only` — permits traffic only if the requested service matches the policy's service list; non-matching services fall through to later rules (allowlist semantics)
- `block all` — denies all traffic between zones regardless of service
- `block only` — denies traffic only if the requested service matches the policy's service list (denylist semantics)

#### policy_db.json

Runtime data file (gitignored). Copy from a known-good source or build from scratch. Structure:

```json
{
  "zones": {
    "ZoneName": {
      "domain": "Default", "is_shared": false, "description": "",
      "subnets": [{"subnet": "10.1.0.0/16", "description": ""}],
      "children": [], "parents": [],
      "trust_level": 90
    }
  },
  "policies": [
    {
      "policy_set": "Corp", "from_zone": "ZoneA", "to_zone": "ZoneB",
      "access_type": "allow all", "severity": "high",
      "services": [], "description": ""
    }
  ]
}
```

`trust_level` is an optional integer 0–100 per zone; used by the Segmentation Health report to flag trust-boundary mismatches between zones (e.g. a high-trust zone allowing all traffic to a low-trust zone).

#### Standalone production deployment

4THealth can run standalone (without FortiManager) if only the Zone Policy tab is needed. The only requirement is `policy_db.json`. All other tabs degrade gracefully when FMG is unreachable. To deploy standalone:

1. Copy `policy_db.json` to the project root
2. Create `users.json` with at least one account (`python manage_users.py add ...`)
3. Set `SECRET_KEY` and optionally `FMG_PRIMARY_HOST` in `.env`
4. Generate TLS certs: `openssl req -x509 -newkey rsa:2048 -keyout certs/key.pem -out certs/cert.pem -days 365 -nodes`
5. Run: `gunicorn --workers 2 --threads 4 --worker-class gthread --bind 0.0.0.0:5443 wsgi:app`

### Map tab (Beta)

`GET /map` → `map.html` + `map.js`

Interactive Leaflet map displaying all managed devices in selected ADOMs. Device markers color-coded by health status (green/yellow/red/offline). Backend: `app/map_cache.py` maintains in-memory device cache with periodic refresh from FortiManager; `app/map_regions.py` provides regional grouping. Routes in `app/routes/map_routes.py`:
- `GET /map` — page (tab_required)
- `GET /api/map/devices` — device list with coordinates (filtered by ADOM access)

#### Map → Firewalls deep-link

`map.html` injects `window._canSeeFirewalls = {{ ('firewalls' in allowed_tabs) | tojson }}` before `map.js` loads. When `true`, each device popup includes a **View Details →** anchor linking to `/firewalls?device=<encodeURIComponent(device.name)>&adom=<encodeURIComponent(device.adom)>`. `firewalls.js` reads these params in `checkDeepLink()` at page load, pre-fills `#searchInput`, calls `doSearch()`, then auto-clicks the matching `[data-device]` button to open the detail modal. The URL is cleaned with `history.replaceState()` immediately after reading params.

#### Health status ledger

`#mapHealthLedger` is a `position:fixed` overlay (bottom-right, `z-index:1000`) populated by `updateHealthLedger()` in `map.js`. It counts `.status` values from the `allDevices` array and displays four `.ledger-item` spans using `.status-dot` color classes (`green`, `yellow`, `red`, `offline`). Called once from `loadDevices()` after `renderMarkers()`. Fleet-wide counts — not affected by ADOM filter.

New CSS classes added to `style.css`: `.map-health-ledger`, `.ledger-item`, `.map-popup-footer`, `.map-popup-details-link`.

### Config-Delta tab

`GET /pending-changes` → `pending_changes.html` + `pending_changes.js`

Shows FortiManager install-preview diffs per device. All operations are read-only — the tab triggers FMG's install-preview workflow but never pushes any configuration to devices.

**Workflow:**
1. Select ADOM → device table loads with sync status for every device (parallelised, 10-worker thread pool).
2. Optionally filter by name/IP, or check **Pending only** to show only devices with outstanding changes.
3. Click a device row → diff panel fetches and renders the per-VDOM CLI diff.
4. Click **+ Add to Export Queue** to stage the diff for bulk export.
5. Export the queue as CSV, JSON, or PDF.

**Status fields per device:**

| Field | Values | Meaning |
|---|---|---|
| `conf_status` | `insync` / `outofsync` | Device config vs. FMG database |
| `db_status` | `modified` / `nochange` | FMG database has changes not yet installed |
| `pkg_status` | `modified` / `nochange` | Policy package modified but not yet installed |

Table rows show a single compact badge (highest-priority state). The diff panel header shows all three badges simultaneously.

**Diff generation:** `get_install_preview()` in `app/fmg_client.py` chains four FMG JSON-RPC calls: stage the modified package (`/securityconsole/install/package`, `flags=["preview"]`) → generate the combined preview (`/securityconsole/install/preview`) → fetch the CLI text (`/securityconsole/preview/result`) → cancel the pending-install lock (`/securityconsole/package/cancel/install`). `get_package_info()` treats FMG 7.6.x's `"conflict"` package status the same as `"modified"` for staging purposes (7.4.x never returns `"conflict"`). `preview/result` is looked up first by the `install/preview` task's own ID (the key confirmed working on FMG 7.4.10), falling back to the staging task's ID if that returns no diff (required on FMG 7.6.7) — this fallback ordering was reverse-engineered by capturing FMG 7.6.7's own GUI JSON-RPC traffic. `parse_preview_diff()` then parses the raw CLI text into `{type: "add"|"remove"|"modify", line: str}` objects grouped by VDOM.

**Export queue:** Multiple devices can be staged before exporting. Changing ADOM clears the queue with a confirmation prompt. Each export includes a metadata header (ADOM, device list, timestamp, username via `PC_USER` template global).

**Routes in `app/routes/pending_changes_routes.py`:**
- `GET /pending-changes` — page (tab_required)
- `GET /api/pending-changes/adoms` — ADOM list (forti-prefix filtered, ADOM-access filtered)
- `GET /api/pending-changes/adoms/<adom>/devices` — device list with status fields
- `POST /api/pending-changes/adoms/<adom>/device/<device>/preview` — trigger + return parsed diff

### Scheduled Exports

Two scheduler modules support recurring exports (plus the Package Change Alerts hook described below): Config-Delta diffs (`app/config_diff_scheduler.py`) and Audit Review CIS audit results (`app/device_review_scheduler.py`). Both are APScheduler-based, persist jobs in gitignored JSON files, and are registered in `app/__init__.py` alongside other background schedulers.

#### Config-Delta Scheduled Jobs

`app/config_diff_scheduler.py` — APScheduler-based export engine supporting scheduled jobs on one or more days of the week. Persists jobs and run history in `config_diff_jobs.json` (project root, gitignored); jobs store `days_of_week` (array of day codes like `["MON","THU"]`) that APScheduler converts to a comma-joined lowercase cron string. Reuses `bulk_preview_adom()` from `app/routes/pending_changes_routes.py` for the actual FMG diff fetching.

`app/smtp_client.py` — stdlib `smtplib` wrapper. Config in `smtp_config.json` (project root, gitignored). `send_email()` raises on failure; `test_connection()` always returns a dict.

**Email batching:** each job has `batch_size` (devices per email, default 100, 1–500). ADOMs with more devices are split into `[Part N of M]` emails; Part 1 carries the full per-device summary table, every part has its own attachment (`config-delta-<adom>-<date>-partNofM.<ext>`). ADOMs at or under `batch_size` send one email exactly as before.

**Run records:** a run record is written as `status: "running"` (with `run_id`, `started_at`) the moment a job starts and updated in place as it progresses (`devices_total`/`devices_with_changes` once the FMG fetch completes, `emails_sent` after each part) and finally set to `ok` or `error` with `ran_at` = completion time. The Admin jobs table shows **RUNNING…** while in progress. At app startup `_mark_interrupted_runs()` flips any `running` record whose per-job flock is not held (the process died mid-run) to `interrupted`. `/status` reports `running` from either the in-process set or the persisted record, since gunicorn runs multiple workers.

**Admin UI:** Admin → Scheduled sub-tab. SMTP form + jobs table. JS in `app/static/js/admin.js`.

**Persistence pattern:** Same as `app_settings.json` / `api_tokens.json` — atomic JSON writes via `app/atomic_io.py`, threading.Lock for concurrent access.

**Run history pruning:** On each successful job execution, records older than `run_history_days` (default 30) are removed from `runs[]` in `config_diff_jobs.json`.

#### Audit Review Scheduled Jobs

`app/device_review_scheduler.py` — APScheduler-based scheduler mirroring `config_diff_scheduler.py`. (Scheduler module filename remains `device_review_scheduler.py` for backward compatibility.)

Persists jobs in `device_review_jobs.json` (gitignored; copy `device_review_jobs.example.json` to create).

**Job schema:**
```json
{
  "id": "uuid",
  "name": "Weekly CIS Audit",
  "adom": "Enterprise Services",
  "days_of_week": ["MON", "FRI"],
  "time": "02:00",
  "checks": ["ntp_config", "trusted_hosts"],
  "check_params": { "ntp_config": { "expected_servers": "10.1.1.1" } },
  "email": "alice@corp.com, bob@corp.com",
  "format": "pdf",
  "enabled": true,
  "runs": [...]
}
```

`checks`: list of check keys from `CHECKS_META`; empty list = run all 18.
`check_params`: only entries for parameterized checks; omitted keys = `CONFIG_MISSING`.
`email`: comma-separated string — `smtp_client._parse_recipients()` handles splitting.

**`bulk_device_review_adom(adom, checks, check_params, max_workers=4)`** in `app/routes/audit_review_routes.py` — session-free entry point for the scheduler. Uses `ThreadPoolExecutor(max_workers=4)`.

**Admin API endpoints** (all `admin_required`):

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/admin/api/audit-review/jobs` | List all Audit Review scheduled jobs |
| `POST` | `/admin/api/audit-review/jobs` | Create a new job |
| `PUT` | `/admin/api/audit-review/jobs/<id>` | Update an existing job |
| `DELETE` | `/admin/api/audit-review/jobs/<id>` | Delete a job |
| `POST` | `/admin/api/audit-review/jobs/<id>/run` | Trigger an immediate run |
| `GET` | `/admin/api/audit-review/jobs/<id>/status` | Get last run status / history |

**Scheduled report output:** Email reports include a **per-host summary table** at the top of both the email body and the attached file (HTML, CSV, and JSON formats), showing per-device counts for each result type: Device | PASS | FAIL | INSECURE | WARN | CONFIG_MISSING | INFO | Total. The per-check aggregate summary follows below the host summary in the email body.

#### Rule Hygiene Scheduled Jobs

`app/rule_hygiene_scheduler.py` — APScheduler-based scheduler mirroring `device_review_scheduler.py`.

Persists jobs in `rule_hygiene_jobs.json` (gitignored; copy `rule_hygiene_jobs.example.json` to create).

**Job schema:**
```json
{
  "id": "uuid",
  "name": "Weekly Rule Hygiene",
  "adom": "Enterprise Services",
  "days_of_week": ["MON", "FRI"],
  "time": "03:00",
  "checks": ["unnamed", "unlogged"],
  "include_unused_objects": false,
  "batch_size": 20,
  "format": "html",
  "email": "alice@corp.com",
  "enabled": true,
  "runs": [...]
}
```

`checks`: list of check keys from `hygiene.CHECKS`; empty list = run all 8.
`include_unused_objects`: when true, fetches ADOM-level address/service catalogs once and runs `find_unused_objects()` per package.
`batch_size`: number of per-package report files per zip email (1–100, default 20). For ADOMs with >20 packages, multiple emails are sent: email 1 has the full summary table + Part 1 zip; subsequent emails contain `[Part N of M]` subject and the next zip.

**`bulk_hygiene_adom(adom, checks, include_unused_objects, max_workers=4)`** in `app/routes/hygiene_routes.py` — session-free entry point for the scheduler. Uses `ThreadPoolExecutor(max_workers=4)`. Scope member data from each package object is used to determine the device name for file naming.

**Admin API endpoints** (all `admin_required`):

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/admin/api/rule-hygiene/jobs` | List all Rule Hygiene scheduled jobs |
| `POST` | `/admin/api/rule-hygiene/jobs` | Create a new job |
| `PUT` | `/admin/api/rule-hygiene/jobs/<id>` | Update an existing job |
| `DELETE` | `/admin/api/rule-hygiene/jobs/<id>` | Delete a job |
| `POST` | `/admin/api/rule-hygiene/jobs/<id>/run` | Trigger an immediate run |
| `GET` | `/admin/api/rule-hygiene/jobs/<id>/status` | Get last run status / history |

#### NAT Report Scheduled Jobs

`app/nat_report_scheduler.py` — APScheduler-based scheduler mirroring `rule_hygiene_scheduler.py`. Persists jobs in `nat_report_jobs.json` (gitignored; copy `nat_report_jobs.example.json`). Job fields: `name`, `adom`, `days_of_week`, `time`, `format` (`csv|json|html`), `email`, `enabled`, `runs[]`.

Each run lists every NATted address in the ADOM and the rules using it, per policy package, as one emailed attachment. Rows carry a `Type`: **VIP** (inbound destination NAT; matched when the VIP name is in a rule's `dstaddr`, address groups expanded) or **IP Pool** (outbound source NAT; matched on a rule's `poolname`). VIPs come from the ADOM shared DB plus a per-device sweep; a per-device VIP only matches packages whose scope includes that device/VDOM. NAT objects no rule uses get one row with blank package/rule fields. Known limits: VIP groups and per-device IP pools are not matched. Run history shows last run time and ok/error status in Admin → Scheduled → NAT Report Jobs.

Admin endpoints (all `admin_required`): `GET/POST /admin/api/nat-report/jobs`, `PUT/DELETE /admin/api/nat-report/jobs/<id>`, `POST .../<id>/run`, `GET .../<id>/status`.

#### Rule Policy Scheduled Jobs

`app/rule_policy_scheduler.py` — APScheduler-based scheduler that emails per-package policy rule reports for an ADOM. Persists jobs in `rule_policy_jobs.json` (gitignored; copy `rule_policy_jobs.example.json` to create).

**Job schema:**
```json
{
  "id": "uuid",
  "name": "Weekly Policy Review",
  "adom": "Enterprise Services",
  "packages": [],
  "schedule_type": "weekly",
  "days_of_week": ["MON"],
  "monthly_position": "beginning",
  "time": "04:00",
  "include_global_policies": false,
  "live_hit_counts": false,
  "format": "html",
  "batch_size": 10,
  "email": "alice@corp.com",
  "enabled": true,
  "runs": [...]
}
```

`packages: []` = all packages in the ADOM. `schedule_type`: `"daily"`, `"weekly"` (uses `days_of_week`), or `"monthly"` (uses `monthly_position`: `"beginning"` or `"end"`). `batch_size`: number of per-package report files per zip email (1–50, default 10). `live_hit_counts`: when true, fetches live hit counts from FMG per rule (slower; limits concurrency to 2 workers).

**`bulk_policy_adom(adom, packages, include_global, live_hits, max_workers=4)`** in `app/rule_policy_scheduler.py` — session-free entry point for the scheduler and for Package Change Alerts. Builds address/service/VIP catalogs once, then dispatches per-package workers via `ThreadPoolExecutor`. Returns `{adom, results, skipped}`.

**Admin API endpoints** (all `admin_required`):

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/admin/api/rule-policy/jobs` | List all Rule Policy scheduled jobs |
| `POST` | `/admin/api/rule-policy/jobs` | Create a new job |
| `PUT` | `/admin/api/rule-policy/jobs/<id>` | Update an existing job |
| `DELETE` | `/admin/api/rule-policy/jobs/<id>` | Delete a job |
| `POST` | `/admin/api/rule-policy/jobs/<id>/run` | Trigger an immediate run |
| `GET` | `/admin/api/rule-policy/jobs/<id>/status` | Get last run status / history |

**Scheduled report output:** Email body contains an HTML summary (ADOM, packages reviewed, total rules, skipped packages). Per-package report files in the chosen `format` are zipped and sent as attachments. When package count exceeds `batch_size`, multiple emails are sent as `[Rule Policy] <name> — Part N of M`; the first email carries the full summary, subsequent emails reference Part 1. If no attachment files are generated (e.g. all packages errored), a standalone summary email is sent without attachments.

#### Package Change Alerts

`app/package_change_alerts.py` — not a scheduler: it is driven by `config_diff_scheduler._execute_job`, which calls `evaluate_alerts(adom, results)` right after `bulk_preview_adom()` returns (wrapped in its own try/except so an alert failure never fails the Config-Delta job or its digest email). It reuses those install-preview results — no extra FMG preview calls.

Rules persist in `package_change_alerts.json` (gitignored; copy `package_change_alerts.example.json`):
```json
{
  "id": "uuid", "name": "Policy owners alert", "adom": "Example ADOM",
  "packages": [], "email": "alice@corp.com", "format": "html", "enabled": true,
  "sent": { "<package>": "<sha256 of filtered diff>" }, "runs": [...]
}
```
`packages: []` = every package in the ADOM. Per run and per watched package: map devices to packages from scope members (device groups expanded via `get_device_group_members`), keep only `config firewall policy|address|addrgrp|service|vip` sections of each device/VDOM diff (`filter_policy_changes`), hash the result, skip if it equals `sent[package]`, otherwise send one email with attachment 1 (filtered diff) and attachment 2 (policy report built by `rule_policy_scheduler._bulk_policy_adom` / `_build_attachment_rp`, live hits off). `sent[package]` is written only after a successful send; it is cleared only when the package has no policy diff **and** every target device previewed successfully. If any target device errored or is missing from the preview results, or the package is not found in the ADOM, the package is skipped for that run with state untouched (noted in `runs[].skipped`); a failed package lookup is recorded as an error on each rule. `filter_policy_changes` uses indentation as well as config/end depth, because `parse_preview_diff` strips the first `end` of each VDOM block and real diffs arrive unbalanced.

Admin endpoints (all `admin_required`): `GET/POST /admin/api/package-alerts/rules`, `PUT/DELETE /admin/api/package-alerts/rules/<id>`, `POST /admin/api/package-alerts/rules/<id>/test` (sample email; no FMG calls, no dedupe state). UI: Admin → Scheduled → Package Change Alerts (`admin.html` / `admin.js`, `pca*` functions).

### External API

`app/routes/external_api_routes.py` — blueprint at `/external/api/`

Provides read-only zone policy access to external programs (e.g. FW-Analyst) via bearer token authentication. No browser session is required.

**Feature gate:** The external API is disabled by default. Enable it in **Admin → External API** — this writes `{"external_api_enabled": true}` to `app_settings.json`. Disabling it returns 503 on all `/external/api/` requests without touching token records.

**Authentication:** Every request must include `Authorization: Bearer <token>`. Tokens are created in Admin → External API → New Token. Plaintext is shown once; only the SHA-256 hash is stored in `api_tokens.json`.

**Endpoints (all read-only):**
- `POST /external/api/zone/query` — same payload/response as internal `/api/zone/query`
- `GET  /external/api/zone/zones` — zone list
- `GET  /external/api/zone/policies` — policy list

**CSRF:** `/external/api/` requests are exempt from CSRF validation (bearer token is the auth mechanism, no session cookie exists).

**Supporting modules:**
- `app/app_settings.py` — atomic read/write of `app_settings.json` (feature flags)
- `app/api_tokens.py` — token create/list/revoke/validate; tokens stored as SHA-256 hashes

**Admin endpoints added to `admin_routes.py`:**
- `GET/PUT /admin/api/settings` — get/set `external_api_enabled`
- `GET /admin/api/tokens` — list tokens
- `POST /admin/api/tokens` — create token (returns plaintext once)
- `DELETE /admin/api/tokens/<id>` — revoke token

### Pending Changes tab

`GET /pending-changes` → `pending_changes.html` + `pending_changes.js`

Shows FortiManager install-pending changes — config committed in FortiManager but not yet pushed to physical FortiGate devices. Uses the FMG Install Preview API (async task-based diff generation).

**Tab key:** `pending_changes`

**Workflow:**
1. Select ADOM → device list loads with sync status badges.
2. Optionally filter via search (name or IP) or "Pending only" toggle.
3. Click a device → right panel shows spinner while FMG generates the diff (10–60s).
4. Diff renders as CLI-format lines grouped by VDOM (add/remove/modify).
5. "Add to Export Queue" → chip appears in sticky footer bar.
6. Export queue: CSV, JSON, or PDF covering all queued devices in one document.

**`conf_status` integer-to-string mapping** (from FMG dvmdb):
- `0` → `"unknown"`
- `1` → `"insync"`
- `2` → `"outofsync"`

The "Pending only" toggle filters the device list by `conf_status`. It does not gate the preview call — clicking any device always triggers a live preview because `conf_status` can lag behind actual state.

**New FMGClient methods** (`app/fmg_client.py`):

`get_devices_with_sync_status(adom)` — calls `/dvmdb/adom/{adom}/device`; normalises `conf_status` integer to string.

`get_install_preview(adom, device)` — async three-step:
1. POST `/securityconsole/install/preview` → `taskid`
2. Poll `/task/task/{taskid}` every 2s until `percent == 100` (timeout: `PREVIEW_TIMEOUT_SECS = 90`)
3. GET `/securityconsole/preview/result/{adom}` → raw CLI diff text

`parse_preview_diff(raw)` — module-level helper; parses CLI diff into `{summary, vdoms, raw}`. **Implementation note:** The FMG preview output format must be verified against a real FMG instance — the parser in `_classify_lines()` may need adjustment based on actual output. The `raw` field is always returned so the frontend has an unprocessed fallback.

**Export queue pattern:** Export queue is client-side only (`exportQueue` array in `pending_changes.js`). Queue clears on ADOM change (with confirmation dialog). CSV/JSON/PDF exports cover all queued devices in one document.

**API endpoints:**
- `GET  /api/pending-changes/adoms` — ADOM list (filtered by access)
- `GET  /api/pending-changes/adoms/<adom>/devices` — device list with `conf_status`
- `POST /api/pending-changes/adoms/<adom>/device/<device>/preview` — trigger preview, return structured diff

### Login Metrics

`app/login_metrics.py` — SQLite-backed login event store. Writes one row per login attempt to `login_events.db` (project root, gitignored) via `record_event(success)`.

- **What is tracked:** each login attempt is stored with a Unix timestamp and a success/failure flag (1/0); both successful and failed logins are recorded.
- **Time resolution:** `get_metrics(range_key)` aggregates events into fixed-width time buckets. Supported range keys and bucket sizes: `1h` (60 s), `4h` (300 s), `12h` (600 s), `1d` (900 s), `7d` (3 600 s), `14d` (7 200 s). Returns `{success: [{ts, v}, …], failed: [{ts, v}, …]}`.
- **Prune schedule:** APScheduler cron job fires at 03:30 nightly and deletes all events older than 90 days.
- **Admin API endpoint:** `GET /admin/api/login-metrics?range=<key>` (`api_login_metrics()` in `admin_routes.py`; `admin_required`). Default range is `1h`.
- **UI:** drives the Login Activity chart in the Admin dashboard.

## Dependency management

This project uses `uv`. `uv.lock` is committed; `pyproject.toml` should be too. Do not use `pip install` directly — use `uv add <package>` to keep the lockfile in sync.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- Two hooks in `.githooks/` run automatically: `pre-commit` blocks commits containing sensitive strings, and `post-commit` updates the graphify graph. One-time setup per clone: `git config core.hooksPath .githooks`.
