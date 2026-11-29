"""Trace + HAR correlation: relative-time overlap of delay episodes."""
import contextlib
import copy
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from reclaimlab import trace_har
from reclaimlab.cli import main
from reclaimlab.demo import synthetic as synthetic_trace
from reclaimlab.report import create_trace_har
from reclaimlab.trace import exclusive, write_row
from test_har import archive, entry


def har_at(*starts):
    return archive(*[entry(start=start) for start in starts])


def save_trace(directory):
    trace = synthetic_trace()
    path = Path(directory) / 'trace.jsonl'
    with exclusive(path) as stream:
        for row in [trace['header'], *trace['samples'], *trace['markers'], trace['footer']]:
            write_row(stream, row)
    return path, trace


class TraceHARTests(unittest.TestCase):
    def test_requests_inside_delay_episodes_overlap_and_others_do_not(self):
        result = trace_har.analyse(synthetic_trace(), har_at(0, 13000, 15500, 20000, 40100, 41000, 44000))
        self.assertGreaterEqual(result['summary']['episodes'], 2)
        self.assertEqual(result['summary']['episodes_with_overlap'], 2)
        overlapping = [e for e in result['episodes'] if e['overlapping_requests']]
        self.assertEqual([e['overlapping_requests'] for e in overlapping], [3, 3])
        self.assertEqual(result['summary']['overlapping_requests'], 6)
        self.assertTrue(all(e['max_wait_ms'] is not None for e in overlapping))

    def test_no_overlap_when_capture_predates_all_episodes(self):
        result = trace_har.analyse(synthetic_trace(), har_at(0, 500, 1000, 2000))
        self.assertEqual(result['summary']['episodes_with_overlap'], 0)
        self.assertEqual(result['summary']['overlapping_requests'], 0)
        self.assertTrue(all(e['overlapping_requests'] == 0 for e in result['episodes']))

    def test_missing_body_and_wait_measurements_stay_unknown(self):
        capture = har_at(0, 14000)
        capture['log']['entries'][1]['response']['bodySize'] = -1
        capture['log']['entries'][1]['timings']['wait'] = -1
        result = trace_har.analyse(synthetic_trace(), capture)
        episode = next(e for e in result['episodes'] if e['overlapping_requests'])
        self.assertEqual(episode['overlapping_requests'], 1)
        self.assertEqual(episode['body_known_requests'], 0)
        self.assertEqual(episode['known_body_bytes'], 0)
        self.assertIsNone(episode['max_wait_ms'])

    def test_instant_request_with_unknown_duration_still_overlaps(self):
        capture = har_at(0, 14000)
        capture['log']['entries'][1]['time'] = -1
        result = trace_har.analyse(synthetic_trace(), capture)
        self.assertEqual(result['summary']['overlapping_requests'], 1)

    def test_alignment_is_relative_and_absolute_dates_are_discarded(self):
        result = trace_har.analyse(synthetic_trace(), har_at(0, 13000))
        text = json.dumps(result)
        self.assertNotIn('2025-01-01', text)
        self.assertNotIn('example.invalid', text)
        self.assertIn('Relative time only', result['alignment'])
        episode = next(e for e in result['episodes'] if e['overlapping_requests'])
        self.assertLess(episode['start_s'], 14)
        self.assertGreater(episode['end_s'], 13)

    def test_synthetic_demo_overlaps_both_delay_windows(self):
        result = trace_har.synthetic()
        self.assertTrue(result['synthetic'])
        self.assertEqual(result['summary']['episodes_with_overlap'], 2)
        self.assertIn('not as a cause', result['interpretation'])

    def test_cli_json_output_and_exclusive_html(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            trace_path, _ = save_trace(root)
            capture_path = root / 'capture.har'
            capture_path.write_text(json.dumps(har_at(0, 13000, 15500)))
            out = root / 'overlap.html'
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(['trace-har', str(trace_path), str(capture_path), '--json', '--output', str(out)])
            self.assertEqual(code, 0, stderr.getvalue())
            result = json.loads(stdout.getvalue())
            self.assertEqual(result['summary']['overlapping_requests'], 2)
            self.assertTrue(out.is_file() and out.stat().st_size > 0)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(['trace-har', str(trace_path), str(capture_path), '--output', str(out)]), 2)

    def test_html_embeds_inert_json_and_text_only_labels(self):
        result = trace_har.synthetic()
        result['episodes'][0]['top_origins'] = [{'origin': '</script><img src=x onerror=EVIL()>', 'requests': 1}]
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'overlap.html'
            create_trace_har(result, out)
            text = out.read_text()
            self.assertNotIn('</script><img', text)
            self.assertNotIn('innerHTML', text)
            raw = re.search(r'<script id="trace-har-data" type="application/json">(.*?)</script>', text, re.S)[1]
            self.assertEqual(json.loads(raw)['episodes'][0]['top_origins'][0]['origin'], result['episodes'][0]['top_origins'][0]['origin'])

    def test_compact_keeps_episode_summaries_without_request_ids(self):
        result = trace_har.synthetic()
        brief = trace_har.compact(result)
        self.assertNotIn('request_ids', json.dumps(brief['episodes']))
        self.assertEqual(brief['summary']['episodes'], result['summary']['episodes'])
