import sys
import threading
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent / "Image-Multitool-EXE"))
import image_multitool.tools.images.image_quality_grader as grader


def test_summary_counts_successful_grades_even_when_separation_fails(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("a.png", "b.png", "c.png", "d.png", "bad.png"):
        (source / name).write_bytes(b"placeholder")

    def fake_grade(path, evaluator, grading_mode="both"):
        letter = Path(path).stem.upper()
        if letter == "BAD":
            raise ValueError("unreadable")
        return grader.QualityReport(path, 1, "label", 1, "label", None, "N/A", f"{letter} (grade)")

    def fail_copy(path, destination, mode):
        raise OSError("copy failed")

    monkeypatch.setattr(grader, "grade_image", fake_grade)
    monkeypatch.setattr(grader, "separate_image", fail_copy)
    logs = []
    reports = grader.grade_folder(source, separation="copy", logger=logs.append)
    assert len(reports) == 4
    assert logs[-1] == "[INFO] Grade totals: A: 1, B: 1, C: 1, D: 1, E: 0, F: 0"
    assert any("1 failed" in line for line in logs)
    assert any("4 separation(s) failed" in line for line in logs)


def test_cancelled_batch_summarizes_completed_images(tmp_path):
    for name in ("a.png", "b.png"):
        Image.new("RGB", (20, 20), "gray").save(tmp_path / name)
    event = threading.Event()
    logs = []
    reports = grader.grade_folder(tmp_path, logger=logs.append, cancel_event=event,
                                  progress_callback=lambda _: event.set())
    assert len(reports) == 1
    assert logs[-1] == "[INFO] Grade totals: A: 0, B: 0, C: 0, D: 0, E: 0, F: 1"


@pytest.mark.parametrize("cancelled", [True, False])
def test_no_graded_images_shows_zero_counts(tmp_path, cancelled):
    event = threading.Event()
    if cancelled:
        event.set()
    logs = []
    assert grader.grade_folder(tmp_path, cancel_event=event, logger=logs.append) == []
    assert logs[-1] == "[INFO] Grade totals: A: 0, B: 0, C: 0, D: 0, E: 0, F: 0"


def test_reference_is_not_counted_unless_it_is_in_batch(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    base = tmp_path / "reference.png"
    Image.new("RGB", (20, 20), "gray").save(base)
    Image.new("RGB", (20, 20), "white").save(source / "image.png")
    logs = []
    grader.grade_folder(source, reference_path=base, logger=logs.append)
    assert logs[-1] == "[INFO] Grade totals: A: 0, B: 0, C: 0, D: 0, E: 0, F: 1"
