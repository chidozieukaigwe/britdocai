"""
Extractors for UK invoice data from multiple sources.
"""
import logging
import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class UKInvoiceExtractor:
    """
    Ensemble extractor that combines multiple extraction strategies.
    """

    def __init__(self):
        self.pattern_extractor = PatternBasedExtractor()
        self.zone_extractor = ZoneAwareExtractor()
        self.entity_extractor = EntityTagExtractor()
        self.layout_extractor = LayoutBasedExtractor()

    def extract_via_patterns(self, text: str) -> Dict[str, Any]:
        """Extract using regex patterns."""
        return self.pattern_extractor.extract(text)

    def extract_via_zones(
        self, df: pd.DataFrame, zone_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Extract using zone assignments."""
        return self.zone_extractor.extract(df, zone_data)

    def extract_via_entities(
        self, df: pd.DataFrame, bio_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Extract using BIO entity tags."""
        return self.entity_extractor.extract(df, bio_data)

    def extract_via_layout(
        self, df: pd.DataFrame, image_dimensions: Tuple[int, int]
    ) -> Dict[str, Any]:
        """Extract using document layout analysis."""
        return self.layout_extractor.extract(df, image_dimensions)


class PatternBasedExtractor:
    """Extract UK invoice data using regex patterns."""

    VAT_PATTERNS = [
        r"GB\s?\d{3}\s?\d{4}\s?\d{2}(?:\s?\d{3})?",  # GB123456789 or GB123456789123
        r"VAT\s*(?:No\.?|Number|Reg(?:istration)?)\s*[:]?\s*(GB\s?\d{3}\s?\d{4}\s?\d{2})",
        r"VAT\s*[:]?\s*(GB\s?\d{3}\s?\d{4}\s?\d{2})",
        r"\b\d{3}\s?\d{4}\s?\d{2}\b",  # Without GB prefix
    ]

    # Invoice number patterns - UPDATED to handle Unicode/accented characters
    INVOICE_PATTERNS = [
        # Pattern for "Invoice" or "Inv" with various separators
        r"(?:Invoice|Inv\.?)\s*(?:No\.?|Number|#)?\s*[:]?\s*([A-Za-z0-9À-ÿ][A-Za-z0-9À-ÿ\-_/]*)",
        # Pattern for INV prefix with separator
        r"(?<!\w)INV[-_]([A-Za-z0-9À-ÿ]+)(?!\w)",
        # Pattern for INV directly with alphanumeric
        r"(?<!\w)(INV[A-Za-z0-9À-ÿ]+)(?!\w)",
        # Pattern for any reasonable looking invoice number
        r"\b([A-Z][A-Za-z0-9À-ÿ]*[-_/][A-Za-z0-9À-ÿ]+(?:[-_/][A-Za-z0-9À-ÿ]+)*)\b",
    ]

    # Date patterns (UK format preferred)
    DATE_PATTERNS = [
        r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}",  # DD/MM/YYYY or DD-MM-YYYY
        r"\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}",  # 15 Jan 2023
        r"(?:Invoice\s+)?Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",  # Date: 15/01/2023
    ]

    # Amount patterns with categories
    AMOUNT_PATTERNS = [
        # (pattern, category)
        (r"Total\s*(?:Amount|Due)?\s*:?\s*[£\xA3]?\s*([\d,]+\.?\d*)", "total"),
        (r"Net\s*(?:Amount|Total)?\s*:?\s*[£\xA3]?\s*([\d,]+\.?\d*)", "net"),
        # More robust VAT pattern to handle VAT (20%): £35.10
        (r"VAT[^£\d]*[£\xA3]?\s*([\d,]+\.?\d*)", "vat"),
        (r"Subtotal\s*:?\s*[£\xA3]?\s*([\d,]+\.?\d*)", "subtotal"),
        (r"Gross\s*(?:Amount|Total)?\s*:?\s*[£\xA3]?\s*([\d,]+\.?\d*)", "gross"),
        # Generic patterns (processed last)
        (r"[£\xA3]\s*([\d,]+\.?\d*)", "unknown"),
        (r"([\d,]+\.?\d*)\s*GBP", "unknown"),
    ]

    # Common invoice prefixes
    INVOICE_PREFIXES = {"INV", "ORD", "REF", "BIL", "PO", "SO", "QUO", "CR", "DR"}

    # Common words that are NOT invoice numbers
    INVOICE_BLACKLIST = {
        "no",
        "number",
        "here",
        "date",
        "total",
        "invoice",
        "inv",
        "net",
        "vat",
        "amount",
        "due",
        "gross",
        "subtotal",
        "there",
        "where",
        "when",
        "what",
        "which",
        "invalid",
        "valid",
        "multiline",
        "text",
        "sample",
        "test",
        "example",
    }

    def extract(self, text: str) -> Dict[str, Any]:
        """Extract fields using regex patterns."""

        if not text or not isinstance(text, str):
            return {
                "invoice_number": None,
                "invoice_date": None,
                "vat_number": None,
                "amounts": {},
                "confidence": 0.0,
            }

        text_lower = text.lower()
        results = {
            "invoice_number": None,
            "invoice_date": None,
            "vat_number": None,
            "amounts": {},
            "confidence": 0.0,
        }

        found_patterns = 0

        # Extract VAT number
        vat_number = self._extract_vat_number(text)
        if vat_number:
            results["vat_number"] = vat_number
            found_patterns += 1

        # Extract invoice number
        invoice_number = self._extract_invoice_number(text)
        if invoice_number:
            results["invoice_number"] = invoice_number
            found_patterns += 1

        # Extract dates
        dates = self._extract_dates(text)
        if dates:
            results["invoice_date"] = dates[0]  # First date found
            found_patterns += 1

        # Extract amounts
        amounts = self._extract_amounts(text)
        if amounts:
            results["amounts"] = amounts
            found_patterns += 1

        # Calculate confidence
        total_patterns = 5  # VAT, Invoice, Date, Net Amount, Total Amount
        results["confidence"] = found_patterns / total_patterns

        return results

    def _extract_vat_number(self, text: str) -> Optional[str]:
        """Extract UK VAT number."""
        for pattern in self.VAT_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            if matches:
                vat_number = matches[0]
                if isinstance(vat_number, tuple):
                    vat_number = vat_number[0]

                # Clean and format
                vat_number = vat_number.replace(" ", "").upper()
                if not vat_number.startswith("GB"):
                    vat_number = f"GB{vat_number}"

                return vat_number
        return None

    def _extract_invoice_number(self, text: str) -> Optional[str]:
        """Extract invoice number."""
        candidates = []

        for pattern in self.INVOICE_PATTERNS:
            matches = re.finditer(pattern, text, re.IGNORECASE)
            for match in matches:
                inv_number = match.group(1).strip()

                # Validate the candidate
                if self._is_valid_invoice_number(inv_number):
                    candidates.append(inv_number)

        # Return the best candidate (prefer longer, more complex matches)
        if candidates:
            # Sort by: 1. Has invoice prefix, 2. Length, 3. Has separators
            def candidate_score(candidate):
                score = 0
                if candidate[:3].upper() in self.INVOICE_PREFIXES:
                    score += 100
                score += len(candidate)  # Prefer longer
                if any(c in "-_/" for c in candidate):
                    score += 50  # Prefer those with separators
                return score

            return max(candidates, key=candidate_score)
        return None

    def _is_valid_invoice_number(self, candidate: str) -> bool:
        """Validate if a candidate looks like a real invoice number."""
        candidate_lower = candidate.lower()

        # Basic checks
        if len(candidate) < 3:
            return False

        if candidate_lower in self.INVOICE_BLACKLIST:
            return False

        # Should contain at least one alphanumeric character
        if not any(c.isalnum() for c in candidate):
            return False

        # Check for common invoice-like patterns
        has_numbers = any(c.isdigit() for c in candidate)
        has_separators = any(c in "-_/" for c in candidate)
        starts_with_prefix = candidate[:3].upper() in self.INVOICE_PREFIXES

        # Accept if it has numbers, separators, or starts with invoice prefix
        if has_numbers or has_separators or starts_with_prefix:
            return True

        # For pure letters, require at least 4 characters for codes
        # Check if string contains only letters (including accented)
        if (
            candidate.replace(" ", "").isalpha()
            and candidate.isupper()
            and len(candidate) >= 4
        ):
            return True

        # Just numbers is also valid (e.g., "123", "1001")
        if candidate.isdigit() and len(candidate) >= 3:
            return True

        return False

    def _extract_dates(self, text: str) -> List[datetime]:
        """Extract dates from text."""
        dates = []
        seen_date_strings = set()  # Track seen date strings to avoid duplicates

        for pattern in self.DATE_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                if isinstance(match, tuple):
                    match = match[0]

                date_str = match.strip()

                # Skip if we've already seen this exact date string
                if not date_str or date_str in seen_date_strings:
                    continue

                seen_date_strings.add(date_str)

                try:
                    # Try different date formats
                    for fmt in [
                        "%d/%m/%Y",
                        "%d-%m-%Y",
                        "%d %b %Y",
                        "%d %B %Y",
                        "%d/%m/%y",
                        "%d-%m-%y",
                    ]:
                        try:
                            date_obj = datetime.strptime(date_str, fmt)
                            dates.append(date_obj)
                            break
                        except ValueError:
                            continue
                except Exception:
                    continue

        return dates

    def _extract_amounts(self, text: str) -> Dict[str, float]:
        """Extract monetary amounts."""
        amounts = {}
        seen_amounts = set()  # Track exact amounts we've already categorized

        # First, extract all specific categorized amounts
        for pattern, category in self.AMOUNT_PATTERNS:
            if category == "unknown":
                continue  # Skip generic patterns for now

            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                try:
                    # Handle both simple matches and group matches
                    if isinstance(match, tuple):
                        amount_str = match[0]  # Get the captured group
                    else:
                        amount_str = match

                    amount_str = amount_str.replace(",", "")
                    amount = float(amount_str)

                    amounts[category] = amount
                    seen_amounts.add(amount)  # Mark this amount as already categorized

                except (ValueError, IndexError):
                    continue

        # Now handle generic amounts
        for pattern, category in self.AMOUNT_PATTERNS:
            if category != "unknown":
                continue  # Only process generic patterns

            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                try:
                    if isinstance(match, tuple):
                        amount_str = match[0]
                    else:
                        amount_str = match

                    amount_str = amount_str.replace(",", "")
                    amount = float(amount_str)

                    # Skip if this amount is already categorized
                    if amount in seen_amounts:
                        continue

                    # Only create 'total' if we don't already have one
                    # and this is the largest uncategorized amount
                    if "total" not in amounts and amount > amounts.get("total", 0):
                        amounts["total"] = amount

                except (ValueError, IndexError):
                    continue

        return amounts


class ZoneAwareExtractor:
    """Extract data using zone assignments."""

    def extract(self, df: pd.DataFrame, zone_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract fields based on zone assignments."""
        results = {"supplier": {}, "customer": {}, "dates": {}, "confidence": 0.0}

        if df.empty or "zone" not in df.columns:
            return results

        # Group by zone
        zone_groups = df.groupby("zone")

        # Extract from specific zones
        if "supplier_details" in zone_groups.groups:
            supplier_text = self._extract_zone_text(
                zone_groups.get_group("supplier_details")
            )
            results["supplier"] = self._parse_business_entity(supplier_text)

        if "customer_details" in zone_groups.groups:
            customer_text = self._extract_zone_text(
                zone_groups.get_group("customer_details")
            )
            results["customer"] = self._parse_business_entity(customer_text)

        if "invoice_metadata" in zone_groups.groups:
            metadata_text = self._extract_zone_text(
                zone_groups.get_group("invoice_metadata")
            )
            results["dates"] = self._extract_dates_from_text(metadata_text)

        # Calculate confidence based on zone coverage
        found_zones = len(
            [
                z
                for z in ["supplier_details", "customer_details", "invoice_metadata"]
                if z in zone_groups.groups
            ]
        )
        results["confidence"] = found_zones / 3

        return results

    def _extract_zone_text(self, zone_df: pd.DataFrame) -> str:
        """Extract text from zone DataFrame."""
        if zone_df.empty or "text" not in zone_df.columns:
            return ""

        # Sort by position (top to bottom, left to right)
        if "top" in zone_df.columns and "left" in zone_df.columns:
            zone_df = zone_df.sort_values(["top", "left"])

        # Join with newlines to preserve line structure
        return "\n".join(zone_df["text"].astype(str).tolist())

    def _parse_business_entity(self, text: str) -> Dict[str, Any]:
        """Parse business entity from text."""
        lines = text.split("\n")
        entity = {"name": None, "address": None, "contact": {}}

        # First non-empty line that doesn't look like contact info is likely the name
        for line in lines:
            line = line.strip()
            if line:
                # Skip lines that look like contact information
                # (not company suffixes like 'ltd', 'limited', 'plc')
                contact_keywords = ["tel", "phone", "email", "@", "www", "http"]
                if not any(keyword in line.lower() for keyword in contact_keywords):
                    entity["name"] = line
                    break

        # Rest is address/contact
        address_lines = []
        for line in lines:
            line = line.strip()
            if line and line != entity.get("name"):
                if any(
                    keyword in line.lower()
                    for keyword in ["tel", "phone", "email", "@", "www", "http"]
                ):
                    # Contact info
                    if "tel" in line.lower() or "phone" in line.lower():
                        entity["contact"]["phone"] = line
                    elif "email" in line.lower() or "@" in line:
                        entity["contact"]["email"] = line
                    elif "www" in line.lower() or "http" in line.lower():
                        entity["contact"]["website"] = line
                else:
                    address_lines.append(line)

        if address_lines:
            entity["address"] = "\n".join(address_lines)

        return entity

    def _extract_dates_from_text(self, text: str) -> Dict[str, Any]:
        """Extract dates from text."""
        # Simple date extraction - would be enhanced in production
        dates = {}

        # Look for invoice date
        if "date" in text.lower():
            # Extract date after "Date:" or similar
            date_patterns = [
                r"Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
                r"Invoice\s+Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
            ]

            for pattern in date_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    dates["invoice_date"] = match.group(1)
                    break

        return dates


class EntityTagExtractor:
    """Extract data using BIO entity tags."""

    def extract(self, df: pd.DataFrame, bio_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract fields based on entity tags."""
        results = {"dates": {}, "amounts": {}, "entities": {}, "confidence": 0.0}

        if df.empty or "tag" not in df.columns:
            return results

        # Group by entity tags
        for tag, group in df.groupby("tag"):
            if tag == "O":
                continue

            entity_type = tag[2:] if tag.startswith(("B-", "I-")) else tag
            entity_text = " ".join(group["text"].astype(str).tolist())

            results["entities"][entity_type] = entity_text

            # Map entity types to fields
            if entity_type == "VAT_REGISTRATION":
                results["vat_number"] = entity_text
            elif entity_type == "INVOICE_METADATA":
                # Extract date from invoice metadata
                dates = self._extract_dates(entity_text)
                if dates:
                    results["dates"] = dates
            elif entity_type in [
                "TOTAL_INCLUDING_VAT",
                "TOTAL_VAT_AMOUNT",
                "SUBTOTAL_EXCLUDING_VAT",
            ]:
                amount = self._extract_amount(entity_text)
                if amount is not None:
                    results["amounts"][entity_type.lower()] = amount

        # Calculate confidence
        entity_count = len(results["entities"])
        results["confidence"] = min(entity_count / 10, 1.0)  # Normalize to 0-1

        return results

    def _extract_dates(self, text: str) -> Dict[str, str]:
        """Extract dates from text."""
        dates = {}

        # First, try to find specific date types
        # Look for Due Date
        due_match = re.search(
            r"Due\s+Date\s*:?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})", text, re.IGNORECASE
        )
        if due_match:
            dates["due_date"] = due_match.group(1)

        # Look for Tax Point Date
        tax_match = re.search(
            r"Tax\s+Point\s*:?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})", text, re.IGNORECASE
        )
        if tax_match:
            dates["tax_point_date"] = tax_match.group(1)

        # Look for Invoice Date
        # We need to find "Date:" that's not part of "Due Date:"
        # Simple approach: find all "Date:" patterns and check if they're invoice dates
        date_pattern = r"Date\s*:?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"
        date_matches = list(re.finditer(date_pattern, text, re.IGNORECASE))

        for match in date_matches:
            date_value = match.group(1)
            # Check if this date is already captured as due_date or tax_point_date
            if date_value in dates.values():
                continue

            # Check if this "Date:" is part of "Due Date:" or "Tax Point Date:"
            match_start = match.start()
            # Get the text before this match
            before_text = text[:match_start]

            # If "Due" or "Tax Point" appears right before "Date:", then it's not an invoice date
            is_due_date = re.search(r"Due\s+$", before_text, re.IGNORECASE)
            is_tax_point_date = re.search(
                r"Tax\s+Point\s+$", before_text, re.IGNORECASE
            )

            if not (is_due_date or is_tax_point_date):
                dates["invoice_date"] = date_value
                break  # Only take the first invoice date

        # If we found specific dates, return them
        if dates:
            return dates

        # Otherwise, look for any date
        any_match = re.search(r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})", text)
        if any_match:
            dates["any_date"] = any_match.group(1)

        return dates

    def _extract_amount(self, text: str) -> Optional[float]:
        """Extract amount from text."""
        amount_patterns = [r"£\s*([\d,]+\.?\d*)", r"([\d,]+\.?\d*)\s*GBP"]

        for pattern in amount_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    return float(match.group(1).replace(",", ""))
                except ValueError:
                    continue

        return None


class LayoutBasedExtractor:
    """Extract data using document layout analysis."""

    def extract(
        self, df: pd.DataFrame, image_dimensions: Tuple[int, int]
    ) -> Dict[str, Any]:
        """Extract fields based on document layout."""
        results = {"layout_analysis": {}, "confidence": 0.0}

        if df.empty or image_dimensions[0] <= 0 or image_dimensions[1] <= 0:
            return results

        img_height, img_width = image_dimensions

        # Normalize coordinates to 0-1 range
        df_normalized = df.copy()
        if all(col in df.columns for col in ["left", "top", "width", "height"]):
            df_normalized["left_norm"] = df["left"] / img_width
            df_normalized["top_norm"] = df["top"] / img_height
            df_normalized["right_norm"] = (df["left"] + df["width"]) / img_width
            df_normalized["bottom_norm"] = (df["top"] + df["height"]) / img_height

        # Analyze document structure
        results["layout_analysis"] = {
            "text_density": len(df) / (img_width * img_height) * 1000000,
            "avg_confidence": df["conf"].mean() if "conf" in df.columns else 0,
            "likely_columns": self._detect_columns(df_normalized),
            "header_footer": self._detect_header_footer(df_normalized),
        }

        return results

    def _detect_columns(self, df: pd.DataFrame) -> int:
        """Detect number of columns in document."""
        if df.empty or "left_norm" not in df.columns:
            return 1

        # Cluster x positions to detect columns
        x_positions = df["left_norm"].values

        # Simple clustering: if positions are bimodal, likely 2 columns

        if len(x_positions) > 10:
            hist, bin_edges = np.histogram(x_positions, bins=10)
            peaks = np.where(hist > len(x_positions) * 0.1)[0]
            return len(peaks) if len(peaks) > 0 else 1

        return 1

    def _detect_header_footer(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Detect header and footer regions."""
        if df.empty or "top_norm" not in df.columns:
            return {"has_header": False, "has_footer": False}

        top_threshold = 0.2  # Top 20% is header
        bottom_threshold = 0.8  # Bottom 20% is footer

        header_df = df[df["top_norm"] < top_threshold]
        footer_df = df[df["top_norm"] > bottom_threshold]

        return {
            "has_header": len(header_df) > 0,
            "has_footer": len(footer_df) > 0,
            "header_text_count": len(header_df),
            "footer_text_count": len(footer_df),
        }
