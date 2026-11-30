import copy
import importlib
import inspect
import json
import threading
import tkinter as tk
from collections import deque
from concurrent.futures import Future
from types import SimpleNamespace

import pytest
from PIL import Image

from image_multitool.gui.workflows import editor as _editor, task_dialog as _task_dialog
from image_multitool.workflows import models as _models, storage as _storage

_WORKFLOW_MODULES = (_models, _storage, _editor, _task_dialog)


class _WorkflowFacade:
    """Resolves names across the split workflow modules."""

    def __getattr__(self, name):
        for module in _WORKFLOW_MODULES:
            if hasattr(module, name):
                return getattr(module, name)
        raise AttributeError(name)


workflow = _WorkflowFacade()
_legacy_workflow_directory = _storage._legacy_workflow_directory


@pytest.fixture(autouse=True)
def isolate_legacy_workflows(tmp_path, monkeypatch):
    monkeypatch.setattr(_storage, "_legacy_workflow_directory", lambda: str(tmp_path / "legacy"))


def patch_wf(monkeypatch, name, value):
    """Patch a name in every workflow module that uses it."""
    patched = False
    for module in _WORKFLOW_MODULES:
        if name in vars(module):
            monkeypatch.setattr(module, name, value)
            patched = True
    assert patched, name


FUNCTIONS = {
    "count_files": ("image_multitool.tools.files.count_files_by_extension", "count_files_by_extension"),
    "list_files": ("image_multitool.tools.files.list_files_by_extension", "list_files_by_extension_gui"),
    "search_files": ("image_multitool.tools.files.search_files", "search_files_gui"),
    "image_reformat": ("image_multitool.tools.images.image_reformatting", "batch_convert_in_folder"),
    "image_optimize": ("image_multitool.tools.images.image_optimization", "optimize_folder"),
    "image_quality_grader": ("image_multitool.tools.images.image_quality_grader", "grade_folder"),
    "rename_excel": ("image_multitool.tools.excel.rename_wt_excel", "rename_from_excel_gui"),
    "compare_txt_excel": ("image_multitool.tools.excel.compare_txt_to_excel", "run_txt_excel_compare_gui"),
    "download_excel": ("image_multitool.tools.excel.web_downloading", "download_from_excel"),
    "folder_compare": ("image_multitool.tools.folders.folder_compare", "run_folder_compare_gui"),
    "backup_files": ("image_multitool.tools.files.create_backup", "create_backup"),
}


def bare_app(auto_start, items=()):
    """A GUI shell with a real TaskQueue whose process() is recorded instead of run."""
    from image_multitool.core.task_queue import TaskQueue
    from image_multitool.gui.main_window import GUI

    app = GUI.__new__(GUI)
    app.log = lambda message: None
    app.queue = TaskQueue(
        log=app.log, schedule=lambda delay, func, *args: None,
        runner=lambda func, *args, **kwargs: func(*args, **kwargs), auto_start=auto_start,
    )
    app.queue.task_queue.extend(items)
    app.queue.total_tasks_started = len(items)
    started = []
    app.queue.process = lambda: started.append(list(app.queue.task_queue))
    return app, started


def task_for(task_type):
    settings = {}
    for field in workflow.TASK_TYPES[task_type][1]:
        value = field.default
        if field.kind in ("list", "paths"):
            value = list(value)
        if field.required and not value:
            value = ["example"] if field.kind in ("list", "paths") else "example"
        settings[field.key] = value
    if task_type == "search_files":
        settings["search_terms"] = ["example"]
    return {"type": task_type, "settings": settings}


@pytest.mark.parametrize("task_type", list(FUNCTIONS))
def test_task_settings_round_trip_and_match_tool_arguments(tmp_path, task_type):
    task = task_for(task_type)
    document = {"version": 1, "name": "Example", "tasks": [task]}
    path = tmp_path / "workflow.json"
    workflow.save_workflow(path, document)
    assert workflow.load_workflow(path) == document

    module, function = FUNCTIONS[task_type]
    parameters = inspect.signature(getattr(importlib.import_module(module), function)).parameters
    assert set(task["settings"]) <= set(parameters)


def test_saved_json_preserves_task_order_and_plain_values(tmp_path):
    document = {
        "version": 1,
        "name": "Image preparation",
        "tasks": [
            {"type": "count_files", "settings": {
                "folder": "C:\\Images", "include_subfolders": True,
            }},
            {"type": "image_reformat", "settings": {
                **task_for("image_reformat")["settings"],
                "input_folder": "C:\\Images",
                "resize": [1200, 700],
            }},
        ],
    }
    path = tmp_path / "workflow.json"
    workflow.save_workflow(path, document)
    assert json.loads(path.read_text(encoding="utf-8")) == document
    assert workflow.load_workflow(path) == document

    document["tasks"][0]["settings"]["include_subfolders"] = lambda: True
    with pytest.raises(ValueError, match="Include subfolders"):
        workflow.save_workflow(path, document)
    assert json.loads(path.read_text(encoding="utf-8"))["tasks"][0]["settings"]["include_subfolders"] is True


def test_validation_rejects_bad_documents_and_conditional_settings():
    document = {"version": 1, "name": "Example", "tasks": [task_for("search_files")]}
    document["tasks"][0]["settings"]["search_terms"] = []
    with pytest.raises(ValueError, match="Task 1.*search terms"):
        workflow.validate_workflow(document)

    document["tasks"] = [task_for("image_quality_grader")]
    document["tasks"][0]["settings"]["model_path"] = "model"
    with pytest.raises(ValueError, match="both model and range"):
        workflow.validate_workflow(document)

    document["version"] = 2
    with pytest.raises(ValueError, match="Unsupported workflow version"):
        workflow.validate_workflow(document)


@pytest.mark.parametrize("task_type", list(FUNCTIONS))
def test_prepare_resolves_tool_and_accepts_queue_callbacks(task_type):
    task = task_for(task_type)
    document = {"version": 1, "name": "Example", "tasks": [task]}
    original = copy.deepcopy(document)
    prepared = workflow.prepare_workflow_tasks(document)
    module, function = FUNCTIONS[task_type]

    assert len(prepared) == 1
    assert prepared[0].func is getattr(importlib.import_module(module), function)
    assert prepared[0].task_name == workflow.TASK_TYPES[task_type][0]
    expected = copy.deepcopy(task["settings"])
    if task_type == "download_excel":
        expected["use_tqdm"] = False
    assert prepared[0].kwargs == expected
    inspect.signature(prepared[0].func).bind(
        **prepared[0].kwargs, logger=lambda _: None,
        progress_callback=lambda _: None, cancel_event=threading.Event(),
    )
    assert document == original


def test_prepare_resolves_all_tasks_before_running_and_keeps_settings_independent(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    Image.new("RGB", (20, 10), "red").save(source / "example.jpg")
    reformat = task_for("image_reformat")
    reformat["settings"].update(input_folder=str(source), target_ext=".png", resize=[8, 8])
    count = task_for("count_files")
    count["settings"]["folder"] = str(source / "converted_to_png")
    document = {"version": 1, "name": "Convert then count", "tasks": [reformat, count]}
    path = tmp_path / "workflow.json"
    workflow.save_workflow(path, document)

    prepared = workflow.prepare_workflow_tasks(workflow.load_workflow(path))
    assert not (source / "converted_to_png").exists()
    assert prepared[0].kwargs["resize"] == (8, 8)
    assert document["tasks"][0]["settings"]["resize"] == [8, 8]

    logs = []
    for task in prepared:
        task.func(**task.kwargs, logger=logs.append,
                  progress_callback=lambda _: None, cancel_event=threading.Event())
    with Image.open(source / "converted_to_png" / "example.png") as image:
        assert image.size == (8, 8)
    assert ".png - 1" in logs


def test_prepared_tasks_do_not_share_mutable_settings():
    task = task_for("list_files")
    document = {"version": 1, "name": "Example", "tasks": [task, copy.deepcopy(task)]}
    prepared = workflow.prepare_workflow_tasks(document)
    prepared[0].kwargs["extensions"].append("png")
    assert prepared[1].kwargs["extensions"] == ["jpg"]
    assert document["tasks"][0]["settings"]["extensions"] == ["jpg"]


def test_prepare_rejects_invalid_workflow_before_loading_tools(monkeypatch):
    document = {"version": 1, "name": "Invalid", "tasks": [
        task_for("count_files"), {"type": "unknown", "settings": {}},
    ]}
    imports = []
    monkeypatch.setattr(workflow.importlib, "import_module", lambda name: imports.append(name))
    with pytest.raises(ValueError, match="Task 2.*Unknown task type"):
        workflow.prepare_workflow_tasks(document)
    assert imports == []


def test_prepare_reports_missing_tool(monkeypatch):
    document = {"version": 1, "name": "Example", "tasks": [task_for("count_files")]}
    def missing_module(name):
        raise ImportError("missing dependency")
    monkeypatch.setattr(workflow.importlib, "import_module", missing_module)
    with pytest.raises(RuntimeError, match="Task 1.*missing dependency"):
        workflow.prepare_workflow_tasks(document)


def test_invalid_or_failed_save_preserves_existing_file(tmp_path, monkeypatch):
    path = tmp_path / "workflow.json"
    original = {"version": 1, "name": "Original", "tasks": []}
    workflow.save_workflow(path, original)
    invalid = copy.deepcopy(original)
    invalid["name"] = " "
    with pytest.raises(ValueError):
        workflow.save_workflow(path, invalid)

    def fail_replace(source, destination):
        raise OSError("disk failure")

    monkeypatch.setattr(workflow.os, "replace", fail_replace)
    with pytest.raises(OSError, match="disk failure"):
        workflow.save_workflow(path, {"version": 1, "name": "New", "tasks": []})
    assert json.loads(path.read_text(encoding="utf-8")) == original
    assert list(tmp_path.iterdir()) == [path]


@pytest.fixture
def editor(tmp_path, monkeypatch):
    patch_wf(monkeypatch, "workflow_directory", lambda: str(tmp_path / "WKF_JSON"))
    root = tk.Tk()
    root.withdraw()
    instance = workflow.WorkflowEditor(root, lambda tasks: None)
    yield instance
    root.destroy()


def test_saved_workflows_are_listed_when_editor_opens(tmp_path, monkeypatch):
    directory = tmp_path / "WKF_JSON"
    directory.mkdir()
    workflow.save_workflow(directory / "saved.json", {
        "version": 1, "name": "Ready", "tasks": [],
    })
    patch_wf(monkeypatch, "workflow_directory", lambda: str(directory))
    root = tk.Tk()
    root.withdraw()
    try:
        instance = workflow.WorkflowEditor(root, lambda tasks: None)
        assert instance.saved_list.get(0) == "Ready (saved.json)"
    finally:
        root.destroy()


def test_saved_workflow_list_discovers_and_refreshes(editor, tmp_path, monkeypatch):
    directory = tmp_path / "WKF_JSON"
    assert editor.saved_list.size() == 0
    directory.mkdir()
    workflow.save_workflow(directory / "old-name.json", {
        "version": 1, "name": "Renamed", "tasks": [],
    })
    workflow.save_workflow(directory / "second.JSON", {
        "version": 1, "name": "Another", "tasks": [],
    })
    (directory / "broken.json").write_text("{", encoding="utf-8")
    (directory / "ignored.txt").write_text("ignored", encoding="utf-8")
    (directory / "subdirectory.json").mkdir()
    library = editor.saved_list.master.master
    refresh = next(button for button in library.winfo_children()
                   if isinstance(button, workflow.ttk.Button) and button.cget("text") == "Refresh")
    refresh.invoke()
    labels = editor.saved_list.get(0, tk.END)
    assert len(labels) == 3
    assert any(label.startswith("Renamed (old-name.json)") for label in labels)
    assert any(label.startswith("Another (second.JSON)") for label in labels)
    assert any("broken.json [Invalid or unreadable:" in label for label in labels)

    editor.name.set("New workflow")
    assert editor._save()
    assert any(label.startswith("New workflow (New workflow.json)")
               for label in editor.saved_list.get(0, tk.END))
    monkeypatch.setattr(workflow.simpledialog, "askstring", lambda *args, **kwargs: "Copy")
    editor._duplicate()
    assert any(label.startswith("Copy (Copy.json)") for label in editor.saved_list.get(0, tk.END))
    monkeypatch.setattr(workflow.messagebox, "askyesno", lambda *args, **kwargs: True)
    editor._delete()
    assert not any(label.startswith("Copy (") for label in editor.saved_list.get(0, tk.END))


def test_selected_workflow_can_be_queued_or_opened_without_file_dialog(editor, tmp_path, monkeypatch):
    directory = tmp_path / "WKF_JSON"
    directory.mkdir()
    document = {"version": 1, "name": "Saved", "tasks": [task_for("count_files")]}
    document["tasks"][0]["settings"]["folder"] = "saved folder"
    path = directory / "saved.json"
    workflow.save_workflow(path, document)
    original = path.read_bytes()
    editor._refresh_saved_list()
    editor.saved_list.selection_set(0)
    editor.name.set("Unsaved work")
    queued = []
    editor.enqueue_tasks = queued.extend
    monkeypatch.setattr(workflow.messagebox, "showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        workflow.filedialog, "askopenfilename",
        lambda **kwargs: pytest.fail("Selecting a saved workflow should not open a file dialog"),
    )
    library = editor.saved_list.master.master
    queue_button = next(button for button in library.winfo_children()
                        if isinstance(button, workflow.ttk.Button) and button.cget("text") == "Queue Selected")
    open_button = next(button for button in library.winfo_children()
                       if isinstance(button, workflow.ttk.Button) and button.cget("text") == "Open Selected")
    queue_button.invoke()
    assert len(queued) == 1
    assert queued[0].kwargs["folder"] == "saved folder"
    assert editor.name.get() == "Unsaved work"
    assert path.read_bytes() == original

    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: None)
    open_button.invoke()
    assert editor.name.get() == "Unsaved work"
    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: False)
    open_button.invoke()
    assert editor.name.get() == "Saved"
    assert editor.path == str(path)


def test_saved_workflow_list_reports_invalid_or_missing_files(editor, tmp_path, monkeypatch):
    directory = tmp_path / "WKF_JSON"
    directory.mkdir()
    path = directory / "broken.json"
    path.write_text("{", encoding="utf-8")
    editor._refresh_saved_list()
    assert "Invalid or unreadable" in editor.saved_list.get(0)
    editor.saved_list.selection_set(0)
    queued = []
    editor.enqueue_tasks = queued.extend
    errors = []
    monkeypatch.setattr(workflow.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    editor._queue_selected()
    assert errors and errors[-1][0] == "Cannot add workflow"
    assert not queued
    path.unlink()
    editor._open_selected()
    assert errors[-1][0] == "Cannot open workflow"
    editor._refresh_saved_list()
    assert editor.saved_list.size() == 0

    blocked = tmp_path / "not-a-directory"
    blocked.write_text("unchanged", encoding="utf-8")
    patch_wf(monkeypatch, "workflow_directory", lambda: str(blocked))
    editor._refresh_saved_list()
    assert errors[-1][0] == "Cannot list workflows"


def test_open_selected_keeps_selection_after_saving_unsaved_edits(editor, tmp_path, monkeypatch):
    directory = tmp_path / "WKF_JSON"
    directory.mkdir()
    path = directory / "saved.json"
    workflow.save_workflow(path, {"version": 1, "name": "Saved", "tasks": []})
    editor._refresh_saved_list()
    editor.saved_list.selection_set(0)
    editor.name.set("Unsaved work")
    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: True)
    editor._open_selected()
    assert editor.name.get() == "Saved"
    assert editor._selected_saved_path() == str(path)
    assert workflow.load_workflow(directory / "Unsaved work.json")["name"] == "Unsaved work"


def test_legacy_workflow_directory_uses_project_root_or_executable_folder(tmp_path, monkeypatch):
    source = tmp_path / "project" / "src" / "image_multitool" / "workflows" / "storage.py"
    patch_wf(monkeypatch, "__file__", str(source))
    monkeypatch.delattr(workflow.sys, "frozen", raising=False)
    assert _legacy_workflow_directory() == str(tmp_path / "project" / "WKF_JSON")

    executable = tmp_path / "installed" / "Multitool.exe"
    monkeypatch.setattr(workflow.sys, "frozen", True, raising=False)
    monkeypatch.setattr(workflow.sys, "executable", str(executable))
    assert _legacy_workflow_directory() == str(tmp_path / "installed" / "WKF_JSON")


def test_automatic_save_and_duplicate_do_not_overwrite(editor, tmp_path, monkeypatch):
    directory = tmp_path / "WKF_JSON"
    editor.name.set("Example")
    monkeypatch.setattr(
        workflow.filedialog, "asksaveasfilename",
        lambda **kwargs: pytest.fail("Save dialog should not be opened"),
    )
    assert editor._save()
    first = directory / "Example.json"
    original = first.read_bytes()

    editor._new()
    editor.name.set("Example")
    assert editor._save()
    second = directory / "Example (2).json"
    assert second.exists()
    assert first.read_bytes() == original

    monkeypatch.setattr(workflow.simpledialog, "askstring", lambda *args, **kwargs: "Example")
    editor._duplicate()
    assert (directory / "Example (3).json").exists()
    assert first.read_bytes() == original
    assert second.exists()

    editor.name.set("Renamed")
    assert editor._save()
    assert workflow.load_workflow(directory / "Example (3).json")["name"] == "Renamed"


@pytest.mark.parametrize("name", ["../outside", "CON", "bad:name"])
def test_automatic_filename_stays_inside_workflow_directory(editor, tmp_path, name):
    editor.name.set(name)
    assert editor._save()
    path = tmp_path / "WKF_JSON"
    assert len(list(path.iterdir())) == 1
    assert workflow.load_workflow(editor.path)["name"] == name


def test_open_external_workflow_saves_a_copy_without_deleting_original(editor, tmp_path, monkeypatch):
    external = tmp_path / "existing.json"
    (tmp_path / "WKF_JSON").mkdir()
    document = {"version": 1, "name": "Existing", "tasks": [task_for("count_files")]}
    workflow.save_workflow(external, document)
    original = external.read_bytes()
    dialog_options = []
    monkeypatch.setattr(
        workflow.filedialog, "askopenfilename",
        lambda **kwargs: (dialog_options.append(kwargs), str(external))[1],
    )
    editor._open()
    assert dialog_options[0]["initialdir"] == str(tmp_path / "WKF_JSON")
    assert editor.path is None

    messages = []
    monkeypatch.setattr(workflow.messagebox, "showinfo", lambda *args, **kwargs: messages.append(args))
    editor._delete()
    assert messages and external.exists()
    editor.workflow["tasks"][0]["settings"]["folder"] = "changed"
    assert editor._save()
    assert editor.path == str(tmp_path / "WKF_JSON" / "Existing.json")
    assert workflow.load_workflow(editor.path)["tasks"][0]["settings"]["folder"] == "changed"
    assert external.read_bytes() == original


def test_automatic_save_reports_failure_and_removes_reserved_file(editor, tmp_path, monkeypatch):
    editor.name.set("Example")

    def fail_save(path, document):
        raise OSError("disk failure")

    errors = []
    patch_wf(monkeypatch, "save_workflow", fail_save)
    monkeypatch.setattr(workflow.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    assert not editor._save()
    assert "disk failure" in errors[0][1]
    assert list((tmp_path / "WKF_JSON").iterdir()) == []
    assert editor.path is None


def test_unavailable_workflow_directory_reports_error(editor, tmp_path, monkeypatch):
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("unchanged", encoding="utf-8")
    patch_wf(monkeypatch, "workflow_directory", lambda: str(blocked))
    errors = []
    monkeypatch.setattr(workflow.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    editor.name.set("Example")
    assert not editor._save()
    assert errors and errors[0][0] == "Cannot save workflow"
    assert blocked.read_text(encoding="utf-8") == "unchanged"
    assert editor.path is None


@pytest.mark.parametrize("auto_start", [False, True])
def test_activation_appends_complete_workflow_in_order(editor, tmp_path, monkeypatch, auto_start):
    original = {"func": lambda: None, "args": (), "kwargs": {}, "task_name": "Existing"}
    app, started = bare_app(auto_start, [original])
    editor.enqueue_tasks = app._enqueue_workflow_tasks

    document = {"version": 1, "name": "Example", "tasks": [
        task_for("count_files"), task_for("list_files"),
    ]}
    path = tmp_path / "workflow.json"
    workflow.save_workflow(path, document)
    editor._set_workflow(workflow.load_workflow(path), str(path))
    editor.workflow["tasks"][0]["settings"]["folder"] = "unsaved folder"
    messages = []
    monkeypatch.setattr(workflow.messagebox, "showinfo", lambda *args, **kwargs: messages.append(args))
    editor._activate()

    queued = list(app.task_queue)
    assert queued[0] is original
    assert [item["task_name"] for item in queued] == [
        "Existing", "Count files by extension", "List filenames",
    ]
    assert queued[1]["kwargs"]["folder"] == "unsaved folder"
    assert queued[1]["kwargs"]["logger"] is app.log
    assert app.queue.total_tasks_started == 3
    assert started == ([queued] if auto_start else [])
    assert workflow.load_workflow(path) == document
    assert messages


@pytest.mark.parametrize("case", ["empty", "invalid", "missing_tool"])
def test_activation_failure_shows_error_without_changing_queue(editor, monkeypatch, case):
    original = {"task_name": "Existing"}
    app, started = bare_app(True, [original])
    editor.enqueue_tasks = app._enqueue_workflow_tasks
    editor.name.set("Example")
    if case != "empty":
        editor.workflow["tasks"] = [task_for("count_files"), task_for("list_files")]
    if case == "invalid":
        editor.workflow["tasks"][1]["settings"]["folder"] = ""
    if case == "missing_tool":
        original_import = workflow.importlib.import_module

        def import_tool(name):
            if name.endswith(".list_files_by_extension"):
                raise ImportError("missing tool dependency")
            return original_import(name)

        monkeypatch.setattr(workflow.importlib, "import_module", import_tool)

    errors = []
    monkeypatch.setattr(workflow.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    editor._activate()
    assert errors and errors[0][0] == "Cannot add workflow"
    assert list(app.task_queue) == [original]
    assert app.queue.total_tasks_started == 1
    assert not started


def test_activation_does_not_interrupt_a_running_task(editor, monkeypatch):
    from image_multitool.gui.main_window import GUI

    app, _started = bare_app(True)
    app.queue.total_tasks_started = 1
    app.queue._current_task_future = object()
    running = app.queue._current_task_future
    editor.enqueue_tasks = app._enqueue_workflow_tasks
    editor.name.set("Example")
    editor.workflow["tasks"] = [task_for("count_files")]
    monkeypatch.setattr(workflow.messagebox, "showinfo", lambda *args, **kwargs: None)

    editor._activate()
    assert app.queue._current_task_future is running
    assert len(app.task_queue) == 1
    assert app.queue.total_tasks_started == 2


def test_activated_workflow_runs_after_existing_tasks_when_started(tmp_path, monkeypatch):
    import image_multitool.gui.main_window as gui

    patch_wf(monkeypatch, "workflow_directory", lambda: str(tmp_path / "WKF_JSON"))
    monkeypatch.setattr(gui, "load_saved_auto_start", lambda: False)
    monkeypatch.setattr(gui.GUI, "_run_update_check", lambda *args: None)
    monkeypatch.setattr(workflow.messagebox, "showinfo", lambda *args, **kwargs: None)
    root = tk.Tk()
    root.withdraw()
    app = gui.GUI(root)
    try:
        source = tmp_path / "source"
        source.mkdir()
        Image.new("RGB", (20, 10), "red").save(source / "example.jpg")
        app.run_in_thread(
            lambda logger, progress_callback, cancel_event: logger("Existing task completed"),
            task_name="Existing", logger=app.log,
        )
        app._open_workflows()
        editor = app.workflow_editor
        editor.name.set("Convert and count")
        reformat = task_for("image_reformat")
        reformat["settings"].update(input_folder=str(source), target_ext=".png", resize=[8, 8])
        count = task_for("count_files")
        count["settings"]["folder"] = str(source / "converted_to_png")
        editor.workflow["tasks"] = [reformat, count]
        editor.queue_editor_button.invoke()
        assert len(app.task_queue) == 3
        assert app.queue._current_task_future is None

        app.queue.start()
        timed_out = []

        def finish_when_idle():
            if app.queue._current_task_future is None and not app.task_queue:
                root.quit()
            else:
                root.after(20, finish_when_idle)

        root.after(20, finish_when_idle)
        root.after(8000, lambda: (timed_out.append(True), root.quit()))
        root.mainloop()
        root.update()
        assert not timed_out
        assert (source / "converted_to_png" / "example.png").exists()
        log = app.log_text.get("1.0", "end")
        assert log.index("Existing task completed") < log.index("Converting images") < log.index(".png - 1")
    finally:
        app.executor.shutdown(wait=True)
        root.destroy()


def test_progress_updates_are_scheduled_without_holding_queue_lock():
    from image_multitool.core.task_queue import TaskQueue

    scheduled = []
    updates = []
    queue = TaskQueue(log=print, schedule=lambda delay, callback: scheduled.append(callback))
    queue.active_tasks = ["Counting"]
    queue._current_cancel_event = threading.Event()

    def update_progress(value, text=None):
        assert not queue.task_lock.locked()
        updates.append((value, threading.current_thread()))

    queue.on_progress = update_progress
    worker = threading.Thread(target=queue.report_progress, args=("Counting", 50, queue._current_cancel_event))
    worker.start()
    worker.join(timeout=3)
    assert not worker.is_alive()
    assert updates == []
    assert len(scheduled) == 1
    scheduled.pop()()
    assert updates == [(50, threading.current_thread())]

    queue.report_progress("Counting", 80, queue._current_cancel_event)
    queue.active_tasks.clear()
    scheduled.pop()()
    assert len(updates) == 1
    queue.shutdown()


def test_delayed_progress_does_not_update_another_task_with_the_same_name():
    from image_multitool.core.task_queue import TaskQueue

    callbacks = []
    scheduled = []
    updates = []
    queue = TaskQueue(log=print, schedule=lambda delay, callback, *args: scheduled.append(lambda: callback(*args)))
    queue.executor = SimpleNamespace(
        submit=lambda *args, **kwargs: (callbacks.append(kwargs["progress_callback"]), Future())[1]
    )
    queue.task_queue.extend([
        {"func": lambda: None, "task_name": "Count files by extension", "kwargs": {}},
        {"func": lambda: None, "task_name": "Count files by extension", "kwargs": {}},
    ])
    queue.on_progress = lambda value, text=None: updates.append(value)
    queue.process()
    callbacks[0](95)
    delayed = scheduled[-1]

    queue.active_tasks.clear()
    queue._current_task_future = None
    queue.process()
    delayed()
    assert updates == []
    callbacks[1](30)
    scheduled[-1]()
    assert updates == [30]


def test_workflow_cancellation_progress_and_saved_file_compatibility(tmp_path, monkeypatch):
    import image_multitool.tools.files.count_files_by_extension as count_files_by_extension
    import image_multitool.gui.main_window as gui

    patch_wf(monkeypatch, "workflow_directory", lambda: str(tmp_path / "WKF_JSON"))
    monkeypatch.setattr(gui, "load_saved_auto_start", lambda: False)
    monkeypatch.setattr(gui.GUI, "_run_update_check", lambda *args: None)
    monkeypatch.setattr(workflow.messagebox, "showinfo", lambda *args, **kwargs: None)
    started = threading.Event()
    events = []

    def controlled_count(folder, include_subfolders, logger, progress_callback, cancel_event):
        events.append(("start", folder))
        logger(f"Started {folder}")
        progress_callback(25)
        if folder == "first":
            started.set()
            if cancel_event.wait(5):
                events.append(("cancelled", folder))
                logger("First task cancelled")
            else:
                events.append(("timeout", folder))
        events.append(("end", folder))

    monkeypatch.setattr(count_files_by_extension, "count_files_by_extension", controlled_count)
    root = tk.Tk()
    root.withdraw()
    app = gui.GUI(root)
    try:
        progress = []
        original_update = app.queue.on_progress

        def capture_progress(value, text=None):
            progress.append(value)
            original_update(value, text)

        app.queue.on_progress = capture_progress
        app._open_workflows()
        editor = app.workflow_editor
        tasks = [task_for("count_files") for _ in range(3)]
        for task, folder in zip(tasks, ("first", "skip", "last")):
            task["settings"]["folder"] = folder
        document = {"version": 1, "name": "Cancellation", "tasks": tasks}
        path = tmp_path / "workflow.json"
        workflow.save_workflow(path, document)
        saved = path.read_bytes()
        editor._set_workflow(workflow.load_workflow(path), str(path))
        editor._activate()
        app.queue.start()
        timed_out = []
        cancelled = []

        def cancel_when_running():
            if not started.is_set():
                root.after(10, cancel_when_running)
                return
            app.panel.cancel_pending()
            dialog = next(
                child for child in root.winfo_children()
                if isinstance(child, tk.Toplevel) and child.title() == "Cancel Pending Task"
            )
            widgets = []

            def collect(widget):
                widgets.append(widget)
                for child in widget.winfo_children():
                    collect(child)

            collect(dialog)
            task_list = next(widget for widget in widgets if isinstance(widget, tk.Listbox))
            button = next(widget for widget in widgets if isinstance(widget, workflow.ttk.Button)
                          and widget.cget("text") == "Cancel Selected Task")
            task_list.selection_set(0)
            button.config(state="normal")
            button.invoke()
            app.queue.cancel_current()
            cancelled.append(True)

        def finish_when_idle():
            if cancelled and app.queue._current_task_future is None and not app.task_queue:
                root.quit()
            else:
                root.after(20, finish_when_idle)

        root.after(10, cancel_when_running)
        root.after(20, finish_when_idle)
        root.after(8000, lambda: (timed_out.append(True), root.quit()))
        root.mainloop()
        root.update()
        assert not timed_out
        assert events == [
            ("start", "first"), ("cancelled", "first"), ("end", "first"),
            ("start", "last"), ("end", "last"),
        ]
        assert 25 in progress
        log = app.log_text.get("1.0", "end")
        assert "Started first" in log
        assert "First task cancelled" in log
        assert "Removed pending task" in log
        assert "Started last" in log
        assert path.read_bytes() == saved
    finally:
        app.executor.shutdown(wait=True)
        root.destroy()


def test_workflow_logs_failure_and_continues_with_next_task(tmp_path, monkeypatch):
    import image_multitool.tools.files.count_files_by_extension as count_files_by_extension
    import image_multitool.gui.main_window as gui

    patch_wf(monkeypatch, "workflow_directory", lambda: str(tmp_path / "WKF_JSON"))
    monkeypatch.setattr(gui, "load_saved_auto_start", lambda: True)
    monkeypatch.setattr(gui.GUI, "_run_update_check", lambda *args: None)
    monkeypatch.setattr(workflow.messagebox, "showinfo", lambda *args, **kwargs: None)
    events = []

    def controlled_count(folder, include_subfolders, logger, progress_callback, cancel_event):
        events.append(folder)
        if folder == "bad":
            raise ValueError("test failure")
        logger("Next task completed")

    monkeypatch.setattr(count_files_by_extension, "count_files_by_extension", controlled_count)
    root = tk.Tk()
    root.withdraw()
    app = gui.GUI(root)
    try:
        app._open_workflows()
        editor = app.workflow_editor
        editor.name.set("Failure handling")
        tasks = [task_for("count_files") for _ in range(2)]
        tasks[0]["settings"]["folder"] = "bad"
        tasks[1]["settings"]["folder"] = "next"
        editor.workflow["tasks"] = tasks
        editor._activate()
        timed_out = []

        def finish_when_idle():
            if app.queue._current_task_future is None and not app.task_queue:
                root.quit()
            else:
                root.after(20, finish_when_idle)

        root.after(20, finish_when_idle)
        root.after(8000, lambda: (timed_out.append(True), root.quit()))
        root.mainloop()
        root.update()
        assert not timed_out
        assert events == ["bad", "next"]
        log = app.log_text.get("1.0", "end")
        assert "[ERROR] test failure" in log
        assert log.index("[ERROR] test failure") < log.index("Next task completed")
    finally:
        app.executor.shutdown(wait=True)
        root.destroy()


def test_editor_create_edit_reorder_duplicate_reopen_and_delete(editor, tmp_path, monkeypatch):
    first_path = tmp_path / "WKF_JSON" / "First.json"
    copy_path = tmp_path / "WKF_JSON" / "Copy.json"
    editor.name.set("First")
    additions = iter([task_for("count_files"), task_for("list_files")])
    patch_wf(monkeypatch, "TaskDialog", lambda *args: type("Result", (), {"result": next(additions)})())
    editor._add()
    editor._add()
    editor._move(-1)
    assert [task["type"] for task in editor.workflow["tasks"]] == ["list_files", "count_files"]

    changed = copy.deepcopy(editor.workflow["tasks"][0])
    changed["settings"]["folder"] = "new folder"
    patch_wf(monkeypatch, "TaskDialog", lambda *args: type("Result", (), {"result": changed})())
    editor._edit()
    assert editor._save()
    assert workflow.load_workflow(first_path)["tasks"][0]["settings"]["folder"] == "new folder"

    monkeypatch.setattr(workflow.simpledialog, "askstring", lambda *args, **kwargs: "Copy")
    editor._duplicate()
    assert workflow.load_workflow(first_path)["name"] == "First"
    assert workflow.load_workflow(copy_path)["name"] == "Copy"
    editor.tasks.selection_set(0)
    editor._remove()
    assert len(editor.workflow["tasks"]) == 1

    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: False)
    monkeypatch.setattr(workflow.filedialog, "askopenfilename", lambda *args, **kwargs: str(first_path))
    editor._open()
    assert len(editor.workflow["tasks"]) == 2
    monkeypatch.setattr(workflow.messagebox, "askyesno", lambda *args, **kwargs: True)
    editor._delete()
    assert not first_path.exists()
    assert copy_path.exists()
    assert editor.workflow == workflow.new_workflow()


def test_editor_protects_unsaved_changes_and_failed_open(editor, tmp_path, monkeypatch):
    editor.name.set("Unsaved")
    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: None)
    assert not editor.close()
    editor._new()
    assert editor.name.get() == "Unsaved"

    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"version": 99}', encoding="utf-8")
    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: False)
    monkeypatch.setattr(workflow.filedialog, "askopenfilename", lambda *args, **kwargs: str(invalid))
    errors = []
    monkeypatch.setattr(workflow.messagebox, "showerror", lambda *args, **kwargs: errors.append(args))
    editor._open()
    assert errors
    assert editor.name.get() == "Unsaved"


def test_task_dialog_collects_and_edits_settings(editor, monkeypatch):
    original_build = workflow.TaskDialog._build_form

    def build_and_save(dialog, settings):
        original_build(dialog, settings)
        def finish():
            dialog.controls["folder"].set("C:\\Images")
            dialog.controls["include_subfolders"].set(True)
            dialog._save()
        dialog.window.after(10, finish)

    monkeypatch.setattr(workflow.TaskDialog, "_build_form", build_and_save)
    editor._add()
    task = editor.workflow["tasks"][0]
    assert task["settings"] == {"folder": "C:\\Images", "include_subfolders": True}


@pytest.mark.parametrize("theme", ["light", "dark", "forest", "ocean"])
def test_task_dialog_padding_matches_frame_background(editor, monkeypatch, theme):
    from image_multitool.gui.options_window import THEMES
    from tkinter import ttk

    background = THEMES[theme]["frame_bg"]
    ttk.Style(editor.window).configure("TFrame", background=background)
    original_build = workflow.TaskDialog._build_form
    colors = []

    def build_and_close(dialog, settings):
        original_build(dialog, settings)
        colors.extend([dialog.window.cget("background"), dialog.canvas.cget("background")])
        dialog.window.after(10, dialog.window.destroy)

    monkeypatch.setattr(workflow.TaskDialog, "_build_form", build_and_close)
    workflow.TaskDialog(editor.window)
    assert colors == [background, background]


def test_task_dialog_round_trips_all_tool_settings(editor, monkeypatch):
    original_build = workflow.TaskDialog._build_form

    def build_and_save(dialog, settings):
        original_build(dialog, settings)
        dialog.window.after(10, dialog._save)

    monkeypatch.setattr(workflow.TaskDialog, "_build_form", build_and_save)
    tasks = [task_for(task_type) for task_type in FUNCTIONS]
    tasks[3]["settings"].update(resize=[1200, 700], ppi=72)
    tasks[4]["settings"]["chroma_subsampling"] = "4:4:4"
    tasks[6]["settings"]["image_col"] = 0
    for task in tasks:
        assert workflow.TaskDialog(editor.window, task).result == task


def test_application_exit_respects_unsaved_workflow(editor, monkeypatch):
    from image_multitool.gui.main_window import GUI

    editor.name.set("Unsaved")
    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: None)
    closed = []
    app = SimpleNamespace(
        workflow_editor=editor,
        queue=SimpleNamespace(shutdown=lambda **kwargs: closed.append("executor")),
        root=SimpleNamespace(destroy=lambda: closed.append("root")),
    )
    GUI._on_exit(app)
    assert closed == []
    monkeypatch.setattr(workflow.messagebox, "askyesnocancel", lambda *args, **kwargs: False)
    GUI._on_exit(app)
    assert closed == ["executor", "root"]
