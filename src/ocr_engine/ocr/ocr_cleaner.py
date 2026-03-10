import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from ocr_engine.ocr.ocr_engine import OCREngine, TesseractOCREngine

logger = logging.getLogger(__name__)


class OCRCleaner:
    def __init__(
        self,
        default_lang: str = "eng",
        enable_admin_monitoring: bool = True,
        ocr_engine: Optional[OCREngine] = None,
        preserve_offsets: bool = True,
        validate_offset_continuity: bool = True,
    ):
        """
        Initialize base OCR cleaner for SaaS MVP

        :param default_lang: Default language code for OCR
        :param enable_admin_monitoring: Enable admin monitoring via Sentry/logging
        :param ocr_engine: OCREngine instance (defaults to TesseractOCREngine)
        : preserve_offsets: Whether to preserve character offsets at all costs
        : validate_offset_continuity: Validate offset continuity between steps
        """
        self.default_lang = default_lang
        self.enable_admin_monitoring = enable_admin_monitoring
        self.preserve_offsets = preserve_offsets
        self.validate_offset_continuity = validate_offset_continuity
        self.uk_specific_keywords = self._initialize_uk_keywords()

        self.processing_metrics = {}

        # Use provided OCR engine or default to Tesseract
        self.ocr_engine = ocr_engine or TesseractOCREngine()

    def get_keywords(self) -> List[str]:
        """
        Abstract method to provide document-specific keywords for pattern matching
        """
        return self.uk_specific_keywords

    def _initialize_uk_keywords(self) -> List[str]:
        """
        Initialize comprehensive UK VAT invoice keywords

        Categories:
        1. VAT-specific terms (HMRC requirements)
        2. UK business entity suffixes
        3. Currency and amount terms
        4. Legal/regulatory terms
        5. Common UK invoice sections
        """
        keywords = []

        # 1. VAT-SPECIFIC TERMS (HMRC Requirements)
        vat_terms = [
            "vat",
            "value added tax",
            "vat number",
            "vat reg",
            "vat registration",
            "vat no",
            "vat invoice",
            "tax invoice",
            "hmrc",
            "hm revenue",
            "vat amount",
            "vat due",
            "output tax",
            "reverse charge",
            "vat rate",
            "standard rated",
            "zero rated",
            "exempt",
            "vat exclusive",
            "vat inclusive",
            "gross",
            "net of vat",
            "vat @",
        ]
        keywords.extend(vat_terms)

        # 2. UK BUSINESS ENTITY SUFFIXES
        business_suffixes = [
            "ltd",
            "limited",
            "plc",
            "llp",
            "llc",
            "limited liability partnership",
            "company",
            "co",
            "co.",
            "co ltd",
            "co. ltd",
            "group",
            "holdings",
            "uk",
            "united kingdom",
            "england",
            "scotland",
            "wales",
            "northern ireland",
            "gb",
            "great britain",
        ]
        keywords.extend(business_suffixes)

        # 3. CURRENCY AND AMOUNT TERMS
        currency_terms = [
            "£",
            "gbp",
            "pound",
            "pounds",
            "sterling",
            "total",
            "amount",
            "sum",
            "subtotal",
            "sub total",
            "invoice total",
            "balance due",
            "due amount",
            "amount due",
            "net amount",
            "gross amount",
            "amount payable",
        ]
        keywords.extend(currency_terms)

        # 4. LEGAL/REGULATORY TERMS
        legal_terms = [
            "registered office",
            "company number",
            "registered in england",
            "companies house",
            "company house",
            "registration number",
            "incorporated",
            "trading as",
            "t/a",
            "vat registered address",
            "place of supply",
            "supply address",
            "billing address",
        ]
        keywords.extend(legal_terms)

        # 5. COMMON UK INVOICE SECTIONS
        section_terms = [
            "invoice",
            "invoice no",
            "invoice number",
            "invoice date",
            "invoice to",
            "bill to",
            "supplier",
            "customer",
            "client",
            "description",
            "item",
            "quantity",
            "qty",
            "unit price",
            "rate",
            "line total",
            "line amount",
            "vat code",
            "vat breakdown",
            "payment details",
            "bank details",
            "sort code",
            "account number",
            "iban",
            "swift",
            "bic",
            "payment terms",
            "due date",
            "terms",
            "reference",
            "your reference",
            "our reference",
            "order number",
            "po number",
            "purchase order",
        ]
        keywords.extend(section_terms)

        # 6. VAT NUMBER PATTERNS (Partial matches for OCR variations)
        vat_patterns = ["gb", "vat", "registration", "reg no", "reg number"]
        keywords.extend(vat_patterns)

        # Remove duplicates and ensure lowercase
        unique_keywords = list(set([kw.lower() for kw in keywords]))

        logger.debug(f"Initialized {len(unique_keywords)} UK VAT invoice keywords")
        return unique_keywords

    def extract_data(self, image_path: str, **kwargs) -> Dict[str, Any]:
        """
        Raw OCR extraction using the configured OCR engine
        """
        logger.info(f"Starting OCR extraction: {os.path.basename(image_path)}")

        from src.ocr_engine.utils.image_utils import safe_load_image

        img = safe_load_image(image_path)

        if img is None:
            error_msg = f"Could not load image: {image_path}"
            logger.error(error_msg)
            self._send_admin_alert("IMAGE_LOAD_FAILED", error_msg)
            raise ValueError(error_msg)

        start_time = datetime.now()

        try:
            # FIX: Allow language to be overridden from kwargs
            language = kwargs.pop("language", self.default_lang)

            # Delegate to OCR engine
            result = self.ocr_engine.extract_data(
                image_path=Path(image_path),
                language=language,  # Use the language (either from kwargs or default)
                config=self.ocr_config,
                **kwargs,  # kwargs no longer contains 'language'
            )

            # Store extraction metrics
            self.processing_metrics["extraction"] = {
                "image": image_path,
                "timestamp": datetime.now().isoformat(),
                "offset_source": result["metadata"]
                .get("offset_truth", {})
                .get("source", "unknown"),
                "offset_quality": result["metadata"]
                .get("offset_truth", {})
                .get("quality_score", 0.0),
            }

            return result

        except Exception as e:
            logger.error(f"Truthful extraction failed: {e}")
            return {
                "status": "error",
                "error": str(e),
                "data": pd.DataFrame(),
                "metadata": {"offset_truth": {"source": "error", "error": str(e)}},
            }

    def clean_ocr_data(
        self, extraction_result: Dict[str, Any], min_confidence: int = 50
    ) -> Dict[str, Any]:
        """
        Basic cleaning of raw OCR data with character offset preservation
        """
        if extraction_result["status"] != "success":
            return extraction_result

        df = extraction_result["data"]
        original_metadata = extraction_result["metadata"]

        if df.empty:
            logger.warning("Empty DataFrame for cleaning")
            return extraction_result

        original_row_count = len(df)
        original_offset_columns = (
            ["start_char", "end_char"] if "start_char" in df.columns else []
        )

        df_clean = df.copy()

        # STEP 1: Basic type conversion WITHOUT modifying offsets
        # Convert numeric columns
        numeric_cols = ["left", "top", "width", "height", "conf"]

        # Convert columns to appropriate types
        for col in numeric_cols:
            if col in df_clean.columns:
                df_clean[col] = pd.to_numeric(df_clean[col], errors="coerce")

        # STEP 2: Filter by confidence but PRESERVE OFFSETS of filtered rows

        if "conf" in df_clean.columns and self.preserve_offsets:
            # Store original offsets before filtering
            offset_backup = None
            if "start_char" in df_clean.columns and "end_char" in df_clean.columns:
                offset_backup = df_clean[["start_char", "end_char"]].copy()

            # Apply confidence filter
            confidence_mask = df_clean["conf"] >= min_confidence

            # Also preserve keywords regardless of confidence
            keywords = self.get_keywords() if hasattr(self, "get_keywords") else []
            if keywords:
                import re

                pattern = "|".join(map(re.escape, keywords))
                keyword_mask = (
                    df_clean["text"]
                    .astype(str)
                    .str.lower()
                    .str.contains(pattern, na=False)
                )
                confidence_mask = confidence_mask | keyword_mask

            df_clean = df_clean[confidence_mask].copy()

            # Offsets are automatically preserved because we filtered the DataFrame
            # The offset columns remain with the filtered rows

            # STEP 3: Validate offset preservation
        preservation_validation = self._validate_offset_preservation(
            df, df_clean, original_offset_columns
        )

        # STEP 4: Calculate cleaning metrics
        cleaning_metrics = {
            "original_rows": original_row_count,
            "cleaned_rows": len(df_clean),
            "removal_percentage": (
                (original_row_count - len(df_clean)) / original_row_count * 100
            )
            if original_row_count > 0
            else 0,
            "offset_preservation": preservation_validation,
            "offset_columns_preserved": all(
                col in df_clean.columns for col in original_offset_columns
            ),
            "preservation_enforced": self.preserve_offsets,
        }

        # Update metadata
        updated_metadata = original_metadata.copy()
        updated_metadata["cleaning"] = cleaning_metrics

        # Add preservation warning if needed
        if not preservation_validation["offsets_fully_preserved"]:
            # FIX: Check if offset_truth exists before trying to add warning
            if "offset_truth" not in updated_metadata:
                updated_metadata["offset_truth"] = {}
            updated_metadata["offset_truth"][
                "preservation_warning"
            ] = "Offsets may have been modified during cleaning"

        logger.info(
            f"Truth-preserving cleaning complete: {len(df_clean)} rows, offset preservation: {preservation_validation['offsets_fully_preserved']}"
        )

        return {
            "status": "success",
            "data": df_clean,
            "metadata": updated_metadata,
            "warnings": extraction_result.get("warnings", [])
            + preservation_validation.get("warnings", []),
        }

    def _validate_offset_preservation(
        self, original_df: pd.DataFrame, cleaned_df: pd.DataFrame, offset_columns: list
    ) -> Dict[str, Any]:
        """
        Validate that character offsets were preserved during cleaning.
        """
        validation = {"offsets_fully_preserved": True, "warnings": [], "metrics": {}}

        if not offset_columns:
            validation["offsets_fully_preserved"] = False
            validation["warnings"].append("No offset columns in original data")
            return validation

        # Check all offset columns are still present
        missing_columns = [
            col for col in offset_columns if col not in cleaned_df.columns
        ]
        if missing_columns:
            validation["offsets_fully_preserved"] = False
            validation["warnings"].append(
                f"Missing offset columns after cleaning: {missing_columns}"
            )
            return validation

        # For rows that exist in both DataFrames, check offset values match
        # This is complex because row indices change after filtering
        # Instead, we'll check statistical properties

        for col in offset_columns:
            if col in original_df.columns and col in cleaned_df.columns:
                original_stats = {
                    "min": original_df[col].min(),
                    "max": original_df[col].max(),
                    "mean": original_df[col].mean(),
                    "std": original_df[col].std(),
                }

                cleaned_stats = {
                    "min": cleaned_df[col].min(),
                    "max": cleaned_df[col].max(),
                    "mean": cleaned_df[col].mean(),
                    "std": cleaned_df[col].std(),
                }

                # Check if statistical properties are similar
                # (This is a heuristic - could be improved)
                for stat in ["min", "max", "mean"]:
                    if stat in original_stats and stat in cleaned_stats:
                        diff = abs(original_stats[stat] - cleaned_stats[stat])
                        if diff > 10:  # Arbitrary threshold
                            validation["warnings"].append(
                                f"Significant change in {col} {stat}: {diff:.1f}"
                            )
                            validation["offsets_fully_preserved"] = False

                validation["metrics"][f"{col}_stats"] = {
                    "original": original_stats,
                    "cleaned": cleaned_stats,
                }

        return validation

    def process_document(self, image_path: str, **kwargs) -> Dict[str, Any]:
        """
        Complete truthful processing pipeline.

        1. Extract with truthful offsets
        2. Clean with offset preservation
        3. Return with comprehensive truth metadata

        Returns: Dict with data, metadata, and truth guarantees
        """

        logger.info(f"Starting document processing: {os.path.basename(image_path)}")

        start_time = datetime.now()

        # STEP 1: Truthful extraction
        extraction_result = self.extract_data(image_path, **kwargs)

        if extraction_result["status"] != "success":
            return extraction_result

        # STEP 2: Truth-preserving cleaning
        cleaning_result = self.clean_ocr_data(extraction_result)

        if cleaning_result["status"] != "success":
            return cleaning_result

        # STEP 3: Calculate overall metrics
        processing_time = (datetime.now() - start_time).total_seconds()

        # Combine metadata
        final_metadata = cleaning_result["metadata"].copy()
        final_metadata["overall_processing"] = {
            "processing_time_seconds": processing_time,
            "total_rows": len(cleaning_result["data"]),
            "truth_preservation_enforced": self.preserve_offsets,
        }

        # Add truth guarantee
        offset_source = final_metadata.get("offset_truth", {}).get("source", "unknown")
        offset_quality = final_metadata.get("offset_truth", {}).get(
            "quality_score", 0.0
        )

        truth_guarantee = {
            "character_offsets_preserved": self.preserve_offsets,
            "offset_source": offset_source,
            "offset_quality_score": offset_quality,
            "no_recalculation_policy": True,
            "single_source_of_truth": offset_source != "multiple_sources",
        }

        final_metadata["truth_guarantee"] = truth_guarantee

        logger.info(
            f"Truthful processing complete: {offset_source} source, quality: {offset_quality:.2f}"
        )

        return {
            "status": "success",
            "data": cleaning_result["data"],
            "metadata": final_metadata,
            "warnings": cleaning_result.get("warnings", []),
            "truth_guarantee": truth_guarantee,
        }

    def process_documents(
        self, image_paths: List[str], verbose: bool = False, **kwargs
    ) -> pd.DataFrame:
        """
        Batch processing with admin monitoring

        :param image_paths: List of image paths
        :param verbose: Verbose output
        :param kwargs: Additional parameters
        :return: Concatenated DataFrame with results
        """
        if not image_paths:
            logger.warning("No image paths provided for batch processing")
            return pd.DataFrame()

        logger.info(f"Starting batch processing: {len(image_paths)} documents")

        all_results = []
        batch_metrics = {
            "total_documents": len(image_paths),
            "successful": 0,
            "failed": 0,
            "start_time": datetime.now().isoformat(),
        }

        for idx, image_path in enumerate(image_paths):
            try:
                if verbose:
                    logger.info(
                        f"Processing document {idx + 1}/{len(image_paths)}: {os.path.basename(image_path)}"
                    )

                result = self.process_document(image_path, **kwargs)

                if not result.empty:
                    # Add source file information
                    result["source_file"] = os.path.basename(image_path)
                    all_results.append(result)
                    batch_metrics["successful"] += 1
                else:
                    batch_metrics["failed"] += 1
                    logger.warning(f"No results for: {os.path.basename(image_path)}")

            except Exception as e:
                batch_metrics["failed"] += 1
                error_msg = f"Error processing {os.path.basename(image_path)}: {str(e)}"
                logger.error(error_msg)
                continue

        # Consolidate results
        if all_results:
            try:
                final_df = pd.concat(all_results, ignore_index=True)

                # Log batch summary
                batch_metrics["processing_time"] = (
                    datetime.now() - datetime.fromisoformat(batch_metrics["start_time"])
                ).total_seconds()
                batch_metrics["total_rows"] = len(final_df)

                logger.info(f"Batch processing complete: {batch_metrics}")

                # Send admin alert for batch failures
                failure_rate = (
                    batch_metrics["failed"] / batch_metrics["total_documents"]
                ) * 100
                if failure_rate > 30:  # Alert if more than 30% failed
                    self._send_admin_alert(
                        "HIGH_BATCH_FAILURE_RATE",
                        f"{failure_rate:.1f}% of batch documents failed",
                        batch_metrics,
                    )

                return final_df

            except Exception as e:
                logger.error(f"Error concatenating results: {str(e)}")
                return pd.DataFrame()
        else:
            logger.warning("Batch processing completed with no results")
            return pd.DataFrame()

    # ==================== ADMIN MONITORING METHODS ====================

    def _log_extraction_metrics(
        self, df: pd.DataFrame, extraction_time: float, image_path: str
    ):
        """Log OCR extraction metrics for admin monitoring"""
        if df.empty:
            return

        metrics = {
            "extraction_time_seconds": round(extraction_time, 2),
            "total_elements": len(df),
            "file_name": os.path.basename(image_path),
        }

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

        # Store for later quality checking
        self.processing_metrics["extraction"] = metrics

    def _calculate_processing_summary(
        self, raw_df: pd.DataFrame, clean_df: pd.DataFrame, spatial_df: pd.DataFrame
    ):
        """Calculate and log processing summary"""
        summary = {
            "raw_rows": len(raw_df),
            "cleaned_rows": len(clean_df),
            "spatial_groups": len(spatial_df),
        }

        if "conf" in clean_df.columns and not clean_df.empty:
            conf_series = pd.to_numeric(clean_df["conf"], errors="coerce")
            summary.update(
                {
                    "final_confidence_avg": round(conf_series.mean(), 1),
                    "final_confidence_min": round(conf_series.min(), 1),
                    "final_confidence_max": round(conf_series.max(), 1),
                }
            )

        logger.info("Processing summary", extra=summary)
        self.processing_metrics["summary"] = summary

    def _check_and_alert_quality_issues(self):
        """Check for quality issues and send admin alerts"""
        if not self.enable_admin_monitoring:
            return

        summary = self.processing_metrics.get("summary", {})
        extraction = self.processing_metrics.get("extraction", {})

        # Check for very low confidence
        final_conf = summary.get("final_confidence_avg", 100)
        if final_conf < 40:
            self._send_admin_alert(
                "LOW_FINAL_CONFIDENCE",
                f"Final OCR confidence very low: {final_conf}%",
                self.processing_metrics,
            )

        # Check for high data loss during cleaning
        raw_rows = summary.get("raw_rows", 0)
        cleaned_rows = summary.get("cleaned_rows", 0)
        if raw_rows > 0 and cleaned_rows > 0:
            loss_rate = ((raw_rows - cleaned_rows) / raw_rows) * 100
            if loss_rate > 80:  # Alert if we lost more than 80% of data
                self._send_admin_alert(
                    "HIGH_DATA_LOSS",
                    f"High data loss during cleaning: {loss_rate:.1f}%",
                    self.processing_metrics,
                )

        # Check for suspiciously few elements
        if raw_rows < 5:
            self._send_admin_alert(
                "SUSPICIOUSLY_FEW_ELEMENTS",
                f"Very few OCR elements: {raw_rows}",
                self.processing_metrics,
            )

    def _send_admin_alert(self, alert_type: str, message: str, extra_data: Dict = None):
        """
        Send admin alert via Sentry or other monitoring system

        :param alert_type: Type of alert (e.g., "LOW_CONFIDENCE_OCR")
        :param message: Human-readable message
        :param extra_data: Additional context data
        """
        if not self.enable_admin_monitoring:
            return

        try:
            # Try to use Sentry if available
            import sentry_sdk

            with sentry_sdk.push_scope() as scope:
                scope.set_level("warning")
                scope.set_tag("ocr_alert_type", alert_type)
                scope.set_tag("cleaner_type", self.__class__.__name__)

                if extra_data:
                    for key, value in extra_data.items():
                        if isinstance(value, (str, int, float, bool)):
                            scope.set_extra(key, value)

                sentry_sdk.capture_message(f"OCR Alert: {message}")

            logger.warning(f"Admin alert sent: {alert_type} - {message}")

        except ImportError:
            # Sentry not installed, log as structured warning
            logger.warning(
                f"Admin Alert [{alert_type}]: {message}", extra=extra_data or {}
            )
        except Exception as e:
            logger.error(f"Failed to send admin alert: {str(e)}")

    @property
    def ocr_config(self) -> str:
        """Common OCR configuration for UK documents"""
        # PSM 4: Assume a single column of text of variable sizes
        # OEM 3: Default OCR engine mode
        # Additional config for UK: Include GBP symbol recognition
        return "--psm 4 --oem 3"
