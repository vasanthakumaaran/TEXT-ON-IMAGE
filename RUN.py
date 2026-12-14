import io
import os
import zipfile
import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageDraw, ImageFont
import openpyxl

# --- Configuration ---
XLSX_FILE = None                   # None = opens file picker window; or set a path like "students.xlsx"
SHEET_NAME = None                  # None = active sheet, or pass a specific sheet name
NAME_COL_INDEX = 0                 # 0 = Column A, 1 = Column B, etc.
PHOTO_COL_INDEX = None             # Optional: e.g. 1 for Column B; None = match by row only
MAX_SIZE_KB = 40                   # Target maximum size per photo in KB
MAX_BYTES = MAX_SIZE_KB * 1024
FONT_PATH = None                   # Optional: custom .ttf path if needed


def choose_xlsx_file():
    """Open a Windows file dialog to pick an .xlsx workbook."""
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    file_path = filedialog.askopenfilename(
        title="Select Student Excel File",
        filetypes=[("Excel Workbook", "*.xlsx")],
    )
    root.destroy()
    return file_path


def load_font(size):
    """Load Times New Roman (Bold first, then Regular) on Windows 11 with safe fallbacks."""
    candidates = [
        FONT_PATH,
        "C:/Windows/Fonts/timesbd.ttf",
        "C:/Windows/Fonts/times.ttf",
        "timesbd.ttf",
        "times.ttf",
        "Times New Roman Bold.ttf",
        "Times New Roman.ttf",
    ]
    for path in candidates:
        if path and os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def draw_name_on_image(img, name):
    """Render photo in a grey frame with a solid white bottom strip and centered name (no date)."""
    base = img.convert("RGB")
    orig_w, orig_h = base.size

    border_px = max(4, int(min(orig_w, orig_h) * 0.015))
    strip_h = max(36, int(orig_h * 0.14))

    canvas_w = orig_w + border_px * 2
    canvas_h = orig_h + strip_h + border_px * 2

    canvas = Image.new("RGB", (canvas_w, canvas_h), (110, 110, 110))
    draw = ImageDraw.Draw(canvas)

    photo_x = border_px
    photo_y = border_px
    canvas.paste(base, (photo_x, photo_y))

    strip_left = border_px
    strip_top = photo_y + orig_h
    strip_right = canvas_w - border_px
    strip_bottom = canvas_h - border_px
    draw.rectangle(
        [(strip_left, strip_top), (strip_right, strip_bottom)],
        fill=(255, 255, 255),
    )

    label_text = name.strip().upper()
    max_text_w = int((strip_right - strip_left) * 0.90)
    max_text_h = int(strip_h * 0.65)

    font_size = max(14, int(strip_h * 0.45))
    font = load_font(font_size)

    while font_size > 10:
        font = load_font(font_size)
        bbox = draw.textbbox((0, 0), label_text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        if text_w <= max_text_w and text_h <= max_text_h:
            break
        font_size -= 2

    bbox = draw.textbbox((0, 0), label_text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    text_x = strip_left + ((strip_right - strip_left) - text_w) / 2 - bbox[0]
    text_y = strip_top + (strip_h - text_h) / 2 - bbox[1]

    draw.text((text_x, text_y), label_text, fill=(15, 15, 15), font=font)
    return canvas


def encode_under_limit(img, max_bytes):
    """Encode image as JPEG under max_bytes by lowering quality and, if needed, dimensions."""
    current_img = img.copy()
    data = b""

    for _ in range(8):
        for quality in range(85, 14, -5):
            buf = io.BytesIO()
            current_img.save(
                buf,
                format="JPEG",
                quality=quality,
                optimize=True,
                progressive=True,
            )
            data = buf.getvalue()
            if len(data) <= max_bytes:
                return data

        new_w = max(80, int(current_img.width * 0.8))
        new_h = max(80, int(current_img.height * 0.8))
        if (new_w, new_h) == current_img.size:
            break
        current_img = current_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    return data


def extract_row_images(ws):
    """Map 1-based worksheet row numbers to embedded image bytes."""
    row_images = {}
    images = getattr(ws, "_images", [])

    for img in images:
        anchor = getattr(img, "anchor", None)
        marker = getattr(anchor, "_from", None)
        if marker is None:
            continue

        row_1_based = marker.row + 1
        col_0_based = marker.col

        if PHOTO_COL_INDEX is not None and col_0_based != PHOTO_COL_INDEX:
            continue

        if row_1_based not in row_images:
            row_images[row_1_based] = img._data()

    return row_images


def main():
    input_xlsx = XLSX_FILE if XLSX_FILE else choose_xlsx_file()

    if not input_xlsx:
        print("No Excel file selected.")
        return

    if not os.path.exists(input_xlsx):
        print(f"Workbook '{input_xlsx}' not found.")
        return

    xlsx_dir = os.path.dirname(os.path.abspath(input_xlsx))
    base_no_ext = os.path.splitext(os.path.basename(input_xlsx))[0]
    output_zip = os.path.join(xlsx_dir, f"{base_no_ext}.zip")

    wb = openpyxl.load_workbook(input_xlsx, data_only=True)
    ws = wb[SHEET_NAME] if SHEET_NAME else wb.active

    row_images = extract_row_images(ws)
    processed_count = 0
    missing_photos = []

    with zipfile.ZipFile(output_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for row_idx in range(1, ws.max_row + 1):
            cell_val = ws.cell(row=row_idx, column=NAME_COL_INDEX + 1).value
            if cell_val is None:
                continue

            name = str(cell_val).strip()
            if not name:
                continue

            if row_idx == 1 and name.lower() in {"name", "student name", "student_name", "names"}:
                continue

            img_bytes = row_images.get(row_idx)
            if img_bytes is None:
                missing_photos.append(name)
                continue

            with Image.open(io.BytesIO(img_bytes)) as raw_img:
                labeled_img = draw_name_on_image(raw_img, name)
                jpeg_bytes = encode_under_limit(labeled_img, MAX_BYTES)

            clean_name = name.replace("/", "_").replace("\\", "_")
            safe_filename = f"{clean_name}.jpg"
            zf.writestr(safe_filename, jpeg_bytes)
            processed_count += 1
            print(f"Added {safe_filename} ({len(jpeg_bytes) / 1024:.1f} KB)")

    print(f"\nDone! Created '{output_zip}' with {processed_count} photo(s).")
    if missing_photos:
        print("Missing photos for:", ", ".join(missing_photos))


if __name__ == "__main__":
    main()
