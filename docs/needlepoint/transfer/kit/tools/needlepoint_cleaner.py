#!/usr/bin/env python3
"""
Needlepoint Pattern Processor

Three modes of operation:

1. STITCH FIDDLE MODE (default):
   Processes Stitch Fiddle exports - removes grid lines, numbers, watermark.

2. PIXEL ART MODE (--pixelart):
   Processes generic pixel art - auto-detects or manually specify stitch count.

3. CANVAS PHOTO MODE (--canvas):
   Processes photos of physical needlepoint canvases. Applies Gaussian blur to
   smooth canvas weave texture, samples with large radius, auto-detects optimal
   color count, and quantizes to flat colors. Requires --stitches WxH.

All modes:
- Make white background transparent
- Resize output for canvas printing at 300 DPI

Usage:
    # Stitch Fiddle patterns
    python3 -m tools.needlepoint_cleaner "pattern.png"

    # Pixel art with auto-detect
    python3 -m tools.needlepoint_cleaner --pixelart "pixelart.png"

    # Pixel art with specific stitch count
    python3 -m tools.needlepoint_cleaner --pixelart --stitches 45 "pixelart.png"

    # Canvas photo with stitch count (auto-detects colors)
    python3 -m tools.needlepoint_cleaner --canvas --stitches 74x47 "photo.png"

    # Canvas photo with explicit color count
    python3 -m tools.needlepoint_cleaner --canvas --stitches 74x47 --colors 10 "photo.png"

    # Batch processing
    python3 -m tools.needlepoint_cleaner *.png
"""

import sys
import argparse
from pathlib import Path

try:
    from PIL import Image
    import numpy as np
except ImportError:
    print("Error: This script requires Pillow and NumPy.")
    print("Install with: pip3 install Pillow numpy")
    sys.exit(1)


# Constants for 12-count canvas at 300 DPI
PIXELS_PER_STITCH = 25  # At 300 DPI, 1/12 inch = 25 pixels
WHITE_THRESHOLD = 250   # RGB values >= this are considered white


# =============================================================================
# STITCH FIDDLE MODE
# =============================================================================

def find_thick_grid_lines(gray, axis):
    """
    Find the center positions of thick black grid lines.
    """
    if axis == 1:
        line_brightness = np.mean(gray, axis=0)
    else:
        line_brightness = np.mean(gray, axis=1)

    threshold = 100
    dark_positions = []
    in_dark = False
    dark_start = 0

    for i in range(len(line_brightness)):
        if line_brightness[i] < threshold:
            if not in_dark:
                in_dark = True
                dark_start = i
        else:
            if in_dark:
                dark_center = (dark_start + i) // 2
                dark_positions.append(dark_center)
                in_dark = False

    if in_dark:
        dark_positions.append((dark_start + len(line_brightness)) // 2)

    return dark_positions


def find_grid_parameters(img_array):
    """
    Find grid bounds and cell size for Stitch Fiddle images.
    """
    height, width = img_array.shape[:2]

    if len(img_array.shape) == 3:
        gray = np.mean(img_array[:, :, :3], axis=2)
    else:
        gray = img_array

    v_lines = find_thick_grid_lines(gray, axis=1)
    h_lines = find_thick_grid_lines(gray, axis=0)

    if len(v_lines) < 2 or len(h_lines) < 2:
        raise ValueError("Could not detect Stitch Fiddle grid - try --pixelart mode")

    v_gaps = [v_lines[i+1] - v_lines[i] for i in range(len(v_lines)-1)]
    h_gaps = [h_lines[i+1] - h_lines[i] for i in range(len(h_lines)-1)]

    cell_width = np.mean(v_gaps) / 10
    cell_height = np.mean(h_gaps) / 10

    left = int(v_lines[0] - 10 * cell_width + 1)
    top = int(h_lines[0] - 10 * cell_height + 1)

    last_v_line = v_lines[-1]
    last_h_line = h_lines[-1]

    extra_cols = 5
    test_x = int(last_v_line + 6 * cell_width)
    if test_x < width:
        col_slice = gray[int(height * 0.3):int(height * 0.7), test_x]
        if np.mean(col_slice) < 250:
            extra_cols = 10

    extra_rows = 5
    test_y = int(last_h_line + 6 * cell_height)
    if test_y < height:
        row_slice = gray[test_y, int(width * 0.3):int(width * 0.7)]
        if np.mean(row_slice) < 250:
            extra_rows = 10

    num_cols = (len(v_lines) - 1) * 10 + 10 + extra_cols
    num_rows = (len(h_lines) - 1) * 10 + 10 + extra_rows

    right = int(left + num_cols * cell_width)
    bottom = int(top + num_rows * cell_height)

    cell_width = (right - left) / num_cols
    cell_height = (bottom - top) / num_rows

    return left, top, right, bottom, num_cols, num_rows, cell_width, cell_height


# =============================================================================
# PIXEL ART MODE
# =============================================================================

def detect_pixel_size(img_array):
    """
    Auto-detect the pixel/stitch size in a pixel art image.

    Returns: (pixel_width, pixel_height) or None if detection fails
    """
    height, width = img_array.shape[:2]

    if len(img_array.shape) == 3:
        gray = np.mean(img_array[:, :, :3], axis=2)
    else:
        gray = img_array

    # Try common pixel sizes and see which gives the cleanest result
    best_size = None
    best_score = float('inf')

    for test_size in range(10, 35):
        # Check if this pixel size divides evenly (or nearly so)
        cols = width / test_size
        rows = height / test_size

        # Skip if dimensions don't work out reasonably
        if cols < 20 or rows < 20 or cols > 100 or rows > 100:
            continue

        # Score based on how close to integer dimensions
        col_error = abs(cols - round(cols))
        row_error = abs(rows - round(rows))

        # Also check color consistency within sampled cells
        consistency_score = 0
        sample_count = 0

        for test_row in range(0, min(10, int(rows))):
            for test_col in range(0, min(10, int(cols))):
                x1 = int(test_col * test_size)
                y1 = int(test_row * test_size)
                x2 = min(width, x1 + test_size)
                y2 = min(height, y1 + test_size)

                if x2 > x1 and y2 > y1:
                    cell = gray[y1:y2, x1:x2]
                    # Good pixel art should have low variance within a cell
                    consistency_score += np.std(cell)
                    sample_count += 1

        if sample_count > 0:
            avg_consistency = consistency_score / sample_count
            total_score = col_error + row_error + avg_consistency / 50

            if total_score < best_score:
                best_score = total_score
                best_size = test_size

    return best_size


def find_content_bounds(img_array):
    """
    Find the bounding box of non-white content in the image.
    Treats transparent pixels as white/empty.

    Returns: (left, top, right, bottom)
    """
    has_alpha = len(img_array.shape) == 3 and img_array.shape[2] == 4

    if len(img_array.shape) == 3:
        # Check if all RGB channels are near-white
        is_white_rgb = np.all(img_array[:, :, :3] >= WHITE_THRESHOLD, axis=2)

        if has_alpha:
            # Also treat transparent pixels (alpha < 128) as white
            is_transparent = img_array[:, :, 3] < 128
            is_white = is_white_rgb | is_transparent
        else:
            is_white = is_white_rgb
    else:
        is_white = img_array >= WHITE_THRESHOLD

    # Find rows and columns that have non-white pixels
    non_white_rows = np.any(~is_white, axis=1)
    non_white_cols = np.any(~is_white, axis=0)

    if not np.any(non_white_rows) or not np.any(non_white_cols):
        # All white - return full image
        return 0, 0, img_array.shape[1], img_array.shape[0]

    top = np.argmax(non_white_rows)
    bottom = len(non_white_rows) - np.argmax(non_white_rows[::-1])
    left = np.argmax(non_white_cols)
    right = len(non_white_cols) - np.argmax(non_white_cols[::-1])

    return left, top, right, bottom


def process_pixelart(img_array, stitch_count=None):
    """
    Process a pixel art image.

    Args:
        img_array: numpy array of the image
        stitch_count: tuple (cols, rows) or int for square, or None for auto-detect

    Returns: (colors array, num_cols, num_rows, pixel_size)
    """
    height, width = img_array.shape[:2]
    has_alpha = img_array.shape[2] == 4 if len(img_array.shape) == 3 else False

    # Find content bounds (crop whitespace)
    content_left, content_top, content_right, content_bottom = find_content_bounds(img_array)
    content_width = content_right - content_left
    content_height = content_bottom - content_top

    if stitch_count:
        # User specified stitch count
        if isinstance(stitch_count, tuple):
            num_cols, num_rows = stitch_count
        else:
            num_cols = num_rows = stitch_count

        pixel_width = content_width / num_cols
        pixel_height = content_height / num_rows
    else:
        # Auto-detect pixel size
        pixel_size = detect_pixel_size(img_array)

        if pixel_size is None:
            raise ValueError("Could not auto-detect pixel size. Try specifying --stitches")

        pixel_width = pixel_height = pixel_size
        num_cols = round(content_width / pixel_size)
        num_rows = round(content_height / pixel_size)

    # Sample colors from each cell
    colors = np.zeros((num_rows, num_cols, 3), dtype=np.uint8)

    for row in range(num_rows):
        for col in range(num_cols):
            # Calculate cell center in content coordinates
            center_x = content_left + int((col + 0.5) * pixel_width)
            center_y = content_top + int((row + 0.5) * pixel_height)

            # Sample from a small region at the very center to avoid anti-aliased edges
            # Use only ~10% of cell size to stay well away from edges
            sample_radius = max(1, int(min(pixel_width, pixel_height) * 0.1))

            sx1 = max(0, center_x - sample_radius)
            sx2 = min(width, center_x + sample_radius + 1)
            sy1 = max(0, center_y - sample_radius)
            sy2 = min(height, center_y + sample_radius + 1)

            region = img_array[sy1:sy2, sx1:sx2]

            # Handle transparent pixels - treat them as white
            if has_alpha:
                # Get alpha channel for this region
                alpha = region[:, :, 3]
                rgb = region[:, :, :3]

                # Check if mostly transparent (alpha < 128)
                if np.mean(alpha) < 128:
                    # Treat as white
                    colors[row, col] = [255, 255, 255]
                else:
                    # Use only opaque pixels for color sampling
                    opaque_mask = alpha >= 128
                    if np.any(opaque_mask):
                        opaque_pixels = rgb[opaque_mask]
                        # Use mode (most common color) to get the true pixel color
                        # Fall back to median if mode fails
                        try:
                            from scipy import stats
                            pixel_tuples = [tuple(p) for p in opaque_pixels]
                            mode_color = stats.mode(pixel_tuples, keepdims=False)[0]
                            colors[row, col] = np.array(mode_color, dtype=np.uint8)
                        except:
                            color = np.median(opaque_pixels, axis=0).astype(np.uint8)
                            colors[row, col] = color
                    else:
                        colors[row, col] = [255, 255, 255]
            else:
                # Use mode (most common color) to get the true pixel color
                rgb_region = region[:, :, :3].reshape(-1, 3)
                try:
                    from scipy import stats
                    pixel_tuples = [tuple(p) for p in rgb_region]
                    mode_color = stats.mode(pixel_tuples, keepdims=False)[0]
                    colors[row, col] = np.array(mode_color, dtype=np.uint8)
                except:
                    color = np.median(rgb_region, axis=0).astype(np.uint8)
                    colors[row, col] = color

    return colors, num_cols, num_rows, (pixel_width, pixel_height)


# =============================================================================
# CANVAS PHOTO MODE
# =============================================================================

def preprocess_canvas_photo(img_array, sigma=2.0):
    """
    Apply Gaussian blur to smooth out high-frequency canvas weave texture.

    Canvas photos have a regular grid pattern from the mesh threads that creates
    noisy color sampling. Blurring before sampling collapses this into flat colors.

    Args:
        img_array: numpy array of the image (H, W, C)
        sigma: Gaussian blur radius (default 2.0)

    Returns: blurred image array
    """
    from scipy.ndimage import gaussian_filter

    result = img_array.copy().astype(np.float64)

    # Blur each channel independently
    for c in range(min(3, img_array.shape[2])):
        result[:, :, c] = gaussian_filter(img_array[:, :, c].astype(np.float64), sigma=sigma)

    # Preserve alpha channel if present
    if img_array.shape[2] == 4:
        result[:, :, 3] = img_array[:, :, 3]

    return result.astype(np.uint8)


def process_canvas(img_array, stitch_count):
    """
    Process a canvas photo image. Optimized for photos of physical needlepoint canvases.

    Uses 30% sampling radius (vs 10% in pixelart) to average over more of each stitch cell,
    and median color to be robust against bimodal weave pattern (thread color + shadow).

    Args:
        img_array: numpy array of the image (already blurred)
        stitch_count: tuple (cols, rows) - required for canvas photos

    Returns: (colors array, num_cols, num_rows, pixel_size)
    """
    height, width = img_array.shape[:2]

    # Find content bounds (crop whitespace)
    content_left, content_top, content_right, content_bottom = find_content_bounds(img_array)
    content_width = content_right - content_left
    content_height = content_bottom - content_top

    if isinstance(stitch_count, tuple):
        num_cols, num_rows = stitch_count
    else:
        num_cols = num_rows = stitch_count

    pixel_width = content_width / num_cols
    pixel_height = content_height / num_rows

    # Sample colors from each cell with larger radius for canvas photos
    colors = np.zeros((num_rows, num_cols, 3), dtype=np.uint8)

    for row in range(num_rows):
        for col in range(num_cols):
            center_x = content_left + int((col + 0.5) * pixel_width)
            center_y = content_top + int((row + 0.5) * pixel_height)

            # 30% sampling radius - much larger than pixelart's 10%
            sample_radius = max(2, int(min(pixel_width, pixel_height) * 0.3))

            sx1 = max(0, center_x - sample_radius)
            sx2 = min(width, center_x + sample_radius + 1)
            sy1 = max(0, center_y - sample_radius)
            sy2 = min(height, center_y + sample_radius + 1)

            region = img_array[sy1:sy2, sx1:sx2, :3]
            # Median is robust against bimodal weave pattern
            color = np.median(region.reshape(-1, 3), axis=0).astype(np.uint8)
            colors[row, col] = color

    return colors, num_cols, num_rows, (pixel_width, pixel_height)


def auto_detect_colors(colors, min_k=4, max_k=15):
    """
    Auto-detect optimal number of thread colors using the elbow method.

    Runs k-means for each k in [min_k, max_k] and finds the "elbow" point
    where adding more clusters gives diminishing returns. Uses the second
    derivative of inertia to find the sharpest bend.

    Args:
        colors: numpy array of shape (rows, cols, 3)
        min_k: minimum number of clusters to try
        max_k: maximum number of clusters to try

    Returns: optimal number of colors (int)
    """
    from sklearn.cluster import KMeans

    all_pixels = colors.reshape(-1, 3).astype(np.float64)

    # Subsample for speed if too many pixels
    if len(all_pixels) > 5000:
        rng = np.random.RandomState(42)
        indices = rng.choice(len(all_pixels), 5000, replace=False)
        sample = all_pixels[indices]
    else:
        sample = all_pixels

    # Compute inertia for each k
    ks = list(range(min_k, max_k + 1))
    inertias = []

    for k in ks:
        kmeans = KMeans(n_clusters=k, random_state=42, n_init=5, max_iter=100)
        kmeans.fit(sample)
        inertias.append(kmeans.inertia_)

    # Find elbow using second derivative (largest acceleration)
    if len(ks) < 3:
        return ks[0]

    # Compute second derivative of inertia
    # d1[i] = inertia[i+1] - inertia[i]  (should be negative, decreasing)
    # d2[i] = d1[i+1] - d1[i]  (positive = rate of decrease is slowing = elbow)
    d1 = [inertias[i + 1] - inertias[i] for i in range(len(inertias) - 1)]
    d2 = [d1[i + 1] - d1[i] for i in range(len(d1) - 1)]

    # The elbow is where second derivative is largest (biggest slowdown)
    best_idx = np.argmax(d2)
    best_k = ks[best_idx + 1]  # +1 because d2 is offset by 1 from ks

    return best_k


# =============================================================================
# COLOR QUANTIZATION
# =============================================================================

def fill_interior_white(colors, brightness_threshold=200):
    """
    Replace interior light pixels with their nearest dark neighbor.

    This removes white/light details like stars while preserving the background.
    Uses brightness (average of RGB) instead of strict white check.
    """
    from collections import deque

    num_rows, num_cols = colors.shape[:2]
    result = colors.copy()

    # Find which pixels are "light" based on brightness
    def is_light(color):
        return np.mean(color[:3]) > brightness_threshold

    is_light_pixel = np.zeros((num_rows, num_cols), dtype=bool)
    for row in range(num_rows):
        for col in range(num_cols):
            is_light_pixel[row, col] = is_light(colors[row, col])

    # Flood fill from edges to find background
    visited = np.zeros((num_rows, num_cols), dtype=bool)
    background = np.zeros((num_rows, num_cols), dtype=bool)
    queue = deque()

    # Add edge light pixels
    for col in range(num_cols):
        if is_light_pixel[0, col]:
            queue.append((0, col))
            visited[0, col] = True
        if is_light_pixel[num_rows-1, col]:
            queue.append((num_rows-1, col))
            visited[num_rows-1, col] = True
    for row in range(num_rows):
        if is_light_pixel[row, 0]:
            queue.append((row, 0))
            visited[row, 0] = True
        if is_light_pixel[row, num_cols-1]:
            queue.append((row, num_cols-1))
            visited[row, num_cols-1] = True

    while queue:
        row, col = queue.popleft()
        background[row, col] = True
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = row + dr, col + dc
            if 0 <= nr < num_rows and 0 <= nc < num_cols:
                if not visited[nr, nc] and is_light_pixel[nr, nc]:
                    visited[nr, nc] = True
                    queue.append((nr, nc))

    # For each interior light pixel, find nearest dark neighbor
    interior_light = is_light_pixel & ~background

    print(f"    Found {np.sum(interior_light)} interior light pixels to fill")

    for row in range(num_rows):
        for col in range(num_cols):
            if interior_light[row, col]:
                # BFS to find nearest dark pixel
                q = deque([(row, col, 0)])
                seen = {(row, col)}
                found_color = None

                while q and found_color is None:
                    r, c, dist = q.popleft()
                    for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                        nr, nc = r + dr, c + dc
                        if 0 <= nr < num_rows and 0 <= nc < num_cols and (nr, nc) not in seen:
                            seen.add((nr, nc))
                            if not is_light_pixel[nr, nc]:
                                found_color = colors[nr, nc]
                                break
                            q.append((nr, nc, dist + 1))

                if found_color is not None:
                    result[row, col] = found_color

    return result


def quantize_colors(colors, num_colors):
    """
    Reduce the color palette to a specified number of colors using k-means clustering.

    All pixels are clustered. If one cluster is very light (near white), those pixels
    become pure white for transparency.

    Args:
        colors: numpy array of shape (rows, cols, 3)
        num_colors: target number of colors (including white)

    Returns: quantized colors array
    """
    from sklearn.cluster import KMeans

    num_rows, num_cols = colors.shape[:2]

    # Flatten all pixels for clustering
    all_pixels = colors.reshape(-1, 3)

    # Run k-means clustering on all colors
    kmeans = KMeans(n_clusters=num_colors, random_state=42, n_init=10)
    labels = kmeans.fit_predict(all_pixels)
    centers = kmeans.cluster_centers_.astype(np.uint8)

    # Find the lightest cluster and make it pure white
    brightness = np.mean(centers, axis=1)
    lightest_idx = np.argmax(brightness)
    if brightness[lightest_idx] > 200:  # Only if it's actually light
        centers[lightest_idx] = [255, 255, 255]

    # Create quantized output
    quantized_flat = centers[labels]
    quantized = quantized_flat.reshape(num_rows, num_cols, 3)

    return quantized


def apply_custom_palette(colors, palette):
    """
    Map all pixels to the nearest color in a custom palette.
    Uses Euclidean distance in RGB space to find nearest match.

    Args:
        colors: numpy array of shape (rows, cols, 3)
        palette: list of RGB tuples, e.g., [(0,0,0), (255,255,255), ...]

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


# =============================================================================
# SHARED FUNCTIONS
# =============================================================================

def sample_cell_colors(img_array, left, top, num_cols, num_rows, cell_width, cell_height):
    """Sample colors from Stitch Fiddle grid cells."""
    height, width = img_array.shape[:2]
    colors = np.zeros((num_rows, num_cols, 3), dtype=np.uint8)

    for row in range(num_rows):
        for col in range(num_cols):
            center_x = int(left + (col + 0.5) * cell_width)
            center_y = int(top + (row + 0.5) * cell_height)

            sample_radius = max(2, int(min(cell_width, cell_height) * 0.2))

            sx1 = max(0, center_x - sample_radius)
            sx2 = min(width, center_x + sample_radius + 1)
            sy1 = max(0, center_y - sample_radius)
            sy2 = min(height, center_y + sample_radius + 1)

            region = img_array[sy1:sy2, sx1:sx2, :3]
            color = np.median(region.reshape(-1, 3), axis=0).astype(np.uint8)
            colors[row, col] = color

    return colors


def is_white(color):
    """Check if a color is white (or very close to white)."""
    return all(c >= WHITE_THRESHOLD for c in color[:3])


def find_interior_mask(colors):
    """
    Find which white pixels are 'interior' (surrounded by non-white content).

    Uses flood fill from edges to find background white pixels.
    Any white pixel NOT reachable from the edges is considered interior.

    Returns: 2D boolean array where True = interior white (should stay opaque)
    """
    num_rows, num_cols = colors.shape[:2]

    # Create mask of white pixels
    is_white_pixel = np.zeros((num_rows, num_cols), dtype=bool)
    for row in range(num_rows):
        for col in range(num_cols):
            is_white_pixel[row, col] = is_white(colors[row, col])

    # Flood fill from edges to find background white pixels
    visited = np.zeros((num_rows, num_cols), dtype=bool)
    background_white = np.zeros((num_rows, num_cols), dtype=bool)

    # Start flood fill from all edge pixels that are white
    from collections import deque
    queue = deque()

    # Add all edge white pixels to queue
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

    # Flood fill - only spread through white pixels
    while queue:
        row, col = queue.popleft()
        background_white[row, col] = True

        # Check 4-connected neighbors
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = row + dr, col + dc
            if 0 <= nr < num_rows and 0 <= nc < num_cols:
                if not visited[nr, nc] and is_white_pixel[nr, nc]:
                    visited[nr, nc] = True
                    queue.append((nr, nc))

    # Interior white = white but NOT background
    interior_mask = is_white_pixel & ~background_white

    return interior_mask


def create_clean_image(colors, pixels_per_stitch=PIXELS_PER_STITCH, add_scale_bar=False, cut_border=0):
    """Create output image with proper sizing and transparency.

    Interior white pixels (surrounded by colored content) are preserved as opaque white.
    Only background white pixels (connected to edges) become transparent.
    """
    num_rows, num_cols = colors.shape[:2]

    # Find interior white pixels (should stay opaque)
    interior_mask = find_interior_mask(colors)

    # Find content bounds to determine if we need padding for cut border
    min_row, max_row = num_rows, 0
    min_col, max_col = num_cols, 0
    for row in range(num_rows):
        for col in range(num_cols):
            if not is_white(colors[row, col]):
                min_row = min(min_row, row)
                max_row = max(max_row, row)
                min_col = min(min_col, col)
                max_col = max(max_col, col)

    # Calculate padding needed for cut border (ensure border fits with margin)
    pad_left = pad_right = pad_top = pad_bottom = 0
    if cut_border > 0 and max_row >= min_row:
        # Need at least cut_border + 1 stitch of space on each side
        needed = cut_border + 1
        pad_top = max(0, needed - min_row)
        pad_bottom = max(0, needed - (num_rows - 1 - max_row))
        pad_left = max(0, needed - min_col)
        pad_right = max(0, needed - (num_cols - 1 - max_col))

    # Total dimensions including padding
    total_cols = num_cols + pad_left + pad_right
    total_rows = num_rows + pad_top + pad_bottom

    out_width = total_cols * pixels_per_stitch
    out_height = total_rows * pixels_per_stitch

    # Add space for scale bar if requested
    scale_bar_height = 60 if add_scale_bar else 0  # 60 pixels for bar + label
    total_height = out_height + scale_bar_height

    output = np.zeros((total_height, out_width, 4), dtype=np.uint8)

    # Create padded colors array and interior mask
    padded_colors = np.full((total_rows, total_cols, 3), 255, dtype=np.uint8)  # White padding
    padded_colors[pad_top:pad_top+num_rows, pad_left:pad_left+num_cols] = colors

    padded_interior = np.zeros((total_rows, total_cols), dtype=bool)
    padded_interior[pad_top:pad_top+num_rows, pad_left:pad_left+num_cols] = interior_mask

    for row in range(total_rows):
        for col in range(total_cols):
            color = padded_colors[row, col]

            x1 = col * pixels_per_stitch
            x2 = (col + 1) * pixels_per_stitch
            y1 = row * pixels_per_stitch
            y2 = (row + 1) * pixels_per_stitch

            output[y1:y2, x1:x2, 0] = color[0]
            output[y1:y2, x1:x2, 1] = color[1]
            output[y1:y2, x1:x2, 2] = color[2]

            # Make transparent only if white AND not interior
            if is_white(color) and not padded_interior[row, col]:
                output[y1:y2, x1:x2, 3] = 0
            else:
                output[y1:y2, x1:x2, 3] = 255

    img = Image.fromarray(output, mode='RGBA')

    if cut_border > 0:
        img = draw_cut_border(img, padded_colors, pixels_per_stitch, cut_border, out_height)

    if add_scale_bar:
        img = draw_scale_bar(img, out_height)

    return img


def draw_cut_border(img, colors, pixels_per_stitch, margin_stitches, pattern_height):
    """
    Draw a rectangular cutting border around the pattern content.

    The border is placed `margin_stitches` away from the outermost non-white pixels.
    """
    from PIL import ImageDraw

    num_rows, num_cols = colors.shape[:2]

    # Find the bounding box of non-white content (in stitch coordinates)
    min_row, max_row = num_rows, 0
    min_col, max_col = num_cols, 0

    for row in range(num_rows):
        for col in range(num_cols):
            if not is_white(colors[row, col]):
                min_row = min(min_row, row)
                max_row = max(max_row, row)
                min_col = min(min_col, col)
                max_col = max(max_col, col)

    if max_row < min_row or max_col < min_col:
        # No content found
        return img

    # Add margin (in stitches)
    border_top = max(0, min_row - margin_stitches)
    border_bottom = min(num_rows - 1, max_row + margin_stitches)
    border_left = max(0, min_col - margin_stitches)
    border_right = min(num_cols - 1, max_col + margin_stitches)

    # Convert to pixels
    px_left = border_left * pixels_per_stitch
    px_right = (border_right + 1) * pixels_per_stitch - 1
    px_top = border_top * pixels_per_stitch
    px_bottom = (border_bottom + 1) * pixels_per_stitch - 1

    # Draw the border
    draw = ImageDraw.Draw(img)

    # Draw a dashed/solid rectangle for cutting guide
    line_width = 2
    line_color = (100, 100, 100, 255)  # Gray

    # Draw rectangle
    draw.rectangle([px_left, px_top, px_right, px_bottom],
                   outline=line_color, width=line_width)

    # Add corner marks (small L-shapes) for easier alignment
    mark_length = 15
    for corner_x, corner_y, dx, dy in [
        (px_left, px_top, 1, 1),      # top-left
        (px_right, px_top, -1, 1),    # top-right
        (px_left, px_bottom, 1, -1),  # bottom-left
        (px_right, px_bottom, -1, -1) # bottom-right
    ]:
        # Horizontal mark
        draw.line([(corner_x, corner_y), (corner_x + dx * mark_length, corner_y)],
                  fill=line_color, width=line_width + 1)
        # Vertical mark
        draw.line([(corner_x, corner_y), (corner_x, corner_y + dy * mark_length)],
                  fill=line_color, width=line_width + 1)

    return img


def add_alignment_box(colors, gap=2, box_color=(0, 0, 0)):
    """
    Add a 1-stitch black box around the design, `gap` stitches away from
    the outermost non-white content (standing rule, June 2026: every chart
    gets this for ease of lining up on the canvas).

    Operates on the stitch-cell array BEFORE rendering. Pads the grid with
    white cells if the box wouldn't fit inside the existing margins.
    Returns a new (rows, cols, 3) array.
    """
    colors = np.asarray(colors)
    num_rows, num_cols = colors.shape[:2]

    nonwhite = ~np.all(colors >= WHITE_THRESHOLD, axis=2)
    if not nonwhite.any():
        return colors.copy()
    rows = np.where(nonwhite.any(axis=1))[0]
    cols = np.where(nonwhite.any(axis=0))[0]

    ring = gap + 1  # gap white stitches, then the 1-stitch box
    pad_top = max(0, ring - rows.min())
    pad_left = max(0, ring - cols.min())
    pad_bottom = max(0, ring - (num_rows - 1 - rows.max()))
    pad_right = max(0, ring - (num_cols - 1 - cols.max()))

    out = np.full((num_rows + pad_top + pad_bottom,
                   num_cols + pad_left + pad_right, 3), 255, dtype=np.uint8)
    out[pad_top:pad_top + num_rows, pad_left:pad_left + num_cols] = colors

    top = rows.min() + pad_top - ring
    bottom = rows.max() + pad_top + ring
    left = cols.min() + pad_left - ring
    right = cols.max() + pad_left + ring
    out[top, left:right + 1] = box_color
    out[bottom, left:right + 1] = box_color
    out[top:bottom + 1, left] = box_color
    out[top:bottom + 1, right] = box_color
    return out


def draw_scale_bar(img, pattern_height):
    """
    Draw a 1-inch scale bar at the bottom of the image.

    At 300 DPI, 1 inch = 300 pixels.
    """
    from PIL import ImageDraw, ImageFont

    draw = ImageDraw.Draw(img)

    # Scale bar dimensions
    bar_length = 300  # 1 inch at 300 DPI
    bar_height = 8
    margin = 20

    # Position: centered horizontally, below the pattern
    img_width = img.width
    bar_x1 = (img_width - bar_length) // 2
    bar_x2 = bar_x1 + bar_length
    bar_y1 = pattern_height + margin
    bar_y2 = bar_y1 + bar_height

    # Draw the scale bar (black rectangle)
    draw.rectangle([bar_x1, bar_y1, bar_x2, bar_y2], fill=(0, 0, 0, 255))

    # Draw end caps (vertical lines)
    cap_height = 12
    cap_y1 = bar_y1 - (cap_height - bar_height) // 2
    cap_y2 = cap_y1 + cap_height
    draw.rectangle([bar_x1, cap_y1, bar_x1 + 2, cap_y2], fill=(0, 0, 0, 255))
    draw.rectangle([bar_x2 - 2, cap_y1, bar_x2, cap_y2], fill=(0, 0, 0, 255))

    # Draw label
    label = "1 inch (print at 100%)"
    try:
        # Try to use a nicer font if available
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 14)
    except (OSError, IOError):
        try:
            font = ImageFont.truetype("/System/Library/Fonts/SFNSMono.ttf", 14)
        except (OSError, IOError):
            font = ImageFont.load_default()

    # Get text size for centering
    bbox = draw.textbbox((0, 0), label, font=font)
    text_width = bbox[2] - bbox[0]
    text_x = (img_width - text_width) // 2
    text_y = bar_y2 + 6

    draw.text((text_x, text_y), label, fill=(0, 0, 0, 255), font=font)

    return img


def process_stitch_fiddle(input_path, add_scale_bar=False, cut_border=0):
    """Process a Stitch Fiddle image."""
    input_path = Path(input_path)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    print(f"Processing (Stitch Fiddle): {input_path.name}")

    img = Image.open(input_path)
    img_array = np.array(img)

    print(f"  Input size: {img.width}x{img.height} pixels")

    left, top, right, bottom, num_cols, num_rows, cell_w, cell_h = find_grid_parameters(img_array)

    print(f"  Grid bounds: ({left}, {top}) to ({right}, {bottom})")
    print(f"  Grid size: {num_cols}x{num_rows} stitches (cell: {cell_w:.1f}x{cell_h:.1f}px)")

    colors = sample_cell_colors(img_array, left, top, num_cols, num_rows, cell_w, cell_h)

    unique_colors = set()
    white_count = 0
    for row in colors:
        for c in row:
            unique_colors.add(tuple(c))
            if is_white(c):
                white_count += 1

    print(f"  Found {len(unique_colors)} colors ({white_count} white/transparent)")

    output_img = create_clean_image(colors, add_scale_bar=add_scale_bar, cut_border=cut_border)
    pattern_height = num_rows * PIXELS_PER_STITCH
    print(f"  Output: {output_img.width}x{output_img.height}px ({output_img.width/300:.2f}\" x {pattern_height/300:.2f}\" pattern at 300 DPI)")
    if cut_border > 0:
        print(f"  Cut border: {cut_border} stitches from pattern edge")
    if add_scale_bar:
        print(f"  Scale bar: 1 inch reference added at bottom")

    output_path = input_path.parent / f"{input_path.stem}_clean.png"
    output_img.save(output_path, 'PNG', dpi=(300, 300))
    print(f"  Saved: {output_path.name}")

    return output_path


def process_pixelart_file(input_path, stitch_count=None, add_scale_bar=False, cut_border=0, num_colors=None, fill_white=False, palette=None, mesh_count=12):
    """Process a pixel art image file."""
    input_path = Path(input_path)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    print(f"Processing (Pixel Art): {input_path.name}")

    img = Image.open(input_path)
    img_array = np.array(img)

    print(f"  Input size: {img.width}x{img.height} pixels")

    colors, num_cols, num_rows, pixel_size = process_pixelart(img_array, stitch_count)

    print(f"  Detected: {num_cols}x{num_rows} stitches (pixel: {pixel_size[0]:.1f}x{pixel_size[1]:.1f}px)")

    unique_colors = set()
    white_count = 0
    for row in colors:
        for c in row:
            unique_colors.add(tuple(c))
            if is_white(c):
                white_count += 1

    print(f"  Found {len(unique_colors)} colors ({white_count} white/transparent)")

    # Fill interior white pixels if requested
    if fill_white:
        print(f"  Filling interior white pixels...")
        colors = fill_interior_white(colors)

    # Apply custom palette OR color quantization (palette takes precedence)
    if palette is not None:
        print(f"  Applying custom palette ({len(palette)} colors)...")
        colors = apply_custom_palette(colors, palette)

        # Recount colors after palette mapping
        unique_colors = set()
        for row in colors:
            for c in row:
                unique_colors.add(tuple(c))
        print(f"  After palette mapping: {len(unique_colors)} colors")
    elif num_colors is not None:
        print(f"  Quantizing to {num_colors} colors...")
        colors = quantize_colors(colors, num_colors)

        # Recount colors after quantization
        unique_colors = set()
        for row in colors:
            for c in row:
                unique_colors.add(tuple(c))
        print(f"  After quantization: {len(unique_colors)} colors")

    pixels_per_stitch = round(300 / mesh_count)
    output_img = create_clean_image(colors, pixels_per_stitch=pixels_per_stitch, add_scale_bar=add_scale_bar, cut_border=cut_border)
    pattern_height = num_rows * pixels_per_stitch
    print(f"  Output: {output_img.width}x{output_img.height}px ({output_img.width/300:.2f}\" x {pattern_height/300:.2f}\" pattern at 300 DPI)")
    if cut_border > 0:
        print(f"  Cut border: {cut_border} stitches from pattern edge")
    if add_scale_bar:
        print(f"  Scale bar: 1 inch reference added at bottom")

    output_path = input_path.parent / f"{input_path.stem}_clean.png"
    output_img.save(output_path, 'PNG', dpi=(300, 300))
    print(f"  Saved: {output_path.name}")

    return output_path


def process_canvas_file(input_path, stitch_count, add_scale_bar=False, cut_border=2,
                        num_colors=None, mesh_count=13, palette=None):
    """Process any image into a clean needlepoint pattern.

    Pipeline: Crop whitespace -> Quantize colors at full resolution ->
              Downscale to stitch grid (NEAREST neighbor) -> Output clean PNG

    Quantizing FIRST at full resolution eliminates anti-aliased transition colors,
    so every stitch is a pure flat color with no gray mush at edges.
    """
    from sklearn.cluster import KMeans

    input_path = Path(input_path)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    if stitch_count is None:
        raise ValueError("Canvas mode requires --stitches WxH (e.g., --stitches 74x47)")

    print(f"Processing (Canvas): {input_path.name}")

    img = Image.open(input_path).convert('RGB')
    img_array = np.array(img)

    print(f"  Input size: {img.width}x{img.height} pixels")
    print(f"  Mesh count: {mesh_count} (pixels per stitch: {round(300 / mesh_count)})")

    if isinstance(stitch_count, tuple):
        num_cols, num_rows = stitch_count
    else:
        num_cols = num_rows = stitch_count

    # Step 1: Crop to content (remove white/light border)
    # Use a lower threshold (220) to catch near-white backgrounds like JPEG artifacts
    is_light = np.all(img_array[:, :, :3] >= 220, axis=2)
    non_light_rows = np.any(~is_light, axis=1)
    non_light_cols = np.any(~is_light, axis=0)
    if np.any(non_light_rows) and np.any(non_light_cols):
        content_top = int(np.argmax(non_light_rows))
        content_bottom = int(len(non_light_rows) - np.argmax(non_light_rows[::-1]))
        content_left = int(np.argmax(non_light_cols))
        content_right = int(len(non_light_cols) - np.argmax(non_light_cols[::-1]))
    else:
        content_top, content_left = 0, 0
        content_bottom, content_right = img_array.shape[0], img_array.shape[1]
    cropped = img_array[content_top:content_bottom, content_left:content_right]
    print(f"  Cropped to content: {cropped.shape[1]}x{cropped.shape[0]} pixels")

    # Step 2: Quantize at FULL resolution first
    h, w = cropped.shape[:2]
    all_pixels = cropped.reshape(-1, 3).astype(np.float64)

    # Subsample for k-means fitting (speed)
    max_sample = min(10000, len(all_pixels))
    rng = np.random.RandomState(42)
    sample_idx = rng.choice(len(all_pixels), max_sample, replace=False)
    sample = all_pixels[sample_idx]

    if palette is not None:
        print(f"  Applying custom palette ({len(palette)} colors)...")
        palette_array = np.array(palette)
        # Map all pixels to nearest palette color
        quantized_flat = np.zeros_like(all_pixels, dtype=np.uint8)
        for i, px in enumerate(all_pixels):
            distances = np.sum((palette_array - px) ** 2, axis=1)
            quantized_flat[i] = palette_array[np.argmin(distances)]
        color_count = len(palette)
    else:
        # Auto-detect or use specified color count
        if num_colors is None:
            # Use elbow method on the sample
            print(f"  Auto-detecting optimal color count...")
            # Build a small quantized version for auto-detection
            small_for_detect = Image.fromarray(cropped).resize((74, 47), Image.BOX)
            detect_colors = np.array(small_for_detect)
            color_count = auto_detect_colors(detect_colors)
            print(f"  Auto-detected: {color_count} colors")
        else:
            color_count = num_colors
            print(f"  Using specified color count: {color_count}")

        print(f"  Quantizing to {color_count} colors at full resolution...")
        kmeans = KMeans(n_clusters=color_count, random_state=42, n_init=10)
        kmeans.fit(sample)
        labels = kmeans.predict(all_pixels)
        centers = kmeans.cluster_centers_.astype(np.uint8)

        # Make lightest cluster pure white
        brightness = np.mean(centers, axis=1)
        lightest = np.argmax(brightness)
        if brightness[lightest] > 200:
            centers[lightest] = [255, 255, 255]

        quantized_flat = centers[labels]

    quantized_full = quantized_flat.reshape(h, w, 3)

    # Step 3: Downscale to stitch grid using majority vote per cell
    # For each stitch cell, count which quantized color appears most and use that.
    # This avoids edge artifacts from NEAREST neighbor sampling.
    colors = np.zeros((num_rows, num_cols, 3), dtype=np.uint8)
    cell_w = w / num_cols
    cell_h = h / num_rows

    for row in range(num_rows):
        for col in range(num_cols):
            y1 = int(row * cell_h)
            y2 = int((row + 1) * cell_h)
            x1 = int(col * cell_w)
            x2 = int((col + 1) * cell_w)
            cell = quantized_full[y1:y2, x1:x2].reshape(-1, 3)
            # Find most common color (majority vote)
            unique, counts = np.unique(cell, axis=0, return_counts=True)
            colors[row, col] = unique[np.argmax(counts)]

    # Count final colors
    unique_colors = set()
    white_count = 0
    for row in colors:
        for c in row:
            unique_colors.add(tuple(c))
            if is_white(c):
                white_count += 1
    print(f"  Final: {num_cols}x{num_rows} stitches, {len(unique_colors)} colors ({white_count} white)")

    # Step 4: Output
    pixels_per_stitch = round(300 / mesh_count)

    output_img = create_clean_image(colors, pixels_per_stitch=pixels_per_stitch,
                                    add_scale_bar=add_scale_bar, cut_border=cut_border)
    pattern_height = num_rows * pixels_per_stitch
    print(f"  Output: {output_img.width}x{output_img.height}px ({output_img.width/300:.2f}\" x {pattern_height/300:.2f}\" pattern at 300 DPI)")
    if cut_border > 0:
        print(f"  Cut border: {cut_border} stitches from pattern edge")
    if add_scale_bar:
        print(f"  Scale bar: 1 inch reference added at bottom")

    output_path = input_path.parent / f"{input_path.stem}_clean.png"
    output_img.save(output_path, 'PNG', dpi=(300, 300))
    print(f"  Saved: {output_path.name}")

    return output_path


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Process needlepoint patterns for 12-count canvas printing",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s pattern.png                    # Stitch Fiddle pattern
  %(prog)s --pixelart art.png             # Pixel art, auto-detect size
  %(prog)s --pixelart --stitches 45 art.png    # Pixel art, 45x45 stitches
  %(prog)s --pixelart --stitches 45x48 art.png # Pixel art, 45x48 stitches
  %(prog)s --canvas --stitches 74x47 photo.png # Canvas photo, auto-detect colors
  %(prog)s --canvas --stitches 74x47 --colors 10 photo.png  # Canvas, 10 colors
  %(prog)s *.png                          # Batch process all PNGs
        """
    )

    parser.add_argument('files', nargs='+', help='PNG file(s) to process')
    parser.add_argument('--pixelart', action='store_true',
                        help='Process as generic pixel art (no grid lines)')
    parser.add_argument('--canvas', action='store_true',
                        help='Process as canvas photo (blur + quantize for flat colors)')
    parser.add_argument('--stitches', type=str, default=None,
                        help='Stitch count: single number (45) or WxH (45x48)')
    parser.add_argument('--mesh', type=int, default=None, metavar='N',
                        help='Canvas mesh count (default: 13 for --canvas, 12 for others)')
    parser.add_argument('--scale-bar', action='store_true',
                        help='Add a 1-inch scale bar at bottom to verify print size')
    parser.add_argument('--cut-border', type=int, default=0, metavar='N',
                        help='Add cutting border N stitches from pattern edge (e.g., --cut-border 3)')
    parser.add_argument('--white-threshold', type=int, default=250, metavar='N',
                        help='RGB threshold for white/transparent (default 250, lower = more transparent)')
    parser.add_argument('--colors', type=int, default=None, metavar='N',
                        help='Reduce palette to N colors (e.g., --colors 7)')
    parser.add_argument('--fill-white', action='store_true',
                        help='Fill interior white pixels with nearest color (removes white details like stars)')
    parser.add_argument('--palette', type=str, default=None,
                        help='Custom color palette as "R,G,B;R,G,B;..." (e.g., "0,0,0;255,255,255;129,65,36")')

    args = parser.parse_args()

    # Parse stitch count if provided
    stitch_count = None
    if args.stitches:
        if 'x' in args.stitches.lower():
            parts = args.stitches.lower().split('x')
            stitch_count = (int(parts[0]), int(parts[1]))
        else:
            stitch_count = int(args.stitches)

    # Parse custom palette if provided
    palette = None
    if args.palette:
        palette = []
        for color_str in args.palette.split(';'):
            r, g, b = map(int, color_str.strip().split(','))
            palette.append((r, g, b))
        print(f"Custom palette: {len(palette)} colors")

    # Filter valid files
    valid_extensions = {'.png', '.jpg', '.jpeg'}
    valid_files = []
    for f in args.files:
        path = Path(f)
        if path.exists() and path.suffix.lower() in valid_extensions:
            if not path.stem.endswith('_clean'):
                valid_files.append(path)
        elif not path.exists():
            print(f"Warning: File not found: {f}")
        elif path.suffix.lower() not in valid_extensions:
            print(f"Warning: Not a supported image file: {f}")

    if not valid_files:
        print("Error: No valid image files to process.")
        sys.exit(1)

    # Determine mesh count
    if args.mesh is not None:
        mesh_count = args.mesh
    elif args.canvas:
        mesh_count = 13
    else:
        mesh_count = 12

    mode = "Canvas Photo" if args.canvas else ("Pixel Art" if args.pixelart else "Stitch Fiddle")
    print(f"\nProcessing {len(valid_files)} file(s) in {mode} mode...\n")

    success_count = 0
    for input_file in valid_files:
        try:
            if args.canvas:
                process_canvas_file(input_file, stitch_count,
                                    add_scale_bar=args.scale_bar,
                                    cut_border=args.cut_border if args.cut_border > 0 else 2,
                                    num_colors=args.colors,
                                    mesh_count=mesh_count,
                                    palette=palette)
            elif args.pixelart:
                process_pixelart_file(input_file, stitch_count,
                                      add_scale_bar=args.scale_bar,
                                      cut_border=args.cut_border,
                                      num_colors=args.colors,
                                      fill_white=args.fill_white,
                                      palette=palette,
                                      mesh_count=mesh_count)
            else:
                process_stitch_fiddle(input_file,
                                      add_scale_bar=args.scale_bar,
                                      cut_border=args.cut_border)
            success_count += 1
            print()
        except Exception as e:
            print(f"  Error: {e}")
            if args.canvas:
                print(f"  Tip: Canvas mode requires --stitches WxH\n")
            elif not args.pixelart:
                print(f"  Tip: Try --pixelart mode if this isn't a Stitch Fiddle export\n")
            else:
                print()

    print(f"Completed: {success_count}/{len(valid_files)} files processed successfully.")

    if success_count > 0:
        print(f"\nOutput sized for {mesh_count}-count canvas at 300 DPI (each stitch = 1/{mesh_count}\")")


if __name__ == "__main__":
    main()
