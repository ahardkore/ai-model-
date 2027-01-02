"""Build provenance for installers: the workflows attest what they publish, and publish verifies it.

Text checks, because the regression suite is stdlib only. They pin the
properties that matter: the permissions are scoped to the job that attests,
the attestation happens before the artifacts are uploaded, the attested files
are exactly the ones published, and publishing verifies each of them before
any release asset is written.

A real signature check needs a GitHub run; see docs/ARCHITECTURE.md.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Pinned to the commit the actions/attest v4 tag resolved to when the pin was taken.
ATTEST_SHA = '1e69f48acb82d1966a394da916b4c1698aa569d6'
BUILD = (ROOT / '.github' / 'workflows' / 'build-installers.yml').read_text(encoding='utf-8')
PUBLISH = (ROOT / '.github' / 'workflows' / 'publish-installers.yml').read_text(encoding='utf-8')


def build_job():
    # The build job is the only job in build-installers.yml.
    return BUILD.split('\njobs:\n', 1)[1]


def step_block(text, name):
    """The YAML text of one named step, up to the next step."""
    marker = '      - name: ' + name + '\n'
    assert text.count(marker) == 1, name
    start = text.index(marker)
    following = text.find('\n      - ', start + len(marker))
    return text[start:following if following != -1 else len(text)]


class BuildAttestationTest(unittest.TestCase):

    def test_the_workflow_default_stays_read_only(self):
        top = BUILD.split('\njobs:\n', 1)[0] + '\n'
        self.assertIn('permissions:\n  contents: read\n', top)
        self.assertNotIn('id-token', top)
        self.assertNotIn('attestations:', top)

    def test_only_the_build_job_may_request_the_oidc_token_and_write_attestations(self):
        job = build_job()
        self.assertIn('    permissions:\n      contents: read\n      id-token: write\n      attestations: write\n', job)

    def test_the_windows_installer_is_attested_before_upload(self):
        job = build_job()
        block = step_block(job, 'Attest Windows installer')
        self.assertIn("if: matrix.platform == 'windows'", block)
        self.assertIn('uses: actions/attest@' + ATTEST_SHA + ' # v4', block)
        self.assertIn('subject-path: installer-build/GroveSetup-${{ steps.ver.outputs.version }}.exe', block)
        self.assertLess(job.index('Attest Windows installer'), job.index('name: Preserve tested installers'))

    def test_the_pi_archives_are_attested_before_upload(self):
        job = build_job()
        block = step_block(job, 'Attest Raspberry Pi archives')
        self.assertIn("if: matrix.platform == 'pi'", block)
        self.assertIn('uses: actions/attest@' + ATTEST_SHA + ' # v4', block)
        self.assertIn('installer-build/grove-${{ steps.ver.outputs.version }}.tar.gz', block)
        self.assertIn('installer-build/zero-w/grove-zero-w-${{ steps.ver.outputs.version }}.tar.gz', block)
        self.assertLess(job.index('Attest Raspberry Pi archives'), job.index('name: Preserve tested installers'))

    def test_the_attested_files_are_the_files_the_build_writes(self):
        # The exe is copied to installer-build/ and the archives are written there
        # (or in zero-w/) by the steps above; the attest paths must match those.
        job = build_job()
        self.assertIn('Copy-Item $exe installer-build/', job)
        self.assertIn('$name = "GroveSetup-$version.exe"', job)
        self.assertIn('--out installer-build/zero-w --with-models --model-count 0 --prefix grove-zero-w', job)
        self.assertIn('sha256sum "grove-zero-w-$version.tar.gz"', job)

    def test_publish_can_read_attestations_and_keeps_its_write_scope(self):
        top = PUBLISH.split('\njobs:\n', 1)[0] + '\n'
        self.assertIn('  contents: write\n', top)
        self.assertIn('  actions: read\n', top)
        self.assertIn('  attestations: read\n', top)
        self.assertNotIn('id-token', PUBLISH)

    def test_publish_verifies_every_published_file_before_writing_assets(self):
        verify = step_block(PUBLISH, 'Verify build provenance')
        self.assertIn('gh attestation verify "$file" --repo "$GITHUB_REPOSITORY"', verify)
        self.assertIn('--signer-workflow "$GITHUB_REPOSITORY/.github/workflows/build-installers.yml"', verify)
        for path in ('artifacts/windows/GroveSetup-$VERSION.exe',
                     'artifacts/pi/grove-$VERSION.tar.gz',
                     'artifacts/pi/zero-w/grove-zero-w-$VERSION.tar.gz'):
            self.assertIn(path, verify)
        self.assertLess(PUBLISH.index('name: Verify build provenance'),
                        PUBLISH.index('name: Publish release assets after verification'))
        self.assertLess(PUBLISH.index('name: Verify build provenance'),
                        PUBLISH.index('name: Publish the Raspberry Pi Zero W edition'))

    def test_the_release_notes_tell_users_how_to_verify(self):
        self.assertIn('gh attestation verify <file> --repo ${GITHUB_REPOSITORY}', PUBLISH)

    def test_every_attest_action_is_pinned_to_a_commit_of_the_current_major(self):
        for text in (BUILD, PUBLISH):
            for match in re.finditer(r'uses: actions/attest@(\S+) # (\S+)', text):
                self.assertEqual(match.group(1), ATTEST_SHA)
                self.assertEqual(match.group(2), 'v4')


if __name__ == '__main__':
    unittest.main()
