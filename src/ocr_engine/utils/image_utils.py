import os
from pathlib import Path

import cv2


def safe_load_image(img_path):
    """Safely load image with validation"""
    if not isinstance(img_path, (str, os.PathLike)):
        raise ValueError(
            f"Invalid path type: {type(img_path)}. Expected string or path-like object"
        )

    if not os.path.isfile(img_path):
        raise FileNotFoundError(f"Image {img_path} not found")

    if not img_path.lower().endswith((".png", ".jpg", ".jpeg")):
        raise ValueError(
            f"Invalid image format: {img_path}. Only .png, .jpg, .jpeg supported"
        )

    image = get_image(img_path)

    if image is None:
        raise ValueError(f"Failed to read image (may be corrupt): {img_path}")

    return image


def get_image(path):
    return cv2.imread(str(Path(path)))
