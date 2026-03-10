import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest
from PIL import Image

pytestmark = pytest.mark.integration

from ocr_engine.ocr.ocr_engine import TesseractOCREngine


# Replicate minimal fixtures from unit tests needed by this integration test
@pytest.fixture
def sample_image_path():
    """Create a temporary sample image file"""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        img = Image.new("RGB", (100, 100), color="black")
        img.save(tmp.name)
        yield Path(tmp.name)
    # Cleanup
    if os.path.exists(tmp.name):
        os.unlink(tmp.name)


@pytest.fixture
def sample_word_data():
    return pd.DataFrame(
        {
            "level": [1, 2, 3, 4, 5, 5, 5],
            "page_num": [1, 1, 1, 1, 1, 1, 1],
            "block_num": [0, 1, 1, 1, 1, 1, 1],
            "par_num": [0, 1, 1, 1, 1, 1, 1],
            "line_num": [0, 1, 1, 1, 1, 1, 1],
            "word_num": [0, 1, 2, 3, 4, 5, 6],
            "left": [10, 20, 40, 60, 80, 100, 120],
            "top": [10, 20, 20, 20, 20, 20, 20],
            "width": [100, 15, 18, 20, 25, 30, 35],
            "height": [100, 10, 10, 10, 10, 10, 10],
            "conf": [-1, 95, 96, 97, 98, 99, 100],
            "text": ["", "", "", "", "Hello", "World", "!"],
        }
    )


@pytest.fixture
def sample_character_boxes():
    char_boxes_str = """H 20 25 30 35 1
e 32 25 37 35 1
l 40 25 45 35 1
l 48 25 53 35 1
o 56 25 61 35 1
W 80 25 90 35 1
o 92 25 97 35 1
r 100 25 105 35 1
l 108 25 113 35 1
d 116 25 121 35 1
! 130 25 135 35 1"""
    return char_boxes_str


@pytest.fixture
def mock_pytesseract_module():
    """Mock the pytesseract module used by the engine"""
    mock_tesseract = MagicMock()
    mock_tesseract.get_tesseract_version.return_value = "5.0.0"
    mock_tesseract.get_languages.return_value = ["eng", "fra", "deu"]
    mock_output = MagicMock()
    mock_output.STRING = "string"
    mock_output.DICT = "dict"
    mock_tesseract.Output = mock_output
    mock_tesseract.image_to_boxes = MagicMock()
    mock_tesseract.image_to_data = MagicMock()
    return mock_tesseract


@pytest.fixture
def mock_safe_load_image():
    mock_load = MagicMock()
    mock_img = MagicMock()
    mock_img.size = (100, 100)
    mock_img.close = MagicMock()
    mock_load.return_value = mock_img
    return mock_load, mock_img


@pytest.fixture
def engine(mock_pytesseract_module, mock_safe_load_image):
    """Create engine instance with mocked dependencies (keeps behavior deterministic)"""
    mock_load, mock_img = mock_safe_load_image
    engine = TesseractOCREngine(
        enable_character_boxes=True,
        fallback_to_calculation=True,
        enable_preprocessing=True,
    )
    engine.pytesseract = mock_pytesseract_module
    engine.safe_load_image = mock_load
    engine._initialized = True
    engine._character_box_support = True
    return engine


# Original integration test (moved from unit file)


def test_full_extraction_pipeline(
    engine, sample_image_path, sample_word_data, sample_character_boxes
):
    """Integration test of the full extraction pipeline"""
    # Setup all mocks
    engine.pytesseract.image_to_boxes.return_value = sample_character_boxes
    engine.pytesseract.image_to_data.return_value = sample_word_data.to_dict("list")

    # Execute full pipeline
    result = engine.extract_data(
        image_path=sample_image_path, language="eng", config="--psm 6", timeout=30
    )

    # Verify complete result structure
    assert result["status"] == "success"
    assert isinstance(result["data"], pd.DataFrame)
    assert "metadata" in result
    assert "warnings" in result
