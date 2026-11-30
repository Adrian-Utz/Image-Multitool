# Running tests

Run these commands in PowerShell from the project root (the folder containing
`pyproject.toml`). Python 3.9 or newer is required.

## Set up the environment

Create a virtual environment if you do not already have one, then install the
application dependencies and pytest:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest
```

The commands below use the virtual environment directly; activation is not
required.

## Run the pytest suite

```powershell
.\.venv\Scripts\python.exe -m pytest -q --ignore=tests\test_smoke.py --ignore=tests\test_smoke_extended.py
```

The smoke scripts are excluded because they create and delete fixed-name
directories during collection. See the separate instructions below. The
remaining tests use pytest's temporary directories. The project configuration
automatically adds `src` to Python's import path.

To run a specific file or test:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\test_file_organization.py
.\.venv\Scripts\python.exe -m pytest -q tests\test_file_organization.py::test_recursive_collisions_and_repeat_runs
```

Remove `-q` for more output, or add `-x` to stop at the first failure. A nonzero
exit code means the run did not pass; review pytest's failure details.

On November 30, 2026, the suite command above reported 229 passed and six
failures in SVG conversion and unmatched-search-term tests. These are existing
test failures, not installation instructions; check the current failure output
rather than assuming every run has the same result.

## Run the smoke scripts separately

The smoke scripts are standalone checks, not ordinary pytest test functions.
They delete `smoke_test_dir`, `smoke_test_dir2`, and `smoke_ext` in their
current working directory if those folders exist. **Never run them in a
directory containing data you want to keep.** The extended script also starts a
temporary local HTTP server.

From the project root, this creates a new temporary directory and runs both
scripts there:

```powershell
$project = (Get-Location).Path
$scratch = Join-Path ([System.IO.Path]::GetTempPath()) ("image-multitool-smoke-" + [guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $scratch | Out-Null
$previousPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = Join-Path $project "src"
    Push-Location $scratch
    try {
        & "$project\.venv\Scripts\python.exe" "$project\tests\test_smoke.py"
        & "$project\.venv\Scripts\python.exe" "$project\tests\test_smoke_extended.py"
    } finally {
        Pop-Location
    }
} finally {
    $env:PYTHONPATH = $previousPythonPath
}
Write-Host "Smoke output: $scratch"
```

Inspect the printed results: these scripts do not assert every outcome and may
report errors or skipped checks without a failing exit code. The temporary
directory remains available for inspection and can be removed afterward.
