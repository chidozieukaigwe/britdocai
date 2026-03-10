# src/ocr_engine/ocr/ocr_engine.py
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd

from ocr_engine.utils.image_preprocessor import ImagePreprocessor

logger = logging.getLogger(__name__)


class OCREngine(ABC):
    """Abstract base class for OCR engines in SaaS architecture."""

    @abstractmethod
    def extract_data(
        self,
        image_path: Path,
        language: str = "eng",
        config: str = "",
        timeout: int = 30,
    ) -> Dict[str, Any]:
        """
        Extract OCR data from an image and return a DataFrame.

        :param image_path: Path to image file
        :param language: Language code for OCR
        :param config: Tesseract configuration string
        :param timeout: Maximum processing time in seconds
        :return: Dictionary with OCR results and metadata
        """
        pass

    @abstractmethod
    def get_engine_info(self) -> Dict[str, Any]:
        """Get information about the OCR engine"""
        pass

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Check if OCR engine is healthy/available"""
        pass


class TesseractOCREngine(OCREngine):
    """OCREngine implementation using Tesseract with SaaS optimizations."""

    def __init__(
        self,
        enable_character_boxes: bool = True,
        fallback_to_calculation: bool = True,
        enable_preprocessing: bool = True,
    ):
        """
        Initialize Tesseract OCR Engine
        """
        # Lazy imports to avoid dependencies if using different engine
        self.enable_character_boxes = enable_character_boxes
        self.fallback_to_calculation = fallback_to_calculation
        self.enable_preprocessing = enable_preprocessing
        self.pytesseract = None
        self._initialized = False
        self.safe_load_image = None
        self._character_box_support = None
        self.preprocessor = ImagePreprocessor()

    def _initialize(self):
        """Lazy initialization of Tesseract dependencies"""
        if not self._initialized:
            try:
                import pytesseract

                from src.ocr_engine.utils.image_utils import safe_load_image

                self.pytesseract = pytesseract
                self.safe_load_image = safe_load_image
                self._initialized = True

                # Test if character boxes are supported
                self._character_box_support = self._detect_character_box_support()

                logger.info(
                    f"Truthful Tesseract initialized. Character boxes: {self._character_box_support}"
                )

            except ImportError as e:
                logger.error(f"Failed to import Tesseract dependencies: {e}")
                raise

    def _detect_character_box_support(self) -> bool:
        """Detect if Tesseract supports character-level boxes."""
        try:
            # Test with minimal image to check support
            test_version = self.pytesseract.get_tesseract_version()
            logger.info(f"Tesseract version: {test_version}")

            # Character boxes are generally supported in Tesseract 4+
            import re

            version_match = re.search(r"(\d+)\.(\d+)", str(test_version))
            if version_match:
                major = int(version_match.group(1))
                return major >= 4
            return True  # Assume supported if can't determine

        except Exception as e:
            logger.warning(f"Could not detect character box support: {e}")
            return False

    def extract_data(
        self,
        image_path: Path,
        language: str = "eng",
        config: str = "",
        timeout: int = 30,
    ) -> Dict[str, Any]:
        """
        Extract OCR data with TRUTHFUL character offsets.
        Returns complete metadata about offset source and quality.

        Returns:
            Dictionary with:
            - data: DataFrame with OCR results
            - metadata: Offset source, quality metrics, validation results
            - warnings: Any issues with offset accuracy
        """

        self._initialize()

        logger.info(
            f"Tesseract OCR extracting: {image_path.name}, language: {language}"
        )

        start_time = datetime.now()

        extraction_metadata = {
            "image": image_path.name,
            "language": language,
            "start_time": start_time.isoformat(),
            "character_box_enabled": self.enable_character_boxes,
            "character_box_supported": self._character_box_support,
            "preprocessing_enabled": self.enable_preprocessing,
            "preprocessing_applied": False,  # Default value
        }

        # Load image with optional preprocessing
        if self.enable_preprocessing:
            logger.info(f"Applying UK VAT invoice preprocessing for {image_path.name}")
            try:
                img = self.preprocessor.preprocess(image_path)
                extraction_metadata["preprocessing_applied"] = True
            except Exception as e:
                logger.warning(f"Preprocessing failed, using original image: {e}")
                img = self.safe_load_image(str(image_path))
                extraction_metadata["preprocessing_applied"] = False
                extraction_metadata["preprocessing_error"] = str(e)
        else:
            img = self.safe_load_image(str(image_path))
            extraction_metadata["preprocessing_applied"] = False

        if img is None:
            error_msg = f"Could not load image: {image_path}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        try:
            # STEP 1: Attempt to get character-level truth if enabled and supported
            character_truth = None
            if self.enable_character_boxes and self._character_box_support:
                character_truth = self._extract_with_character_truth(
                    img, language, config, timeout
                )
                extraction_metadata["character_extraction_attempted"] = True
                extraction_metadata["character_extraction_success"] = (
                    character_truth is not None
                )
            else:
                extraction_metadata["character_extraction_attempted"] = False

            # STEP 2: Always get word-level data (fallback and reference)
            word_data = self._extract_word_data(img, language, config, timeout)

            # STEP 3: Establish single source of truth
            if character_truth and not character_truth["data"].empty:
                # We have character-level truth - use it as source
                truthful_df = character_truth["data"]
                source_type = "character_boxes"
                source_metadata = character_truth["metadata"]
                logger.info("Using character-level boxes as single source of truth")

            elif self.fallback_to_calculation and not word_data.empty:
                # Calculate offsets with IMPROVED algorithm
                truthful_df = self._calculate_truthful_offsets(word_data)
                source_type = "calculated_improved"
                source_metadata = {
                    "calculation_method": "improved_line_aware",
                    "assumptions_made": ["line_grouping", "single_space_between_words"],
                }
                logger.info("Using improved calculation as offset source")

            else:
                # No offsets available
                truthful_df = word_data
                source_type = "no_offsets"
                source_metadata = {"warning": "No character offsets available"}
                logger.warning("No character offsets available - pipeline may fail")

            # STEP 4: Add truth metadata to DataFrame
            truthful_df = self._add_truth_metadata(
                truthful_df, source_type, source_metadata
            )

            # STEP 5: Validate truth quality
            validation_results = self._validate_offset_truth(truthful_df)

            # STEP 6: Calculate processing metrics
            processing_time = (datetime.now() - start_time).total_seconds()

            # Build comprehensive result
            result = {
                "status": "success",
                "data": truthful_df,
                "metadata": {
                    "processing_time_seconds": processing_time,
                    "offset_truth": {
                        "source": source_type,
                        "source_metadata": source_metadata,
                        "validation": validation_results,
                        "quality_score": validation_results.get("quality_score", 0.0),
                    },
                    "extraction_metrics": {
                        "total_elements": len(truthful_df),
                        "character_truth_available": source_type == "character_boxes",
                        "word_count": len(truthful_df[truthful_df["level"] == 5])
                        if "level" in truthful_df.columns
                        else 0,
                    },
                    **extraction_metadata,
                },
                "warnings": validation_results.get("warnings", []),
            }

            logger.info(
                f"Truthful extraction complete: {source_type} source, quality: {validation_results.get('quality_score', 0.0):.2f}"
            )
            return result

        except Exception as e:
            processing_time = (datetime.now() - start_time).total_seconds()
            error_msg = (
                f"Truthful extraction failed after {processing_time:.2f}s: {str(e)}"
            )
            logger.error(error_msg, exc_info=True)
            return {
                "status": "error",
                "error": error_msg,
                "data": pd.DataFrame(),
                "metadata": {
                    "processing_time_seconds": processing_time,
                    "offset_truth": {"source": "error", "error": str(e)},
                    **extraction_metadata,
                },
            }

        finally:
            # Clean up image resources
            if "img" in locals():
                try:
                    if hasattr(img, "close"):
                        img.close()
                except:
                    pass

    def _extract_with_character_truth(
        self, img, language: str, config: str, timeout: int
    ) -> Optional[Dict[str, Any]]:
        """
        Extract OCR with character-level boxes for maximum truth.
        """
        try:
            from pytesseract import Output

            # Get character boxes
            char_boxes_str = self.pytesseract.image_to_boxes(
                img,
                lang=language,
                config=config,
                output_type=Output.STRING,
                timeout=timeout,
            )

            if not char_boxes_str or not char_boxes_str.strip():
                logger.debug("No character boxes detected")
                return None

            # Get word data for context
            word_dict = self.pytesseract.image_to_data(
                img,
                lang=language,
                config=config,
                output_type=Output.DICT,
                timeout=timeout,
            )

            if not word_dict or "text" not in word_dict:
                logger.debug("No word data available for alignment")
                return None

            word_df = pd.DataFrame(word_dict)

            if word_df.empty:
                return None

            # Parse character boxes
            char_data = []
            for line in char_boxes_str.strip().split("\n"):
                if line:
                    parts = line.split()
                    if len(parts) >= 6:
                        char_data.append(
                            {
                                "character": parts[0],
                                "left": int(parts[1]),
                                "bottom": int(parts[2]),
                                "right": int(parts[3]),
                                "top": int(parts[4]),
                                "page": int(parts[5]) if len(parts) > 5 else 0,
                            }
                        )

            if not char_data:
                logger.debug("No valid character boxes parsed")
                return None

            char_df = pd.DataFrame(char_data)

            if char_df.empty:
                logger.warning("Character boxes extraction returned empty results")
                return None

            # Align characters to words to create truthful offsets
            truthful_df = self._align_characters_to_words_truthful(word_df, char_df)

            if truthful_df.empty or "start_char" not in truthful_df.columns:
                logger.debug("Character-word alignment failed")
                return None

            # Calculate character-level metrics
            char_metrics = {
                "total_characters": len(char_df),
                "unique_characters": char_df["character"].nunique(),
                "character_coverage": len(char_df)
                / max(len("".join(word_df["text"].astype(str).tolist())), 1),
            }

            if not word_df.empty and "text" in word_df.columns:
                total_text = "".join(word_df["text"].astype(str).tolist())
                char_metrics["character_coverage"] = len(char_data) / max(
                    len(total_text), 1
                )

            return {
                "data": truthful_df,
                "metadata": {
                    "character_extraction_method": "image_to_boxes",
                    "character_metrics": char_metrics,
                    "alignment_performed": True,
                },
            }

        except Exception as e:
            logger.warning(f"Character-level extraction failed: {e}")
            return None

    def _align_characters_to_words_truthful(
        self, word_df: pd.DataFrame, char_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Align character boxes to words to create TRUTHFUL character offsets.
        """
        if word_df.empty or char_df.empty:
            # Return empty DataFrame with expected columns
            return pd.DataFrame(
                columns=[
                    "start_char",
                    "end_char",
                    "character_count",
                    "character_alignment_confidence",
                ]
            )

        # Validate required columns
        required_word_cols = ["level", "text", "left", "top", "width", "height"]
        required_char_cols = ["character", "left", "right", "top", "bottom"]

        if not all(col in word_df.columns for col in required_word_cols) or not all(
            col in char_df.columns for col in required_char_cols
        ):
            logger.warning("Missing required columns for character alignment")
            # Return word_df with offset columns if possible
            word_df = word_df.copy()
            if not word_df.empty:
                word_df["start_char"] = -1
                word_df["end_char"] = -1
                word_df["character_count"] = 0
                word_df["character_alignment_confidence"] = 0.0
            return word_df

        word_df = word_df.copy()

        # Initialize offset columns
        word_df["start_char"] = -1
        word_df["end_char"] = -1
        word_df["character_count"] = 0
        word_df["character_alignment_confidence"] = 0.0

        # Filter to word-level entries
        word_mask = (
            (word_df["level"] == 5)
            & word_df["text"].notna()
            & (word_df["text"].astype(str).str.strip() != "")
        )
        words = word_df[word_mask]

        if words.empty:
            return word_df

        # Sort characters by position
        char_df = char_df.sort_values(["page", "top", "left"]).reset_index(drop=True)

        # Build global character index
        global_char_index = []
        current_offset = 0

        for _, char_row in char_df.iterrows():
            char_text = char_row["character"]
            global_char_index.append(
                {
                    "character": char_text,
                    "global_offset": current_offset,
                    "char_left": char_row["left"],
                    "char_right": char_row["right"],
                    "char_top": char_row["top"],
                    "char_bottom": char_row["bottom"],
                }
            )
            current_offset += 1

        # Match words to character sequences with FIXED boundary logic
        for idx, word_row in words.iterrows():
            word_text = str(word_row["text"]).strip()
            if not word_text:
                continue

            # Word boundaries with tolerance
            word_left = word_row["left"]
            word_right = word_row["left"] + word_row["width"]
            word_top = word_row["top"]
            word_bottom = word_row["top"] + word_row["height"]

            # More reasonable tolerance (20% instead of 10%)
            tolerance_x = word_row["width"] * 0.2
            tolerance_y = word_row["height"] * 0.2

            # Find characters in this word region
            # FIXED: Check if character is INSIDE word bounds, not aligned to edges
            matching_chars = []
            for char_info in global_char_index:
                char_in_word = (
                    char_info["char_left"] >= (word_left - tolerance_x)
                    and char_info["char_right"] <= (word_right + tolerance_x)
                    and char_info["char_top"] >= (word_top - tolerance_y)
                    and char_info["char_bottom"]  # FIXED
                    <= (word_bottom + tolerance_y)  # FIXED
                )

                if char_in_word:
                    matching_chars.append(char_info)

            if matching_chars:
                # Sort by global offset
                matching_chars.sort(key=lambda x: x["global_offset"])

                # Update word with character truth
                word_df.loc[idx, "start_char"] = matching_chars[0]["global_offset"]
                word_df.loc[idx, "end_char"] = matching_chars[-1]["global_offset"] + 1
                word_df.loc[idx, "character_count"] = len(matching_chars)

                # Calculate alignment confidence
                expected_chars = list(word_text)
                actual_chars = [c["character"] for c in matching_chars]

                # Simple character matching
                match_count = sum(
                    1
                    for i, (exp, act) in enumerate(zip(expected_chars, actual_chars))
                    if i < len(actual_chars) and exp == act
                )
                confidence = match_count / max(len(expected_chars), 1)
                word_df.loc[idx, "character_alignment_confidence"] = confidence

        return word_df

    def _extract_word_data(
        self, img, language: str, config: str, timeout: int
    ) -> pd.DataFrame:
        """Extract basic word-level OCR data with MVP validation."""
        from pytesseract import Output

        try:
            word_dict = self.pytesseract.image_to_data(
                img,
                lang=language,
                config=config,
                output_type=Output.DICT,
                timeout=timeout,
            )

            # MVP validation: Check if result is usable
            if not word_dict:
                logger.warning("Tesseract returned empty word_dict")
                return pd.DataFrame()

            # Check if we have the expected structure
            if "text" not in word_dict:
                logger.warning(
                    f"Missing 'text' in word_dict. Keys: {list(word_dict.keys())}"
                )
                return pd.DataFrame()

            # Basic length validation
            if len(word_dict.get("text", [])) == 0:
                logger.info("No text detected in image")
                return pd.DataFrame()

            return pd.DataFrame(word_dict)

        except Exception as e:
            logger.error(f"Word extraction failed: {e}")
            return pd.DataFrame()

    def _calculate_truthful_offsets(self, word_df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate character offsets with maximum truthfulness when character boxes aren't available.
        Explicit about assumptions made.
        """

        if word_df is None or word_df.empty:
            logger.debug("Empty word_df for offset calculation")
            return pd.DataFrame()

        word_df = word_df.copy()

        # Initialize offset columns
        word_df["start_char"] = -1
        word_df["end_char"] = -1
        word_df["offset_calculation_assumptions"] = ""

        if "text" not in word_df.columns:
            logger.warning("Missing 'text' column for offset calculation")
            return word_df

        # Filter to word-level entries
        word_mask = (
            (word_df["level"] == 5)
            & word_df["text"].notna()
            & (word_df["text"].astype(str).str.strip() != "")
        )
        words = word_df[word_mask].copy()

        if words.empty:
            logger.debug("No valid words for offset calculation")
            return word_df

        # Detect document structure for better offset calculation
        structure_info = self._analyze_document_structure(words)

        # Sort by detected reading order
        words = self._sort_by_reading_order(words, structure_info)

        # Calculate offsets with structure awareness
        cumulative_offset = 0
        previous_line = None
        previous_block = None

        for idx, row in words.iterrows():
            text = str(row["text"]).strip()
            text_length = len(text)

            # Check for structure breaks
            current_line = None
            current_block = None
            has_structure_cols = all(
                col in row.index
                for col in ["page_num", "block_num", "par_num", "line_num"]
            )

            if has_structure_cols:
                current_line = (
                    row["page_num"],
                    row["block_num"],
                    row["par_num"],
                    row["line_num"],
                )
                current_block = (row["page_num"], row["block_num"])

                # Add separators for structure breaks
                if previous_line is not None and current_line != previous_line:
                    # New line - add newline or space based on vertical distance
                    if previous_block is not None and current_block != previous_block:
                        cumulative_offset += len("\n\n")  # Block separator
                        # When we have a block break, we should NOT add space after previous word
                        # Update assumption for previous word if it had 'added_space_after'
                        prev_idx = (
                            words.index[words.index.get_loc(idx) - 1]
                            if words.index.get_loc(idx) > 0
                            else None
                        )
                        if (
                            prev_idx is not None
                            and "added_space_after"
                            in word_df.loc[prev_idx, "offset_calculation_assumptions"]
                        ):
                            word_df.loc[
                                prev_idx, "offset_calculation_assumptions"
                            ] = word_df.loc[
                                prev_idx, "offset_calculation_assumptions"
                            ].replace(
                                "added_space_after", "block_break_after"
                            )
                    else:
                        cumulative_offset += len("\n")  # Line separator
                        # When we have a line break, we should NOT add space after previous word
                        # Update assumption for previous word if it had 'added_space_after'
                        prev_idx = (
                            words.index[words.index.get_loc(idx) - 1]
                            if words.index.get_loc(idx) > 0
                            else None
                        )
                        if (
                            prev_idx is not None
                            and "added_space_after"
                            in word_df.loc[prev_idx, "offset_calculation_assumptions"]
                        ):
                            word_df.loc[
                                prev_idx, "offset_calculation_assumptions"
                            ] = word_df.loc[
                                prev_idx, "offset_calculation_assumptions"
                            ].replace(
                                "added_space_after", "line_break_after"
                            )

            # Set offsets
            word_df.loc[idx, "start_char"] = cumulative_offset
            word_df.loc[idx, "end_char"] = cumulative_offset + text_length

            # Add space between words (but not after punctuation that likely connects)
            # Also don't add space if the next word will be on a different line/block
            needs_space = False
            if text_length > 0:
                last_char = text[-1]
                ends_with_punctuation = last_char in ",.!?;:)-"

                # Check if there's a next word and if it's on the same line
                next_word_same_line = True  # Default to True for backward compatibility

                if has_structure_cols:
                    # Find next word index
                    current_idx_pos = words.index.get_loc(idx)
                    if current_idx_pos + 1 < len(words):
                        next_row = words.iloc[current_idx_pos + 1]
                        next_line = (
                            next_row["page_num"],
                            next_row["block_num"],
                            next_row["par_num"],
                            next_row["line_num"],
                        )
                        next_word_same_line = next_line == current_line
                    else:
                        # Last word - no next word
                        next_word_same_line = False

                # Add space if:
                # 1. Word doesn't end with connecting punctuation
                # 2. Next word is on the same line (or we don't know)
                needs_space = not ends_with_punctuation and next_word_same_line

            if needs_space:
                cumulative_offset += text_length + 1  # Word + space
                word_df.loc[idx, "offset_calculation_assumptions"] = "added_space_after"
            else:
                cumulative_offset += text_length  # Word only
                if text_length > 0 and last_char in ",.!?;:)-":
                    word_df.loc[
                        idx, "offset_calculation_assumptions"
                    ] = "no_space_after_punctuation"

            if has_structure_cols:
                previous_line = current_line
                previous_block = current_block

        # Document the assumptions made
        assumptions = [
            "words_sorted_by_reading_order",
            "line_and_block_detection_used",
            "punctuation_aware_spacing",
        ]

        if "offset_calculation_assumptions" in word_df.columns:
            for idx in words.index:
                current = word_df.loc[idx, "offset_calculation_assumptions"]
                # Only append general assumptions if we have a specific assumption
                if current:
                    word_df.loc[
                        idx, "offset_calculation_assumptions"
                    ] = f"{current};{';'.join(assumptions)}"
                else:
                    # If no specific assumption, just set the general ones
                    word_df.loc[idx, "offset_calculation_assumptions"] = ";".join(
                        assumptions
                    )

        return word_df

    def _analyze_document_structure(self, words_df: pd.DataFrame) -> Dict[str, Any]:
        """Analyze document structure for better offset calculation."""
        if words_df.empty:
            return {}

        structure = {}

        # Only include metrics for columns that exist
        if "page_num" in words_df.columns:
            structure["page_count"] = words_df["page_num"].nunique()

        if "block_num" in words_df.columns:
            structure["block_count"] = words_df["block_num"].nunique()

        if "par_num" in words_df.columns:
            structure["paragraph_count"] = words_df["par_num"].nunique()

        if "line_num" in words_df.columns:
            structure["line_count"] = words_df["line_num"].nunique()

        if "height" in words_df.columns:
            structure["avg_line_height"] = words_df["height"].mean()

        if "width" in words_df.columns:
            structure["avg_word_width"] = words_df["width"].mean()

        # Detect multi-column layout
        if "left" in words_df.columns:
            x_positions = words_df["left"].unique()
            if len(x_positions) > 10:  # Arbitrary threshold
                # Could be multi-column
                structure["potential_multi_column"] = True
                structure["unique_x_positions"] = len(x_positions)

        return structure

    def _sort_by_reading_order(
        self, words_df: pd.DataFrame, structure_info: Dict
    ) -> pd.DataFrame:
        """Sort words by reading order with structure awareness."""
        if words_df.empty:
            return words_df

        words_df = words_df.copy()

        # Build sort columns dynamically based on what exists
        sort_columns = []

        # Add structure columns if they exist
        for col in ["page_num", "block_num", "par_num", "line_num"]:
            if col in words_df.columns:
                sort_columns.append(col)

        # If we have coordinates, use them for finer sorting
        if all(col in words_df.columns for col in ["top", "left"]):
            # Add coordinates to sort
            sort_columns.extend(["top", "left"])

        # Sort if we have any columns to sort by
        if sort_columns:
            words_df = words_df.sort_values(sort_columns)

        return words_df

    def _add_truth_metadata(
        self, df: pd.DataFrame, source_type: str, source_metadata: Dict
    ) -> pd.DataFrame:
        """Add metadata columns about the truthfulness of offsets."""
        if df.empty:
            return df

        df = df.copy()

        # Add truth metadata columns
        df["offset_source"] = source_type
        df["offset_timestamp"] = datetime.now().isoformat()

        # Add source-specific metadata as JSON string
        import json

        df["offset_source_metadata"] = json.dumps(source_metadata)

        # Add quality flags
        if "start_char" in df.columns and "end_char" in df.columns:
            df["has_character_offsets"] = (df["start_char"] >= 0) & (
                df["end_char"] > df["start_char"]
            )
        else:
            df["has_character_offsets"] = False

        return df

    def _validate_offset_truth(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Validate the quality of character offsets."""
        if df.empty:
            return {
                "is_valid": False,
                "message": "Empty DataFrame",
                "quality_score": 0.0,
            }

        validation = {
            "is_valid": True,
            "warnings": [],
            "quality_score": 0.0,
            "metrics": {},
        }

        # Check if offset columns exist
        has_offsets = "start_char" in df.columns and "end_char" in df.columns
        if not has_offsets:
            validation["is_valid"] = False
            validation["warnings"].append("Missing character offset columns")
            return validation

        # Check for sentinel values
        invalid_starts = (df["start_char"] == -1).sum()
        invalid_ends = (df["end_char"] == -1).sum()

        if invalid_starts > 0 or invalid_ends > 0:
            validation["warnings"].append(
                f"Uninitialized offsets: {invalid_starts} start, {invalid_ends} end"
            )

        # Check offset ordering
        invalid_order = (df["end_char"] <= df["start_char"]).sum()
        if invalid_order > 0:
            validation["warnings"].append(
                f"Invalid offset ordering: {invalid_order} rows"
            )
            validation["is_valid"] = False

        # Check for negative offsets
        negative_starts = (df["start_char"] < 0).sum()
        negative_ends = (df["end_char"] < 0).sum()

        if negative_starts > 0 or negative_ends > 0:
            validation["warnings"].append(
                f"Negative offsets: {negative_starts} start, {negative_ends} end"
            )

        # Check text length vs offset length
        if "text" in df.columns:
            text_lengths = df["text"].astype(str).str.len()
            offset_lengths = df["end_char"] - df["start_char"]

            mismatches = text_lengths != offset_lengths
            mismatch_count = mismatches.sum()
            mismatch_percentage = (mismatch_count / len(df)) * 100 if len(df) > 0 else 0

            if mismatch_count > 0:
                validation["warnings"].append(
                    f"Text-offset length mismatch: {mismatch_count} rows ({mismatch_percentage:.1f}%)"
                )
                validation["metrics"]["mismatch_percentage"] = mismatch_percentage

            # Calculate quality score (0-1)
            if len(df) > 0:
                base_score = 1.0

                # Deduct for issues
                base_score -= (invalid_order / len(df)) * 0.5
                base_score -= (mismatch_percentage / 100) * 0.3
                base_score -= ((invalid_starts + invalid_ends) / (2 * len(df))) * 0.2

                validation["quality_score"] = max(0.0, min(1.0, base_score))

        return validation

    def health_check(self) -> Dict[str, Any]:
        """Comprehensive health check with capability reporting."""
        self._initialize()

        try:
            version = self.pytesseract.get_tesseract_version()
            langs = self.pytesseract.get_languages(config="")

            if not version or str(version).strip() == "":
                logger.error("Tesseract returned empty version")
                return {
                    "status": "unhealthy",
                    "reason": "Tesseract returned empty version",
                }

            return {
                "status": "healthy",
                "engine": "truthful_tesseract",
                "version": str(version),
                "languages": langs,
                "capabilities": {
                    "character_boxes": self._character_box_support,
                    "word_extraction": True,
                    "offset_calculation": True,
                    "truth_validation": True,
                    "preprocessing": self.enable_preprocessing,  # NEW
                },
                "initialized": self._initialized,
            }
        except Exception as e:
            return {
                "status": "unhealthy",
                "error": str(e),
                "initialized": self._initialized,
            }

    def _log_extraction_metrics(
        self, df: pd.DataFrame, processing_time: float, filename: str, language: str
    ):
        """Log OCR extraction metrics for monitoring"""
        if df.empty:
            metrics = {
                "engine": "tesseract",
                "filename": filename,
                "language": language,
                "processing_time": round(processing_time, 2),
                "elements_extracted": 0,
                "status": "empty_result",
            }
        else:
            metrics = {
                "engine": "tesseract",
                "filename": filename,
                "language": language,
                "processing_time": round(processing_time, 2),
                "elements_extracted": len(df),
                "status": "success",
            }

            # Add confidence metrics if available
            if "conf" in df.columns:
                conf_series = pd.to_numeric(df["conf"], errors="coerce")
                metrics.update(
                    {
                        "confidence_avg": round(conf_series.mean(), 1),
                        "confidence_min": round(conf_series.min(), 1),
                        "confidence_max": round(conf_series.max(), 1),
                        "low_confidence_count": int((conf_series < 30).sum()),
                    }
                )

        logger.info("OCR extraction metrics", extra=metrics)

    def get_engine_info(self) -> Dict[str, Any]:
        """Get Tesseract engine information"""
        self._initialize()

        try:
            # Get Tesseract version
            version = self.pytesseract.get_tesseract_version()

            # Get available languages
            langs = self.pytesseract.get_languages(config="")

            return {
                "engine_type": "tesseract",
                "version": str(version),
                "available_languages": langs,
                "initialized": self._initialized,
            }
        except Exception as e:
            logger.error(f"Failed to get Tesseract info: {str(e)}")
            return {
                "engine_type": "tesseract",
                "error": str(e),
                "initialized": self._initialized,
            }
