"""xmlsafe: the single shared DOCTYPE guard for stdlib XML parsing.

Regression coverage for the centralization of the formerly duplicated
_PrologGuard copies in books.py/packs08.py and the inline check in
web_document_worker.py. A DOCTYPE must be rejected before the parser
sees it (internal-entity expansion / billion-laughs), including when
the marker is split across stream chunks or hidden behind prolog
comment/PI padding; ordinary documents must parse unchanged.
"""
import io
import unittest
from xml.etree import ElementTree

import xmlsafe


class PrologGuardTests(unittest.TestCase):
    def test_doctype_in_prolog_rejected(self):
        hostile = (b'<?xml version="1.0"?>\n'
                   b'<!-- padding comment -->\n'
                   b'<!DOCTYPE root [<!ENTITY x "boom">]><root/>')
        with self.assertRaises(ValueError):
            list(ElementTree.iterparse(xmlsafe.PrologGuard(io.BytesIO(hostile))))

    def test_doctype_split_across_small_chunks_rejected(self):
        hostile = b'<!-- pad --><!DOCTYPE root [<!ENTITY x "boom">]><root/>'
        guard = xmlsafe.PrologGuard(io.BytesIO(hostile))
        with self.assertRaises(ValueError):
            while guard.read(7):
                pass

    def test_normal_document_parses(self):
        good = b'<root><item id="1">text</item><item id="2"/></root>'
        items = [el for _event, el in ElementTree.iterparse(
            xmlsafe.PrologGuard(io.BytesIO(good)), events=('end',))
            if el.tag == 'item']
        self.assertEqual([el.get('id') for el in items], ['1', '2'])
        self.assertEqual(items[0].text, 'text')

    def test_text_stream_parses(self):
        items = [el for _event, el in ElementTree.iterparse(
            xmlsafe.PrologGuard(io.StringIO('<root><a>x</a></root>')),
            events=('end',)) if el.tag == 'a']
        self.assertEqual(items[0].text, 'x')

    def test_doctype_after_root_open_is_not_scanned(self):
        # The guard only scans the prolog; a literal '<!DOCTYPE' inside
        # character data after the root opens is the parser's business
        # (it is not a declaration there) and must not trip the guard.
        doc = b'<root><a>&lt;!DOCTYPE</a></root>'
        items = [el for _event, el in ElementTree.iterparse(
            xmlsafe.PrologGuard(io.BytesIO(doc)), events=('end',))
            if el.tag == 'a']
        self.assertEqual(items[0].text, '<!DOCTYPE')


class RejectDoctypeTests(unittest.TestCase):
    def test_bytes_and_str_and_custom_message(self):
        with self.assertRaises(ValueError) as caught:
            xmlsafe.reject_doctype(b'<x/><!DOCTYPE y>')
        self.assertIn('DOCTYPE', str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            xmlsafe.reject_doctype('<!DOCTYPE svg>', 'custom refusal')
        self.assertEqual(str(caught.exception), 'custom refusal')
        xmlsafe.reject_doctype(b'<x>plain</x>')  # no raise
        xmlsafe.reject_doctype('plain text')

    def test_require_returns_data_unchanged(self):
        data = b'<root/>'
        self.assertIs(xmlsafe.require_no_doctype(data), data)

    def test_fromstring_no_doctype(self):
        root = xmlsafe.fromstring_no_doctype('<root><a>1</a></root>')
        self.assertEqual(root.find('a').text, '1')
        with self.assertRaises(ValueError):
            xmlsafe.fromstring_no_doctype(
                '<!DOCTYPE root [<!ENTITY x "y">]><root>&x;</root>')


class CentralizationTests(unittest.TestCase):
    def test_callers_share_the_one_guard(self):
        import books
        import packs08
        import web_document_worker
        self.assertIs(books._PrologGuard, xmlsafe.PrologGuard)
        self.assertIs(packs08._PrologGuard, xmlsafe.PrologGuard)
        self.assertIs(web_document_worker.xmlsafe, xmlsafe)


if __name__ == '__main__':
    unittest.main()
