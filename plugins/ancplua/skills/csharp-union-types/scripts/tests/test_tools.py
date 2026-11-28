from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_links import check


class LinkTests(unittest.TestCase):
    def test_local_files_and_duplicate_anchors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.md').write_text('# Title\n# Title\n[second](a.md#title-1)\n[file](b.txt)\n')
            (root / 'b.txt').write_text('content')
            self.assertEqual([], check(root))

    def test_missing_file_and_anchor_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.md').write_text('# Present\n[missing](none.md)\n[anchor](a.md#absent)\n')
            errors = check(root)
            self.assertEqual(2, len(errors))
            self.assertTrue(any('missing destination' in error for error in errors))
            self.assertTrue(any('missing anchor' in error for error in errors))

    def test_code_fences_do_not_create_headings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.md').write_text('```md\n# Fake\n[ignored](missing.md)\n```\n[bad](a.md#fake)\n')
            self.assertEqual(['a.md:5: a.md#fake missing anchor'], check(root))

    def test_unicode_setext_and_reference_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'a.md').write_text('Überblick\n===\n[ok][section]\n[section]: a.md#%C3%BCberblick\n')
            self.assertEqual([], check(root))


if __name__ == '__main__':
    unittest.main()
