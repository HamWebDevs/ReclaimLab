# Commands

## Individual captured assets (1.2+)

`reclaimlab har-assets page.har --max-asset-kib 256 --max-duration-ms 1000 --json` ranks selected captured assets and gates each request. Repeat `--kind` to choose MIME-derived kinds; `--top 1..50` bounds details while all selected records affect budgets. `har-assets-demo` uses labelled synthetic evidence. [Measurements, privacy, coverage and plugin](har-assets.md).

## Browser capture comparison (1.1+)

`har-compare BEFORE AFTER --output changes.html --json` compares saved HTTP route groups with private aliases. `--before-page`/`--after-page` select explicit pages and `--include-paths` opts into origin/path labels. `har-compare-demo --output demo.html` creates a labelled offline example. Growth alone returns 0; this is descriptive. See [matching, measurements, privacy and limits](har-comparison.md).

## Multi-capture HAR trends (1.4+)

`har-trend FIRST.har SECOND.har [THIRD.har ...] --output trend.html --json` follows per-route and overall request counts, captured body bytes, response-wait p95 and errors across 2..64 captures in the order given, with first-vs-last change, slope per step and largest single-step change. `--max-growth-pct` (default 10) flags a metric only when its growth exceeds the budget and is still present in the last capture; a spike that fell back is “not sustained”. A flagged verdict exits 1; missing measurements stay unknown and cannot pass. `har-trend-demo --output demo.html` creates a labelled offline example. See [trend rules, privacy and plugin](har-trend.md).

## Trace and HAR overlap (1.4+)

`trace-har TRACE.jsonl CAPTURE.har --output overlap.html --json` lists the captured HTTP requests that overlapped each delay episode, aligned on relative time only (first HAR request and first trace sample are both t=0). `--delay-threshold-ms` (default 50) sets the episode threshold. Overlap is a clue, never a demonstrated cause. `trace-har-demo --output demo.html` creates a labelled offline example. See [alignment, privacy and plugin](trace-har.md).

## Portable measurement bundles (1.0+)

`bundle create MANIFEST --output experiment.rlb` writes an exclusive measurement-only archive after verifying that the field/time transformation preserves analysis. `bundle verify FILE --output verified.html --json` checks its inventory and evidence, reanalyses in memory and generates a fresh report. An optional `--max-growth` reapplies your chosen budget without changing the archive. See [format, privacy, bounds and gate statuses](bundles.md).

## Repeated browser experiments (0.4+)

`network-plan` declares one primary metric, manual capture context and a balanced pair schedule. `network-next MANIFEST` shows the next manual export. `network-study MANIFEST --max-growth AMOUNT --output report.html --json` audits the exports, compares whole paired runs and gates uncertainty conservatively. `network-study-demo --directory fresh-demo --output demo.html` creates labelled synthetic inputs and an offline report. See [all options, metric units and exit codes](network-studies.md).

[Back to ReclaimLab](../README.md)

## Capture

`reclaimlab record --output trace.jsonl`

| Option | Default | Meaning |
| --- | --- | --- |
| `--seconds` | 60 | Wall-clock capture budget, 2–3,600 seconds. |
| `--interval` | 0.5 | Native-counter interval, 0.2–10 seconds; actual deltas use observed clock time. |
| `--label` | Laptop capture | Report title, up to 200 characters. |
| `--workload` | Empty | Description of the repeated task; a mismatch blocks an experiment verdict when both are declared. |
| `--processes` | Off | Opt in to names, PIDs, per-process CPU and RSS when accessible. No command lines. |
| `--interactive` | Off | Type a short label and Enter to add a marker; `quit` finishes. |

Ctrl+C finalises an interrupted trace where possible and returns 130. Collector failures retain an error-marked footer where possible, then return a tool error. An incomplete trace can still be analysed if it has usable complete samples, but cannot support a comparison verdict. A power failure can leave truncated JSON, which is rejected rather than guessed at.

The tool reads counters and writes only the requested output. It does not change services, startup items, power plans, registry values, priorities, swap settings, timer resolution or device settings.

## Analyse and report

```bash
reclaimlab analyze trace.jsonl --json
reclaimlab analyze trace.jsonl --window 10:30
reclaimlab analyze trace.jsonl --around "video froze" --radius 5
reclaimlab report trace.jsonl --output report.html
```

`--threshold` defaults to 50 ms and accepts 5–5,000 ms. It controls which timer observations are labelled delayed; it is not a universal perceptual threshold. `--radius` accepts 0.1–600 seconds. Marker matching is exact and case-sensitive, selecting the first matching label. Windows select whole sample records whose endpoints fall in the range; observations inside a record are not individually timestamped. Around-marker selection takes precedence over an explicit window if both are supplied.

The report's sliders zoom already plotted data. They do not recompute the evidence or summary cards. Use the analysis command for selected-window statistics.

## Compare

```bash
reclaimlab compare before.jsonl after.jsonl --json
reclaimlab compare before.jsonl after.jsonl --iterations 500 --output experiment.html
```

`--iterations` accepts 50–2,000; the default is 300 with deterministic seed 0. A completed comparison, including a not-comparable result, returns 0. Inspect its verdict and incompatibility reasons rather than treating exit 0 as an improvement. The HTML timeline is the first capture; the experiment tab compares both summaries.

## Demonstration and capabilities

```bash
reclaimlab demo --output demo.html --trace-output synthetic.jsonl
reclaimlab doctor
```

The demonstration is synthetic and labelled accordingly. `doctor` probes the live backend; it fails clearly on platforms without a capture backend. Offline analysis/report/demo commands work there.

All outputs are UTF-8, created with restrictive permissions where supported, and never overwrite an existing path. Exit codes: 0 completed, 1 a configured HAR budget failed or could not be verified, 2 invalid input/tool error, 130 interrupted. No network requests are made by the application. Normal Python/package installation may use a package registry for build tools.

## Browser network captures

```bash
reclaimlab har artifacts/page.har --output network.html
reclaimlab har artifacts/page.har --max-body-kib 1024 --max-wait-p95-ms 800 --max-errors 0 --json
reclaimlab har artifacts/pages.har --page 2 --include-paths --output named-network.html
reclaimlab har-demo --output synthetic-network.html
```

HAR 1.2 inputs are read offline; no requests are replayed. Aliases are the default; origin/path labels require opt-in. Budget units, pass/fail/unknown behavior, page scoping, discarded fields and interpretation are documented in the [browser network guide](browser-network.md).

## Repeated studies

```bash
reclaimlab plan --workload "same browser task" --candidate "Lower video resolution" --pairs 6 --seed 42 --output trial/study.json
reclaimlab next trial/study.json --json
reclaimlab next trial/study.json --record
reclaimlab study trial/study.json --iterations 2000 --output study.html --json
reclaimlab study-demo --directory synthetic-study --output synthetic-study.html
```

`plan` defaults to six pairs, 60 seconds per capture, a 0.5-second native interval and order seed 0. It accepts 2–20 pairs, 20–3,600 seconds and 0.2–10 seconds between native samples. `--title`, `--baseline` and `--candidate` describe the protocol; `--workload` is required. Descriptions are limited to 200 characters.

`next` only inspects existing files and shows the next condition. Apply that condition yourself before using `--record`; recording starts immediately with that flag. Existing captures are never overwritten. `study` accepts 500–10,000 bootstrap iterations, default 2,000, with separate analysis seed 0. A completed audit can return a not-comparable result with exit 0; inspect its verdict or use the DevPocket plugin's quality gates. [Full protocol and statistical limits](studies.md).
