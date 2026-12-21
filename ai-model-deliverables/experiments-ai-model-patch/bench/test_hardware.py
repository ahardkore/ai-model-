"""Platform-specific dashboard metric tests."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

# The dashboard's hardware module lives at the repository root, not in bench/.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import hardware


class LoadAverageTests(unittest.TestCase):
    def test_rounds_supported_load_average(self):
        with patch.object(hardware.os, 'getloadavg', return_value=(1.234, 2.0, 3.0), create=True):
            self.assertEqual(hardware.load_average(), 1.23)

    def test_returns_none_when_platform_has_no_load_average(self):
        with patch.object(hardware.os, 'getloadavg', None, create=True):
            self.assertIsNone(hardware.load_average())

    def test_returns_none_when_load_average_is_unavailable(self):
        with patch.object(hardware.os, 'getloadavg', side_effect=OSError, create=True):
            self.assertIsNone(hardware.load_average())


if __name__ == '__main__':
    unittest.main()
