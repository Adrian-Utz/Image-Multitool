import sys
import threading
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
import tkinter.filedialog as _filedialog
import image_multitool.tools.images.image_quality_grader as _grader_dialog
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent / "Image-Multitool-EXE"))
import image_multitool.gui.main_window as gui
import image_multitool.tools.images.image_quality_grader as grader


@pytest.mark.parametrize("mode", ["copy", "move"])
def test_separation_preserves_tree_and_grade(tmp_path, monkeypatch, mode):
    source = tmp_path / "source"
    (source / "sub").mkdir(parents=True)
    for path in (source / "same.png", source / "sub" / "same.png", source / "bad.png"):
        path.write_bytes(b"bad" if path.name == "bad.png" else b"image")

    def fake_grade(path, evaluator, grading_mode="both"):
        if path.endswith("bad.png"):
            raise ValueError("unreadable")
        grade = "A (Professional / Crisp)" if Path(path).parent == source else "D (Flawed / Hard to see)"
        return grader.QualityReport(path, 123, "Acceptable", 123, "Good Exposure", None, "N/A", grade)

    monkeypatch.setattr(grader, "grade_image", fake_grade)
    logs, progress = [], []
    reports = grader.grade_folder(source, True, separation=mode, logger=logs.append, progress_callback=progress.append)
    output = next(tmp_path.glob("source_grades_*"))
    assert (output / "A" / "same.png").read_bytes() == b"image"
    assert (output / "D" / "sub" / "same.png").read_bytes() == b"image"
    assert (source / "same.png").exists() == (mode == "copy")
    assert (source / "sub" / "same.png").exists() == (mode == "copy")
    assert (source / "bad.png").exists()
    assert len(reports) == 2
    assert progress[-1] == 100
    assert any("1 failed" in line for line in logs)
    assert any(str(output) in line for line in logs)


def test_multiple_runs_and_default_do_not_overwrite(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    image = source / "photo.png"
    Image.new("RGB", (16, 16), "gray").save(image)
    grader.grade_folder(source, logger=lambda _: None)
    assert list(tmp_path.glob("source_grades_*")) == []
    for _ in range(2):
        grader.grade_folder(source, separation="copy", logger=lambda _: None)
    outputs = list(tmp_path.glob("source_grades_*"))
    assert len(outputs) == 2
    assert all((output / "F" / "photo.png").read_bytes() == image.read_bytes() for output in outputs)


@pytest.mark.parametrize("letter", ["A", "B", "C", "D", "E", "F"])
def test_each_grade_goes_to_its_matching_folder(tmp_path, monkeypatch, letter):
    source = tmp_path / "source"
    source.mkdir()
    image = source / "photo.png"
    image.write_bytes(b"image")
    report = grader.QualityReport(str(image), 123, "Acceptable", 123, "Good Exposure",
                                  None, "N/A", f"{letter} (Example)")
    monkeypatch.setattr(grader, "grade_image", lambda path, evaluator, grading_mode="both": report)
    grader.grade_folder(source, separation="copy", logger=lambda _: None)
    assert (next(tmp_path.glob("source_grades_*")) / letter / "photo.png").read_bytes() == b"image"


def test_move_preserves_modification_time(tmp_path):
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.write_bytes(b"image")
    os.utime(source, (946684800, 946684800))
    grader.separate_image(source, destination, "move")
    assert not source.exists()
    assert destination.read_bytes() == b"image"
    assert destination.stat().st_mtime == 946684800


def test_copy_errors_do_not_remove_source_or_overwrite(tmp_path, monkeypatch):
    src, dst = tmp_path / "source", tmp_path / "dest"
    src.write_bytes(b"original")
    dst.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        grader.separate_image(src, dst, "move")
    assert src.read_bytes() == b"original"
    assert dst.read_bytes() == b"existing"
    dst.unlink()

    def fail_copy(source, destination):
        destination.write(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(grader.shutil, "copyfileobj", fail_copy)
    with pytest.raises(OSError, match="disk full"):
        grader.separate_image(src, dst, "move")
    assert src.read_bytes() == b"original"
    assert not dst.exists()


def test_move_removal_failure_keeps_copy_and_logs(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    image = source / "photo.png"
    Image.new("RGB", (16, 16), "gray").save(image)
    remove = grader.os.remove

    def fail_remove(path):
        if Path(path) == image:
            raise PermissionError("locked")
        return remove(path)

    monkeypatch.setattr(grader.os, "remove", fail_remove)
    logs = []
    reports = grader.grade_folder(source, separation="move", logger=logs.append)
    output = next(tmp_path.glob("source_grades_*"))
    assert (output / "F" / "photo.png").read_bytes() == image.read_bytes()
    assert len(reports) == 1
    assert any("could not remove original" in line for line in logs)
    assert any("1 separation(s) failed" in line for line in logs)


def test_copy_failure_is_logged_and_other_images_continue(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("a.png", "b.png"):
        Image.new("RGB", (16, 16), "gray").save(source / name)
    separate = grader.separate_image

    def fail_one(path, destination, mode):
        if Path(path).name == "a.png":
            raise OSError("permission denied")
        separate(path, destination, mode)

    monkeypatch.setattr(grader, "separate_image", fail_one)
    logs = []
    reports = grader.grade_folder(source, separation="copy", logger=logs.append)
    output = next(tmp_path.glob("source_grades_*"))
    assert len(reports) == 2
    assert (source / "a.png").exists()
    assert (output / "F" / "b.png").exists()
    assert any("[ERROR]" in line and "a.png" in line for line in logs)
    assert any("1 separation(s) failed" in line for line in logs)


def test_cancellation_leaves_unprocessed_files(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("a.png", "b.png"):
        Image.new("RGB", (16, 16), "gray").save(source / name)
    event = threading.Event()
    logs = []
    reports = grader.grade_folder(source, separation="move", logger=logs.append,
                                  cancel_event=event, progress_callback=lambda _: event.set())
    assert len(reports) == 1
    assert not (source / "a.png").exists()
    assert (source / "b.png").exists()
    assert any("cancelled after 1 of 2" in line for line in logs)


@pytest.mark.parametrize("mode", ["copy", "move"])
def test_cli_choice_and_invalid_retry(tmp_path, monkeypatch, capsys, mode):
    source = tmp_path / "source"
    source.mkdir()
    Image.new("RGB", (16, 16), "gray").save(source / "photo.png")
    answers = iter([str(source), "n", "both", "n", "n", "invalid", mode])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    grader.run_image_quality_grader()
    assert (next(tmp_path.glob("source_grades_*")) / "F" / "photo.png").exists()
    assert (source / "photo.png").exists() == (mode == "copy")
    assert "Choose none, copy, or move" in capsys.readouterr().out


@pytest.mark.parametrize("choice,expected", [("none", None), ("copy", "copy"), ("move", "move")])
def test_gui_passes_separation_choice(tmp_path, monkeypatch, choice, expected):
    monkeypatch.setattr(_filedialog, "askdirectory", lambda **kwargs: str(tmp_path))
    tasks = []
    fake = SimpleNamespace(
        ask_yes_no=lambda *args, **kwargs: False,
        choose_option=lambda title, *args, **kwargs: "both" if title == "Grading criteria" else choice,
        log=lambda _: None,
        run_in_thread=lambda func, **kwargs: tasks.append((func, kwargs)),
    )
    _grader_dialog.run_dialog(fake)
    assert tasks[0][0] is grader.grade_folder
    assert tasks[0][1]["separation"] == expected


def test_invalid_separation_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="Separation"):
        grader.grade_folder(tmp_path, separation="invalid")
