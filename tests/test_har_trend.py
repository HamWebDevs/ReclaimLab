"""Multi-capture HAR trend detection: slopes, changepoints and growth gates."""
import contextlib
import copy
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from reclaimlab import har_trend
from reclaimlab.cli import main
from reclaimlab.report import create_har_trend
from test_har import archive, entry


def sized(url, size, wait=90):
    row = entry(url=url)
    row['response']['bodySize'] = size
    row['response']['content']['size'] = size * 2
    row['timings']['wait'] = wait
    return row


class HARTrendTests(unittest.TestCase):
    def test_routes_match_independently_of_order_and_series_follow_capture_order(self):
        first = archive(sized('https://example.invalid/a', 1000), sized('https://example.invalid/b', 500))
        second = archive(sized('https://example.invalid/b', 500), sized('https://example.invalid/a', 2000))
        third = archive(sized('https://example.invalid/a', 4000), sized('https://example.invalid/b', 500))
        result = har_trend.analyse([first, second, third])
        self.assertEqual(result['captures'], 3)
        self.assertEqual(result['summary']['routes'], 2)
        route_a = next(r for r in result['routes'] if r['series'][0]['requests'] == 1 and r['trends']['body_bytes']['first'] == 1000)
        self.assertEqual([p['body_bytes'] for p in route_a['series']], [1000, 2000, 4000])
        self.assertEqual(route_a['trends']['body_bytes']['slope_per_step'], 1500)
        self.assertEqual(route_a['trends']['body_bytes']['largest_step'], {'from_capture': 2, 'to_capture': 3, 'change': 2000})
        self.assertEqual(route_a['trends']['body_bytes']['percent'], 300)
        route_b = next(r for r in result['routes'] if r['trends']['body_bytes']['first'] == 500)
        self.assertEqual(route_b['trends']['body_bytes']['percent'], 0)

    def test_sustained_growth_flags_regression_and_exit_code(self):
        captures = [archive(sized('https://example.invalid/a', 1000)), archive(sized('https://example.invalid/a', 1500)), archive(sized('https://example.invalid/a', 2000))]
        result = har_trend.analyse(captures, max_growth_pct=10)
        self.assertEqual(result['verdict'], 'regression flagged')
        self.assertEqual(result['exit_code'], 1)
        self.assertEqual(result['routes'][0]['state'], 'regression')
        self.assertEqual(result['routes'][0]['trends']['body_bytes']['state'], 'regression')

    def test_spike_that_falls_back_is_not_sustained_and_not_flagged(self):
        captures = [archive(sized('https://example.invalid/a', 1000)), archive(sized('https://example.invalid/a', 4000)), archive(sized('https://example.invalid/a', 1200))]
        result = har_trend.analyse(captures, max_growth_pct=10)
        self.assertEqual(result['routes'][0]['trends']['body_bytes']['percent'], 20)
        self.assertEqual(result['routes'][0]['trends']['body_bytes']['state'], 'not sustained')
        self.assertEqual(result['verdict'], 'within growth budget')
        self.assertEqual(result['exit_code'], 0)

    def test_unknown_measurements_keep_trends_unknown_and_cannot_pass(self):
        first = archive(sized('https://example.invalid/a', 1000))
        last = archive(sized('https://example.invalid/a', 1000))
        last['log']['entries'][0]['response']['bodySize'] = -1
        last['log']['entries'][0]['timings']['wait'] = -1
        result = har_trend.analyse([first, last], max_growth_pct=10)
        self.assertEqual(result['overall']['trends']['body_bytes']['state'], 'unknown')
        self.assertIsNone(result['overall']['trends']['body_bytes']['last'])
        self.assertEqual(result['verdict'], 'insufficient data')
        self.assertEqual(result['exit_code'], 0)

    def test_added_and_removed_routes_are_not_gated(self):
        result = har_trend.analyse([archive(sized('https://example.invalid/old', 1000)), archive(sized('https://example.invalid/new', 1000))])
        self.assertEqual({r['state'] for r in result['routes']}, {'added', 'removed'})
        self.assertEqual(result['verdict'], 'within growth budget')

    def test_no_growth_budget_is_not_evaluated(self):
        result = har_trend.analyse([archive(sized('https://example.invalid/a', 1000)), archive(sized('https://example.invalid/a', 9000))], max_growth_pct=None)
        self.assertEqual(result['verdict'], 'not evaluated')
        self.assertEqual(result['overall']['trends']['body_bytes']['state'], 'not evaluated')

    def test_aliases_hide_origins_and_paths_by_default(self):
        result = har_trend.analyse([archive(entry()), archive(entry())])
        text = json.dumps(result)
        self.assertNotIn('example.invalid', text)
        self.assertNotIn('/app.js', text)

    def test_synthetic_demo_is_flagged_and_marked_synthetic(self):
        result = har_trend.synthetic()
        self.assertTrue(result['synthetic'])
        self.assertEqual(result['captures'], 3)
        self.assertEqual(result['verdict'], 'regression flagged')

    def test_cli_json_output_and_exclusive_html(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = []
            for index, size in enumerate((1000, 1500, 2000)):
                path = root / f'capture{index}.har'
                path.write_text(json.dumps(archive(sized('https://example.invalid/a', size))))
                paths.append(str(path))
            out = root / 'trend.html'
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(['har-trend', *paths, '--json', '--output', str(out)])
            self.assertEqual(code, 1, stderr.getvalue())
            self.assertEqual(json.loads(stdout.getvalue())['verdict'], 'regression flagged')
            self.assertTrue(out.is_file() and out.stat().st_size > 0)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(['har-trend', *paths, '--output', str(out)]), 2)

    def test_html_embeds_inert_json_and_text_only_labels(self):
        result = har_trend.synthetic()
        result['routes'][0]['label'] = '</script><img src=x onerror=EVIL()>'
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'trend.html'
            create_har_trend(result, out)
            text = out.read_text()
            self.assertNotIn('</script><img', text)
            self.assertNotIn('innerHTML', text)
            raw = re.search(r'<script id="trend-data" type="application/json">(.*?)</script>', text, re.S)[1]
            self.assertEqual(json.loads(raw)['routes'][0]['label'], result['routes'][0]['label'])

    def test_compact_keeps_flagged_routes_only(self):
        result = har_trend.synthetic()
        brief = har_trend.compact(result)
        self.assertNotIn('routes', brief)
        self.assertEqual(len(brief['flagged_routes']), result['summary']['regression'])
        self.assertIn('overall', brief)
