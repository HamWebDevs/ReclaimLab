"""Multi-capture HAR trend detection.

A series of saved HAR captures, given in chronological order, is reduced to
per-route and overall series of allowlisted measurements (request count,
captured body bytes, response-wait p95, error count). Trends are described
with first-vs-last change, a least-squares slope per step and the largest
single-step change. A regression flag is a descriptive gate, not proof of a
regression or a cause: see INTERPRETATION and docs/har-trend.md.
"""
from __future__ import annotations

import copy
import math
from collections import defaultdict
from pathlib import Path

from . import har
from .analysis import quantile
from .har_compare import _key, _metrics, _read

INTERPRETATION = (
    "This describes how captured HTTP measurements moved across a series of "
    "manual HAR exports, in the order given. A regression flag means a "
    "measurement grew by more than the configured growth percentage from "
    "the first to the last capture and the growth was still present in the "
    "last capture; it does not establish a regression, an improvement or a "
    "cause, and it is not a substitute for a planned repeated network "
    "study. Route groups combine origin, HTTP method and encoded path; "
    "query variants are aggregated. Missing measurements keep dependent "
    "values unknown; a route absent from a capture has zero requests there "
    "and no wait estimate. Capture order is the order the files were given, "
    "not a timestamp. Use sequence numbers, never absolute capture dates, "
    "when sharing results."
)

METRICS = ("requests", "body_bytes", "wait_p95_ms", "errors")
MAX_CAPTURES = 64
MAX_ROUTES = 10000


def _slope(points):
    """Least-squares slope per step over (index, value) points, or None."""
    known = [(i, v) for i, v in points if v is not None]
    if len(known) < 2:
        return None
    n = len(known)
    mean_x = sum(i for i, _ in known) / n
    mean_y = sum(v for _, v in known) / n
    denom = sum((i - mean_x) ** 2 for i, _ in known)
    if denom == 0:
        return None
    return round(sum((i - mean_x) * (v - mean_y) for i, v in known) / denom, 3)


def _largest_step(points):
    """Largest absolute change between consecutive known points, or None."""
    known = [(i, v) for i, v in points if v is not None]
    best = None
    for (i0, v0), (i1, v1) in zip(known, known[1:]):
        change = round(v1 - v0, 3)
        if best is None or abs(change) > abs(best["change"]):
            best = {"from_capture": i0 + 1, "to_capture": i1 + 1, "change": change}
    return best


def _percent(first, last):
    if first is None or last is None or first == 0:
        return None
    return round((last - first) / abs(first) * 100, 3)


def _metric_trend(values, max_growth_pct):
    """Trend for one metric across the capture series.

    Regression rule (documented): the metric is flagged only when the
    first and last values are both known, the first is non-zero, the
    first-vs-last percentage growth exceeds ``max_growth_pct``, and the
    growth was still present in the last capture (last value is not below
    the second-last known value, so a spike that fell back is reported as
    "not sustained" instead of flagged). With two captures the second
    condition is the same as the first. Unknown first/last values give
    state "unknown" and can never flag. A zero baseline with no change is
    known and within budget; growth from a zero baseline has no defined
    percentage, so it stays unknown rather than being flagged or passed.
    """
    known = [(i, v) for i, v in enumerate(values) if v is not None]
    first = values[0] if values else None
    last = values[-1] if values else None
    percent = _percent(first, last)
    second_last = known[-2][1] if len(known) >= 2 else None
    if max_growth_pct is None:
        state = "not evaluated"
    elif first is None or last is None:
        state = "unknown"
    elif first == 0 and last == 0:
        # A zero baseline with no change is known, not missing evidence.
        state = "within budget"
    elif first == 0:
        # Growth from a zero baseline has no defined percentage.
        state = "unknown"
    elif percent is not None and percent > max_growth_pct and (second_last is None or last >= second_last):
        state = "regression"
    elif percent is not None and percent > max_growth_pct:
        state = "not sustained"
    else:
        state = "within budget"
    return {
        "first": first,
        "last": last,
        "change": round(last - first, 3) if first is not None and last is not None else None,
        "percent": percent,
        "slope_per_step": _slope(list(enumerate(values))),
        "largest_step": _largest_step(list(enumerate(values))),
        "state": state,
    }


def _series_trends(series, max_growth_pct):
    return {metric: _metric_trend([point[metric] for point in series], max_growth_pct) for metric in METRICS}


def analyse(captures, *, max_growth_pct=10, include_paths=False, pages=None):
    """Analyse already-parsed HAR dicts in chronological order."""
    if type(include_paths) is not bool:
        raise ValueError("include_paths must be boolean")
    if max_growth_pct is not None and (type(max_growth_pct) not in {int, float} or not math.isfinite(max_growth_pct) or not 0 <= max_growth_pct <= 1e12):
        raise ValueError("max_growth_pct must be a finite non-negative number up to 1e12")
    if not isinstance(captures, list) or not 2 <= len(captures) <= MAX_CAPTURES:
        raise ValueError("HAR trend analysis needs 2..64 captures, in chronological order")
    pages = pages or [None] * len(captures)
    if len(pages) != len(captures):
        raise ValueError("One page selection per capture is required")
    reports = [har.analyse(data, page=page) for data, page in zip(captures, pages)]
    groups = [defaultdict(list) for _ in captures]
    ordered, seen = [], set()
    for data, report, grouped in zip(captures, reports, groups):
        for row in report["requests"]:
            identity = _key(data, row)
            grouped[identity].append(row)
            if identity not in seen:
                seen.add(identity)
                ordered.append(identity)
    if len(ordered) > MAX_ROUTES:
        raise ValueError("HAR trend exceeds 10000 route groups; select smaller captures")
    origins, rows = {}, []
    for number, key in enumerate(ordered, 1):
        method, origin, path = key
        origin_id = origins.setdefault(origin, "origin-" + str(len(origins) + 1))
        series = []
        for grouped in groups:
            present = grouped.get(key, [])
            metrics = _metrics(present)
            metrics["present"] = bool(present)
            series.append(metrics)
        trends = _series_trends(series, max_growth_pct)
        present_first, present_last = series[0]["present"], series[-1]["present"]
        if present_first and present_last:
            state = "regression" if any(t["state"] == "regression" for t in trends.values()) else "unknown" if any(t["state"] == "unknown" for t in trends.values()) else "within budget"
        elif present_first or present_last:
            state = "removed" if present_first else "added"
        else:
            state = "absent"
        rows.append({
            "id": "route-" + str(number),
            "label": (origin + path)[:400] if include_paths else "Route " + str(number).zfill(4),
            "origin": origin_id, "method": method,
            "kinds": sorted({r["kind"] for grouped_rows in groups for r in grouped_rows.get(key, [])}),
            "state": state, "series": series, "trends": trends,
        })
    overall_series = [_metrics(report["requests"]) for report in reports]
    overall_trends = _series_trends(overall_series, max_growth_pct)
    flagged_routes = [r["id"] for r in rows if r["state"] == "regression"]
    if flagged_routes or any(t["state"] == "regression" for t in overall_trends.values()):
        verdict = "regression flagged"
    elif max_growth_pct is None:
        verdict = "not evaluated"
    elif any(t["state"] == "unknown" for t in overall_trends.values()):
        verdict = "insufficient data"
    else:
        verdict = "within growth budget"
    notes = ["Capture quality needs review" for r in reports if r["quality"]]
    if any(r["scope"]["entries_outside_selected_page"] or r["scope"]["excluded_non_http_entries"] for r in reports):
        notes.append("The trend covers only the selected HTTP scopes")
    return {
        "schema": 1, "tool": "reclaimlab-har-trend", "mode": "descriptive",
        "synthetic": any(r["synthetic"] for r in reports),
        "captures": len(captures), "max_growth_pct": max_growth_pct,
        "privacy": {"mode": "origin-and-path" if include_paths else "aliases", "discarded": reports[0]["privacy"]["discarded"], "matching": "Origin, method and full encoded path; query variants aggregated; private matching keys discarded; capture order is the order files were given"},
        "summary": {"routes": len(rows), "regression": len(flagged_routes), "added": sum(r["state"] == "added" for r in rows), "removed": sum(r["state"] == "removed" for r in rows)},
        "overall": {"series": overall_series, "trends": overall_trends},
        "capture_summaries": [{"requests": r["summary"]["requests"], "known_body_bytes": r["summary"]["known_body_bytes"], "wait_p95_ms": r["summary"]["wait_p95_ms"], "errors": r["summary"]["http_errors"] + r["summary"]["failed_requests"], "quality": r["quality"]} for r in reports],
        "origins": [{"id": identity, "label": origin if include_paths else identity} for origin, identity in origins.items()],
        "routes": rows, "notes": sorted(set(notes)),
        "verdict": verdict, "exit_code": 1 if verdict == "regression flagged" else 0,
        "interpretation": INTERPRETATION,
    }


def load(paths, **options):
    if len(paths) < 2:
        raise ValueError("HAR trend analysis needs at least two captures")
    return analyse([_read(path) for path in paths], **options)


def compact(report):
    result = {k: v for k, v in report.items() if k not in {"routes", "origins"}}
    flagged = [r for r in report["routes"] if r["state"] == "regression"]
    result["flagged_routes"] = [{k: r[k] for k in ("id", "label", "origin", "method", "state", "trends")} for r in flagged[:20]]
    result["flagged_routes_omitted"] = max(0, len(flagged) - 20)
    result["routes_omitted"] = max(0, len(report["routes"]) - len(flagged))
    return result


def synthetic():
    """Three synthetic captures with steadily growing body sizes and waits."""
    base = har.synthetic()
    captures = []
    for factor in (1.0, 1.5, 2.0):
        capture = copy.deepcopy(base)
        for entry in capture["log"]["entries"]:
            entry["response"]["bodySize"] = int(entry["response"]["bodySize"] * factor)
            entry["response"]["content"]["size"] = int(entry["response"]["content"]["size"] * factor)
            entry["time"] = round(entry["time"] * (1 + (factor - 1) * 0.5), 3)
            for phase in ("wait", "receive"):
                entry["timings"][phase] = round(entry["timings"][phase] * (1 + (factor - 1) * 0.5), 3)
        captures.append(capture)
    return analyse(captures, max_growth_pct=10, include_paths=True)
