"""Independent offline baseline; does not access DNS or the network."""
import unittest
from unittest.mock import patch
import internet


class InternetBaseline(unittest.TestCase):
    def test_disabled_does_not_fetch(self):
        with patch('internet.get_json') as fetch:
            with self.assertRaises(ValueError):
                internet.lookup('/online wiki computer',{'internet':False})
            fetch.assert_not_called()

    def test_fixed_hosts_and_paths(self):
        with patch('internet.HTTPSConnection') as connection:
            for host,path in [('localhost','/'),('example.com','/'),('api.github.com','//example.com')]:
                with self.assertRaises(ValueError):
                    internet.get_json(host,path)
            connection.assert_not_called()

    def test_wiki_query_encoded(self):
        with patch('internet.get_json',return_value={'query':{'search':[]}}) as fetch:
            internet.lookup('/online wiki a & b',{'internet':{'enabled':True}})
        host,path=fetch.call_args.args
        self.assertEqual(host,'en.wikipedia.org')
        self.assertIn('a+%26+b',path)


if __name__ == '__main__':
    unittest.main()
