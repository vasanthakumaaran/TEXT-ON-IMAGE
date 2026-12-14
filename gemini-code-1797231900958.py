import csv
import io
import os
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# --- Configuration ---
CSV_FILE = "students.csv"          # First column should contain student names
PHOTOS_DIR = Path("photos")        # Folder containing original student photos
OUTPUT_ZIP = "student_photos.zip"  # Final single ZIP output
MAX_SIZE_KB = 40                   # Target maximum size per photo in KB
MAX_BYTES = MAX_SIZE_KB * 1024
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
FONT_PATH = None                   # Optional: custom .ttf path if needed


def load_font(size: int) -> ImageFont.ImageFont:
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


def find_student_photo(student_name: str, photos_dir: Path) -> Path | None:
    """Find a photo matching the student's name (case-insensitive, spaces or underscores)."""
    normalized_target = student_name.strip().lower()
    alt_target = normalized_target.replace(" ", "_")

    if not photos_dir.exists():
        return None

    for file_path in photos_dir.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in IMAGE_EXTENSIONS:
            stem = file_path.stem.strip().lower()
            if stem in (normalized_target, alt_target):
                return file_path
    return None


def draw_name_on_image(img: Image.Image, name: str) -> Image.Image:
    """Render photo in a grey frame with a solid white bottom strip and centered name (no date)."""
    base = img.convert("RGB")
    orig_w, orig_h = base.size

    border_px = max(4, int(min(orig_w, orig_h) * 0.015))
    strip_h = max(36, int(orig_h * 0.14))

    canvas_w = orig_w + border_px * 2
    canvas_h = orig_h + strip_h + border_px * 2

    # Grey outer border fill
    canvas = Image.new("RGB", (canvas_w, canvas_h), (110, 110, 110))
    draw = ImageDraw.Draw(canvas)

    # Paste original portrait inside the top border
    photo_x = border_px
    photo_y = border_px
    canvas.paste(base, (photo_x, photo_y))

    # Solid white bottom strip inside the outer border
    strip_left = border_px
    strip_top = photo_y + orig_h
    strip_right = canvas_w - border_px
    strip_bottom = canvas_h - border_px
    draw.rectangle(
        [(strip_left, strip_top), (strip_right, strip_bottom)],
        fill=(255, 255, 255),
    )

    # Uppercase name without date, auto-scaled to fit inside the white strip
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


def encode_under_limit(img: Image.Image, max_bytes: int) -> bytes:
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


def read_student_names(csv_path: str) -> list[str]:
    """Read student names from the first column of the CSV file."""
    names = []
    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row_idx, row in enumerate(reader):
            if not row:
                continue
            cell = row[0].strip()
            if not cell:
                continue
            if row_idx == 0 and cell.lower() in {"name", "student name", "student_name", "names"}:
                continue
            names.append(cell)
    return names


def main() -> None:
    if not os.path.exists(CSV_FILE):
        print(f"CSV file '{CSV_FILE}' not found.")
        return

    student_names = read_student_names(CSV_FILE)
    if not student_names:
        print("No student names found in the first column.")
        return

    processed_count = 0
    missing_photos = []

    with zipfile.ZipFile(OUTPUT_ZIP, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in student_names:
            photo_path = find_student_photo(name, PHOTOS_DIR)
            if photo_path is None:
                missing_photos.append(name)
                continue

            with Image.open(photo_path) as raw_img:
                labeled_img = draw_name_on_image(raw_img, name)
                jpeg_bytes = encode_under_limit(labeled_img, MAX_BYTES)

            safe_filename = f"{name.strip().replace('/', '_').replace('\\\\', '_')}.jpg"
            zf.writestr(safe_filename, jpeg_bytes)
            processed_count += 1
            print(f"Added {safe_filename} ({len(jpeg_bytes) / 1024:.1f} KB)")

    print(f"\nDone! Created '{OUTPUT_ZIP}' with {processed_count} photo(s).")
    if missing_photos:
        print("Missing photos for:", ", ".join(missing_photos))


if __name__ == "__main__":
    main()