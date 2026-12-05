import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from catalog_relational_worker.reporting import event, message


class ReportingTest(unittest.TestCase):
    def test_failure_event_omits_destination_credentials(self):
        password = "dummy-worker-secret"
        dsn = f"postgresql://worker:{password}@localhost/catalog"
        output = io.StringIO()
        with patch.dict("os.environ", {"RELATIONAL_DATABASE_URL": dsn}), redirect_stdout(output):
            event("fatal", error=message(ValueError(f"Invalid DSN {dsn}, password {password}")))

        record = json.loads(output.getvalue())
        self.assertEqual(record["severity"], "ERROR")
        self.assertEqual(record["event_name"], "catalog.fatal")
        self.assertTrue(record["timestamp"].endswith("Z"))
        self.assertNotIn(password, output.getvalue())
        self.assertNotIn(dsn, output.getvalue())
