"""
Complete UK VAT invoice data model for IDP OCR MVP.
HMRC compliant with MTD compatibility.
"""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Dict, Any, Literal
from enum import Enum
import re


class VATRateType(Enum):
    """UK VAT rate types as per HMRC."""
    STANDARD = "STANDARD"  # 20%
    REDUCED = "REDUCED"  # 5%
    ZERO = "ZERO"  # 0%
    EXEMPT = "EXEMPT"  # Exempt from VAT
    OUT_OF_SCOPE = "OUT_OF_SCOPE"  # Outside UK VAT scope
    REVERSE_CHARGE = "REVERSE_CHARGE"  # Reverse charge mechanism


@dataclass
class VATRate:
    """UK VAT rate information with validation."""
    rate_type: VATRateType
    percentage: Decimal  # e.g., 20.0, 5.0, 0.0
    description: str

    def __post_init__(self):
        """Validate VAT rate percentage."""
        valid_percentages = {
            VATRateType.STANDARD: Decimal('20.0'),
            VATRateType.REDUCED: Decimal('5.0'),
            VATRateType.ZERO: Decimal('0.0'),
            VATRateType.EXEMPT: Decimal('0.0'),
            VATRateType.OUT_OF_SCOPE: Decimal('0.0'),
            VATRateType.REVERSE_CHARGE: Decimal('0.0')
        }

        if self.rate_type in valid_percentages:
            expected = valid_percentages[self.rate_type]
            if self.percentage != expected:
                raise ValueError(f"VAT rate {self.rate_type.value} must be {expected}%, got {self.percentage}%")


@dataclass
class UKAddress:
    """Parsed UK address with postcode validation."""
    building_name: Optional[str] = None
    building_number: Optional[str] = None
    street: Optional[str] = None
    locality: Optional[str] = None
    town_city: Optional[str] = None
    county: Optional[str] = None
    postcode: Optional[str] = None
    country: str = "United Kingdom"
    postcode_valid: bool = False
    postcode_area: Optional[str] = None  # e.g., "SW1", "EC2"
    raw_address: Optional[str] = None

    def __post_init__(self):
        """Validate and clean address data."""
        if self.postcode:
            self.postcode = self._clean_postcode(self.postcode)
            self.postcode_valid = self._validate_postcode_format(self.postcode)
            if self.postcode_valid:
                self.postcode_area = self.postcode.split(' ')[0] if ' ' in self.postcode else self.postcode[:2]

    @staticmethod
    def _clean_postcode(postcode: str) -> str:
        """Clean and format UK postcode."""
        if not postcode:
            return ""

        # Remove extra spaces, convert to uppercase
        postcode = postcode.strip().upper()

        # Insert space if missing in correct position
        if len(postcode) > 3 and ' ' not in postcode:
            # Format: A9 9AA, A99 9AA, AA9 9AA, AA99 9AA, A9A 9AA, AA9A 9AA
            inward_code_start = -3  # Last 3 characters are inward code
            if postcode[-4].isdigit():  # Handle A9A 9AA format
                inward_code_start = -4

            postcode = f"{postcode[:inward_code_start]} {postcode[inward_code_start:]}"

        return postcode

    @staticmethod
    def _validate_postcode_format(postcode: str) -> bool:
        """Validate UK postcode format."""
        if not postcode:
            return False

        # Remove spaces for validation
        clean_postcode = postcode.replace(' ', '').upper()

        # Check length
        if len(clean_postcode) < 5 or len(clean_postcode) > 7:
            return False

        # Official UK postcode format
        patterns = [
            r'^[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}$',  # Standard
            r'^GIR0AA$',  # Girobank
            r'^BF1[A-Z]{2}$',  # British Forces
            r'^BFPO[0-9]{1,4}$'  # British Forces Post Office
        ]

        return any(re.match(pattern, clean_postcode) for pattern in patterns)

    def to_string(self) -> str:
        """Format address as string."""
        parts = []
        if self.building_number and self.street:
            parts.append(f"{self.building_number} {self.street}")
        elif self.building_name:
            parts.append(self.building_name)
        elif self.street:
            parts.append(self.street)

        if self.locality:
            parts.append(self.locality)
        if self.town_city:
            parts.append(self.town_city)
        if self.county:
            parts.append(self.county)
        if self.postcode:
            parts.append(self.postcode)
        if self.country and self.country != "United Kingdom":
            parts.append(self.country)

        return ", ".join(filter(None, parts))


@dataclass
class ContactInfo:
    """Contact information for business entities."""
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None

    def validate_email(self) -> bool:
        """Validate email format."""
        if not self.email:
            return False
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        return bool(re.match(pattern, self.email))

    def validate_phone(self) -> bool:
        """Validate UK phone number format."""
        if not self.phone:
            return False

        # Remove spaces, hyphens, parentheses
        clean_phone = re.sub(r'[\s\-\(\)]', '', self.phone)

        # UK phone patterns
        patterns = [
            r'^\+44\d{10}$',  # International format
            r'^0\d{10}$',  # National format
            r'^0\d{9}$',  # Some numbers are 10 digits including 0
            r'^0\d{4}\d{6}$'  # Area code + number
        ]

        return any(re.match(pattern, clean_phone) for pattern in patterns)


@dataclass
class UKBusinessEntity:
    """UK business entity with Companies House compatibility."""
    name: Optional[str] = None
    trading_name: Optional[str] = None
    company_number: Optional[str] = None  # Companies House number
    vat_number: Optional[str] = None
    address: UKAddress = field(default_factory=UKAddress)
    contact: ContactInfo = field(default_factory=ContactInfo)
    entity_type: Optional[str] = None  # e.g., "LTD", "PLC", "LLP"

    def __post_init__(self):
        """Clean and validate business entity data."""
        if self.vat_number:
            self.vat_number = self._clean_vat_number(self.vat_number)

        if self.company_number:
            self.company_number = self._clean_company_number(self.company_number)

    @staticmethod
    def _clean_vat_number(vat_number: str) -> str:
        """Clean UK VAT number."""
        if not vat_number:
            return ""

        # Remove spaces, convert to uppercase
        vat_number = vat_number.replace(' ', '').upper()

        # Ensure starts with GB
        if not vat_number.startswith('GB'):
            vat_number = f"GB{vat_number}"

        return vat_number

    @staticmethod
    def _clean_company_number(company_number: str) -> str:
        """Clean Companies House number."""
        if not company_number:
            return ""

        # Remove spaces and common prefixes
        company_number = re.sub(r'[\s\-]', '', company_number.upper())
        company_number = re.sub(r'^(CRN|COMPANYNO|COMPANYNUMBER|NO)', '', company_number)

        # Should be 8 digits (or 2 letters + 6 digits for older companies)
        if re.match(r'^(\d{8}|[A-Z]{2}\d{6})$', company_number):
            return company_number

        return company_number

    def is_vat_registered(self) -> bool:
        """Check if entity appears to be VAT registered."""
        if not self.vat_number:
            return False

        # Basic format validation
        pattern = r'^GB\d{9}$|^GB\d{12}$|^GBGD\d{3}$|^GBHA\d{3}$'
        return bool(re.match(pattern, self.vat_number))


@dataclass
class InvoiceLineItem:
    """Individual invoice line item with VAT analysis."""
    line_number: int
    description: str
    quantity: Decimal
    unit_price: Decimal
    net_amount: Decimal
    vat_rate: VATRate
    vat_amount: Decimal
    line_total: Decimal
    unit_of_measure: Optional[str] = None  # e.g., "each", "kg", "hour"
    commodity_code: Optional[str] = None  # For international trade

    def __post_init__(self):
        """Validate line item calculations."""
        # Verify calculations match
        calculated_net = self.quantity * self.unit_price
        if abs(calculated_net - self.net_amount) > Decimal('0.01'):
            raise ValueError(f"Net amount mismatch: {calculated_net} != {self.net_amount}")

        calculated_vat = self.net_amount * (self.vat_rate.percentage / Decimal('100'))
        if abs(calculated_vat - self.vat_amount) > Decimal('0.01'):
            raise ValueError(f"VAT amount mismatch: {calculated_vat} != {self.vat_amount}")

        calculated_total = self.net_amount + self.vat_amount
        if abs(calculated_total - self.line_total) > Decimal('0.01'):
            raise ValueError(f"Line total mismatch: {calculated_total} != {self.line_total}")


@dataclass
class HMRCComplianceResult:
    """HMRC VAT Notice 700/12 compliance results."""
    passed: bool
    missing_required_fields: List[str]
    validation_errors: List[Dict[str, Any]]
    warnings: List[Dict[str, Any]]
    tax_point_valid: bool
    vat_number_valid: bool
    currency_valid: bool

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            'passed': self.passed,
            'missing_required_fields': self.missing_required_fields,
            'validation_errors': self.validation_errors,
            'warnings': self.warnings,
            'tax_point_valid': self.tax_point_valid,
            'vat_number_valid': self.vat_number_valid,
            'currency_valid': self.currency_valid,
            'overall_score': self._calculate_score()
        }

    def _calculate_score(self) -> float:
        """Calculate compliance score (0-100)."""
        total_checks = 7
        passed_checks = sum([
            self.passed,
            self.tax_point_valid,
            self.vat_number_valid,
            self.currency_valid,
            len(self.missing_required_fields) == 0,
            len(self.validation_errors) == 0,
            len(self.warnings) < 3  # Allow some warnings
        ])

        return (passed_checks / total_checks) * 100


@dataclass
class UKInvoiceData:
    """Complete UK VAT invoice data model."""

    # Core Identification
    invoice_number: Optional[str] = None
    invoice_date: Optional[datetime] = None
    tax_point_date: Optional[datetime] = None  # HMRC requirement
    order_number: Optional[str] = None
    reference: Optional[str] = None

    # VAT Information
    vat_number: Optional[str] = None
    vat_number_validated: bool = False
    vat_rates_present: List[VATRate] = field(default_factory=list)
    is_vat_invoice: bool = True
    vat_scheme: Optional[str] = None  # e.g., "Standard", "Flat Rate", "Cash Accounting"

    # Business Entities
    supplier: UKBusinessEntity = field(default_factory=UKBusinessEntity)
    customer: UKBusinessEntity = field(default_factory=UKBusinessEntity)

    # Monetary Amounts (all in GBP)
    net_amount: Optional[Decimal] = None
    vat_amount: Optional[Decimal] = None
    total_amount: Optional[Decimal] = None
    amount_paid: Optional[Decimal] = None
    amount_due: Optional[Decimal] = None
    currency: str = "GBP"

    # Line Items
    line_items: List[InvoiceLineItem] = field(default_factory=list)

    # Payment Information
    payment_terms: Optional[str] = None
    due_date: Optional[datetime] = None
    payment_method: Optional[str] = None
    bank_details: Optional[Dict[str, str]] = None

    # Document Metadata
    document_type: str = "UK_VAT_INVOICE"
    processing_timestamp: datetime = field(default_factory=datetime.now)
    source_filename: Optional[str] = None
    page_count: int = 1

    # Validation Results
    hmrc_compliance: HMRCComplianceResult = field(default_factory=lambda: HMRCComplianceResult(
        passed=False,
        missing_required_fields=[],
        validation_errors=[],
        warnings=[],
        tax_point_valid=False,
        vat_number_valid=False,
        currency_valid=False
    ))

    # MTD Compatibility
    mtd_compatible_data: Dict[str, Any] = field(default_factory=dict)

    # Quality Metrics
    extraction_confidence: float = 0.0
    data_completeness_score: float = 0.0
    validation_score: float = 0.0

    # Raw Data References
    raw_ocr_text: Optional[str] = None
    raw_zone_assignments: Optional[Dict[str, Any]] = None
    raw_entity_tags: Optional[Dict[str, Any]] = None

    def __post_init__(self):
        """Calculate derived fields and validate."""
        self._calculate_amounts()
        self._extract_vat_rates()
        self._calculate_completeness()

    def _calculate_amounts(self):
        """Calculate derived amounts if not provided."""
        if self.line_items and not self.net_amount:
            self.net_amount = sum(item.net_amount for item in self.line_items)

        if self.line_items and not self.vat_amount:
            self.vat_amount = sum(item.vat_amount for item in self.line_items)

        if not self.total_amount and self.net_amount and self.vat_amount:
            self.total_amount = self.net_amount + self.vat_amount

        if self.total_amount and self.amount_paid and not self.amount_due:
            self.amount_due = self.total_amount - self.amount_paid

    def _extract_vat_rates(self):
        """Extract unique VAT rates from line items."""
        if not self.vat_rates_present and self.line_items:
            unique_rates = {}
            for item in self.line_items:
                rate_key = (item.vat_rate.rate_type.value, float(item.vat_rate.percentage))
                if rate_key not in unique_rates:
                    unique_rates[rate_key] = item.vat_rate
            self.vat_rates_present = list(unique_rates.values())

    def _calculate_completeness(self):
        """Calculate data completeness score."""
        required_fields = [
            self.invoice_number,
            self.invoice_date,
            self.supplier.name,
            self.supplier.address.to_string() if self.supplier.address else None,
            self.customer.name,
            self.total_amount,
            self.vat_amount,
            self.net_amount
        ]

        filled_fields = sum(1 for field in required_fields if field is not None)
        self.data_completeness_score = (filled_fields / len(required_fields)) * 100

    def to_mtd_format(self) -> Dict[str, Any]:
        """Convert to Making Tax Digital compatible format."""
        return {
            "invoice": {
                "invoiceNumber": self.invoice_number,
                "invoiceDate": self.invoice_date.isoformat() if self.invoice_date else None,
                "taxPointDate": self.tax_point_date.isoformat() if self.tax_point_date else None,
                "currency": self.currency,
                "invoiceType": "vat_invoice" if self.is_vat_invoice else "invoice"
            },
            "supplier": {
                "name": self.supplier.name,
                "tradingName": self.supplier.trading_name,
                "companyNumber": self.supplier.company_number,
                "vatNumber": self.supplier.vat_number,
                "address": self.supplier.address.to_dict() if hasattr(self.supplier.address, 'to_dict') else {},
                "contact": self.supplier.contact.to_dict() if hasattr(self.supplier.contact, 'to_dict') else {}
            },
            "customer": {
                "name": self.customer.name,
                "tradingName": self.customer.trading_name,
                "companyNumber": self.customer.company_number,
                "vatNumber": self.customer.vat_number,
                "address": self.customer.address.to_dict() if hasattr(self.customer.address, 'to_dict') else {},
                "contact": self.customer.contact.to_dict() if hasattr(self.customer.contact, 'to_dict') else {}
            },
            "financials": {
                "netAmount": float(self.net_amount) if self.net_amount else None,
                "vatAmount": float(self.vat_amount) if self.vat_amount else None,
                "totalAmount": float(self.total_amount) if self.total_amount else None,
                "amountPaid": float(self.amount_paid) if self.amount_paid else None,
                "amountDue": float(self.amount_due) if self.amount_due else None,
                "currency": self.currency
            },
            "lineItems": [
                {
                    "lineNumber": item.line_number,
                    "description": item.description,
                    "quantity": float(item.quantity),
                    "unitPrice": float(item.unit_price),
                    "netAmount": float(item.net_amount),
                    "vatRate": {
                        "rateType": item.vat_rate.rate_type.value,
                        "percentage": float(item.vat_rate.percentage),
                        "description": item.vat_rate.description
                    },
                    "vatAmount": float(item.vat_amount),
                    "lineTotal": float(item.line_total)
                }
                for item in self.line_items
            ],
            "compliance": self.hmrc_compliance.to_dict() if self.hmrc_compliance else {},
            "metadata": {
                "processingTimestamp": self.processing_timestamp.isoformat(),
                "sourceFilename": self.source_filename,
                "extractionConfidence": self.extraction_confidence,
                "dataCompleteness": self.data_completeness_score,
                "validationScore": self.validation_score
            }
        }

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "invoice_number": self.invoice_number,
            "invoice_date": self.invoice_date.isoformat() if self.invoice_date else None,
            "tax_point_date": self.tax_point_date.isoformat() if self.tax_point_date else None,
            "vat_number": self.vat_number,
            "vat_number_validated": self.vat_number_validated,
            "supplier": {
                "name": self.supplier.name,
                "vat_number": self.supplier.vat_number,
                "address": self.supplier.address.to_string(),
                "contact": {
                    "email": self.supplier.contact.email,
                    "phone": self.supplier.contact.phone
                }
            },
            "customer": {
                "name": self.customer.name,
                "vat_number": self.customer.vat_number,
                "address": self.customer.address.to_string(),
                "contact": {
                    "email": self.customer.contact.email,
                    "phone": self.customer.contact.phone
                }
            },
            "line_items": self.line_items,
            "amounts": {
                "net": float(self.net_amount) if self.net_amount else None,
                "vat": float(self.vat_amount) if self.vat_amount else None,
                "total": float(self.total_amount) if self.total_amount else None,
                "currency": self.currency
            },
            "line_item_count": len(self.line_items),
            "hmrc_compliance": self.hmrc_compliance.to_dict() if self.hmrc_compliance else {},
            "extraction_confidence": self.extraction_confidence,
            "data_completeness": self.data_completeness_score
        }