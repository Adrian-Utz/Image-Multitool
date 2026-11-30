import tempfile
import unittest
from pathlib import Path

import image_multitool.tools.files.create_backup as create_backup


class CreateBackupTests(unittest.TestCase):
    def test_creates_timestamped_backup_from_folder(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            source_dir = tmp / "source"
            source_dir.mkdir()
            (source_dir / "a.txt").write_text("hello", encoding="utf-8")
            (source_dir / "sub").mkdir()
            (source_dir / "sub" / "b.txt").write_text("world", encoding="utf-8")

            destination_root = tmp / "backups"
            destination_root.mkdir()

            backup_dir = create_backup.create_backup(
                [str(source_dir)],
                str(destination_root),
                include_subfolders=True,
                logger=lambda *args, **kwargs: None,
            )

            self.assertTrue(Path(backup_dir).exists())
            self.assertTrue((Path(backup_dir) / "a.txt").exists())
            self.assertTrue((Path(backup_dir) / "sub" / "b.txt").exists())
            self.assertEqual((Path(backup_dir) / "a.txt").read_text(encoding="utf-8"), "hello")
            self.assertEqual((Path(backup_dir) / "sub" / "b.txt").read_text(encoding="utf-8"), "world")


if __name__ == "__main__":
    unittest.main()
