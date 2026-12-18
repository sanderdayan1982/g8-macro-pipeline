"""Gmail per-minute quota pacing, timeout logging, and 112 full-message gets.

Quota figures: https://developers.google.com/workspace/gmail/api/reference/quota
checked 2026-12-18. messages.get format=full costs 60 units; the per-user
limit is 6,000 units per minute. Session 2026-12-17 listed 112 ids.
"""
import json
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import votes_ingest as V  # noqa: E402


def _message(mid):
    return json.dumps({
        "id": mid,
        "internalDate": "1794607300000",
        "payload": {
            "mimeType": "text/plain",
            "headers": [{"name": "Subject", "value": "Alert: RISK_G8"}],
            "body": {"data": ""},
        },
    }).encode("utf-8")


class QuotaConstants(unittest.TestCase):
    def test_full_get_cost_and_user_minute_limit(self):
        self.assertEqual(V.GMAIL_GET_FULL_UNITS, 60)
        self.assertEqual(V.GMAIL_LIST_UNITS, 5)
        self.assertEqual(V.GMAIL_USER_QUOTA_PER_MINUTE, 6000)
        self.assertGreaterEqual(V.RATE_LIMIT_TOTAL_WAIT_S, 60.0)
        self.assertGreaterEqual(V.RATE_LIMIT_SLEEP_CAP_S, 32.0)


class QuotaPacer(unittest.TestCase):
    def test_112_full_gets_wait_before_crossing_6000_units(self):
        ids = ["m%03d" % i for i in range(112)]
        gets = []

        def http(method, url, headers, body):
            if url == V.TOKEN_URL:
                return 200, {}, b'{"access_token":"access"}'
            if url.startswith(V.LIST_URL + "?"):
                page1 = ids[:100]
                if "pageToken=" in url:
                    payload = {"messages": [{"id": mid} for mid in ids[100:]]}
                else:
                    payload = {
                        "messages": [{"id": mid} for mid in page1],
                        "nextPageToken": "p2",
                    }
                return 200, {}, json.dumps(payload).encode("utf-8")
            for mid in ids:
                if url.startswith(V.LIST_URL + "/" + mid):
                    gets.append(mid)
                    return 200, {}, _message(mid)
            raise AssertionError(url)

        sleeps = []
        msgs = V.fetch_messages(
            "cid", "sec", "ref", http, sleeps.append,
            session="2026-12-17", jitter_unit=lambda: 0.0)
        self.assertEqual([m["id"] for m in msgs], ids)
        self.assertEqual(gets, ids)
        long_waits = [s for s in sleeps if s >= 1.0]
        self.assertTrue(long_waits, sleeps)
        self.assertGreaterEqual(sum(long_waits), 50.0)
        self.assertTrue(all(s == V.MESSAGES_GET_PAUSE_S or s >= 1.0 for s in sleeps))

    def test_65_full_gets_do_not_need_a_minute_wait(self):
        ids = ["m%02d" % i for i in range(65)]

        def http(method, url, headers, body):
            if url == V.TOKEN_URL:
                return 200, {}, b'{"access_token":"access"}'
            if url.startswith(V.LIST_URL + "?"):
                return 200, {}, json.dumps({
                    "messages": [{"id": mid} for mid in ids],
                }).encode("utf-8")
            for mid in ids:
                if url.startswith(V.LIST_URL + "/" + mid):
                    return 200, {}, _message(mid)
            raise AssertionError(url)

        sleeps = []
        msgs = V.fetch_messages(
            "cid", "sec", "ref", http, sleeps.append,
            session="2026-12-16", jitter_unit=lambda: 0.0)
        self.assertEqual(len(msgs), 65)
        self.assertFalse([s for s in sleeps if s >= 1.0], sleeps)


class TimeoutLogging(unittest.TestCase):
    def test_timeout_is_retried_and_logged_without_the_url(self):
        calls = []

        def http(method, url, headers, body):
            calls.append(url)
            if url == V.TOKEN_URL:
                return 200, {}, b'{"access_token":"access"}'
            raise V._TransportError("timeout")

        sleeps = []
        with self.assertRaises(V.GmailError) as caught:
            V.fetch_messages(
                "cid", "sec", "ref", http, sleeps.append,
                session="2026-11-13", jitter_unit=lambda: 0.0)
        self.assertEqual(caught.exception.kind, "api")
        self.assertEqual(caught.exception.api_error, "timeout")
        self.assertIsNone(caught.exception.status)
        self.assertEqual(sum(1 for url in calls if url != V.TOKEN_URL), V.RETRIES)
        line = V.gmail_failure_log(
            __import__("datetime").date(2026, 11, 13), "final", caught.exception)
        self.assertEqual(
            line,
            "Gmail failure (api) on attempt final. Session 2026-11-13. error=timeout",
        )
        self.assertNotIn("gmail.googleapis.com", line)
        self.assertNotIn("Bearer", line)


if __name__ == "__main__":
    unittest.main()
