"""Trace + HAR correlation: which captured requests overlapped delay episodes.

A laptop trace and a browser HAR are aligned on relative time only: the
first HAR request is t=0 and the first trace sample is t=0. Absolute
timestamps are discarded. For each trace delay episode, the overlapping
captured requests are listed with allowlisted measurements only. Overlap is
a clue to investigate, never a demonstrated cause: see INTERPRETATION and
docs/trace-har.md.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import har
from .analysis import analyse as analyse_trace
from .demo import synthetic as synthetic_trace
from .har_compare import _read as _read_har
from .trace import load as load_trace

INTERPRETATION = (
    "Captured HTTP requests that overlapped a delayed timer wake-up are "
    "listed as timing overlap, not as a cause of the delay. The trace and "
    "the HAR were recorded separately, so alignment is by relative time "
    "only: the first HAR request and the first trace sample are both t=0. "
    "A request that overlaps an episode may be unrelated to it, and an "
    "episode with no overlapping requests is not explained by the capture. "
    "Wake delay measures this Python probe's scheduling/sleep lateness, "
    "not GUI input lag, frame time or application responsiveness. Missing "
    "body-size or wait measurements stay unknown; a request with no "
    "duration is treated as an instant at its start."
)

MAX_EPISODE_REQUESTS = 50


def _overlap_rows(rows, start_s, end_s):
    overlapping = []
    for row in rows:
        start = row["start_ms"] / 1000
        end = start + (row["duration_ms"] / 1000 if row["duration_ms"] is not None else 0)
        if start <= end_s and end >= start_s:
            overlapping.append(row)
    return overlapping


def analyse(trace, har_data, *, threshold_ms=50):
    if type(threshold_ms) not in {int, float} or not 5 <= threshold_ms <= 5000:
        raise ValueError("Use a 5..5000 ms delay threshold")
    trace_result = analyse_trace(trace, threshold_ms)
    network = har.analyse(har_data)
    rows = network["requests"]
    episodes = []
    for episode in trace_result["episodes"]:
        overlapping = _overlap_rows(rows, episode["start_s"], episode["end_s"])
        bodies = [r["body_bytes"] for r in overlapping if r["body_bytes"] is not None]
        waits = [r["phases_ms"]["wait"] for r in overlapping if r["phases_ms"]["wait"] is not None]
        by_origin = {}
        for row in overlapping:
            by_origin[row["origin"]] = by_origin.get(row["origin"], 0) + 1
        top_origins = [{"origin": origin, "requests": count} for origin, count in sorted(by_origin.items(), key=lambda item: (-item[1], item[0]))[:5]]
        episodes.append({
            "start_s": round(episode["start_s"], 3), "end_s": round(episode["end_s"], 3),
            "peak_ms": episode["peak_ms"], "records": episode["records"],
            "overlapping_requests": len(overlapping),
            "known_body_bytes": sum(bodies), "body_known_requests": len(bodies),
            "max_wait_ms": max(waits) if waits else None, "wait_known_requests": len(waits),
            "top_origins": top_origins,
            "request_ids": [r["id"] for r in overlapping[:MAX_EPISODE_REQUESTS]],
            "request_ids_omitted": max(0, len(overlapping) - MAX_EPISODE_REQUESTS),
        })
    with_overlap = sum(1 for e in episodes if e["overlapping_requests"])
    return {
        "schema": 1, "tool": "reclaimlab-trace-har", "mode": "descriptive",
        "synthetic": trace_result["synthetic"] or network["synthetic"],
        "threshold_ms": threshold_ms,
        "alignment": "Relative time only: first HAR request is t=0 and first trace sample is t=0; absolute timestamps are discarded",
        "privacy": network["privacy"],
        "trace": {
            "label": trace_result["label"], "duration_s": trace_result["summary"]["duration_s"],
            "wake_p95_ms": trace_result["summary"]["wake_p95_ms"],
            "delayed_records": trace_result["summary"]["delayed_records"],
            "episodes": len(episodes),
        },
        "har": {
            "requests": network["summary"]["requests"],
            "known_body_bytes": network["summary"]["known_body_bytes"],
            "span_ms": network["summary"]["known_span_ms"],
            "quality": network["quality"],
        },
        "summary": {
            "episodes": len(episodes), "episodes_with_overlap": with_overlap,
            "episodes_without_overlap": len(episodes) - with_overlap,
            "overlapping_requests": sum(e["overlapping_requests"] for e in episodes),
        },
        "episodes": episodes,
        "interpretation": INTERPRETATION,
    }


def load(trace_path, har_path, **options):
    trace_path, har_path = Path(trace_path), Path(har_path)
    if not trace_path.is_file() or not har_path.is_file():
        raise ValueError("Trace and HAR inputs must be regular files")
    return analyse(load_trace(trace_path), _read_har(har_path), **options)


def compact(report):
    result = {k: v for k, v in report.items() if k != "episodes"}
    result["episodes"] = [{k: e[k] for k in ("start_s", "end_s", "peak_ms", "records", "overlapping_requests", "known_body_bytes", "max_wait_ms", "top_origins")} for e in report["episodes"][:20]]
    result["episodes_omitted"] = max(0, len(report["episodes"]) - 20)
    return result


def synthetic():
    """Synthetic trace + HAR whose requests fall inside the delay episodes."""
    trace = synthetic_trace()
    capture = har.synthetic()
    offsets = (0, 13.2, 15.5, 20.0, 40.1, 41.0, 44.0)
    base = datetime(2025, 1, 1, tzinfo=timezone.utc)
    for entry, offset in zip(capture["log"]["entries"], offsets):
        entry["startedDateTime"] = (base + timedelta(seconds=offset)).isoformat().replace("+00:00", "Z")
    return analyse(trace, capture)
