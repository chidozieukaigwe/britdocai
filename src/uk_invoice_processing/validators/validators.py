"""
Validators for UK invoice compliance and data quality.
"""
import re
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Any, Optional, Tuple
import logging

from .models import UKInvoiceData, HMRCComplianceResult, UKAddress

logger = logging.getLogger(__name__)


class HMRCValidator:
    """
    Validator for HMRC VAT Notice 700/12 compliance.
    """

    # HMRC required fields for VAT invoices
    REQUIRED_FIELDS = [
        'invoice_number',
        'invoice_date',
        'supplier_name',
        'supplier_address',
        'supplier_vat_number',
        'customer_name',
        'customer_address',
        'description_of_goods_services',
        'net_amount_for_each_vat_rate',
        'vat_amount_for_each_vat_rate',
        'total_excluding_vat',
        'total_vat_amount',
        'total_including_vat'
    ]

    # VAT number validation rules
    VAT_NUMBER_RULES = {
        'format': r'^GB\d{9}$|^GB\d{12}$|^GBGD\d{3}$|^GBHA\d{3}$',
        'checksum_validation': True,
        'allow_test_numbers': True
    }

    # Time of supply (tax point) rules
    TAX_POINT_RULES = {
        'required': True,
        'must_be_before_or_equal_to_invoice_date': True,
        'continuous_supply_special_rules': False
    }

    # Currency rules
    CURRENCY_RULES = {
        'allowed_currencies': ['GBP'],
        'foreign_currency_allowed': False,
        'exchange_rate_required_if_foreign': True
    }

    def validate_invoice(self, invoice_data: UKInvoiceData) -> HMRCComplianceResult:
        """
        Validate invoice against HMRC requirements.
        """
        missing_fields = []
        validation_errors = []
        warnings = []

        # Check required fields
        missing_fields = self._check_required_fields(invoice_data)

        # Validate VAT number
        vat_number_valid = self._validate_vat_number(invoice_data.vat_number)
        if not vat_number_valid and invoice_data.vat_number:
            validation_errors.append({
                'field': 'vat_number',
                'error': 'Invalid VAT number format',
                'value': invoice_data.vat_number
            })

        # Validate tax point date
        tax_point_valid = self._validate_tax_point(
            invoice_data.tax_point_date,
            invoice_data.invoice_date
        )
        if not tax_point_valid and invoice_data.tax_point_date:
            validation_errors.append({
                'field': 'tax_point_date',
                'error': 'Tax point date must be on or before invoice date',
                'tax_point': invoice_data.tax_point_date,
                'invoice_date': invoice_data.invoice_date
            })

        # Validate currency
        currency_valid = self._validate_currency(invoice_data.currency)
        if not currency_valid:
            validation_errors.append({
                'field': 'currency',
                'error': f'Currency must be GBP, got {invoice_data.currency}',
                'value': invoice_data.currency
            })

        # Check amounts consistency
        amount_warnings = self._validate_amounts(invoice_data)
        warnings.extend(amount_warnings)

        # Determine if passed
        passed = (
                len(missing_fields) == 0 and
                len(validation_errors) == 0 and
                vat_number_valid and
                tax_point_valid and
                currency_valid
        )

        return HMRCComplianceResult(
            passed=passed,
            missing_required_fields=missing_fields,
            validation_errors=validation_errors,
            warnings=warnings,
            tax_point_valid=tax_point_valid,
            vat_number_valid=vat_number_valid,
            currency_valid=currency_valid
        )

    def _check_required_fields(self, invoice_data: UKInvoiceData) -> List[str]:
        """Check for missing required fields."""
        missing = []

        # Map invoice data to required fields
        field_checks = {
            'invoice_number': invoice_data.invoice_number,
            'invoice_date': invoice_data.invoice_date,
            'supplier_name': invoice_data.supplier.name if invoice_data.supplier else None,
            'supplier_address': invoice_data.supplier.address.to_string() if invoice_data.supplier and invoice_data.supplier.address else None,
            'supplier_vat_number': invoice_data.supplier.vat_number if invoice_data.supplier else None,
            'customer_name': invoice_data.customer.name if invoice_data.customer else None,
            'customer_address': invoice_data.customer.address.to_string() if invoice_data.customer and invoice_data.customer.address else None,
            'description_of_goods_services': bool(invoice_data.line_items),
            'net_amount_for_each_vat_rate': bool(invoice_data.net_amount),
            'vat_amount_for_each_vat_rate': bool(invoice_data.vat_amount),
            'total_excluding_vat': bool(invoice_data.net_amount),
            'total_vat_amount': bool(invoice_data.vat_amount),
            'total_including_vat': bool(invoice_data.total_amount)
        }

        for field, value in field_checks.items():
            if not value:
                missing.append(field)

        return missing

    def _validate_vat_number(self, vat_number: Optional[str]) -> bool:
        """Validate UK VAT number format."""
        if not vat_number:
            return False

        # Clean the VAT number
        vat_number = vat_number.replace(' ', '').upper()

        # Check format
        if not re.match(self.VAT_NUMBER_RULES['format'], vat_number):
            return False

        # Skip checksum for test numbers
        if self.VAT_NUMBER_RULES['allow_test_numbers'] and vat_number.startswith('GB999'):
            return True

        # Perform checksum validation (mod97 check)
        if self.VAT_NUMBER_RULES['checksum_validation']:
            return self._validate_vat_checksum(vat_number)

        return True

    def _validate_vat_checksum(self, vat_number: str) -> bool:
        """
        Validate VAT number using ISO 7064 mod 97-10 checksum.
        UK VAT numbers use this validation.
        """
        if not vat_number.startswith('GB'):
            return False

        # Remove GB prefix
        number_part = vat_number[2:]

        # Convert letters to numbers (A=10, B=11, ..., Z=35)
        converted = ''
        for char in number_part:
            if char.isdigit():
                converted += char
            elif char.isalpha():
                converted += str(ord(char.upper()) - 55)
            else:
                return False

        # Mod 97 check
        try:
            number = int(converted)
            return number % 97 == 0
        except ValueError:
            return False

    def _validate_tax_point(
            self,
            tax_point_date: Optional[datetime],
            invoice_date: Optional[datetime]
    ) -> bool:
        """Validate tax point date."""
        if not self.TAX_POINT_RULES['required']:
            return True

        if not tax_point_date or not invoice_date:
            return False

        if self.TAX_POINT_RULES['must_be_before_or_equal_to_invoice_date']:
            return tax_point_date <= invoice_date

        return True

    def _validate_currency(self, currency: str) -> bool:
        """Validate currency."""
        return currency.upper() in self.CURRENCY_RULES['allowed_currencies']

    def _validate_amounts(self, invoice_data: UKInvoiceData) -> List[Dict[str, Any]]:
        """Validate amount consistency."""
        warnings = []

        if invoice_data.net_amount and invoice_data.vat_amount and invoice_data.total_amount:
            calculated_total = invoice_data.net_amount + invoice_data.vat_amount

            # Allow small rounding differences
            tolerance = Decimal('0.01')
            if abs(calculated_total - invoice_data.total_amount) > tolerance:
                warnings.append({
                    'field': 'amounts',
                    'warning': f'Amounts don\'t add up: {invoice_data.net_amount} + {invoice_data.vat_amount} = {calculated_total}, but total is {invoice_data.total_amount}',
                    'difference': float(abs(calculated_total - invoice_data.total_amount))
                })

        # Check line items sum matches totals
        if invoice_data.line_items:
            total_net = sum(item.net_amount for item in invoice_data.line_items)
            total_vat = sum(item.vat_amount for item in invoice_data.line_items)

            if invoice_data.net_amount and abs(total_net - invoice_data.net_amount) > Decimal('0.01'):
                warnings.append({
                    'field': 'line_items',
                    'warning': f'Line items net total ({total_net}) doesn\'t match invoice net amount ({invoice_data.net_amount})'
                })

            if invoice_data.vat_amount and abs(total_vat - invoice_data.vat_amount) > Decimal('0.01'):
                warnings.append({
                    'field': 'line_items',
                    'warning': f'Line items VAT total ({total_vat}) doesn\'t match invoice VAT amount ({invoice_data.vat_amount})'
                })

        return warnings


class UKAddressParser:
    """
    Parser for UK addresses with postcode validation.
    """

    # UK postcode areas
    POSTCODE_AREAS = {
        'LONDON': ['E', 'EC', 'N', 'NW', 'SE', 'SW', 'W', 'WC'],
        'SCOTLAND': ['AB', 'DD', 'DG', 'EH', 'FK', 'G', 'HS', 'IV', 'KA',
                     'KW', 'KY', 'ML', 'PA', 'PH', 'TD', 'ZE'],
        'WALES': ['CF', 'LD', 'LL', 'NP', 'SA', 'SY'],
        'NORTHERN_IRELAND': ['BT'],
        'ENGLAND': [
            'AL', 'B', 'BA', 'BB', 'BD', 'BH', 'BL', 'BN', 'BR', 'BS',
            'CA', 'CB', 'CH', 'CM', 'CO', 'CR', 'CT', 'CV', 'CW', 'DA',
            'DE', 'DH', 'DL', 'DN', 'DT', 'DY', 'EN', 'EX', 'FY', 'GL',
            'GU', 'GY', 'HA', 'HD', 'HG', 'HP', 'HR', 'HU', 'HX', 'IG',
            'IP', 'JE', 'KT', 'L', 'LA', 'LE', 'LN', 'LS', 'LU', 'M',
            'ME', 'MK', 'NE', 'NG', 'NN', 'NR', 'OL', 'OX', 'PE', 'PL',
            'PO', 'PR', 'RG', 'RH', 'RM', 'S', 'SK', 'SL', 'SM', 'SN',
            'SO', 'SP', 'SR', 'SS', 'ST', 'SW', 'TA', 'TF', 'TN', 'TQ',
            'TR', 'TS', 'TW', 'UB', 'WA', 'WF', 'WN', 'WR', 'WS', 'WV',
            'YO'
        ]
    }

    # Common UK address patterns
    ADDRESS_PATTERNS = {
        'building_number_street': r'^(\d+[A-Z]?)\s+(.+)$',
        'po_box': r'^(P\.?O\.?\s+Box\s+\d+|POBOX\d+)$',
        'flat_number': r'^(Flat\s+\d+[A-Z]?|Apartment\s+\d+[A-Z]?)$',
        'house_name': r'^(.+?)\s+(House|Cottage|Lodge|Farm|Manor|Hall)$'
    }

    def parse_address(self, address_text: str) -> UKAddress:
        """
        Parse UK address into structured components.

        Args:
            address_text: Raw address string

        Returns:
            Parsed UKAddress object
        """
        if not address_text:
            return UKAddress(raw_address=address_text)

        # Clean address text
        address_text = self._clean_address_text(address_text)

        # Extract postcode first
        postcode = self._extract_postcode(address_text)

        # Remove postcode from address for further parsing
        address_without_postcode = address_text
        if postcode:
            address_without_postcode = address_without_postcode.replace(postcode, '').strip()

        # Split into lines
        lines = [line.strip() for line in address_without_postcode.split('\n') if line.strip()]

        # Parse address components
        components = self._parse_address_lines(lines)

        # Create UKAddress object
        address = UKAddress(
            building_number=components.get('building_number'),
            building_name=components.get('building_name'),
            street=components.get('street'),
            locality=components.get('locality'),
            town_city=components.get('town_city'),
            county=components.get('county'),
            postcode=postcode,
            raw_address=address_text
        )

        return address

    def _clean_address_text(self, text: str) -> str:
        """Clean address text."""
        # Replace multiple spaces with single space
        text = re.sub(r'\s+', ' ', text)

        # Remove common prefixes
        prefixes = ['Address:', 'Addr:', 'Location:']
        for prefix in prefixes:
            if text.startswith(prefix):
                text = text[len(prefix):].strip()

        # Normalize line breaks
        text = re.sub(r'[,\|]', '\n', text)

        return text.strip()

    def _extract_postcode(self, text: str) -> Optional[str]:
        """Extract UK postcode from text."""
        # UK postcode patterns
        patterns = [
            r'([A-Z]{1,2}[0-9][A-Z0-9]?\s*[0-9][A-Z]{2})',  # Standard
            r'(GIR\s*0AA)',  # Girobank
            r'(BF1\s*[A-Z]{2})',  # British Forces
            r'(BFPO\s*[0-9]{1,4})'  # British Forces Post Office
        ]

        for pattern in patterns:
            match = re.search(pattern, text.upper())
            if match:
                postcode = match.group(1)
                # Format properly
                return self._format_postcode(postcode)

        return None

    def _format_postcode(self, postcode: str) -> str:
        """Format postcode with proper spacing."""
        postcode = postcode.replace(' ', '').upper()

        # Insert space before inward code (last 3 chars)
        if len(postcode) > 3:
            inward_code_start = -3
            if postcode[-4].isdigit():  # Handle A9A format
                inward_code_start = -4
            return f"{postcode[:inward_code_start]} {postcode[inward_code_start:]}"

        return postcode

    def _parse_address_lines(self, lines: List[str]) -> Dict[str, str]:
        """Parse address lines into components."""
        components = {}

        if not lines:
            return components

        # Last line is usually town/city and possibly county
        if len(lines) >= 1:
            last_line = lines[-1]
            town_county = self._parse_town_county(last_line)
            components.update(town_county)

        # Second last line might be locality or street continuation
        if len(lines) >= 2:
            second_last = lines[-2]
            if not components.get('town_city'):
                # Might be town/city if not found in last line
                town_match = re.search(r'^([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)$', second_last)
                if town_match:
                    components['town_city'] = town_match.group(1)
                elif not components.get('locality'):
                    components['locality'] = second_last

        # First line usually contains building number/name and street
        if len(lines) >= 1:
            first_line = lines[0]
            building_street = self._parse_building_street(first_line)
            components.update(building_street)

        # Remaining lines might be additional address info
        if len(lines) > 2:
            remaining = lines[1:-2] if len(lines) > 3 else lines[1:-1]
            if remaining:
                if not components.get('locality'):
                    components['locality'] = ' '.join(remaining)
                elif not components.get('building_name') and len(remaining) == 1:
                    components['building_name'] = remaining[0]

        return components

    def _parse_building_street(self, text: str) -> Dict[str, str]:
        """Parse building number/name and street from text."""
        components = {}

        # Check for building number + street pattern
        match = re.match(self.ADDRESS_PATTERNS['building_number_street'], text)
        if match:
            components['building_number'] = match.group(1)
            components['street'] = match.group(2)
        else:
            # Check for house name
            match = re.match(self.ADDRESS_PATTERNS['house_name'], text, re.IGNORECASE)
            if match:
                components['building_name'] = match.group(1) + ' ' + match.group(2)
            else:
                # Assume entire line is street
                components['street'] = text

        return components

    def _parse_town_county(self, text: str) -> Dict[str, str]:
        """Parse town/city and county from text."""
        components = {}

        # Split by comma if present
        parts = [part.strip() for part in text.split(',')]

        if len(parts) >= 2:
            components['town_city'] = parts[0]
            components['county'] = parts[1]
        else:
            # Check if it's just a town/city
            if re.match(r'^[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*$', text):
                components['town_city'] = text
            else:
                # Might be county or other
                components['locality'] = text

        return components

    def validate_postcode_area(self, postcode: str) -> Tuple[bool, Optional[str]]:
        """
        Validate postcode area and return region.

        Returns:
            Tuple of (is_valid, region_name)
        """
        if not postcode:
            return False, None

        # Extract area code (first part before space)
        area_code = postcode.split(' ')[0] if ' ' in postcode else postcode[:2]

        # Check which region the area code belongs to
        for region, areas in self.POSTCODE_AREAS.items():
            for area in areas:
                if area_code.startswith(area):
                    return True, region

        return False, None