"""Generated projects may only declare plain PyPI names in requirements files."""
import unittest

from application_projects import validate_files, validate_requirements


class RequirementsValidation(unittest.TestCase):
    ACCEPTED = [
        '# standard library only\n',
        '\n',
        'requests==2.32.5\n',
        'numpy>=1.24,<2\n',
        'pypdf>=6,<8  # pinned range\n',
        'uvicorn[standard]>=0.30\n',
        'Flask\n',
        'pillow>=13.0.0\n',
        'package.name_with-dashes~=1.0.*\n',
    ]
    REFUSED = [
        '--index-url http://evil.example/simple\n',
        '--extra-index-url https://evil.example/simple\n',
        '-r private.txt\n',
        '-c constraints.txt\n',
        '-e .\n',
        '-i http://evil.example\n',
        'git+https://github.com/example/project\n',
        'https://example.invalid/pkg.whl\n',
        'pkg @ https://example.invalid/pkg.whl\n',
        '../secret\n',
        './local-package\n',
        '/abs/path\n',
        'C:\\packages\\x\n',
        'requests==2.0 --hash=sha256:abc\n',
        'requests==2.0 -i http://evil.example\n',
        'foo; sys_platform == "win32"\n',
        'caf\u00e9\n',
        'requests==2.0,,\n',
    ]

    def test_plain_names_and_ranges_are_accepted(self):
        for text in self.ACCEPTED:
            with self.subTest(text=text):
                validate_requirements(text)

    def test_options_urls_paths_and_markers_are_refused(self):
        for text in self.REFUSED:
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_requirements(text)

    def test_too_many_packages_refused(self):
        with self.assertRaisesRegex(ValueError, 'more than 32'):
            validate_requirements('\n'.join(f'pkg{i}' for i in range(33)))

    def test_error_names_the_project_file_and_line(self):
        with self.assertRaisesRegex(ValueError, r'^sub/requirements-dev\.txt: line 2 '):
            validate_files({'app.py': 'x = 1\n', 'sub/requirements-dev.txt': 'flask\n-r private.txt\n'})

    def test_every_requirements_file_is_checked_in_a_project(self):
        for name in ('requirements.txt', 'Requirements.TXT', 'requirements-dev.txt', 'tools/requirements-test.txt'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_files({'app.py': 'x = 1\n', name: '--index-url http://evil.example\n'})

    def test_scaffold_and_valid_project_still_accepted(self):
        from application_projects import scaffolding
        validate_files(scaffolding('cli', 'A useful application'))
        validate_files({'app.py': 'x = 1\n', 'requirements.txt': 'requests>=2.31,<3\n'})

    def test_other_text_files_are_not_treated_as_requirements(self):
        validate_files({'notes.txt': '--index-url is just a word in notes\n'})


class StoredProjects(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from application_projects import ApplicationProjects
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.projects = ApplicationProjects(Path(self.temp.name), 'owner')

    def test_project_saved_before_the_rule_still_opens_and_edits_must_fix_it(self):
        identifier = self.projects.create('cli', 'A useful application', None)['id']
        data = self.projects.generate(identifier)
        folder = self.projects._project(identifier) / 'revisions' / data['revision']
        (folder / 'requirements.txt').write_text('--index-url http://evil.example\n', encoding='utf8')
        self.assertIn('--index-url', self.projects.files(identifier)['requirements.txt'])
        with self.assertRaisesRegex(ValueError, r'requirements\.txt: line 1 '):
            self.projects.generate(identifier, changes={'app.py': 'x = 1\n'})
        self.projects.generate(identifier, changes={'requirements.txt': 'requests>=2.31\n'})
        self.assertEqual(self.projects.files(identifier)['requirements.txt'], 'requests>=2.31\n')


if __name__ == '__main__':
    unittest.main()
