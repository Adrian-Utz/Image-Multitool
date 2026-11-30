import os
from collections import Counter

import numpy as np
import pytest
from PIL import Image

import image_multitool.tools.images.image_quality_grader as grader


@pytest.mark.parametrize("base_in_folder", [False, True])
@pytest.mark.parametrize("separation", [None, "move"])
def test_similarity_decodes_each_image_only_once(tmp_path, monkeypatch, base_in_folder, separation):
    source = tmp_path / "source"
    source.mkdir()
    base = (source if base_in_folder else tmp_path) / "base.png"
    sample = source / "sample.png"
    pixels = np.random.default_rng(42).integers(0, 256, (32, 32, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(base)
    Image.fromarray(pixels).save(sample)

    original_load = grader.load_image
    reads = Counter()

    def count_load(path):
        reads[os.path.normcase(os.path.abspath(path))] += 1
        return original_load(path)

    monkeypatch.setattr(grader, "load_image", count_load)
    reports = grader.grade_folder(source, reference_path=base, use_similarity=True,
                                  separation=separation, logger=lambda _: None)
    assert len(reports) == (2 if base_in_folder else 1)
    assert reads == Counter({
        os.path.normcase(os.path.abspath(base)): 1,
        os.path.normcase(os.path.abspath(sample)): 1,
    })
    assert all(report.similarity == pytest.approx(1.0) for report in reports)
    if base_in_folder and separation == "move":
        assert not base.exists()


def test_similarity_reuses_metric_pixels_when_file_changes(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    base = tmp_path / "base.png"
    sample = source / "sample.png"
    Image.new("RGB", (32, 32), "white").save(base)
    Image.new("RGB", (32, 32), "white").save(sample)
    original_load = grader.load_image

    def load_then_change(path):
        image = original_load(path)
        if os.path.abspath(path) == str(sample):
            Image.new("RGB", (32, 32), "black").save(sample)
        return image

    monkeypatch.setattr(grader, "load_image", load_then_change)
    reports = grader.grade_folder(source, reference_path=base, use_similarity=True,
                                  logger=lambda _: None)
    assert reports[0].brightness == 255
    assert reports[0].similarity == pytest.approx(1.0)


def test_direct_similarity_api_still_loads_image(tmp_path):
    sample = tmp_path / "sample.png"
    Image.new("RGB", (32, 32), "gray").save(sample)
    report = grader.grade_image(sample)
    gray = grader.cv2.cvtColor(grader.load_image(sample), grader.cv2.COLOR_BGR2GRAY)
    result = grader.add_similarity_grade(report, gray, grader.cv2.quality.QualitySSIM_create(gray))
    assert result.similarity == pytest.approx(1.0)


def test_batch_matches_direct_quality_and_similarity(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    rng = np.random.default_rng(42)
    base = tmp_path / "base.png"
    sample = source / "sample.png"
    Image.fromarray(rng.integers(0, 256, (32, 32, 3), dtype=np.uint8)).save(base)
    Image.fromarray(rng.integers(0, 256, (32, 32, 3), dtype=np.uint8)).save(sample)
    reference_gray = grader.cv2.cvtColor(grader.load_image(base), grader.cv2.COLOR_BGR2GRAY)
    expected = grader.add_similarity_grade(
        grader.grade_image(sample), reference_gray, grader.cv2.quality.QualitySSIM_create(reference_gray)
    )
    actual = grader.grade_folder(source, reference_path=base, use_similarity=True,
                                 logger=lambda _: None)[0]
    assert actual == expected
