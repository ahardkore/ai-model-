"""Dashboard inbox tests. No scheduler, model, or network needed."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import inbox


class InboxStore(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = self.folder.name

    def test_post_orders_newest_first_and_counts_unread(self):
        inbox.post(self.root, 'idle_run', 'Idle run completed')
        inbox.post(self.root, 'attention', 'Idle work needs a test runner')
        items = inbox.load(self.root)
        self.assertEqual([i['title'] for i in items],
                         ['Idle work needs a test runner', 'Idle run completed'])
        self.assertEqual(inbox.unread_count(self.root), 2)
        self.assertTrue((Path(self.root) / 'improvement' / 'inbox.json').is_file())

    def test_same_key_refreshes_one_item_and_marks_unread_again(self):
        first = inbox.post(self.root, 'attention', 'Runner missing', 'old', key='runner-setup-2027-01-01')
        inbox.mark_read(self.root)
        again = inbox.post(self.root, 'attention', 'Runner missing', 'new detail', key='runner-setup-2027-01-01')
        items = inbox.load(self.root)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['id'], first['id'])
        self.assertEqual(items[0]['detail'], 'new detail')
        self.assertFalse(items[0]['read'])
        self.assertEqual(again['id'], first['id'])

    def test_mark_read_by_ids_and_all(self):
        one = inbox.post(self.root, 'idle_run', 'One')
        two = inbox.post(self.root, 'idle_run', 'Two')
        self.assertEqual(inbox.mark_read(self.root, [one['id']]), 1)
        by_id = {i['id']: i['read'] for i in inbox.load(self.root)}
        self.assertTrue(by_id[one['id']])
        self.assertFalse(by_id[two['id']])
        self.assertEqual(inbox.mark_read(self.root), 0)

    def test_items_are_capped(self):
        for index in range(60):
            inbox.post(self.root, 'idle_run', 'Run %d' % index)
        self.assertEqual(len(inbox.load(self.root)), 50)

    def test_corrupt_store_loads_empty_and_recovers(self):
        path = Path(self.root) / 'improvement' / 'inbox.json'
        path.parent.mkdir(parents=True)
        path.write_text('{"not": "a list"}')
        self.assertEqual(inbox.load(self.root), [])
        inbox.post(self.root, 'idle_run', 'Recovered')
        self.assertEqual(inbox.unread_count(self.root), 1)

    def test_public_shape_is_bounded_and_typed(self):
        inbox.post(self.root, 'idle_run', 'Done', 'detail')
        view = inbox.public(self.root)
        self.assertEqual(view['unread'], 1)
        item = view['items'][0]
        self.assertEqual(item['title'], 'Done')
        self.assertIs(item['read'], False)
        self.assertNotIn('key', item)

    def test_post_never_raises_on_bad_root(self):
        self.assertIsNone(inbox.post('/proc/cannot-create/inbox-root', 'idle_run', 'Boom'))


if __name__ == '__main__':
    unittest.main()
