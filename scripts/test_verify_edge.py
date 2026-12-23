import unittest

import verify_edge as edge

GOOD = [("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'"), ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin"), ("Server", "nginx")]


class VerifyEdgeTest(unittest.TestCase):
    def test_only_nginx_on_localhost_is_accepted(self):
        rows = [{"Service": "nginx", "Publishers": [{"URL": "127.0.0.1", "PublishedPort": 18081}]},
                {"Service": "mysql", "Publishers": [{"URL": "", "PublishedPort": 0}]},
                {"Service": "api-1", "Publishers": None}]
        self.assertEqual([], edge.port_problems(edge.published(rows)))

    def test_an_open_database_or_public_address_is_reported(self):
        self.assertEqual(1, len(edge.port_problems({"nginx": ["127.0.0.1:1"], "mysql": ["127.0.0.1:3309"]})))
        self.assertEqual(1, len(edge.port_problems({"nginx": ["0.0.0.0:18081"]})))
        self.assertEqual(1, len(edge.port_problems({})))

    def test_missing_repeated_or_versioned_headers_are_reported(self):
        self.assertEqual([], edge.header_problems("/", GOOD))
        self.assertEqual(1, len(edge.header_problems("/", GOOD[1:])))
        self.assertEqual(1, len(edge.header_problems("/", GOOD + [("x-frame-options", "DENY")])))
        self.assertEqual(1, len(edge.header_problems("/", GOOD[:-1] + [("Server", "nginx/1.27.5")])))


if __name__ == "__main__":
    unittest.main()
