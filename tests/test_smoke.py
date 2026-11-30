import os
import shutil
import sys
from pathlib import Path

import image_multitool.tools.files.count_files_by_extension as cfe
import image_multitool.tools.files.list_files_by_extension as lfe
import image_multitool.tools.files.search_files as sf
import image_multitool.tools.folders.folder_compare as fc

ROOT = Path("smoke_test_dir")
ROOT2 = Path("smoke_test_dir2")

# Clean up previous runs
if ROOT.exists():
    shutil.rmtree(ROOT)
if ROOT2.exists():
    shutil.rmtree(ROOT2)

# Create structure
ROOT.mkdir()
(ROOT / "sub").mkdir()
(ROOT / "a.txt").write_text("hello")
(ROOT / "b.jpg").write_text("jpgdata")
(ROOT / "sub" / "c.txt").write_text("subfile")

# Second folder for comparison
ROOT2.mkdir()
(ROOT2 / "b.jpg").write_text("jpgdata")

print("--- Running count_files_by_extension (include subfolders) ---")
cfe.count_files_by_extension(str(ROOT), True, logger=print)

print("--- Running list_files_by_extension_gui for txt and jpg ---")
lfe.list_files_by_extension_gui(str(ROOT), ("txt","jpg"), True, save_txt=True, txt_file=str(ROOT/"file_list.txt"), logger=print)

print("--- Running search_files_gui for term 'a' ---")
sf.search_files_gui(str(ROOT), ["a"], include_subfolders=True, copy=False, parent_dest='.', logger=print)

print("--- Running folder_compare between ROOT and ROOT2 ---")
fc.run_folder_compare_gui(str(ROOT), str(ROOT2), ignore_extensions=False, save=True, output_file=str(ROOT/"missing.txt"), logger=print)

print("--- Smoke test completed ---")
