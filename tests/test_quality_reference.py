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


def report(path, sharpness, brightness, brisque=None):
    return grader.QualityReport(str(path), sharpness, "Acceptable", brightness,
                                "Good Exposure", brisque, "N/A", "B (Good / Usable)")


def test_comparison_format_and_default_behavior():
    base = report("base", 100, 100, 30)
    sample = report("sample", 150, 70, 40)
    plain = grader.format_report(sample)
    compared = grader.format_report(sample, reference=base)
    assert "Differences" not in plain
    assert "Sharpness variance: +50.00" in compared
    assert "Mean brightness: -30.00" in compared
    assert "BRISQUE: +10.00" in compared
    assert f"RECOMMENDED GRADE: {sample.grade}" in plain
    assert f"RECOMMENDED GRADE: {sample.grade}" in compared
    assert "  BRISQUE:" not in grader.format_report(report("x", 1, 2), reference=base)


def test_reference_differences_with_real_images(tmp_path):
    folder = tmp_path / "source"
    folder.mkdir()
    base = tmp_path / "base.png"
    image = folder / "image.png"
    Image.new("RGB", (20, 20), (100, 100, 100)).save(base)
    Image.new("RGB", (20, 20), (150, 150, 150)).save(image)
    logs = []
    original = grader.grade_folder(folder, logger=lambda _: None)
    compared = grader.grade_folder(folder, reference_path=base, logger=logs.append)
    assert compared == original
    assert any("Mean brightness: +50.00" in line for line in logs)
    assert any("Sharpness variance: +0.00" in line for line in logs)
    assert not any("  BRISQUE:" in line for line in logs)


def test_brisque_reference_uses_same_evaluator(tmp_path, monkeypatch):
    folder = tmp_path / "source"
    folder.mkdir()
    image = folder / "image.png"
    base = tmp_path / "base.png"
    for path in (base, image):
        Image.new("RGB", (20, 20), "gray").save(path)
    scores = iter([20.0, 35.0])
    evaluator = SimpleNamespace(compute=lambda _: (next(scores), 0, 0, 0))
    monkeypatch.setattr(grader, "create_brisque", lambda *_: evaluator)
    logs = []
    grader.grade_folder(folder, reference_path=base, logger=logs.append)
    assert any("BRISQUE: +15.00" in line for line in logs)


@pytest.mark.parametrize("separation", [None, "copy", "move"])
def test_base_in_batch_is_included_and_can_move(tmp_path, separation):
    folder = tmp_path / "source"
    folder.mkdir()
    base = folder / "a.png"
    Image.new("RGB", (20, 20), "gray").save(base)
    Image.new("RGB", (20, 20), "white").save(folder / "b.png")
    logs = []
    reports = grader.grade_folder(folder, reference_path=base, separation=separation, logger=logs.append)
    assert len(reports) == 2
    assert any("a.png" in line and "Mean brightness: +0.00" in line for line in logs)
    assert any("b.png" in line and "Differences from base" in line for line in logs)
    if separation:
        output = next(tmp_path.glob("source_grades_*"))
        assert (output / "F" / "a.png").exists()
    assert base.exists() == (separation != "move")


def test_bad_base_stops_before_batch_or_output(tmp_path):
    folder = tmp_path / "source"
    folder.mkdir()
    image = folder / "image.png"
    Image.new("RGB", (20, 20), "gray").save(image)
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"bad")
    with pytest.raises(RuntimeError, match="Could not grade base image"):
        grader.grade_folder(folder, reference_path=bad, separation="move")
    assert image.exists()
    assert not list(tmp_path.glob("source_grades_*"))
    with pytest.raises(RuntimeError, match="Could not grade base image"):
        grader.grade_folder(folder, reference_path=tmp_path / "missing.png")


@pytest.mark.parametrize("enabled", [True, False])
def test_cli_reference_toggle(tmp_path, monkeypatch, capsys, enabled):
    folder = tmp_path / "source"
    folder.mkdir()
    Image.new("RGB", (20, 20), "gray").save(folder / "image.png")
    base = tmp_path / "base.png"
    Image.new("RGB", (20, 20), "white").save(base)
    inputs = [str(folder), "n", "both", "n", "y" if enabled else "n"]
    if enabled:
        inputs.append(str(base))
        inputs.append("n")
    inputs.append("none")
    responses = iter(inputs)
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    grader.run_image_quality_grader()
    assert ("Differences from base image" in capsys.readouterr().out) == enabled


@pytest.mark.parametrize("enabled", [True, False])
def test_gui_reference_toggle(tmp_path, monkeypatch, enabled):
    monkeypatch.setattr(_filedialog, "askdirectory", lambda **_: str(tmp_path))
    monkeypatch.setattr(_filedialog, "askopenfilename", lambda **_: str(tmp_path / "base.png"))
    answers = iter([False, False, enabled, False])
    tasks = []
    fake = SimpleNamespace(
        ask_yes_no=lambda *args, **kwargs: next(answers),
        choose_option=lambda title, *args, **kwargs: "both" if title == "Grading criteria" else "none",
        log=lambda _: None,
        run_in_thread=lambda func, **kwargs: tasks.append((func, kwargs)),
    )
    _grader_dialog.run_dialog(fake)
    assert tasks[0][1]["reference_path"] == (str(tmp_path / "base.png") if enabled else None)


def test_gui_cancel_reference_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(_filedialog, "askdirectory", lambda **_: str(tmp_path))
    monkeypatch.setattr(_filedialog, "askopenfilename", lambda **_: "")
    answers = iter([False, False, True])
    tasks = []
    fake = SimpleNamespace(
        ask_yes_no=lambda *args, **kwargs: next(answers),
        choose_option=lambda *args, **kwargs: "both",
        run_in_thread=lambda *args, **kwargs: tasks.append(args),
    )
    _grader_dialog.run_dialog(fake)
    assert not tasks
