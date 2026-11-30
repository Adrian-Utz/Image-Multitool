import os

from PIL import Image

from image_multitool.tools.images.image_optimization import apply_quantization, optimize_folder, optimize_image


def test_optimize_folder_creates_copy_without_overwriting_original(tmp_path):
    source_dir = tmp_path / "source_images"
    source_dir.mkdir()
    source = source_dir / "sample.png"

    img = Image.new("RGBA", (200, 200), (255, 0, 0, 255))
    for x in range(0, 200, 20):
        for y in range(0, 200, 20):
            color = (
                (x * 3) % 256,
                (y * 2) % 256,
                (x + y) % 256,
                255,
            )
            for px in range(x, min(x + 20, 200)):
                for py in range(y, min(y + 20, 200)):
                    img.putpixel((px, py), color)

    img.save(source)
    original_size = img.size
    original_extension = source.suffix.lower()
    original_bytes = os.path.getsize(source)

    results = optimize_folder(str(source_dir), max_colors=16, method="median_cut", preserve_alpha=True)

    assert len(results) == 1
    out_path = results[0]
    assert out_path != str(source)
    assert source.exists()
    assert os.path.exists(out_path)
    assert os.path.splitext(out_path)[1].lower() == original_extension

    with Image.open(source) as original_img:
        assert original_img.size == original_size

    with Image.open(out_path) as optimized_img:
        assert optimized_img.size == original_size

    assert os.path.getsize(source) == original_bytes
    assert os.path.getsize(out_path) > 0


def test_optimize_jpeg_converts_palette_output_to_rgb(tmp_path):
    source = tmp_path / "source.jpg"
    output = tmp_path / "optimized.jpg"
    Image.new("RGB", (32, 32), (245, 80, 30)).save(source, quality=95)

    result = optimize_image(source, output, max_colors=4, method="median_cut")

    assert os.fspath(result) == os.fspath(output)
    with Image.open(output) as optimized:
        assert optimized.format == "JPEG"
        assert optimized.mode == "RGB"
        assert optimized.size == (32, 32)


def test_optimize_jpeg_applies_chroma_subsampling(tmp_path):
    from PIL.JpegImagePlugin import get_sampling

    source = tmp_path / "source.jpg"
    output = tmp_path / "optimized.jpg"
    Image.new("RGB", (32, 32), (245, 80, 30)).save(source, quality=95)

    optimize_image(source, output, max_colors=4, method="median_cut", chroma_subsampling="4:4:4")

    with Image.open(output) as optimized:
        assert get_sampling(optimized) == 0


def test_optimizer_does_not_increase_file_size(tmp_path):
    source = tmp_path / "small.png"
    output = tmp_path / "optimized.png"
    img = Image.new("RGB", (64, 64))
    img.putdata([((x * 7) % 256, (y * 11) % 256, (x + y) % 256) for y in range(64) for x in range(64)])
    # Save with the same optimize/compress_level settings the optimizer uses,
    # so a re-encode of unchanged pixel data ties rather than shrinks.
    img.save(source, optimize=True, compress_level=9)
    original_bytes = source.read_bytes()

    result = optimize_image(source, output, method="none")

    assert os.fspath(result) == os.fspath(output)
    assert output.read_bytes() == original_bytes


def test_falls_back_to_metadata_stripped_original_when_quantization_does_not_help(tmp_path, monkeypatch):
    source = tmp_path / "source.png"
    output = tmp_path / "optimized.png"
    Image.new("RGB", (16, 16), (10, 20, 30)).save(source)

    # Control the size comparisons directly so the middle tier is exercised
    # regardless of what real compression happens to produce on this machine.
    sizes = iter([1000, 1200, 500, 500])
    monkeypatch.setattr("image_multitool.tools.images.image_optimization.os.path.getsize", lambda _path: next(sizes))

    logged = []
    result = optimize_image(source, output, method="median_cut", logger=logged.append)

    assert os.fspath(result) == os.fspath(output)
    assert output.exists()
    assert any("Stripped metadata" in message for message in logged)
