import tempfile

from image_multitool.tools.folders.folder_compare import get_files_in_folder


def test_get_files_in_folder_handles_file_path():
    with tempfile.NamedTemporaryFile() as tmp:
        assert get_files_in_folder(tmp.name, False) is None
