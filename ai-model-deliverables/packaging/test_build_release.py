"""Regression tests for runtime data included in Grove release archives."""
from pathlib import Path
import tempfile
import unittest

import build_release


class RuntimeDataTests(unittest.TestCase):
    def test_includes_country_atlas_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary)
            for entry in build_release.ENTRY_POINTS:
                (source / f'{entry}.py').write_text('# entry point\n', encoding='utf-8')
            atlas = source / 'releases' / 'v0.32' / 'atlas.json'
            atlas.parent.mkdir(parents=True)
            atlas.write_text('{}\n', encoding='utf-8')

            archive_files = {name for _, name in build_release.release_files(source)}

        self.assertIn('releases/v0.32/atlas.json', archive_files)


if __name__ == '__main__':
    unittest.main()
