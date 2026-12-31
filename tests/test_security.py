import io
import unittest
from http.client import IncompleteRead
from unittest.mock import patch

import app
import routing


class RateLimitTests(unittest.TestCase):
    def setUp(self):
        app._rate_buckets.clear()
        app._rate_window = None

    def event(self, ip):
        return {"requestContext": {"http": {"sourceIp": ip}}}

    def test_limit_is_per_ip_and_resets_each_window(self):
        with patch.object(app.time, "monotonic", return_value=60):
            for _ in range(app.RATE_LIMIT):
                self.assertTrue(app.allowed(self.event("192.0.2.1")))
            self.assertFalse(app.allowed(self.event("192.0.2.1")))
            self.assertTrue(app.allowed(self.event("192.0.2.2")))

        with patch.object(app.time, "monotonic", return_value=120):
            self.assertTrue(app.allowed(self.event("192.0.2.1")))

    def test_limited_api_request_does_not_call_provider(self):
        event = {"rawPath": "/places", "queryStringParameters": {"q": "Pune"}}
        with patch.object(app, "allowed", return_value=False), patch.object(
            routing, "places"
        ) as places:
            result = app.handler(event, None)

        self.assertEqual(result["statusCode"], 429)
        places.assert_not_called()


class UpstreamProtectionTests(unittest.TestCase):
    def setUp(self):
        with routing._cache_lock:
            routing._cache.clear()
            routing._cache_bytes = 0

    def test_repeated_upstream_request_uses_cache(self):
        with patch.object(routing, "urlopen", return_value=io.BytesIO(b'{"ok":true}')) as urlopen:
            first = routing.fetch("https://example.test/data", q="Pune")
            second = routing.fetch("https://example.test/data", q="Pune")

        self.assertEqual(first, {"ok": True})
        self.assertEqual(second, first)
        urlopen.assert_called_once()

    def test_cache_expires_after_ttl(self):
        clock = [100, 100, 100 + routing.CACHE_TTL_SECONDS + 1,
                 100 + routing.CACHE_TTL_SECONDS + 1]
        with patch.object(routing.time, "monotonic", side_effect=clock), patch.object(
            routing, "urlopen", side_effect=lambda *args, **kwargs: io.BytesIO(b'{"ok":true}')
        ) as urlopen:
            routing.fetch("https://example.test/data")
            routing.fetch("https://example.test/data")

        self.assertEqual(urlopen.call_count, 2)

    def test_oversized_upstream_response_is_rejected(self):
        oversized = b" " * (routing.MAX_RESPONSE_BYTES + 1)
        with patch.object(routing, "urlopen", return_value=io.BytesIO(oversized)):
            with self.assertRaises(ValueError):
                routing.fetch("https://example.test/data")

    def test_distant_route_is_rejected_before_osrm_call(self):
        with patch.object(routing, "fetch") as fetch:
            with self.assertRaises(ValueError):
                routing.route("69,23;95,27")

        fetch.assert_not_called()

    def test_truncated_forecast_is_converted_to_gateway_error(self):
        with patch.object(routing, "fetch", side_effect=IncompleteRead(b"partial")):
            result = app.journey([])

        self.assertEqual(result["statusCode"], 502)


if __name__ == "__main__":
    unittest.main()
