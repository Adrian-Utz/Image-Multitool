import re

from PIL import Image

import image_multitool.tools.images.image_reformatting as image_reformatting
from image_multitool.core.helpers import parse_dimensions

#Here are some test cases for the parse_dimensions function
#Use pytest to run these tests

def test_parse_dimensions_accepts_common_formats():
    assert parse_dimensions("525x700") == (525, 700)
    assert parse_dimensions("525 x 700") == (525, 700)
    assert parse_dimensions("525px by 700px") == (525, 700)
    assert parse_dimensions("525 px x 700 px") == (525, 700)


def test_parse_dimensions_rejects_invalid_input():
    assert parse_dimensions("not-a-size") is None
    assert parse_dimensions("") is None


def test_convert_image_can_write_svg_from_raster(tmp_path):
    input_path = tmp_path / "input.png"
    output_path = tmp_path / "output.svg"
    Image.new("RGB", (10, 10), color="red").save(input_path)

    image_reformatting.convert_image(str(input_path), str(output_path), ".svg")

    assert output_path.exists()
    svg_text = output_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "data:image/png;base64" in svg_text


def test_convert_image_can_read_svg_input(tmp_path):
    input_path = tmp_path / "input.svg"
    output_path = tmp_path / "output.png"
    input_path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20" fill="green" /></svg>', encoding="utf-8")

    image_reformatting.convert_image(str(input_path), str(output_path), ".png")

    assert output_path.exists()
    with Image.open(output_path) as img:
        assert img.size == (20, 20)


def test_svg_output_uses_compact_format_when_compress_enabled(tmp_path):
    input_path = tmp_path / "input.png"
    output_path = tmp_path / "output.svg"
    Image.new("RGB", (100, 100), color="red").save(input_path)

    image_reformatting.convert_image(str(input_path), str(output_path), ".svg", compress=True)

    svg_text = output_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "\n" not in svg_text


def test_svg_output_respects_resize_and_compression(tmp_path):
    input_path = tmp_path / "input.png"
    output_path = tmp_path / "output.svg"
    Image.new("RGB", (400, 400), color="red").save(input_path)

    image_reformatting.convert_image(
        str(input_path),
        str(output_path),
        ".svg",
        compress=True,
        max_size_kb=1,
    )

    svg_text = output_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert output_path.stat().st_size < 1024


def test_convert_image_applies_dpi_metadata(tmp_path):
    input_path = tmp_path / "input.png"
    output_path = tmp_path / "output.jpg"
    Image.new("RGB", (10, 10), color="blue").save(input_path)

    image_reformatting.convert_image(str(input_path), str(output_path), ".jpg", dpi=300)

    with Image.open(output_path) as img:
        assert img.info.get("dpi") == (300, 300)


def test_convert_image_flattens_transparency_to_white_when_requested(tmp_path):
    input_path = tmp_path / "input.png"
    output_path = tmp_path / "output.png"
    Image.new("RGBA", (2, 2), color=(255, 0, 0, 0)).save(input_path)

    image_reformatting.convert_image(
        str(input_path),
        str(output_path),
        ".png",
        preserve_transparency=False,
    )

    with Image.open(output_path) as img:
        assert img.mode == "RGB"
        assert img.getpixel((0, 0)) == (255, 255, 255)
