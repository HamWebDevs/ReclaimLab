# Track how captures change over time

[Back to ReclaimLab](../README.md) · [Compare two captures](har-comparison.md) · [Repeated experiments](network-studies.md)

Use this when the same page or workload is captured several times and you want to see which recorded HTTP route groups moved, and whether the movement held:

```bash
reclaimlab har-trend first.har second.har third.har --output trend.html --json
reclaimlab har-trend first.har second.har --max-growth-pct 25 --output trend.html
reclaimlab har-trend-demo --output synthetic-trend.html
```

Export HAR 1.2 files yourself using your browser's network panel, in the order the captures were taken. ReclaimLab reads the saved files offline; it does not capture or replay requests. Each file is bounded to 32 MiB and 5,000 entries by the HAR reader, and a series holds 2..64 captures.

## What is measured

| Measurement | Meaning |
| --- | --- |
| Requests | Number of selected HTTP requests in that capture. |
| Errors | HTTP status 400+ or status 0; not a claim about all application failures. |
| Response-body bytes | Sum of captured HAR body sizes, excluding headers; unknown if any size is missing. Known partial sizes and coverage are retained separately. |
| Response-wait p95 | p95 across captured request wait phases in that capture; unknown if a wait is missing or phase timing is inconsistent. This is not page-load time. |

For each route group and for the whole capture, the report shows first-vs-last change and percentage, a least-squares slope per capture step, and the largest single-step change between consecutive known captures. Capture positions are sequence numbers (1, 2, 3 …), never absolute capture dates.

## The regression flag

A metric is flagged as a regression only when **all** of these hold:

1. Its first and last values are both known, and the first is non-zero.
2. Its first-vs-last growth exceeds `--max-growth-pct` (default 10).
3. The growth was still present in the last capture: the last value is not below the second-last known value, so a spike that fell back is reported as “not sustained” instead of flagged.

The overall verdict is `regression flagged` when any route or the overall series is flagged (the CLI then exits 1), `insufficient data` when a gate metric is unknown, `within growth budget` when nothing is flagged and all gate metrics are known, and `not evaluated` when `--max-growth-pct` is omitted by the DevPocket adapter. Growth from a zero baseline has no defined percentage and stays unknown. A route added or removed during the series is reported as added/removed, not gated.

## Privacy and interpretation

Matching uses the full origin, HTTP method and encoded path, with normalized host/default port. Request order and truncated report labels are never identities. Query variants are aggregated. Aliases hide origins and paths by default. Private route keys exist only during matching and are discarded, without emitting stable URL hashes. `--include-paths` opts into origin/path labels; it still discards queries, userinfo, headers, cookies, bodies and absolute capture dates. Review labels before sharing: paths can contain private identifiers. Aliases do not guarantee anonymity.

The report is self-contained and makes no network requests. Filters, sort order and pagination change the table while summary totals stay fixed. Route details retain coverage and unknowns. Synthetic examples are prominently marked.

A series of manual captures cannot establish a regression, improvement or cause. Use a [planned repeated network study](network-studies.md) for whole-pair uncertainty and conservative CI growth gates.

## DevPocket

Install both projects in one environment, enable `reclaimlab-har-trend`, then run:

```bash
devpocket run reclaimlab-har-trend --input '{"captures":["first.har","second.har","third.har"],"max_growth_pct":10}' --format json
devpocket serve --root /absolute/project --plugin reclaimlab-har-trend
```

The API v1 adapter returns aliases, overall trends, at most 20 flagged routes and capture coverage. It never returns the original HARs. A flagged trend is an error finding; growth alone is not a regression finding. Normal DevPocket severity/baseline policy applies. Declare **every** capture when opting into project-check caching:

```json
{
  "version": 1,
  "plugins": ["reclaimlab-har-trend"],
  "checks": {
    "capture-trend": {
      "tool": "reclaimlab-har-trend",
      "input": {"captures": ["first.har", "second.har", "third.har"], "max_growth_pct": 10},
      "cache": {"inputs": ["first.har", "second.har", "third.har"]}
    }
  }
}
```

Standalone ReclaimLab does not import or require DevPocket.
