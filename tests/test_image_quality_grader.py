import threading
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
import tkinter.filedialog as _filedialog
import image_multitool.tools.images.image_quality_grader as _grader_dialog
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent / "Image-Multitool-EXE"))

import image_multitool.gui.main_window as gui
import image_multitool.tools.images.image_quality_grader as grader
import image_multitool.cli as multitool


@pytest.mark.parametrize(
    "sharpness,brightness,score,sharp_label,exposure,distortion,grade",
    [
        (501, 40, None, "Excellent", "Good Exposure", "N/A", "A"),
        (500, 215, 29, "Acceptable", "Good Exposure", "High Quality", "B"),
        (101, 100, 30, "Acceptable", "Good Exposure", "Moderate Distortions", "C"),
        (501, 100, 60, "Excellent", "Good Exposure", "Poor Quality", "B"),
        (100, 100, None, "Blurry / Poor", "Good Exposure", "N/A", "D"),
        (501, 39, None, "Excellent", "Underexposed", "N/A", "B"),
        (501, 216, None, "Excellent", "Overexposed", "N/A", "B"),
    ],
)
def test_grading_thresholds(tmp_path, monkeypatch, sharpness, brightness, score,
                            sharp_label, exposure, distortion, grade):
    path = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "gray").save(path)
    monkeypatch.setattr(grader, "calculate_blur_variance", lambda image: sharpness)
    monkeypatch.setattr(grader, "calculate_brightness_score", lambda image: brightness)
    evaluator = None if score is None else SimpleNamespace(compute=lambda image: (score, 0, 0, 0))
    report = grader.grade_image(path, evaluator)
    assert report.sharpness_label == sharp_label
    assert report.exposure_label.startswith(exposure)
    assert report.distortion_label.startswith(distortion)
    assert report.grade.startswith(grade)
    assert report.brisque == score


def test_folder_reports_errors_unicode_paths_and_progress(tmp_path):
    folder = tmp_path / "images"
    folder.mkdir()
    sub = folder / "sub"
    sub.mkdir()
    image = folder / "café.png"
    Image.new("RGB", (16, 16), (128, 128, 128)).save(image)
    original = image.read_bytes()
    Image.new("RGB", (16, 16), "white").save(sub / "nested.JPG")
    (folder / "bad.png").write_bytes(b"not an image")
    (folder / "ignored.txt").write_text("not an image")
    logs, progress = [], []
    reports = grader.grade_folder(folder, True, logger=logs.append, progress_callback=progress.append)
    assert len(reports) == 2
    assert image.read_bytes() == original
    assert progress == [33, 66, 100]
    assert any("bad.png" in line and "[ERROR]" in line for line in logs)
    assert any("café.png" in line and "RECOMMENDED GRADE" in line for line in logs)
    assert any("2 image(s); 1 failed" in line for line in logs)
    assert len(grader.grade_folder(folder, logger=lambda _: None)) == 1


def test_empty_folder_invalid_folder_and_model_errors(tmp_path):
    logs = []
    assert grader.grade_folder(tmp_path, logger=logs.append) == []
    assert any("No supported" in line for line in logs)
    with pytest.raises(NotADirectoryError):
        grader.grade_folder(tmp_path / "missing")
    with pytest.raises(ValueError, match="both"):
        grader.create_brisque("model.yml", None)
    with pytest.raises(FileNotFoundError):
        grader.create_brisque(tmp_path / "missing.yml", tmp_path / "range.yml")


def test_cancel_between_images(tmp_path):
    for name in ("a.png", "b.png"):
        Image.new("RGB", (16, 16), "gray").save(tmp_path / name)
    event = threading.Event()
    logs, progress = [], []

    def update(value):
        progress.append(value)
        event.set()

    reports = grader.grade_folder(tmp_path, logger=logs.append, progress_callback=update, cancel_event=event)
    assert len(reports) == 1
    assert progress == [50]
    assert any("cancelled after 1 of 2" in line for line in logs)


def test_brisque_uses_real_opencv_scalar(tmp_path):
    rng = np.random.default_rng(42)
    svm = cv2.ml.SVM_create()
    svm.setType(cv2.ml.SVM_EPS_SVR)
    svm.setKernel(cv2.ml.SVM_LINEAR)
    svm.setP(0.1)
    features = rng.random((20, 36), dtype=np.float32)
    labels = rng.random((20, 1), dtype=np.float32)
    assert svm.train(features, cv2.ml.ROW_SAMPLE, labels)
    model = str(tmp_path / "model.yml")
    ranges = str(tmp_path / "range.yml")
    svm.save(model)
    storage = cv2.FileStorage(ranges, cv2.FILE_STORAGE_WRITE)
    storage.write("range", np.array([[0] * 36, [1] * 36], dtype=np.float32))
    storage.release()
    image = tmp_path / "sample.png"
    assert cv2.imwrite(str(image), rng.integers(0, 256, (128, 128, 3), dtype=np.uint8))
    report = grader.grade_image(image, grader.create_brisque(model, ranges))
    assert report.brisque is not None
    assert np.isfinite(report.brisque)


def test_cli_menu_runs_grader(monkeypatch, tmp_path, capsys):
    Image.new("RGB", (16, 16), "gray").save(tmp_path / "sample.png")
    answers = iter(["6", str(tmp_path), "n", "both", "n", "n", "", "", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    multitool.main_menu()
    output = capsys.readouterr().out
    assert "sample.png" in output
    assert "RECOMMENDED GRADE" in output


def test_gui_queues_folder_and_optional_brisque(monkeypatch, tmp_path):
    paths = iter(["model.yml", "range.yml"])
    monkeypatch.setattr(_filedialog, "askdirectory", lambda **kwargs: str(tmp_path))
    monkeypatch.setattr(_filedialog, "askopenfilename", lambda **kwargs: next(paths))
    choices = iter([True, True, False])
    queued, logs = [], []
    fake = SimpleNamespace(
        ask_yes_no=lambda *args, **kwargs: next(choices),
        choose_option=lambda title, *args, **kwargs: "both" if title == "Grading criteria" else "none",
        log=logs.append,
        run_in_thread=lambda func, **kwargs: queued.append((func, kwargs)),
    )
    _grader_dialog.run_dialog(fake)
    func, options = queued[0]
    assert func is grader.grade_folder
    assert options["input_folder"] == str(tmp_path)
    assert options["include_subfolders"] is True
    assert options["model_path"] == "model.yml"
    assert options["range_path"] == "range.yml"
    assert options["logger"] == fake.log
