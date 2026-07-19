import os
import unittest
from unittest.mock import patch

import app as flask_app


class DatabaseConfigTests(unittest.TestCase):
    def test_invalid_postgres_url_raises_clear_error_instead_of_falling_back(self):
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://bad-host:5432/postgres'}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'Unable to connect to configured database'):
                flask_app.resolve_database_uri()


if __name__ == '__main__':
    unittest.main()
