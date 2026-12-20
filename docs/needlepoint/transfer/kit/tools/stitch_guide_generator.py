#!/usr/bin/env python3
"""
Stitch Guide Generator

Creates a printable PDF stitch guide with:
- Cover page with F&T logo and pattern title
- Grid preview page showing the pattern with stitch grid overlay
- Pattern pages for different mesh sizes (12-count, 13-mesh, 18-mesh)
- Each page scaled correctly for print at 100%

Usage:
    python3 -m tools.stitch_guide_generator "pattern.png" --title "Pattern Name"
    python3 -m tools.stitch_guide_generator "pattern.png" --title "Pattern Name" --logo "logo.svg"

Output:
    Creates a PDF stitch guide with all mesh sizes properly scaled for printing.
"""

import sys
import argparse
from pathlib import Path
from io import BytesIO

try:
    from PIL import Image, ImageDraw, ImageFont
    import numpy as np
except ImportError:
    print("Error: This script requires Pillow and NumPy.")
    print("Install with: pip3 install Pillow numpy")
    sys.exit(1)

try:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.pdfgen import canvas
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
except ImportError:
    print("Error: This script requires ReportLab for PDF generation.")
    print("Install with: pip3 install reportlab")
    sys.exit(1)

try:
    import cairosvg
    HAS_CAIROSVG = True
except ImportError:
    HAS_CAIROSVG = False
    print("Warning: cairosvg not installed. SVG logo support disabled.")
    print("Install with: pip3 install cairosvg")


# Constants
WHITE_THRESHOLD = 250
DPI = 300

# F&T Brand Colors
FT_GREEN_PRIMARY = "#255B2C"
FT_GREEN_SECONDARY = "#356B45"
FT_GREEN_DARK = "#1A4220"
FT_OLIVE = "#5D4F29"
FT_GRAY_DARK = "#3D3D3D"
FT_GRAY_MED = "#5A5A5A"
FT_GRAY_LIGHT = "#B8B8B8"
FT_OFF_WHITE = "#F7F5F2"
FT_WHITE = "#FEFEFE"

# Mesh configurations: (name, stitches per inch)
MESH_SIZES = [
    ("12-count", 12),
    ("13-mesh", 13),
    ("18-mesh", 18),
]


def register_fonts():
    """Register custom fonts if available."""
    # Try to register Crimson Pro and Outfit fonts
    font_paths = [
        "/System/Library/Fonts",
        "/Library/Fonts",
        "~/Library/Fonts",
    ]

    # For now, use system fonts that are similar
    # Crimson Pro -> Times/Georgia (serif)
    # Outfit -> Helvetica (sans-serif)
    return {
        'headline': 'Helvetica-Bold',
        'headline_regular': 'Helvetica',
        'body': 'Helvetica',
        'body_light': 'Helvetica',
        'body_semibold': 'Helvetica-Bold',
    }


def is_white(color):
    """Check if a color is white (or very close to white)."""
    return all(c >= WHITE_THRESHOLD for c in color[:3])


def find_content_bounds(img_array):
    """Find the bounding box of non-white content."""
    if len(img_array.shape) == 3:
        is_white_px = np.all(img_array[:, :, :3] >= WHITE_THRESHOLD, axis=2)
    else:
        is_white_px = img_array >= WHITE_THRESHOLD

    non_white_rows = np.any(~is_white_px, axis=1)
    non_white_cols = np.any(~is_white_px, axis=0)

    if not np.any(non_white_rows):
        return 0, 0, img_array.shape[1], img_array.shape[0]

    top = np.argmax(non_white_rows)
    bottom = len(non_white_rows) - np.argmax(non_white_rows[::-1])
    left = np.argmax(non_white_cols)
    right = len(non_white_cols) - np.argmax(non_white_cols[::-1])

    return left, top, right, bottom


def apply_palette(colors, palette):
    """
    Map all pixels to the nearest color in a palette.

    Args:
        colors: numpy array of shape (rows, cols, 3)
        palette: list of RGB tuples, e.g., [(255, 0, 128), (255, 200, 220), (255, 255, 255)]

    Returns: colors array with each pixel mapped to nearest palette color
    """
    num_rows, num_cols = colors.shape[:2]
    palette_array = np.array(palette)
    result = colors.copy()

    for row in range(num_rows):
        for col in range(num_cols):
            pixel = colors[row, col]
            # Find nearest palette color by Euclidean distance
            distances = np.sqrt(np.sum((palette_array - pixel) ** 2, axis=1))
            nearest_idx = np.argmin(distances)
            result[row, col] = palette_array[nearest_idx]

    return result


def sample_colors(img_array, num_cols, num_rows):
    """Sample colors from the image at specified stitch resolution."""
    height, width = img_array.shape[:2]
    content_left, content_top, content_right, content_bottom = find_content_bounds(img_array)
    content_width = content_right - content_left
    content_height = content_bottom - content_top

    pixel_width = content_width / num_cols
    pixel_height = content_height / num_rows

    colors = np.zeros((num_rows, num_cols, 3), dtype=np.uint8)

    for row in range(num_rows):
        for col in range(num_cols):
            center_x = content_left + int((col + 0.5) * pixel_width)
            center_y = content_top + int((row + 0.5) * pixel_height)

            sample_radius = max(1, int(min(pixel_width, pixel_height) * 0.1))
            sx1 = max(0, center_x - sample_radius)
            sx2 = min(width, center_x + sample_radius + 1)
            sy1 = max(0, center_y - sample_radius)
            sy2 = min(height, center_y + sample_radius + 1)

            region = img_array[sy1:sy2, sx1:sx2, :3]
            color = np.median(region.reshape(-1, 3), axis=0).astype(np.uint8)
            colors[row, col] = color

    return colors


def find_interior_mask(colors):
    """Find which white pixels are interior (should stay opaque)."""
    from collections import deque

    num_rows, num_cols = colors.shape[:2]
    is_white_pixel = np.zeros((num_rows, num_cols), dtype=bool)

    for row in range(num_rows):
        for col in range(num_cols):
            is_white_pixel[row, col] = is_white(colors[row, col])

    visited = np.zeros((num_rows, num_cols), dtype=bool)
    background_white = np.zeros((num_rows, num_cols), dtype=bool)
    queue = deque()

    # Add edge white pixels
    for col in range(num_cols):
        if is_white_pixel[0, col]:
            queue.append((0, col))
            visited[0, col] = True
        if is_white_pixel[num_rows-1, col]:
            queue.append((num_rows-1, col))
            visited[num_rows-1, col] = True

    for row in range(num_rows):
        if is_white_pixel[row, 0]:
            queue.append((row, 0))
            visited[row, 0] = True
        if is_white_pixel[row, num_cols-1]:
            queue.append((row, num_cols-1))
            visited[row, num_cols-1] = True

    # Flood fill
    while queue:
        row, col = queue.popleft()
        background_white[row, col] = True
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = row + dr, col + dc
            if 0 <= nr < num_rows and 0 <= nc < num_cols:
                if not visited[nr, nc] and is_white_pixel[nr, nc]:
                    visited[nr, nc] = True
                    queue.append((nr, nc))

    return is_white_pixel & ~background_white


def create_pattern_image(colors, pixels_per_stitch, cut_border=3):
    """Create a pattern image at the specified resolution with cut border."""
    num_rows, num_cols = colors.shape[:2]
    interior_mask = find_interior_mask(colors)

    out_width = num_cols * pixels_per_stitch
    out_height = num_rows * pixels_per_stitch

    output = np.zeros((out_height, out_width, 4), dtype=np.uint8)

    for row in range(num_rows):
        for col in range(num_cols):
            color = colors[row, col]
            x1 = col * pixels_per_stitch
            x2 = (col + 1) * pixels_per_stitch
            y1 = row * pixels_per_stitch
            y2 = (row + 1) * pixels_per_stitch

            output[y1:y2, x1:x2, 0] = color[0]
            output[y1:y2, x1:x2, 1] = color[1]
            output[y1:y2, x1:x2, 2] = color[2]

            if is_white(color) and not interior_mask[row, col]:
                output[y1:y2, x1:x2, 3] = 0
            else:
                output[y1:y2, x1:x2, 3] = 255

    img = Image.fromarray(output, mode='RGBA')

    # Add cut border if specified
    if cut_border > 0:
        draw = ImageDraw.Draw(img)

        # Find content bounds
        min_row, max_row = num_rows, 0
        min_col, max_col = num_cols, 0
        for row in range(num_rows):
            for col in range(num_cols):
                if not (is_white(colors[row, col]) and not interior_mask[row, col]):
                    min_row = min(min_row, row)
                    max_row = max(max_row, row)
                    min_col = min(min_col, col)
                    max_col = max(max_col, col)

        if max_row >= min_row and max_col >= min_col:
            # Add margin (in stitches)
            border_top = max(0, min_row - cut_border)
            border_bottom = min(num_rows - 1, max_row + cut_border)
            border_left = max(0, min_col - cut_border)
            border_right = min(num_cols - 1, max_col + cut_border)

            # Convert to pixels
            px_left = border_left * pixels_per_stitch
            px_right = (border_right + 1) * pixels_per_stitch - 1
            px_top = border_top * pixels_per_stitch
            px_bottom = (border_bottom + 1) * pixels_per_stitch - 1

            # Draw border rectangle
            line_color = (100, 100, 100, 255)
            draw.rectangle([px_left, px_top, px_right, px_bottom],
                          outline=line_color, width=2)

            # Corner marks
            mark_length = 15
            for corner_x, corner_y, dx, dy in [
                (px_left, px_top, 1, 1),
                (px_right, px_top, -1, 1),
                (px_left, px_bottom, 1, -1),
                (px_right, px_bottom, -1, -1)
            ]:
                draw.line([(corner_x, corner_y), (corner_x + dx * mark_length, corner_y)],
                         fill=line_color, width=3)
                draw.line([(corner_x, corner_y), (corner_x, corner_y + dy * mark_length)],
                         fill=line_color, width=3)

    return img


def create_gridded_pattern_image(colors, pixels_per_stitch, grid_color=(100, 100, 100, 180)):
    """Create a pattern image with grid lines overlaid."""
    num_rows, num_cols = colors.shape[:2]
    interior_mask = find_interior_mask(colors)

    out_width = num_cols * pixels_per_stitch
    out_height = num_rows * pixels_per_stitch

    # Create base pattern
    output = np.zeros((out_height, out_width, 4), dtype=np.uint8)

    for row in range(num_rows):
        for col in range(num_cols):
            color = colors[row, col]
            x1 = col * pixels_per_stitch
            x2 = (col + 1) * pixels_per_stitch
            y1 = row * pixels_per_stitch
            y2 = (row + 1) * pixels_per_stitch

            output[y1:y2, x1:x2, 0] = color[0]
            output[y1:y2, x1:x2, 1] = color[1]
            output[y1:y2, x1:x2, 2] = color[2]

            if is_white(color) and not interior_mask[row, col]:
                # Light gray background for transparent areas so grid shows
                output[y1:y2, x1:x2, 0] = 245
                output[y1:y2, x1:x2, 1] = 245
                output[y1:y2, x1:x2, 2] = 245
                output[y1:y2, x1:x2, 3] = 255
            else:
                output[y1:y2, x1:x2, 3] = 255

    img = Image.fromarray(output, mode='RGBA')
    draw = ImageDraw.Draw(img)

    # Draw grid lines
    grid_line_color = grid_color

    # Vertical lines
    for col in range(num_cols + 1):
        x = col * pixels_per_stitch
        # Thicker line every 10 stitches
        width = 2 if col % 10 == 0 else 1
        draw.line([(x, 0), (x, out_height)], fill=grid_line_color, width=width)

    # Horizontal lines
    for row in range(num_rows + 1):
        y = row * pixels_per_stitch
        width = 2 if row % 10 == 0 else 1
        draw.line([(0, y), (out_width, y)], fill=grid_line_color, width=width)

    return img


def get_unique_colors(colors):
    """Extract unique colors from the pattern, excluding white/background."""
    unique = {}
    num_rows, num_cols = colors.shape[:2]
    interior_mask = find_interior_mask(colors)

    for row in range(num_rows):
        for col in range(num_cols):
            color = tuple(colors[row, col])
            # Skip background white
            if is_white(colors[row, col]) and not interior_mask[row, col]:
                continue
            if color not in unique:
                unique[color] = 0
            unique[color] += 1

    # Sort by count (most used first)
    sorted_colors = sorted(unique.items(), key=lambda x: -x[1])
    return [c[0] for c in sorted_colors]


def create_symbol_pattern_image(colors, pixels_per_stitch, grid_color=(100, 100, 100, 180), show_color_bg=True):
    """Create a pattern image with symbols for each color, optionally with color backgrounds."""
    num_rows, num_cols = colors.shape[:2]
    interior_mask = find_interior_mask(colors)

    # Get unique colors and assign symbols
    unique_colors = get_unique_colors(colors)

    # Symbol characters - using simple ASCII that renders well
    symbols = ['●', '■', '▲', '◆', '★', '○', '□', '△', '◇', '☆',
               '+', 'X', '/', '\\', '|', '-', '#', '@', '&', '%']

    color_to_symbol = {}
    for i, color in enumerate(unique_colors):
        color_to_symbol[color] = symbols[i % len(symbols)]

    out_width = num_cols * pixels_per_stitch
    out_height = num_rows * pixels_per_stitch

    # Create white background
    img = Image.new('RGBA', (out_width, out_height), (255, 255, 255, 255))
    draw = ImageDraw.Draw(img)

    # Try to load a font for symbols
    font_size = max(8, pixels_per_stitch - 4)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", font_size)
    except:
        font = ImageFont.load_default()

    # Draw cells with color backgrounds and symbols
    for row in range(num_rows):
        for col in range(num_cols):
            color = tuple(colors[row, col])
            x1 = col * pixels_per_stitch
            y1 = row * pixels_per_stitch
            x2 = x1 + pixels_per_stitch
            y2 = y1 + pixels_per_stitch

            # Skip background white cells (leave white)
            if is_white(colors[row, col]) and not interior_mask[row, col]:
                continue

            # Draw color background if enabled
            if show_color_bg:
                draw.rectangle([x1, y1, x2, y2], fill=color + (255,))

            # Get symbol for this color
            symbol = color_to_symbol.get(color, '?')

            # Determine text color based on background brightness
            brightness = (int(color[0]) * 299 + int(color[1]) * 587 + int(color[2]) * 114) / 1000
            text_color = (0, 0, 0, 255) if brightness > 128 else (255, 255, 255, 255)

            # Center symbol in cell
            bbox = draw.textbbox((0, 0), symbol, font=font)
            text_width = bbox[2] - bbox[0]
            text_height = bbox[3] - bbox[1]

            text_x = x1 + (pixels_per_stitch - text_width) / 2
            text_y = y1 + (pixels_per_stitch - text_height) / 2 - 2

            draw.text((text_x, text_y), symbol, fill=text_color, font=font)

    # Draw grid lines
    for col in range(num_cols + 1):
        x = col * pixels_per_stitch
        width = 2 if col % 10 == 0 else 1
        draw.line([(x, 0), (x, out_height)], fill=grid_color, width=width)

    for row in range(num_rows + 1):
        y = row * pixels_per_stitch
        width = 2 if row % 10 == 0 else 1
        draw.line([(0, y), (out_width, y)], fill=grid_color, width=width)

    return img, color_to_symbol, unique_colors


def load_svg_as_image(svg_path, width=None, height=None):
    """Load an SVG file and convert to PIL Image."""
    if not HAS_CAIROSVG:
        return None

    try:
        # Convert SVG to PNG in memory
        png_data = cairosvg.svg2png(
            url=str(svg_path),
            output_width=width,
            output_height=height
        )
        return Image.open(BytesIO(png_data))
    except Exception as e:
        print(f"Warning: Could not load SVG: {e}")
        return None


def create_stitch_guide(pattern_path, title, logo_path=None, output_path=None, target_width_inches=6, palette=None):
    """
    Create a PDF stitch guide with cover page and pattern pages.

    Args:
        pattern_path: Path to the source pattern image
        title: Title for the pattern
        logo_path: Optional path to logo (SVG or image)
        output_path: Output PDF path (default: pattern_stitch_guide.pdf)
        target_width_inches: Target width in inches for the pattern
        palette: Optional list of RGB tuples to limit colors, e.g., [(255,0,128), (255,200,220), (255,255,255)]
    """
    pattern_path = Path(pattern_path)
    fonts = register_fonts()

    if not pattern_path.exists():
        raise FileNotFoundError(f"Pattern file not found: {pattern_path}")

    if output_path is None:
        output_path = pattern_path.parent / f"{pattern_path.stem}_stitch_guide.pdf"

    print(f"Creating stitch guide for: {pattern_path.name}")
    print(f"Title: {title}")

    # Load pattern image
    img = Image.open(pattern_path)
    img_array = np.array(img)

    # Calculate aspect ratio from content bounds
    left, top, right, bottom = find_content_bounds(img_array)
    content_width = right - left
    content_height = bottom - top
    aspect_ratio = content_height / content_width

    print(f"Pattern aspect ratio: {aspect_ratio:.2f}")

    # Load logo if provided
    logo_img = None
    if logo_path:
        logo_path = Path(logo_path)
        if logo_path.suffix.lower() == '.svg':
            logo_img = load_svg_as_image(logo_path, width=400)
        else:
            logo_img = Image.open(logo_path)

        if logo_img:
            print(f"Loaded logo: {logo_path.name}")

    # Create PDF
    c = canvas.Canvas(str(output_path), pagesize=letter)
    page_width, page_height = letter

    from reportlab.lib.utils import ImageReader

    # =========================================================================
    # COVER PAGE
    # =========================================================================

    # Draw logo at top (centered)
    logo_bottom_y = page_height - 1.5 * inch
    if logo_img:
        logo_buffer = BytesIO()
        logo_img.save(logo_buffer, format='PNG')
        logo_buffer.seek(0)
        logo_reader = ImageReader(logo_buffer)

        # Scale logo to reasonable size (1.5 inches wide)
        logo_display_width = 1.5 * inch
        logo_aspect = logo_img.height / logo_img.width
        logo_display_height = logo_display_width * logo_aspect

        logo_x = (page_width - logo_display_width) / 2
        logo_y = page_height - 1 * inch - logo_display_height
        logo_bottom_y = logo_y

        c.drawImage(logo_reader, logo_x, logo_y,
                   width=logo_display_width, height=logo_display_height,
                   preserveAspectRatio=True, mask='auto')

    # Title
    c.setFont(fonts['headline'], 32)
    c.setFillColor(HexColor(FT_GREEN_PRIMARY))
    title_y = logo_bottom_y - 0.6 * inch
    c.drawCentredString(page_width / 2, title_y, title)

    # Subtitle
    c.setFont(fonts['body'], 16)
    c.setFillColor(HexColor(FT_GRAY_MED))
    c.drawCentredString(page_width / 2, title_y - 0.4 * inch, "Needlepoint Stitch Guide")

    # Pattern info
    info_y = title_y - 1.2 * inch
    c.setFont(fonts['body'], 11)
    c.setFillColor(HexColor(FT_GRAY_DARK))
    c.drawCentredString(page_width / 2, info_y, f"Target width: {target_width_inches} inches")

    # Mesh size table
    c.setFont(fonts['body_semibold'], 11)
    c.setFillColor(HexColor(FT_GREEN_SECONDARY))
    c.drawCentredString(page_width / 2, info_y - 0.5 * inch, "This guide includes patterns for:")

    table_y = info_y - 0.9 * inch
    c.setFont(fonts['body'], 10)
    c.setFillColor(HexColor(FT_GRAY_DARK))

    for i, (mesh_name, stitches_per_inch) in enumerate(MESH_SIZES):
        num_stitches = int(target_width_inches * stitches_per_inch)
        num_stitches_h = int(num_stitches * aspect_ratio)
        actual_width = num_stitches / stitches_per_inch
        actual_height = num_stitches_h / stitches_per_inch

        line = f"{mesh_name}: {num_stitches} x {num_stitches_h} stitches ({actual_width:.1f}\" x {actual_height:.1f}\")"
        c.drawCentredString(page_width / 2, table_y - i * 0.28 * inch, line)

    # Instructions box
    instructions_y = table_y - 1.4 * inch

    c.setFont(fonts['body_semibold'], 11)
    c.setFillColor(HexColor(FT_GREEN_PRIMARY))
    c.drawCentredString(page_width / 2, instructions_y, "Printing Instructions")

    c.setFont(fonts['body'], 9)
    c.setFillColor(HexColor(FT_GRAY_DARK))
    instructions = [
        "1. Print each pattern page at 100% scale (no scaling)",
        "2. Verify size using the 1-inch scale bar",
        "3. Transfer pattern to canvas",
        "4. Each square = one stitch",
    ]

    for i, line in enumerate(instructions):
        c.drawCentredString(page_width / 2, instructions_y - 0.32 * inch - i * 0.24 * inch, line)

    # Footer
    c.setFont(fonts['body'], 8)
    c.setFillColor(HexColor(FT_GRAY_LIGHT))
    c.drawCentredString(page_width / 2, 0.5 * inch, "Flourish & Thrive Labs")

    c.showPage()

    # =========================================================================
    # GRID PREVIEW PAGE
    # =========================================================================

    print("  Generating grid preview page...")

    # Use 12-count for the preview (middle ground)
    preview_mesh = 12
    preview_cols = int(target_width_inches * preview_mesh)
    preview_rows = int(preview_cols * aspect_ratio)
    preview_colors = sample_colors(img_array, preview_cols, preview_rows)

    # Apply palette if specified
    if palette:
        print(f"  Applying {len(palette)}-color palette...")
        preview_colors = apply_palette(preview_colors, palette)

    # Create gridded image with higher resolution for clarity
    grid_pixels_per_stitch = 12  # Smaller cells for overview
    gridded_img = create_gridded_pattern_image(preview_colors, grid_pixels_per_stitch)

    # Page header
    c.setFont(fonts['headline'], 16)
    c.setFillColor(HexColor(FT_GREEN_PRIMARY))
    c.drawCentredString(page_width / 2, page_height - 0.6 * inch, f"{title} - Stitch Grid Preview")

    c.setFont(fonts['body'], 10)
    c.setFillColor(HexColor(FT_GRAY_MED))
    c.drawCentredString(page_width / 2, page_height - 0.85 * inch,
                       f"{preview_cols} x {preview_rows} stitches (12-count reference)")

    # Convert to bytes
    grid_buffer = BytesIO()
    gridded_img.save(grid_buffer, format='PNG')
    grid_buffer.seek(0)
    grid_reader = ImageReader(grid_buffer)

    # Calculate display size to fit on page
    usable_width = page_width - 1.5 * inch
    usable_height = page_height - 2.5 * inch

    img_aspect = gridded_img.height / gridded_img.width

    if usable_width * img_aspect <= usable_height:
        display_width = usable_width
        display_height = usable_width * img_aspect
    else:
        display_height = usable_height
        display_width = usable_height / img_aspect

    grid_x = (page_width - display_width) / 2
    grid_y = (page_height - display_height) / 2 - 0.2 * inch

    c.drawImage(grid_reader, grid_x, grid_y,
               width=display_width, height=display_height,
               preserveAspectRatio=True)

    # Note at bottom
    c.setFont(fonts['body'], 8)
    c.setFillColor(HexColor(FT_GRAY_MED))
    c.drawCentredString(page_width / 2, 0.6 * inch,
                       "Grid lines shown every stitch, with bold lines every 10 stitches")

    c.showPage()

    # =========================================================================
    # SYMBOL CHART PAGE
    # =========================================================================

    print("  Generating symbol chart page...")

    # Create symbol pattern image
    symbol_pixels_per_stitch = 12
    symbol_img, color_to_symbol, unique_colors = create_symbol_pattern_image(
        preview_colors, symbol_pixels_per_stitch
    )

    # Page header
    c.setFont(fonts['headline'], 16)
    c.setFillColor(HexColor(FT_GREEN_PRIMARY))
    c.drawCentredString(page_width / 2, page_height - 0.6 * inch, f"{title} - Symbol Chart")

    c.setFont(fonts['body'], 10)
    c.setFillColor(HexColor(FT_GRAY_MED))
    c.drawCentredString(page_width / 2, page_height - 0.85 * inch,
                       f"{preview_cols} x {preview_rows} stitches | {len(unique_colors)} colors")

    # Convert to bytes
    symbol_buffer = BytesIO()
    symbol_img.save(symbol_buffer, format='PNG')
    symbol_buffer.seek(0)
    symbol_reader = ImageReader(symbol_buffer)

    # Calculate display size - leave room for legend
    usable_width_sym = page_width - 1.5 * inch
    usable_height_sym = page_height - 4 * inch  # More room for legend

    img_aspect_sym = symbol_img.height / symbol_img.width

    if usable_width_sym * img_aspect_sym <= usable_height_sym:
        display_width_sym = usable_width_sym
        display_height_sym = usable_width_sym * img_aspect_sym
    else:
        display_height_sym = usable_height_sym
        display_width_sym = usable_height_sym / img_aspect_sym

    symbol_x = (page_width - display_width_sym) / 2
    symbol_y = page_height - 1.2 * inch - display_height_sym

    c.drawImage(symbol_reader, symbol_x, symbol_y,
               width=display_width_sym, height=display_height_sym,
               preserveAspectRatio=True)

    # Draw color legend
    legend_y = symbol_y - 0.4 * inch
    c.setFont(fonts['body_semibold'], 10)
    c.setFillColor(HexColor(FT_GREEN_PRIMARY))
    c.drawCentredString(page_width / 2, legend_y, "Color Key")

    # Calculate legend layout
    legend_cols = 3
    col_width = (page_width - 1.5 * inch) / legend_cols
    legend_start_x = 0.75 * inch
    legend_start_y = legend_y - 0.35 * inch

    c.setFont(fonts['body'], 9)

    for i, color in enumerate(unique_colors):
        col = i % legend_cols
        row = i // legend_cols

        x = legend_start_x + col * col_width
        y = legend_start_y - row * 0.28 * inch

        # Draw color swatch
        swatch_size = 12
        c.setFillColor(HexColor(f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}"))
        c.rect(x, y - 3, swatch_size, swatch_size, fill=1, stroke=1)

        # Draw symbol and color info
        symbol = color_to_symbol[color]
        c.setFillColor(HexColor(FT_GRAY_DARK))
        c.drawString(x + swatch_size + 5, y, f"{symbol}  RGB({color[0]},{color[1]},{color[2]})")

    c.showPage()

    # =========================================================================
    # PATTERN PAGES
    # =========================================================================

    for mesh_name, stitches_per_inch in MESH_SIZES:
        print(f"  Generating {mesh_name} pattern...")

        # Calculate stitch count for this mesh
        num_cols = int(target_width_inches * stitches_per_inch)
        num_rows = int(num_cols * aspect_ratio)

        # Sample colors at this resolution
        colors = sample_colors(img_array, num_cols, num_rows)

        # Apply palette if specified
        if palette:
            colors = apply_palette(colors, palette)

        # Calculate pixels per stitch for 300 DPI output
        pixels_per_stitch = round(DPI / stitches_per_inch)

        # Create pattern image
        pattern_img = create_pattern_image(colors, pixels_per_stitch)

        # Calculate physical size
        actual_width = num_cols / stitches_per_inch
        actual_height = num_rows / stitches_per_inch

        print(f"    {num_cols} x {num_rows} stitches = {actual_width:.2f}\" x {actual_height:.2f}\"")

        # Page header
        c.setFont(fonts['headline'], 14)
        c.setFillColor(HexColor(FT_GREEN_PRIMARY))
        c.drawCentredString(page_width / 2, page_height - 0.5 * inch, f"{title} - {mesh_name}")

        c.setFont(fonts['body'], 10)
        c.setFillColor(HexColor(FT_GRAY_MED))
        c.drawCentredString(page_width / 2, page_height - 0.75 * inch,
                          f"{num_cols} x {num_rows} stitches  |  {actual_width:.1f}\" x {actual_height:.1f}\"")

        # Convert pattern to bytes for ReportLab
        pattern_buffer = BytesIO()
        pattern_img.save(pattern_buffer, format='PNG', dpi=(300, 300))
        pattern_buffer.seek(0)
        pattern_reader = ImageReader(pattern_buffer)

        # Calculate display size (at 72 DPI for PDF)
        display_width = actual_width * inch
        display_height = actual_height * inch

        # Center on page (with margins for header/footer)
        usable_height = page_height - 2.5 * inch  # More margin for scale bar
        pattern_x = (page_width - display_width) / 2
        pattern_y = (usable_height - display_height) / 2 + 1 * inch  # Higher up

        # Check if pattern fits on page
        if display_width > page_width - 1 * inch or display_height > usable_height:
            c.setFont(fonts['body'], 10)
            c.setFillColor(HexColor("#cc0000"))
            c.drawCentredString(page_width / 2, page_height / 2,
                              "Pattern too large for single page - print pattern file separately")
        else:
            c.drawImage(pattern_reader, pattern_x, pattern_y,
                       width=display_width, height=display_height,
                       preserveAspectRatio=True, mask='auto')

        # Scale bar (1 inch)
        scale_bar_y = 0.6 * inch
        scale_bar_width = 1 * inch
        scale_bar_x = (page_width - scale_bar_width) / 2

        c.setStrokeColor(HexColor(FT_GRAY_DARK))
        c.setLineWidth(2)
        c.line(scale_bar_x, scale_bar_y, scale_bar_x + scale_bar_width, scale_bar_y)
        c.line(scale_bar_x, scale_bar_y - 5, scale_bar_x, scale_bar_y + 5)
        c.line(scale_bar_x + scale_bar_width, scale_bar_y - 5,
               scale_bar_x + scale_bar_width, scale_bar_y + 5)

        c.setFont(fonts['body'], 8)
        c.setFillColor(HexColor(FT_GRAY_DARK))
        c.drawCentredString(page_width / 2, scale_bar_y - 15, "1 inch (verify at 100% print scale)")

        c.showPage()

    # Save PDF
    c.save()
    print(f"\nSaved: {output_path}")

    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Generate a printable needlepoint stitch guide PDF",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s "pattern.png" --title "Public Health"
  %(prog)s "pattern.png" --title "My Pattern" --logo "logo.svg"
  %(prog)s "pattern.png" --title "My Pattern" --width 5
  %(prog)s "pattern.png" --title "My Pattern" --palette "255,0,128;255,200,220;255,255,255"
        """
    )

    parser.add_argument('pattern', help='Source pattern image (PNG, JPG)')
    parser.add_argument('--title', required=True, help='Pattern title for the guide')
    parser.add_argument('--logo', help='Logo file (SVG or image) for cover page')
    parser.add_argument('--output', '-o', help='Output PDF path')
    parser.add_argument('--width', type=float, default=6,
                       help='Target pattern width in inches (default: 6)')
    parser.add_argument('--palette', type=str, default=None,
                       help='Custom color palette as "R,G,B;R,G,B;..." (e.g., "255,0,128;255,200,220;255,255,255")')

    args = parser.parse_args()

    # Parse palette if provided
    palette = None
    if args.palette:
        palette = []
        for color_str in args.palette.split(';'):
            r, g, b = map(int, color_str.strip().split(','))
            palette.append((r, g, b))
        print(f"Using custom palette: {len(palette)} colors")

    create_stitch_guide(
        pattern_path=args.pattern,
        title=args.title,
        logo_path=args.logo,
        output_path=args.output,
        target_width_inches=args.width,
        palette=palette
    )


if __name__ == "__main__":
    main()
