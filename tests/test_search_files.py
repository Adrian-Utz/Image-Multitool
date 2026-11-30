import os
import shutil
from pathlib import Path
from image_multitool.tools.files.search_files import filename_matches_search_term, search_files_gui, search_files

#Test for filename_matches_search_term function

def test_filename_matches_search_term():
    filenames = [
        'abc123',
        'abc12',
        'acb123345',
        'abc123_alt',
        'john-abc123.jpg',
        'johns-abc123',
        'abc123.pdf',
        'xabc123',
        'abc123x',
    ]
    term = 'abc123'
    matched = [f for f in filenames if filename_matches_search_term(f, term)]

    assert matched == ['abc123', 'abc123_alt', 'john-abc123.jpg', 'johns-abc123', 'abc123.pdf']


def test_search_files_gui_reports_unmatched_terms(tmp_path):
    (tmp_path / 'alpha.txt').write_text('alpha', encoding='utf-8')
    (tmp_path / 'beta.txt').write_text('beta', encoding='utf-8')

    messages = []

    def logger(message):
        messages.append(str(message))

    search_files_gui(
        folder=str(tmp_path),
        search_terms=['alpha', 'gamma', 'delta'],
        include_subfolders=False,
        copy=False,
        parent_dest=str(tmp_path),
        logger=logger,
    )

    combined_output = '\n'.join(messages)
    assert 'Unmatched search terms' in combined_output
    assert 'gamma' in combined_output
    assert 'delta' in combined_output


def test_search_files_reports_unmatched_terms_from_txt_file(monkeypatch, tmp_path, capsys):
    terms_file = tmp_path / 'terms.txt'
    terms_file.write_text('alpha\ngamma\n', encoding='utf-8')
    (tmp_path / 'alpha.txt').write_text('alpha', encoding='utf-8')

    monkeypatch.chdir(tmp_path)
    responses = iter(['terms.txt', '.', 'n', 'n', 'y'])
    monkeypatch.setattr('builtins.input', lambda prompt='': next(responses))

    search_files()

    captured = capsys.readouterr()
    assert 'Unmatched search terms' in captured.out
    assert 'gamma' in captured.out
