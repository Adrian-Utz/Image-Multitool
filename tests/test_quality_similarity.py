import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import tkinter.filedialog as _filedialog
import image_multitool.tools.images.image_quality_grader as _grader_dialog
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent / "Image-Multitool-EXE"))
import image_multitool.gui.main_window as gui
import image_multitool.tools.images.image_quality_grader as grader


@pytest.mark.parametrize(
    "score, similarity_grade",
    [(1.0, "A"), (0.95, "A"), (0.9499, "B"), (0.85, "B"),
     (0.8499, "C"), (0.70, "C"), (0.6999, "D"), (0.5, "D"),
     (0.4999, "E"), (0.25, "E"), (0.2499, "F"), (-0.1, "F")],
)
def test_similarity_boundaries_and_grade_combination(tmp_path, score, similarity_grade):
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "gray").save(image)
    original = grader.QualityReport(str(image), 600, "Excellent", 100, "Good Exposure",
                                    None, "N/A", "A (Professional / Crisp)")
    evaluator = SimpleNamespace(compute=lambda gray: (score,))
    result = grader.add_similarity_grade(original, np.zeros((20, 20), dtype=np.uint8), evaluator)
    assert result.similarity_grade == similarity_grade
    assert result.grade[0] == similarity_grade
    assert result.quality_grade == original.grade
    assert original.similarity is None


def test_similarity_cannot_raise_quality_grade(tmp_path):
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "gray").save(image)
    original = grader.QualityReport(str(image), 1, "Blurry / Poor", 100, "Good Exposure",
                                    None, "N/A", "D (Flawed / Hard to see)")
    result = grader.add_similarity_grade(original, np.zeros((20, 20), dtype=np.uint8),
                                         SimpleNamespace(compute=lambda _: (1.0,)))
    assert result.grade == original.grade
    assert result.similarity_grade == "A"


def test_real_ssim_and_combined_grade_controls_separation(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    rng = np.random.default_rng(42)
    data = rng.integers(30, 226, (64, 64), dtype=np.uint8)
    base = source / "a-base.png"
    Image.fromarray(data).save(base)
    Image.fromarray(data).save(source / "identical.png")
    Image.fromarray(255 - data).save(source / "different.png")
    Image.new("RGB", (20, 20), "gray").save(source / "wrong-size.png")
    logs = []
    reports = grader.grade_folder(source, reference_path=base, use_similarity=True,
                                  separation="move", logger=logs.append)
    by_name = {Path(report.path).name: report for report in reports}
    assert set(by_name) == {"a-base.png", "identical.png", "different.png"}
    assert by_name["a-base.png"].similarity == pytest.approx(1.0)
    assert by_name["identical.png"].similarity == pytest.approx(1.0)
    assert by_name["different.png"].similarity_grade == "F"
    assert by_name["different.png"].grade.startswith("F")
    assert (source / "wrong-size.png").exists()
    assert not base.exists()
    output = next(tmp_path.glob("source_grades_*"))
    assert (output / "F" / "different.png").exists()
    assert (output / by_name["a-base.png"].grade[0] / "a-base.png").exists()
    assert any("do not match" in line and "wrong-size.png" in line for line in logs)
    assert any("Base image similarity (SSIM)" in line and "Quality-only grade" in line for line in logs)
    assert logs[-1] == "[INFO] Grade totals: A: 2, B: 0, C: 0, D: 0, E: 0, F: 1"


def test_nonfinite_ssim_is_rejected(tmp_path):
    image = tmp_path / "image.png"
    Image.new("RGB", (20, 20), "gray").save(image)
    report = grader.grade_image(image)
    with pytest.raises(ValueError, match="non-finite"):
        grader.add_similarity_grade(report, np.zeros((20, 20), dtype=np.uint8),
                                    SimpleNamespace(compute=lambda _: (float("nan"),)))


def test_reference_required(tmp_path):
    with pytest.raises(ValueError, match="requires a base image"):
        grader.grade_folder(tmp_path, use_similarity=True)


def test_cli_similarity(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source"
    source.mkdir()
    base = source / "base.png"
    Image.new("RGB", (20, 20), "gray").save(base)
    answers = iter([str(source), "n", "both", "n", "y", str(base), "y", "none"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    grader.run_image_quality_grader()
    assert "Base image similarity (SSIM): 1.0000 -> A" in capsys.readouterr().out


@pytest.mark.parametrize("enabled", [True, False])
def test_gui_similarity_toggle(tmp_path, monkeypatch, enabled):
    monkeypatch.setattr(_filedialog, "askdirectory", lambda **_: str(tmp_path))
    monkeypatch.setattr(_filedialog, "askopenfilename", lambda **_: str(tmp_path / "base.png"))
    answers = iter([False, False, True, enabled])
    tasks = []
    fake = SimpleNamespace(
        ask_yes_no=lambda *args, **kwargs: next(answers),
        choose_option=lambda title, *args, **kwargs: "both" if title == "Grading criteria" else "none",
        log=lambda _: None,
        run_in_thread=lambda func, **kwargs: tasks.append((func, kwargs)),
    )
    _grader_dialog.run_dialog(fake)
    assert tasks[0][1]["use_similarity"] is enabled
