import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent / "Image-Multitool-EXE"))
import image_multitool.tools.images.image_quality_grader as grader


@pytest.mark.parametrize("value,grade", [
    (501, "A"), (500, "B"), (251, "B"), (250, "C"), (101, "C"),
    (100, "D"), (51, "D"), (50, "E"), (21, "E"), (20, "F"), (0, "F"),
])
def test_sharpness_boundaries(value, grade):
    assert grader.sharpness_grade(value) == grade


@pytest.mark.parametrize("value,grade", [
    (0, "F"), (4.99, "F"), (5, "E"), (9.99, "E"), (10, "D"), (19.99, "D"),
    (20, "C"), (29.99, "C"), (30, "B"), (39.99, "B"), (40, "A"),
    (215, "A"), (215.01, "B"), (225, "B"), (225.01, "C"), (235, "C"),
    (235.01, "D"), (245, "D"), (245.01, "E"), (250, "E"), (250.01, "F"),
    (255, "F"),
])
def test_brightness_boundaries(value, grade):
    assert grader.brightness_grade(value) == grade


@pytest.mark.parametrize("mode,sharpness,brightness,grade", [
    ("both", 501, 4, "F"),
    ("both", 21, 128, "E"),
    ("both", 300, 20, "C"),
    ("sharpness", 251, 0, "B"),
    ("brightness", 0, 5, "E"),
])
def test_combined_grade_uses_worst_selected_metric(tmp_path, monkeypatch, mode, sharpness, brightness, grade):
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "gray").save(image)
    monkeypatch.setattr(grader, "calculate_blur_variance", lambda _: sharpness)
    monkeypatch.setattr(grader, "calculate_brightness_score", lambda _: brightness)
    assert grader.grade_image(image, grading_mode=mode).grade.startswith(grade)


def test_summary_all_six_grades():
    reports = [
        grader.QualityReport("", 0, "", 0, "", None, "", f"{letter} (test)")
        for letter in grader.GRADES
    ]
    logs = []
    grader.log_grade_summary(reports, logs.append)
    assert logs == ["[INFO] Grade totals: A: 1, B: 1, C: 1, D: 1, E: 1, F: 1"]


def test_batch_populates_each_grade_folder_and_total(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    sharpness_values = [600, 300, 150, 75, 30, 10]
    for index in range(6):
        Image.new("RGB", (20, 20), (index, index, index)).save(source / f"{index}.png")
    monkeypatch.setattr(grader, "calculate_blur_variance", lambda image: sharpness_values[int(image[0, 0])])
    logs = []
    reports = grader.grade_folder(source, grading_mode="sharpness", separation="copy", logger=logs.append)
    output = next(tmp_path.glob("source_grades_*"))
    assert [report.grade[0] for report in reports] == list(grader.GRADES)
    for index, letter in enumerate(grader.GRADES):
        assert (output / letter / f"{index}.png").read_bytes() == (source / f"{index}.png").read_bytes()
    assert logs[-1] == "[INFO] Grade totals: A: 1, B: 1, C: 1, D: 1, E: 1, F: 1"
