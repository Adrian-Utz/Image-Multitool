import os
import shutil
import sys
import time
from pathlib import Path

# Check dependencies
try:
    from PIL import Image
except Exception:
    print('Pillow not installed — skipping image tests')
    Image = None

try:
    import pandas as pd
except Exception:
    print('pandas not installed — skipping excel tests')
    pd = None

try:
    import requests
except Exception:
    print('requests not installed — skipping download tests')
    requests = None

import image_multitool.tools.images.image_reformatting as ir
import image_multitool.tools.excel.rename_wt_excel as rn
import image_multitool.tools.excel.web_downloading as wd

BASE = Path('smoke_ext')
if BASE.exists():
    shutil.rmtree(BASE)
BASE.mkdir()

# Image conversion test
if Image:
    img_dir = BASE / 'images'
    img_dir.mkdir()
    img_path = img_dir / 'test.png'
    # Create a simple red PNG
    Image.new('RGBA', (100, 50), (255, 0, 0, 255)).save(img_path)
    print(f'Created test image at {img_path}')

    # Convert to jpg
    ir.batch_convert_in_folder(str(img_dir), '.jpg', compress=False, resize=(50,50), logger=print)
    converted = img_dir / 'converted_to_jpg'
    if converted.exists():
        print('Image conversion output found:', list(converted.iterdir()))
    else:
        print('Image conversion output not found')
else:
    print('Skipping image conversion test')

# Excel rename test
if pd and Image:
    excel_dir = BASE / 'rename_test'
    excel_dir.mkdir()
    # create a jpg file to be matched
    (excel_dir / '4352019.jpg').write_text('dummy')

    df = pd.DataFrame({
        'image': ['4352019'],
        'sku': ['SKU123']
    })
    excel_path = excel_dir / 'images.xlsx'
    df.to_excel(excel_path, index=False)
    print('Created Excel for rename test at', excel_path)

    rn.rename_from_excel_gui(str(excel_path), 'image', 'sku', preserve_variants=False, folder_path=str(excel_dir), output_folder='renamed_by_sku', logger=print)
    out_dir = excel_dir / 'renamed_by_sku'
    print('Rename output exists:', out_dir.exists(), list(out_dir.iterdir()) if out_dir.exists() else None)
else:
    print('Skipping rename test (missing pandas or Pillow)')

# Downloader test using local HTTP server
if requests and pd:
    dl_dir = BASE / 'downloader'
    dl_dir.mkdir(exist_ok=True)
    out_dir = dl_dir / 'out'
    out_dir.mkdir(exist_ok=True)
    # create image to serve
    server_img = dl_dir / 'serve.png'
    if Image:
        Image.new('RGB', (10,10), (0,255,0)).save(server_img)
    else:
        server_img.write_bytes(b'PNGDATA')

    # create excel with URL to local server 
    excel_dl = dl_dir / 'downloads.xlsx'
    df = pd.DataFrame({'img': ['http://localhost:9999/serve.png']})
    df.to_excel(str(excel_dl), index=False)  # use absolute path before chdir

    # start a local http server serving dl_dir
    import http.server, socketserver, threading

    class SilentHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

    current = os.getcwd()
    os.chdir(str(dl_dir))
    server = socketserver.TCPServer(('localhost', 0), SilentHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    print('Started local HTTP server on port', port)

    # update excel with correct URL using absolute path
    os.chdir(current)  # switch back before write
    df = pd.DataFrame({'img': [f'http://localhost:{port}/serve.png']})
    df.to_excel(str(excel_dl), index=False)

    try:
        wd.download_from_excel(str(excel_dl), ['img'], rename_column=None, output_folder=str(out_dir), max_workers=2, logger=print, use_tqdm=False)
    except Exception as e:
        print('Downloader raised:', e)

    server.shutdown()
    print('Downloader output:', list(out_dir.iterdir()) if out_dir.exists() else 'none')
else:
    print('Skipping downloader test (missing requests or pandas)')

print('\nExtended smoke tests complete')
