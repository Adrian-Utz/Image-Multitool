import os
from unittest.mock import patch

import image_multitool.tools.images.image_reformatting as image_reformatting


def test_batch_convert_in_folder_accepts_multiple_input_folders(tmp_path):
    folder_a = tmp_path / "folder_a"
    folder_a.mkdir()
    (folder_a / "image_a.jpg").write_bytes(b"fake-image")

    folder_b = tmp_path / "folder_b"
    folder_b.mkdir()
    (folder_b / "image_b.png").write_bytes(b"fake-image")

    with patch("image_multitool.tools.images.image_reformatting.convert_image") as mock_convert:
        image_reformatting.batch_convert_in_folder(
            [str(folder_a), str(folder_b)],
            ".jpg",
            include=False,
            logger=lambda *args, **kwargs: None,
        )

    assert mock_convert.call_count == 2
    processed_files = {os.path.basename(call.args[0]) for call in mock_convert.call_args_list}
    assert processed_files == {"image_a.jpg", "image_b.png"}


def test_batch_convert_in_folder_passes_transparency_preference(tmp_path):
    source_folder = tmp_path / "source"
    source_folder.mkdir()
    (source_folder / "image.png").write_bytes(b"fake-image")

    with patch("image_multitool.tools.images.image_reformatting.convert_image") as mock_convert:
        image_reformatting.batch_convert_in_folder(
            str(source_folder),
            ".png",
            preserve_transparency=False,
            logger=lambda *args, **kwargs: None,
        )

    assert mock_convert.call_args.kwargs["preserve_transparency"] is False
