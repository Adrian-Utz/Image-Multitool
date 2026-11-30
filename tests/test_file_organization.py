import threading

from image_multitool.tools.folders import file_organization
from image_multitool.tools.registry import TOOLS
from image_multitool.workflows.models import prepare_workflow_tasks


def test_organize_top_level_and_unknown_extensions(tmp_path):
    (tmp_path / "photo.JPG").write_text("image")
    (tmp_path / "notes.txt").write_text("text")
    (tmp_path / "mystery.xyz").write_text("other")
    (tmp_path / "README").write_text("no extension")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "nested.txt").write_text("nested")
    progress = []

    file_organization.organize_files(tmp_path, progress_callback=progress.append)

    assert (tmp_path / "Images" / "jpg" / "photo.JPG").read_text() == "image"
    assert (tmp_path / "Text File" / "txt" / "notes.txt").read_text() == "text"
    assert (tmp_path / "Other" / "xyz" / "mystery.xyz").read_text() == "other"
    assert (tmp_path / "Other" / "No extension" / "README").read_text() == "no extension"
    assert (sub / "nested.txt").exists()
    assert progress[-1] == 100


def test_recursive_collisions_and_repeat_runs(tmp_path):
    target = tmp_path / "Images" / "jpg"
    target.mkdir(parents=True)
    (target / "photo.jpg").write_text("existing")
    (tmp_path / "photo.jpg").write_text("root")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "photo.jpg").write_text("nested")
    logs = []

    file_organization.organize_files(tmp_path, True, logger=logs.append)
    assert (target / "photo.jpg").read_text() == "existing"
    assert (target / "photo (1).jpg").read_text() == "root"
    assert (target / "photo (2).jpg").read_text() == "nested"
    file_organization.organize_files(tmp_path, True, logger=logs.append)
    assert len(list(target.iterdir())) == 3
    assert logs[-1] == "[INFO] Moved 0 of 0 files."


def test_cancel_invalid_folder_and_copy_error(tmp_path, monkeypatch):
    logs = []
    file_organization.organize_files(tmp_path / "missing", logger=logs.append)
    assert "[ERROR]" in logs[-1]
    source = tmp_path / "a.txt"
    source.write_text("original")
    cancelled = threading.Event()
    cancelled.set()
    file_organization.organize_files(tmp_path, logger=logs.append, cancel_event=cancelled)
    assert source.exists()
    assert "cancelled" in logs[-1]

    def fail_copy(*args):
        raise OSError("copy failed")

    monkeypatch.setattr(file_organization.shutil, "copyfileobj", fail_copy)
    file_organization.organize_files(tmp_path, logger=logs.append)
    assert source.read_text() == "original"
    assert not (tmp_path / "Text File" / "txt" / "a.txt").exists()
    assert any("copy failed" in line for line in logs)


def test_cancel_after_first_file_leaves_remaining_files(tmp_path):
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("b")
    cancelled = threading.Event()
    logs = []

    file_organization.organize_files(
        tmp_path, logger=logs.append, cancel_event=cancelled,
        progress_callback=lambda _: cancelled.set(),
    )

    assert (tmp_path / "Text File" / "txt" / "a.txt").exists()
    assert (tmp_path / "b.txt").exists()
    assert "cancelled after moving 1" in logs[-1]


def test_gui_registration_and_confirmation(tmp_path, monkeypatch):
    from image_multitool.core import helpers

    class App:
        def __init__(self):
            self.answers = iter([True, True])
            self.queued = []

        def ask_yes_no(self, *args):
            return next(self.answers)

        def log(self, message):
            pass

        def run_in_thread(self, func, **kwargs):
            self.queued.append((func, kwargs))

    monkeypatch.setattr(helpers, "select_folder", lambda title: str(tmp_path))
    app = App()
    tool = next(tool for tool in TOOLS if tool.module.endswith(".file_organization"))
    tool.launch(app)
    assert app.queued[0][0] is file_organization.organize_files
    assert app.queued[0][1]["include_subfolders"] is True
    assert app.queued[0][1]["folder"] == str(tmp_path)


def test_workflow_prepares_and_runs_sorter(tmp_path):
    source = tmp_path / "example.txt"
    source.write_text("example")
    workflow = {
        "version": 1,
        "name": "Organize",
        "tasks": [{"type": "organize_files", "settings": {
            "folder": str(tmp_path), "include_subfolders": False,
        }}],
    }
    task = prepare_workflow_tasks(workflow)[0]
    task.func(**task.kwargs, logger=lambda _: None, progress_callback=lambda _: None,
              cancel_event=threading.Event())
    assert (tmp_path / "Text File" / "txt" / "example.txt").read_text() == "example"


def test_cli_menu_runs_sorter(tmp_path, monkeypatch):
    from image_multitool.cli import main_menu

    (tmp_path / "example.txt").write_text("example")
    answers = iter(["12", str(tmp_path), "n", "y", "", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    main_menu()
    assert (tmp_path / "Text File" / "txt" / "example.txt").read_text() == "example"
