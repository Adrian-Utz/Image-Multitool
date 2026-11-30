import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import tkinter.filedialog as _filedialog
import image_multitool.tools.images.image_quality_grader as _grader_dialog
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent / "Image-Multitool-EXE"))
import image_multitool.gui.main_window as gui
import image_multitool.tools.images.image_quality_grader as grader


@pytest.mark.parametrize(
    "mode,sharpness,brightness,score,expected",
    [
        ("sharpness", 501, 0, None, "A"),
        ("sharpness", 500, 255, None, "B"),
        ("sharpness", 101, 0, 60, "C"),
        ("sharpness", 100, 128, None, "D"),
        ("sharpness", 501, 128, 30, "B"),
        ("sharpness", 501, 128, 29, "A"),
        ("brightness", 0, 40, None, "A"),
        ("brightness", 0, 215, None, "A"),
        ("brightness", 1000, 39, None, "B"),
        ("brightness", 1000, 216, None, "B"),
        ("brightness", 0, 128, 30, "B"),
        ("brightness", 0, 128, 29, "A"),
        ("both", 501, 0, None, "F"),
        ("both", 0, 128, None, "F"),
        ("both", 501, 128, None, "A"),
    ],
)
def test_mode_thresholds_and_brisque(tmp_path, monkeypatch, mode, sharpness, brightness, score, expected):
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "gray").save(image)
    monkeypatch.setattr(grader, "calculate_blur_variance", lambda _: sharpness)
    monkeypatch.setattr(grader, "calculate_brightness_score", lambda _: brightness)
    brisque = None if score is None else SimpleNamespace(compute=lambda _: (score,))
    result = grader.grade_image(image, brisque, grading_mode=mode)
    assert result.grade.startswith(expected)
    assert result.grading_mode == mode
    output = grader.format_report(result)
    assert "Grading mode: " + mode in output
    if mode == "sharpness":
        assert "Brightness Score (Mean):" in output and "informational only" in output.splitlines()[3]
    if mode == "brightness":
        assert "Sharpness Score (Variance):" in output and "informational only" in output.splitlines()[2]


@pytest.mark.parametrize("mode", ["both", "sharpness", "brightness"])
def test_batch_reference_separation_totals_and_similarity(tmp_path, monkeypatch, mode):
    source = tmp_path / "source"
    source.mkdir()
    base = tmp_path / "base.png"
    image = source / "image.png"
    Image.new("RGB", (20, 20), "gray").save(base)
    Image.new("RGB", (20, 20), "gray").save(image)
    monkeypatch.setattr(grader, "calculate_blur_variance", lambda _: 600)
    monkeypatch.setattr(grader, "calculate_brightness_score", lambda _: 128)
    monkeypatch.setattr(grader.cv2.quality, "QualitySSIM_create",
                        lambda _: SimpleNamespace(compute=lambda _: (0.65,)))
    logs = []
    reports = grader.grade_folder(source, grading_mode=mode, reference_path=base,
                                  use_similarity=True, separation="copy", logger=logs.append)
    assert len(reports) == 1
    assert reports[0].quality_grade.startswith("A")
    assert reports[0].grade.startswith("D")
    assert reports[0].grading_mode == mode
    assert (next(tmp_path.glob("source_grades_*")) / "D" / "image.png").exists()
    assert logs[-1] == "[INFO] Grade totals: A: 0, B: 0, C: 0, D: 1, E: 0, F: 0"
    assert any("Grading mode: " + mode in line and "base image" in line for line in logs)


def test_invalid_mode_rejected_before_processing(tmp_path):
    with pytest.raises(ValueError, match="Invalid grading mode"):
        grader.grade_folder(tmp_path, grading_mode="invalid")


@pytest.mark.parametrize("mode", ["both", "sharpness", "brightness"])
def test_cli_mode_selection(tmp_path, monkeypatch, capsys, mode):
    Image.new("RGB", (20, 20), "gray").save(tmp_path / "image.png")
    answers = iter([str(tmp_path), "n", "bad", mode, "n", "n", "none"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    grader.run_image_quality_grader()
    output = capsys.readouterr().out
    assert "Choose sharpness, brightness, or both" in output
    assert "Grading mode: " + mode in output


@pytest.mark.parametrize("mode", ["both", "sharpness", "brightness"])
def test_gui_mode_selection(tmp_path, monkeypatch, mode):
    monkeypatch.setattr(_filedialog, "askdirectory", lambda **_: str(tmp_path))
    tasks = []
    fake = SimpleNamespace(
        ask_yes_no=lambda *args, **kwargs: False,
        choose_option=lambda title, *args, **kwargs: mode if title == "Grading criteria" else "none",
        log=lambda _: None,
        run_in_thread=lambda func, **kwargs: tasks.append(kwargs),
    )
    _grader_dialog.run_dialog(fake)
    assert tasks[0]["grading_mode"] == mode
