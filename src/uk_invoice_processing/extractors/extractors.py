"""
Extractors for UK invoice data from multiple sources.
"""
import re
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Any, Optional, Tuple
import pandas as pd
import logging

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

    def extract_via_zones(self, df: pd.DataFrame, zone_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract using zone assignments."""
        return self.zone_extractor.extract(df, zone_data)

    def extract_via_entities(self, df: pd.DataFrame, bio_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract using BIO entity tags."""
        return self.entity_extractor.extract(df, bio_data)

    def extract_via_layout(self, df: pd.DataFrame, image_dimensions: Tuple[int, int]) -> Dict[str, Any]:
        """Extract using document layout analysis."""
        return self.layout_extractor.extract(df, image_dimensions)


class PatternBasedExtractor:
    """Extract UK invoice data using regex patterns."""

    # UK VAT number patterns
    VAT_PATTERNS = [
        r'GB\s?\d{3}\s?\d{4}\s?\d{2}(?:\s?\d{3})?',  # GB123456789 or GB123456789123
        r'VAT\s*(?:No\.?|Number|Reg(?:istration)?)\s*[:]?\s*(GB\s?\d{3}\s?\d{4}\s?\d{2})',
        r'VAT\s*[:]?\s*(GB\s?\d{3}\s?\d{4}\s?\d{2})',
        r'\b\d{3}\s?\d{4}\s?\d{2}\b'  # Without GB prefix
    ]

    # Invoice number patterns
    INVOICE_PATTERNS = [
        r'Invoice\s*(?:No\.?|Number|#)\s*[:]?\s*([A-Z0-9\-_/]+)',
        r'Inv\.?\s*[:]?\s*([A-Z0-9\-_/]+)',
        r'INV[-_]?(\d+)',
        r'\bINV\d{6,}\b'  # INV followed by numbers
    ]

    # Date patterns (UK format preferred)
    DATE_PATTERNS = [
        r'\d{1,2}[/-]\d{1,2}[/-]\d{2,4}',  # DD/MM/YYYY or DD-MM-YYYY
        r'\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}',  # 15 Jan 2023
        r'(?:Invoice\s+)?Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})'
    ]

    # Amount patterns (GBP)
    AMOUNT_PATTERNS = [
        r'£\s*([\d,]+\.?\d*)',  # £1,234.56
        r'([\d,]+\.?\d*)\s*GBP',  # 1,234.56 GBP
        r'Total\s*(?:Amount|Due)?\s*[:]?\s*£?\s*([\d,]+\.?\d*)',  # Total: £1,234.56
        r'Net\s*(?:Amount|Total)?\s*[:]?\s*£?\s*([\d,]+\.?\d*)',  # Net: £1,000.00
        r'VAT\s*(?:Amount|Total)?\s*[:]?\s*£?\s*([\d,]+\.?\d*)'  # VAT: £234.56
    ]

    # Business name patterns
    BUSINESS_PATTERNS = [
        r'(?:Company|Business|Supplier|Vendor)\s*[:]?\s*(.+?)(?:\n|$|Tel|Phone|VAT)',
        r'Trading\s+as\s*[:]?\s*(.+)',
        r'©\s*(.+?)\s+\d{4}'  # Copyright notice
    ]

    def extract(self, text: str) -> Dict[str, Any]:
        """Extract fields using regex patterns."""
        text_lower = text.lower()
        results = {
            'invoice_number': None,
            'invoice_date': None,
            'vat_number': None,
            'amounts': {},
            'confidence': 0.0
        }

        found_patterns = 0

        # Extract VAT number
        vat_number = self._extract_vat_number(text)
        if vat_number:
            results['vat_number'] = vat_number
            found_patterns += 1

        # Extract invoice number
        invoice_number = self._extract_invoice_number(text)
        if invoice_number:
            results['invoice_number'] = invoice_number
            found_patterns += 1

        # Extract dates
        dates = self._extract_dates(text)
        if dates:
            results['invoice_date'] = dates[0]  # First date found
            found_patterns += 1

        # Extract amounts
        amounts = self._extract_amounts(text)
        if amounts:
            results['amounts'] = amounts
            found_patterns += 1

        # Calculate confidence
        total_patterns = 5  # VAT, Invoice, Date, Net Amount, Total Amount
        results['confidence'] = found_patterns / total_patterns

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
                vat_number = vat_number.replace(' ', '').upper()
                if not vat_number.startswith('GB'):
                    vat_number = f"GB{vat_number}"

                return vat_number
        return None

    def _extract_invoice_number(self, text: str) -> Optional[str]:
        """Extract invoice number."""
        for pattern in self.INVOICE_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            if matches:
                inv_number = matches[0]
                if isinstance(inv_number, tuple):
                    inv_number = inv_number[0]
                return inv_number.strip()
        return None

    def _extract_dates(self, text: str) -> List[datetime]:
        """Extract dates from text."""
        dates = []
        for pattern in self.DATE_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                if isinstance(match, tuple):
                    match = match[0]
                try:
                    # Try different date formats
                    for fmt in ['%d/%m/%Y', '%d-%m-%Y', '%d %b %Y', '%d %B %Y']:
                        try:
                            date_obj = datetime.strptime(match, fmt)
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
        text_lower = text.lower()

        for pattern in self.AMOUNT_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE)
            for match in matches:
                try:
                    amount_str = match.replace(',', '')
                    amount = float(amount_str)

                    # Categorize amount based on context
                    if 'total' in pattern.lower() or 'due' in pattern.lower():
                        amounts['total'] = amount
                    elif 'net' in pattern.lower():
                        amounts['net'] = amount
                    elif 'vat' in pattern.lower():
                        amounts['vat'] = amount
                    elif amount > (amounts.get('total', 0)):
                        # Assume largest amount is total
                        amounts['total'] = amount
                except ValueError:
                    continue

        return amounts


class ZoneAwareExtractor:
    """Extract data using zone assignments."""

    def extract(self, df: pd.DataFrame, zone_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract fields based on zone assignments."""
        results = {
            'supplier': {},
            'customer': {},
            'dates': {},
            'confidence': 0.0
        }

        if df.empty or 'zone' not in df.columns:
            return results

        # Group by zone
        zone_groups = df.groupby('zone')

        # Extract from specific zones
        if 'supplier_details' in zone_groups.groups:
            supplier_text = self._extract_zone_text(zone_groups.get_group('supplier_details'))
            results['supplier'] = self._parse_business_entity(supplier_text)

        if 'customer_details' in zone_groups.groups:
            customer_text = self._extract_zone_text(zone_groups.get_group('customer_details'))
            results['customer'] = self._parse_business_entity(customer_text)

        if 'invoice_metadata' in zone_groups.groups:
            metadata_text = self._extract_zone_text(zone_groups.get_group('invoice_metadata'))
            results['dates'] = self._extract_dates_from_text(metadata_text)

        # Calculate confidence based on zone coverage
        found_zones = len([z for z in ['supplier_details', 'customer_details', 'invoice_metadata']
                           if z in zone_groups.groups])
        results['confidence'] = found_zones / 3

        return results

    def _extract_zone_text(self, zone_df: pd.DataFrame) -> str:
        """Extract text from zone DataFrame."""
        if zone_df.empty or 'text' not in zone_df.columns:
            return ""

        # Sort by position (top to bottom, left to right)
        if 'top' in zone_df.columns and 'left' in zone_df.columns:
            zone_df = zone_df.sort_values(['top', 'left'])

        return ' '.join(zone_df['text'].astype(str).tolist())

    def _parse_business_entity(self, text: str) -> Dict[str, Any]:
        """Parse business entity from text."""
        lines = text.split('\n')
        entity = {
            'name': None,
            'address': None,
            'contact': {}
        }

        # First non-empty line is likely the name
        for line in lines:
            line = line.strip()
            if line and not any(keyword in line.lower() for keyword in ['ltd', 'limited', 'plc', 'address', 'tel']):
                entity['name'] = line
                break

        # Rest is address/contact
        address_lines = []
        for line in lines:
            line = line.strip()
            if line and line != entity.get('name'):
                if any(keyword in line.lower() for keyword in ['tel', 'phone', 'email', 'www', 'http']):
                    # Contact info
                    if 'tel' in line.lower() or 'phone' in line.lower():
                        entity['contact']['phone'] = line
                    elif 'email' in line.lower() or '@' in line:
                        entity['contact']['email'] = line
                    elif 'www' in line.lower() or 'http' in line.lower():
                        entity['contact']['website'] = line
                else:
                    address_lines.append(line)

        if address_lines:
            entity['address'] = '\n'.join(address_lines)

        return entity

    def _extract_dates_from_text(self, text: str) -> Dict[str, Any]:
        """Extract dates from text."""
        # Simple date extraction - would be enhanced in production
        dates = {}

        # Look for invoice date
        if 'date' in text.lower():
            # Extract date after "Date:" or similar
            date_patterns = [
                r'Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})',
                r'Invoice\s+Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})'
            ]

            for pattern in date_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    dates['invoice_date'] = match.group(1)
                    break

        return dates


class EntityTagExtractor:
    """Extract data using BIO entity tags."""

    def extract(self, df: pd.DataFrame, bio_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract fields based on entity tags."""
        results = {
            'dates': {},
            'amounts': {},
            'entities': {},
            'confidence': 0.0
        }

        if df.empty or 'tag' not in df.columns:
            return results

        # Group by entity tags
        for tag, group in df.groupby('tag'):
            if tag == 'O':
                continue

            entity_type = tag[2:] if tag.startswith(('B-', 'I-')) else tag
            entity_text = ' '.join(group['text'].astype(str).tolist())

            results['entities'][entity_type] = entity_text

            # Map entity types to fields
            if entity_type == 'VAT_REGISTRATION':
                results['vat_number'] = entity_text
            elif entity_type == 'INVOICE_METADATA':
                # Extract date from invoice metadata
                dates = self._extract_dates(entity_text)
                if dates:
                    results['dates'] = dates
            elif entity_type in ['TOTAL_INCLUDING_VAT', 'TOTAL_VAT_AMOUNT', 'SUBTOTAL_EXCLUDING_VAT']:
                amount = self._extract_amount(entity_text)
                if amount is not None:
                    results['amounts'][entity_type.lower()] = amount

        # Calculate confidence
        entity_count = len(results['entities'])
        results['confidence'] = min(entity_count / 10, 1.0)  # Normalize to 0-1

        return results

    def _extract_dates(self, text: str) -> Dict[str, str]:
        """Extract dates from text."""
        dates = {}

        # Look for various date patterns
        patterns = [
            (r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})', 'any_date'),
            (r'Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})', 'invoice_date'),
            (r'Tax\s+Point\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})', 'tax_point_date'),
            (r'Due\s+Date\s*[:]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})', 'due_date')
        ]

        for pattern, date_type in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                dates[date_type] = match.group(1)

        return dates

    def _extract_amount(self, text: str) -> Optional[float]:
        """Extract amount from text."""
        amount_patterns = [
            r'£\s*([\d,]+\.?\d*)',
            r'([\d,]+\.?\d*)\s*GBP'
        ]

        for pattern in amount_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                try:
                    return float(match.group(1).replace(',', ''))
                except ValueError:
                    continue

        return None


class LayoutBasedExtractor:
    """Extract data using document layout analysis."""

    def extract(self, df: pd.DataFrame, image_dimensions: Tuple[int, int]) -> Dict[str, Any]:
        """Extract fields based on document layout."""
        results = {
            'layout_analysis': {},
            'confidence': 0.0
        }

        if df.empty or image_dimensions[0] == 0 or image_dimensions[1] == 0:
            return results

        img_height, img_width = image_dimensions

        # Normalize coordinates to 0-1 range
        df_normalized = df.copy()
        if all(col in df.columns for col in ['left', 'top', 'width', 'height']):
            df_normalized['left_norm'] = df['left'] / img_width
            df_normalized['top_norm'] = df['top'] / img_height
            df_normalized['right_norm'] = (df['left'] + df['width']) / img_width
            df_normalized['bottom_norm'] = (df['top'] + df['height']) / img_height

        # Analyze document structure
        results['layout_analysis'] = {
            'text_density': len(df) / (img_width * img_height) * 1000000,
            'avg_confidence': df['conf'].mean() if 'conf' in df.columns else 0,
            'likely_columns': self._detect_columns(df_normalized),
            'header_footer': self._detect_header_footer(df_normalized)
        }

        return results

    def _detect_columns(self, df: pd.DataFrame) -> int:
        """Detect number of columns in document."""
        if df.empty or 'left_norm' not in df.columns:
            return 1

        # Cluster x positions to detect columns
        x_positions = df['left_norm'].values

        # Simple clustering: if positions are bimodal, likely 2 columns
        import numpy as np
        if len(x_positions) > 10:
            hist, bin_edges = np.histogram(x_positions, bins=10)
            peaks = np.where(hist > len(x_positions) * 0.1)[0]
            return len(peaks) if len(peaks) > 0 else 1

        return 1

    def _detect_header_footer(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Detect header and footer regions."""
        if df.empty or 'top_norm' not in df.columns:
            return {'has_header': False, 'has_footer': False}

        top_threshold = 0.2  # Top 20% is header
        bottom_threshold = 0.8  # Bottom 20% is footer

        header_df = df[df['top_norm'] < top_threshold]
        footer_df = df[df['top_norm'] > bottom_threshold]

        return {
            'has_header': len(header_df) > 0,
            'has_footer': len(footer_df) > 0,
            'header_text_count': len(header_df),
            'footer_text_count': len(footer_df)
        }