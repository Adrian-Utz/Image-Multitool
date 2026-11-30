import os
import shutil
from pathlib import Path

"""
Sort files into category and extension folders.

Written by: AJ Utz
Written on: 11/30/2026
Latest Update: 11/30/2026
"""

EXTENSION_FOLDER_NAMES = {
    "Images": ("ai", "arw", "avif", "apng", "bmp", "blend", "cr2", "cr3", "dng", "eps", "exr", "fbx", "gif", "glb", "gltf", "heic", "heif", "hdr", "ico", "ind", "indd", "jpeg", "jpg", "jfif", "jxl", "max", "nef", "obj", "pjpeg", "pjp", "png", "ps", "psd", "raw", "svg", "stl", "tif", "tga", "tiff", "webp", "xcf", "3ds", "3dm"),
    "Text File": ("azw3", "doc", "docx", "docm", "dotx", "epub", "eml", "log", "msg", "md", "markdown", "mobi", "odt", "pdf", "pages", "pub", "rtf", "tex", "txt", "wks", "wps", "wpd"),
    "Executable Files": ("aab", "apk", "app", "appx", "appimage", "bat", "bin", "bash", "cgi", "com", "cmd", "cpl", "dll", "dmg", "deb", "exe", "gadget", "ipynb", "ipa", "jar", "js", "jse", "msi", "msc", "msix", "ocx", "ps1", "pkg", "pl", "plx", "py", "pyc", "pyw", "pif", "reg", "rb", "rpm", "run", "scr", "sh", "vbs", "vbe", "wsf", "wsh", "zsh"),
    "Audios": ("aac", "alac", "aif", "aiff", "amr", "awb", "au", "cda", "caf", "dvf", "flac", "gsm", "iff", "mid", "midi", "mp3", "m4a", "m4b", "m4p", "mpa", "oga", "ogg", "opus", "ra", "rm", "tta", "vox", "wv", "wav", "wma", "3g2", "3gp"),
    "Videos": ("avi", "asf", "divx", "flv", "f4v", "hevc", "mpg", "mp4", "mov", "mkv", "m4v", "mpeg", "mxf", "m2v", "mts", "m2ts", "ogv", "rmvb", "swf", "ts", "vob", "qt", "webm", "wmv", "xvid", "264", "3gp", "3g2"),
    "Spreadsheets": ("csv", "numbers", "ods", "tsv", "xlr", "xls", "xlsx", "xlsm", "xlsb", "xltx", "xltm"),
    "Presentations": ("key", "odp", "pps", "ppt", "pptx", "pptm", "potx", "potm", "ppsx", "ppsm"),
    "Database Files": ("accdb", "avro", "bak", "dat", "db", "dbf", "db3", "db-wal", "db-shm", "frm", "ibd", "log", "mdb", "mdf", "ndf", "pdb", "parquet", "sav", "sql", "sqlite", "sqlite3", "ldf", "json", "xml", "yaml", "yml"),
    "Web Files": ("asp", "aspx", "cer", "cfm", "cgi", "css", "htm", "html", "js", "jsx",  "less","mhtml", "part", "pl", "php", "rss", "scss", "sass", "svelte", "ts", "tsx", "url", "vue", "wasm", "webmanifest", "webloc", "xhtml"),
    "System Related File": ("bak", "cab", "cfg", "cpl", "cur", "cat", "dll", "dmp", "drv", "ds_store", "dylib", "icns", "ico", "ini", "iso", "img", "inf", "lnk", "msi", "mui", "nfo", "plist", "reg", "sys", "so", "tmp", "thumbs.db", "vhd", "vhdx", "vmdk"),
    "Archives & Compressed Files":("arj", "ace", "bz2", "cab", "gz", "rar", "lz", "lzma", "tar", "tgz", "xz", "zst", "zip", "z", "7z"),
    "Code & Development": ("c", "cpp", "cs", "dart", "dockerfile", "env", "go", "groovy", "gitignore", "h", "hpp", "java", "kt", "kts", "lua", "m", "r", "rs", "swift", "scala", "toml"),
}


def _destination_folder(folder, source):
    #Create and name the destination folder
    extension = source.suffix[1:].lower()
    category = next(
        (name for name, extensions in EXTENSION_FOLDER_NAMES.items() if extension in extensions),
        "Other",
    )
    return folder / category / (extension or "No extension")


def _move_unique(source, destination_folder):
    """Reserve a unique name before copying, then remove the source on success."""
    destination = destination_folder / source.name
    number = 1
    while True:
        try:
            output = destination.open("xb")
            break
        except FileExistsError:
            destination = destination_folder / f"{source.stem} ({number}){source.suffix}"
            number += 1
    try:
        with output, source.open("rb") as input_file:
            shutil.copyfileobj(input_file, output)
        shutil.copystat(source, destination)
    except OSError:
        destination.unlink()
        raise
    try:
        source.unlink()
    except OSError as exc:
        raise OSError(f"Copied to {destination}, but could not remove the original: {exc}") from exc
    return destination


def organize_files(folder, include_subfolders=False, logger=print, progress_callback=None, cancel_event=None):
    """Move files into category/extension folders, optionally collecting subfolders."""
    if not folder or not os.path.isdir(folder):
        logger(f"[ERROR] Invalid folder: {folder!r}")
        return
    root = Path(os.path.abspath(folder))
    if cancel_event and cancel_event.is_set():
        logger("[INFO] File organization cancelled.")
        return

    def scan_error(error):
        raise error

    try:
        files = []
        for current, dirs, names in os.walk(root, onerror=scan_error):
            if cancel_event and cancel_event.is_set():
                logger("[INFO] File organization cancelled.")
                return
            dirs.sort()
            for name in sorted(names):
                source = Path(current) / name
                if source.is_symlink():
                    logger(f"[INFO] Skipping symbolic link: {source}")
                elif source.is_file() and source.parent != _destination_folder(root, source):
                    files.append(source)
            if not include_subfolders:
                break
    except OSError as exc:
        logger(f"[ERROR] Cannot scan folder: {exc}")
        return

    moved = 0
    for index, source in enumerate(files, 1):
        if cancel_event and cancel_event.is_set():
            logger(f"[INFO] File organization cancelled after moving {moved} files.")
            return
        target = _destination_folder(root, source)
        try:
            for directory in (target.parent, target):
                if directory.is_symlink():
                    raise OSError(f"Destination is a symbolic link: {directory}")
                directory.mkdir(exist_ok=True)
            destination = _move_unique(source, target)
            moved += 1
            logger(f"Moved {source} -> {destination}")
        except OSError as exc:
            logger(f"[ERROR] Could not move {source}: {exc}")
        if progress_callback:
            progress_callback(int(index * 100 / len(files)))
    if not files and progress_callback:
        progress_callback(100)
    logger(f"[INFO] Moved {moved} of {len(files)} files.")


def run_file_organization():
    """CLI I/O menu"""
    print("\n=== File Organization Tool ===\n")
    folder = input("Enter folder path to organize: ").strip()
    if not folder:
        return
    include = input("Include subfolders? (y/n): ").strip().lower() == "y"
    print("Files will be moved into category and extension folders in the selected folder.")
    if input("Continue? (y/n): ").strip().lower() == "y":
        organize_files(folder, include_subfolders=include)


def run_dialog(app):
    """GUI with custom logger support"""
    from image_multitool.core.helpers import select_folder, start_tool_task

    folder = select_folder("Select folder to organize")
    if not folder:
        return
    include = app.ask_yes_no("Include subfolders?", "Include files from subfolders?")
    if not app.ask_yes_no(
        "Organize files",
        "Move files into category and extension folders in the selected folder?",
    ):
        return
    start_tool_task(
        app, organize_files, f"Organizing files in {folder}",
        folder=folder, include_subfolders=include,
    )


if __name__ == "__main__":
    run_file_organization()
