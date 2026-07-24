import os
import unittest
from unittest.mock import patch

import app as flask_app


class DatabaseConfigTests(unittest.TestCase):
    def test_invalid_postgres_url_raises_clear_error_instead_of_falling_back(self):
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://bad-host:5432/postgres'}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'Unable to connect to configured database'):
                flask_app.resolve_database_uri()

    def test_budget_cycle_key_uses_previous_month_until_the_sixth(self):
        cycle_key = flask_app.get_budget_cycle_key(flask_app.datetime.datetime(2026, 7, 5))
        self.assertEqual(cycle_key, '2026-06')

        cycle_key = flask_app.get_budget_cycle_key(flask_app.datetime.datetime(2026, 7, 6))
        self.assertEqual(cycle_key, '2026-07')


if __name__ == '__main__':
    unittest.main()
