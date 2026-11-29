# See which requests overlapped a slowdown

[Back to ReclaimLab](../README.md) · [Browser network lab](browser-network.md) · [Laptop studies](studies.md)

Use this when a laptop trace shows delayed timer wake-ups and a browser capture was taken during the same workload, and you want to see which captured HTTP requests were active at those moments:

```bash
reclaimlab trace-har before.jsonl page.har --output overlap.html --json
reclaimlab trace-har before.jsonl page.har --delay-threshold-ms 100 --output overlap.html
reclaimlab trace-har-demo --output synthetic-overlap.html
```

Record the trace and export the HAR yourself, while doing the same task. ReclaimLab reads both saved files offline; it does not capture or replay requests. The trace is bounded to 128 MiB and 200,000 records; the HAR is bounded to 32 MiB and 5,000 entries.

## How alignment works

The trace and the HAR were recorded separately, so they are aligned on **relative time only**: the first HAR request is t=0 and the first trace sample is t=0. Absolute timestamps are discarded from the output, and episode windows are reported in seconds from the start of each capture. A request overlaps an episode when its captured interval intersects the episode window; a request with no duration is treated as an instant at its start.

Delay episodes come from the same rules as `reclaimlab analyze`: samples whose wake delay reaches `--delay-threshold-ms` (default 50 ms), merged when they are close together. For each episode the report lists the overlapping requests, their known body bytes, the largest response wait among them, and the top origin aliases by request count. Episodes with no overlapping requests are listed too — they are not explained by the capture.

## Privacy and interpretation

HAR origins and paths use aliases by default, exactly as in `har` analysis: headers, cookies, bodies, queries, userinfo and absolute timestamps are discarded. Trace labels and process names are treated as untrusted text and rendered as text only. The report is self-contained and makes no network requests.

Overlap is a clue to investigate, not a demonstrated cause. A request that overlaps an episode may be unrelated to it, and a delay episode may have nothing to do with the browser at all. Wake delay measures the Python probe's scheduling/sleep lateness, not GUI input lag, frame time or application responsiveness. Missing body-size or wait measurements stay unknown. Synthetic examples are prominently marked.

## DevPocket

Install both projects in one environment, enable `reclaimlab-trace-har`, then run:

```bash
devpocket run reclaimlab-trace-har --input '{"trace":"before.jsonl","capture":"artifacts/page.har"}' --format json
devpocket serve --root /absolute/project --plugin reclaimlab-trace-har
```

The API v1 adapter returns episode summaries with overlapping-request counts, known body bytes, largest waits and top origin aliases. It never returns the original trace or HAR. Overlap adds a note finding; episodes without overlapping requests add a second note. Normal DevPocket severity/baseline policy applies. Declare **both** files when opting into project-check caching:

```json
{
  "version": 1,
  "plugins": ["reclaimlab-trace-har"],
  "checks": {
    "trace-har-overlap": {
      "tool": "reclaimlab-trace-har",
      "input": {"trace": "before.jsonl", "capture": "artifacts/page.har"},
      "cache": {"inputs": ["before.jsonl", "artifacts/page.har"]}
    }
  }
}
```

Standalone ReclaimLab does not import or require DevPocket.
