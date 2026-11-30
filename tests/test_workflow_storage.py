import json
import os
import tkinter as tk
from types import SimpleNamespace

import pytest

from image_multitool.gui.workflows import editor
from image_multitool.workflows import storage


@pytest.fixture
def paths(tmp_path, monkeypatch):
    legacy = tmp_path / "old" / "WKF_JSON"
    destination = tmp_path / "data" / "ImageMultitool" / "workflows"
    monkeypatch.setattr(storage, "_legacy_workflow_directory", lambda: str(legacy))
    monkeypatch.setattr(storage, "workflow_directory", lambda: str(destination))
    monkeypatch.setattr(editor, "workflow_directory", lambda: str(destination))
    return legacy, destination


def test_workflow_directory_uses_user_data(monkeypatch, tmp_path):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    else:
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert storage.workflow_directory() == str(tmp_path / "ImageMultitool" / "workflows")


def test_legacy_directory_depends_on_source_or_executable(monkeypatch, tmp_path):
    source = tmp_path / "project" / "src" / "image_multitool" / "workflows" / "storage.py"
    monkeypatch.setattr(storage, "__file__", str(source))
    monkeypatch.delattr(storage.sys, "frozen", raising=False)
    assert storage._legacy_workflow_directory() == str(tmp_path / "project" / "WKF_JSON")
    monkeypatch.setattr(storage.sys, "frozen", True, raising=False)
    monkeypatch.setattr(storage.sys, "executable", str(tmp_path / "installed" / "Multitool.exe"))
    assert storage._legacy_workflow_directory() == str(tmp_path / "installed" / "WKF_JSON")


def test_missing_legacy_directory_does_not_create_new_directory(paths):
    _, destination = paths
    storage.migrate_legacy_workflows()
    assert not destination.exists()


def test_migration_preserves_conflicts_and_does_not_restore_deleted_files(paths):
    legacy, destination = paths
    legacy.mkdir(parents=True)
    destination.mkdir(parents=True)
    (legacy / "Example.json").write_text("old", encoding="utf-8")
    (legacy / "other.JSON").write_text("other", encoding="utf-8")
    (legacy / "notes.txt").write_text("not a workflow", encoding="utf-8")
    (destination / "Example.json").write_text("existing", encoding="utf-8")

    storage.migrate_legacy_workflows()
    assert (destination / "Example.json").read_text(encoding="utf-8") == "existing"
    assert (destination / "Example (2).json").read_text(encoding="utf-8") == "old"
    assert (destination / "other.JSON").read_text(encoding="utf-8") == "other"
    assert (legacy / "Example.json").read_text(encoding="utf-8") == "old"
    assert not (destination / "notes.txt").exists()

    (destination / "Example (2).json").unlink()
    storage.migrate_legacy_workflows()
    assert not (destination / "Example (2).json").exists()


def test_migration_retry_after_copy_failure_does_not_duplicate(paths, monkeypatch):
    legacy, destination = paths
    legacy.mkdir(parents=True)
    (legacy / "a.json").write_text("first", encoding="utf-8")
    (legacy / "b.json").write_text("second", encoding="utf-8")
    copy = storage.shutil.copyfileobj
    calls = []

    def fail_second(source, target):
        calls.append(True)
        if len(calls) == 2:
            target.write(b"partial")
            raise OSError("disk full")
        copy(source, target)

    monkeypatch.setattr(storage.shutil, "copyfileobj", fail_second)
    with pytest.raises(OSError, match="disk full"):
        storage.migrate_legacy_workflows()
    assert (destination / "a.json").read_text(encoding="utf-8") == "first"
    assert not (destination / "b.json").exists()

    monkeypatch.setattr(storage.shutil, "copyfileobj", copy)
    storage.migrate_legacy_workflows()
    assert (destination / "b.json").read_text(encoding="utf-8") == "second"
    assert not (destination / "a (2).json").exists()


def test_editor_lists_migrated_workflows(paths):
    legacy, destination = paths
    legacy.mkdir(parents=True)
    (legacy / "saved.json").write_text(
        json.dumps({"version": 1, "name": "Saved", "tasks": []}), encoding="utf-8"
    )
    root = tk.Tk()
    root.withdraw()
    try:
        instance = editor.WorkflowEditor(root, lambda tasks: None)
        assert instance.saved_paths == [str(destination / "saved.json")]
        assert instance.saved_list.get(0) == "Saved (saved.json)"
    finally:
        root.destroy()


def test_migration_error_is_shown_by_editor(monkeypatch):
    def fail():
        raise OSError("cannot read legacy folder")

    errors = []
    monkeypatch.setattr(editor, "migrate_legacy_workflows", fail)
    monkeypatch.setattr(editor.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    instance = SimpleNamespace(
        window=object(), saved_list=SimpleNamespace(curselection=lambda: ()), saved_paths=[]
    )
    editor.WorkflowEditor._refresh_saved_list(instance)
    assert errors == [("Cannot migrate workflows", "cannot read legacy folder")]
