from pathlib import Path

import pandas as pd

from image_multitool.tools.excel.rename_wt_excel import rename_from_excel_gui


def test_renames_variants_with_sequential_letters(tmp_path):
    for filename in ("product.jpg", "product_C1.jpg", "product_C3.jpg"):
        (tmp_path / filename).write_text("image")

    excel_file = tmp_path / "images.xlsx"
    pd.DataFrame({"image": ["product"], "sku": ["SKU123"]}).to_excel(excel_file, index=False)

    rename_from_excel_gui(
        str(excel_file),
        "image",
        "sku",
        preserve_variants=True,
        folder_path=str(tmp_path),
        logger=lambda message: None,
    )

    output_names = sorted(path.name for path in Path(tmp_path / "renamed_by_sku").iterdir())
    assert output_names == ["SKU123.jpg", "SKU123_A.jpg", "SKU123_B.jpg"]