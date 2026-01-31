"""
Complete UK VAT invoice data model for IDP OCR MVP.
HMRC compliant with MTD compatibility.
"""
import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timedelta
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


####### Consolidated UK Invoice Model/Data Structure ######

@dataclass
class InvoiceProcessingMetadata:
    """Metadata about the processing job."""
    job_id: str
    user_id: str
    status: str  # success/partial/failed
    processing_timestamp: datetime = field(default_factory=datetime.now)
    pipeline_version: str = "2.0"
    uk_specialized: bool = True
    source_filename: Optional[str] = None
    page_count: int = 1
    processing_time_ms: Optional[float] = None
    extraction_methods_used: List[str] = field(default_factory=lambda: ["pattern_matching"])


@dataclass
class UKAddressEnhanced:
    """Enhanced UK address with parsing results."""
    raw: Optional[str] = None
    formatted: Optional[str] = None
    validated: bool = False
    components: Dict[str, Any] = field(default_factory=dict)
    geocoded: Optional[Dict[str, Any]] = None

    @classmethod
    def from_uk_address(cls, address: Optional[UKAddress]) -> 'UKAddressEnhanced':
        """Convert from basic UKAddress to enhanced version."""
        if not address:
            return cls()

        components = {}
        if address.building_number:
            components['building_number'] = address.building_number
        if address.building_name:
            components['building_name'] = address.building_name
        if address.street:
            components['street'] = address.street
        if address.locality:
            components['locality'] = address.locality
        if address.town_city:
            components['town_city'] = address.town_city
        if address.county:
            components['county'] = address.county
        if address.postcode:
            components['postcode'] = address.postcode
            components['postcode_valid'] = address.postcode_valid
            components['postcode_area'] = address.postcode_area
        if address.country:
            components['country'] = address.country

        formatted = address.to_string() if hasattr(address, 'to_string') else None

        return cls(
            raw=address.raw_address,
            formatted=formatted,
            validated=address.postcode_valid if hasattr(address, 'postcode_valid') else False,
            components=components
        )


@dataclass
class ContactInfoEnhanced:
    """Enhanced contact information."""
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    email_valid: Optional[bool] = None
    phone_valid: Optional[bool] = None

    @classmethod
    def from_contact_info(cls, contact: Optional[ContactInfo]) -> 'ContactInfoEnhanced':
        """Convert from basic ContactInfo to enhanced version."""
        if not contact:
            return cls()

        return cls(
            email=contact.email,
            phone=contact.phone,
            website=contact.website,
            email_valid=contact.validate_email() if hasattr(contact, 'validate_email') else None,
            phone_valid=contact.validate_phone() if hasattr(contact, 'validate_phone') else None
        )


@dataclass
class UKBusinessEntityEnhanced:
    """Enhanced UK business entity with verification data."""
    identification: Dict[str, Any] = field(default_factory=dict)
    address: UKAddressEnhanced = field(default_factory=UKAddressEnhanced)
    contact: ContactInfoEnhanced = field(default_factory=ContactInfoEnhanced)
    verification: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_uk_business_entity(cls, entity: Optional[UKBusinessEntity]) -> 'UKBusinessEntityEnhanced':
        """Convert from basic UKBusinessEntity to enhanced version."""
        if not entity:
            return cls()

        identification = {
            'name': entity.name,
            'trading_name': entity.trading_name,
            'company_number': entity.company_number,
            'vat_number': entity.vat_number,
            'entity_type': entity.entity_type,
            'vat_registered': entity.is_vat_registered() if hasattr(entity, 'is_vat_registered') else False
        }

        address = UKAddressEnhanced.from_uk_address(entity.address) if entity.address else UKAddressEnhanced()
        contact = ContactInfoEnhanced.from_contact_info(entity.contact) if entity.contact else ContactInfoEnhanced()

        return cls(
            identification=identification,
            address=address,
            contact=contact,
            verification={}  # Will be populated by external services
        )


@dataclass
class InvoiceLineItemEnhanced:
    """Enhanced invoice line item."""
    id: str
    position: int
    description: str
    parsed_description: Dict[str, Any] = field(default_factory=dict)
    quantity: Dict[str, Any] = field(default_factory=dict)
    price: Dict[str, Any] = field(default_factory=dict)
    vat: Dict[str, Any] = field(default_factory=dict)
    totals: Dict[str, Any] = field(default_factory=dict)
    extraction: Dict[str, Any] = field(default_factory=lambda: {"confidence": 0.0, "source": "unknown"})

    @classmethod
    def from_invoice_line_item(cls, item: InvoiceLineItem, position: int) -> 'InvoiceLineItemEnhanced':
        """Convert from basic InvoiceLineItem to enhanced version."""
        return cls(
            id=f"line_{position}",
            position=position,
            description=item.description,
            parsed_description={
                "raw": item.description,
                "category": None,  # To be determined by ML/categorization
                "keywords": []
            },
            quantity={
                "value": float(item.quantity),
                "unit": item.unit_of_measure or "each",
                "unit_normalized": item.unit_of_measure or "unit"
            },
            price={
                "unit": float(item.unit_price),
                "currency": "GBP",  # Assuming GBP for UK invoices
                "per_unit": True
            },
            vat={
                "rate": float(item.vat_rate.percentage),
                "amount": float(item.vat_amount),
                "type": item.vat_rate.rate_type.value if hasattr(item.vat_rate.rate_type, 'value') else str(
                    item.vat_rate.rate_type),
                "description": item.vat_rate.description
            },
            totals={
                "net": float(item.net_amount),
                "vat": float(item.vat_amount),
                "gross": float(item.line_total)
            },
            extraction={
                "confidence": 0.85,  # Default confidence
                "source": "table_extraction"
            }
        )


@dataclass
class UKInvoiceDataEnhanced:
    """Enhanced UK invoice data with consolidated structure."""

    # Tier 1: Legal Requirements
    legal: Dict[str, Any] = field(default_factory=dict)

    # Tier 2: Business Entities
    entities: Dict[str, UKBusinessEntityEnhanced] = field(default_factory=dict)

    # Tier 3: Transaction Details
    transaction: Dict[str, Any] = field(default_factory=dict)

    # Original data reference
    original_data: Optional[UKInvoiceData] = None

    @classmethod
    def from_uk_invoice_data(cls, invoice_data: UKInvoiceData) -> 'UKInvoiceDataEnhanced':
        """Convert from basic UKInvoiceData to enhanced consolidated version."""

        # Tier 1: Legal Requirements
        legal = {
            "identification": {
                "invoice_number": invoice_data.invoice_number,
                "invoice_date": invoice_data.invoice_date.isoformat() if invoice_data.invoice_date else None,
                "tax_point_date": invoice_data.tax_point_date.isoformat() if invoice_data.tax_point_date else None,
                "order_number": invoice_data.order_number,
                "reference": invoice_data.reference
            },
            "vat_information": {
                "vat_number": invoice_data.vat_number,
                "vat_number_validated": invoice_data.vat_number_validated,
                "is_vat_invoice": invoice_data.is_vat_invoice,
                "vat_scheme": invoice_data.vat_scheme,
                "vat_rates_present": [
                    {
                        "rate_type": rate.rate_type.value if hasattr(rate.rate_type, 'value') else str(rate.rate_type),
                        "percentage": float(rate.percentage),
                        "description": rate.description
                    }
                    for rate in invoice_data.vat_rates_present
                ] if invoice_data.vat_rates_present else []
            },
            "monetary": {
                "total_amount": float(invoice_data.total_amount) if invoice_data.total_amount else None,
                "vat_amount": float(invoice_data.vat_amount) if invoice_data.vat_amount else None,
                "net_amount": float(invoice_data.net_amount) if invoice_data.net_amount else None,
                "amount_paid": float(invoice_data.amount_paid) if invoice_data.amount_paid else None,
                "amount_due": float(invoice_data.amount_due) if invoice_data.amount_due else None,
                "currency": invoice_data.currency
            }
        }

        # Tier 2: Business Entities
        entities = {
            "supplier": UKBusinessEntityEnhanced.from_uk_business_entity(invoice_data.supplier),
            "customer": UKBusinessEntityEnhanced.from_uk_business_entity(invoice_data.customer)
        }

        # Tier 3: Transaction Details
        enhanced_line_items = []
        for i, item in enumerate(invoice_data.line_items, 1):
            enhanced_item = InvoiceLineItemEnhanced.from_invoice_line_item(item, i)
            enhanced_line_items.append(enhanced_item)

        transaction = {
            "line_items": enhanced_line_items,
            "summary": {
                "item_count": len(invoice_data.line_items),
                "vat_rates_present": [
                    {
                        "rate_type": rate.rate_type.value if hasattr(rate.rate_type, 'value') else str(rate.rate_type),
                        "percentage": float(rate.percentage)
                    }
                    for rate in invoice_data.vat_rates_present
                ] if invoice_data.vat_rates_present else []
            },
            "payment": {
                "terms": invoice_data.payment_terms,
                "due_date": invoice_data.due_date.isoformat() if invoice_data.due_date else None,
                "method": invoice_data.payment_method,
                "bank_details": invoice_data.bank_details
            },
            "references": {
                "order_number": invoice_data.order_number,
                "customer_reference": invoice_data.reference
            }
        }

        return cls(
            legal=legal,
            entities=entities,
            transaction=transaction,
            original_data=invoice_data
        )


@dataclass
class ValidationResults:
    """Consolidated validation results."""
    hmrc_compliance: Dict[str, Any] = field(default_factory=dict)
    quality_scores: Dict[str, float] = field(default_factory=dict)
    issues: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    suggestions: List[Dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_hmrc_compliance_and_invoice(
            cls,
            hmrc_compliance: Optional[HMRCComplianceResult],
            invoice_data: UKInvoiceData
    ) -> 'ValidationResults':
        """Create validation results from HMRC compliance and invoice data."""

        # HMRC Compliance
        hmrc_dict = {}
        if hmrc_compliance:
            hmrc_dict = {
                "status": "compliant" if hmrc_compliance.passed else "non_compliant",
                "score": hmrc_compliance._calculate_score() if hasattr(hmrc_compliance, '_calculate_score') else 0,
                "details": {
                    "passed": hmrc_compliance.passed,
                    "missing_required_fields": hmrc_compliance.missing_required_fields,
                    "validation_errors": hmrc_compliance.validation_errors,
                    "warnings": hmrc_compliance.warnings
                },
                "breakdown": {
                    "tax_point_valid": hmrc_compliance.tax_point_valid,
                    "vat_number_valid": hmrc_compliance.vat_number_valid,
                    "currency_valid": hmrc_compliance.currency_valid
                }
            }

        # Quality Scores
        quality_scores = {
            "extraction_confidence": invoice_data.extraction_confidence,
            "data_completeness": invoice_data.data_completeness_score,
            "validation_score": invoice_data.validation_score if hasattr(invoice_data, 'validation_score') else 0,
            "calculation_accuracy": cls._calculate_calculation_accuracy(invoice_data),
            "supplier_verification": cls._calculate_supplier_verification_score(invoice_data)
        }

        # Issues
        issues = cls._identify_issues(invoice_data, hmrc_compliance)

        # Suggestions
        suggestions = cls._generate_suggestions(issues, quality_scores)

        return cls(
            hmrc_compliance=hmrc_dict,
            quality_scores=quality_scores,
            issues=issues,
            suggestions=suggestions
        )

    @staticmethod
    def _calculate_calculation_accuracy(invoice_data: UKInvoiceData) -> float:
        """Calculate calculation accuracy score."""
        checks = []

        # Check net + VAT = total
        if invoice_data.net_amount and invoice_data.vat_amount and invoice_data.total_amount:
            calculated = invoice_data.net_amount + invoice_data.vat_amount
            tolerance = Decimal('0.01')
            checks.append(abs(calculated - invoice_data.total_amount) <= tolerance)

        # Check line items sum to totals
        if invoice_data.line_items:
            line_net = sum(item.net_amount for item in invoice_data.line_items)
            line_vat = sum(item.vat_amount for item in invoice_data.line_items)

            if invoice_data.net_amount:
                checks.append(abs(line_net - invoice_data.net_amount) <= Decimal('0.01'))
            if invoice_data.vat_amount:
                checks.append(abs(line_vat - invoice_data.vat_amount) <= Decimal('0.01'))

        return (sum(checks) / len(checks) * 100) if checks else 100.0

    @staticmethod
    def _calculate_supplier_verification_score(invoice_data: UKInvoiceData) -> float:
        """Calculate supplier verification score."""
        if not invoice_data.supplier:
            return 0.0

        supplier = invoice_data.supplier
        score = 0.0

        if supplier.name:
            score += 20
        if supplier.vat_number:
            score += 30
        if supplier.address and hasattr(supplier.address, 'postcode_valid') and supplier.address.postcode_valid:
            score += 25
        if supplier.company_number:
            score += 25

        return score

    @staticmethod
    def _identify_issues(
            invoice_data: UKInvoiceData,
            hmrc_compliance: Optional[HMRCComplianceResult]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Identify and categorize issues."""
        critical = []
        warnings = []
        info = []

        # Critical: Missing required fields
        if hmrc_compliance and hmrc_compliance.missing_required_fields:
            for field in hmrc_compliance.missing_required_fields[:3]:  # Top 3 most critical
                critical.append({
                    "field": field,
                    "type": "missing",
                    "impact": "legal",
                    "description": f"Missing required field: {field}"
                })

        # Critical: No supplier name
        if not invoice_data.supplier or not invoice_data.supplier.name:
            critical.append({
                "field": "supplier_name",
                "type": "missing",
                "impact": "legal",
                "description": "Supplier name not found"
            })

        # Warnings: No line items
        if not invoice_data.line_items:
            warnings.append({
                "field": "line_items",
                "type": "missing",
                "impact": "accounting",
                "description": "No line items extracted"
            })

        # Info: Low confidence
        if invoice_data.extraction_confidence < 0.5:
            info.append({
                "field": "general",
                "type": "low_confidence",
                "impact": "quality",
                "description": f"Low extraction confidence: {invoice_data.extraction_confidence:.2f}"
            })

        return {
            "critical": critical,
            "warnings": warnings,
            "info": info
        }

    @staticmethod
    def _generate_suggestions(
            issues: Dict[str, List[Dict[str, Any]]],
            quality_scores: Dict[str, float]
    ) -> List[Dict[str, Any]]:
        """Generate improvement suggestions."""
        suggestions = []

        # Suggestions based on critical issues
        for issue in issues.get("critical", []):
            if issue["field"] == "supplier_name":
                suggestions.append({
                    "priority": "high",
                    "suggestion": "Manually enter supplier name",
                    "action": "enter_supplier_name",
                    "reason": "Supplier name is required for UK VAT invoices"
                })
            elif "vat" in issue["field"].lower():
                suggestions.append({
                    "priority": "high",
                    "suggestion": "Verify VAT number format",
                    "action": "verify_vat",
                    "reason": "VAT number may be missing or invalid"
                })

        # Suggestions based on quality scores
        if quality_scores.get("data_completeness", 100) < 70:
            suggestions.append({
                "priority": "medium",
                "suggestion": "Review extracted data for completeness",
                "action": "review_data",
                "reason": f"Data completeness score: {quality_scores['data_completeness']:.1f}%"
            })

        if quality_scores.get("extraction_confidence", 1) < 0.6:
            suggestions.append({
                "priority": "medium",
                "suggestion": "Consider manual verification",
                "action": "manual_verification",
                "reason": f"Extraction confidence: {quality_scores['extraction_confidence']:.2f}"
            })

        return suggestions


@dataclass
class BusinessIntelligence:
    """Business intelligence insights."""
    accounting: Dict[str, Any] = field(default_factory=dict)
    cash_flow: Dict[str, Any] = field(default_factory=dict)
    supplier_insights: Dict[str, Any] = field(default_factory=dict)
    vat_optimization: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_invoice_data(cls, invoice_data: UKInvoiceData) -> 'BusinessIntelligence':
        """Generate business intelligence from invoice data."""

        # Days until due
        days_until_due = None
        if invoice_data.due_date and invoice_data.invoice_date:
            try:
                days_until_due = (invoice_data.due_date - invoice_data.invoice_date).days
            except:
                days_until_due = None

        # Payment priority
        payment_priority = cls._calculate_payment_priority(days_until_due)

        # Expense category
        expense_category = cls._predict_expense_category(invoice_data)

        return cls(
            accounting={
                "ready_for_export": cls._is_ready_for_export(invoice_data),
                "suggested_accounting_code": cls._suggest_accounting_code(expense_category),
                "expense_category": expense_category,
                "export_formats": ["csv", "json"]
            },
            cash_flow={
                "days_until_due": days_until_due,
                "payment_priority": payment_priority,
                "urgency_level": cls._determine_urgency_level(payment_priority, days_until_due),
                "suggested_payment_date": cls._suggest_payment_date(
                    invoice_data.due_date) if invoice_data.due_date else None
            },
            supplier_insights={
                "category": cls._categorize_supplier(invoice_data.supplier) if invoice_data.supplier else "unknown",
                "recommended_action": cls._recommend_supplier_action(
                    invoice_data.supplier) if invoice_data.supplier else "manual_review"
            },
            vat_optimization={
                "reclaimable_amount": float(
                    invoice_data.vat_amount) if invoice_data.vat_amount and invoice_data.is_vat_invoice else None,
                "reclaim_deadline": cls._calculate_vat_reclaim_deadline(
                    invoice_data.invoice_date) if invoice_data.invoice_date else None
            }
        )

    @staticmethod
    def _calculate_payment_priority(days_until_due: Optional[int]) -> Optional[int]:
        """Calculate payment priority (1-5)."""
        if days_until_due is None:
            return None

        if days_until_due <= 7:
            return 1
        elif days_until_due <= 14:
            return 2
        elif days_until_due <= 30:
            return 3
        elif days_until_due <= 60:
            return 4
        else:
            return 5

    @staticmethod
    def _predict_expense_category(invoice_data: UKInvoiceData) -> str:
        """Predict expense category."""
        if not invoice_data.line_items:
            return "general_expenses"

        # Use first line item description
        first_item = invoice_data.line_items[0]
        description = getattr(first_item, 'description', '').lower()

        category_keywords = {
            'office_supplies': ['paper', 'pen', 'stationery', 'office', 'supplies'],
            'software': ['software', 'license', 'subscription', 'saas', 'app'],
            'consulting': ['consult', 'service', 'advice', 'professional', 'fee'],
            'travel': ['travel', 'hotel', 'flight', 'transport', 'mileage'],
            'utilities': ['electricity', 'gas', 'water', 'internet', 'phone']
        }

        for category, keywords in category_keywords.items():
            if any(keyword in description for keyword in keywords):
                return category

        return 'general_expenses'

    @staticmethod
    def _suggest_accounting_code(expense_category: str) -> str:
        """Suggest accounting code."""
        mapping = {
            'office_supplies': 'EX001',
            'software': 'EX002',
            'consulting': 'EX003',
            'travel': 'EX004',
            'utilities': 'EX005',
            'general_expenses': 'EX099'
        }
        return mapping.get(expense_category, 'EX099')

    @staticmethod
    def _is_ready_for_export(invoice_data: UKInvoiceData) -> bool:
        """Check if ready for accounting export."""
        required = [
            invoice_data.invoice_number,
            invoice_data.invoice_date,
            invoice_data.supplier.name if invoice_data.supplier else None,
            invoice_data.total_amount
        ]
        return all(field is not None for field in required)

    @staticmethod
    def _determine_urgency_level(priority: Optional[int], days_until_due: Optional[int]) -> str:
        """Determine urgency level."""
        if priority == 1:
            return 'urgent'
        elif priority == 2:
            return 'high'
        elif days_until_due and days_until_due < 0:
            return 'overdue'
        else:
            return 'normal'

    @staticmethod
    def _suggest_payment_date(due_date: Optional[datetime]) -> Optional[str]:
        """Suggest payment date."""
        if not due_date:
            return None

        try:
            # Suggest 5 days before due
            payment_date = due_date - timedelta(days=5)
            return payment_date.isoformat()
        except:
            return None

    @staticmethod
    def _categorize_supplier(supplier: Optional[UKBusinessEntity]) -> str:
        """Categorize supplier."""
        if not supplier:
            return "unknown"

        if supplier.company_number:
            return "registered_company"
        elif supplier.vat_number:
            return "vat_registered"
        else:
            return "individual_small_business"

    @staticmethod
    def _recommend_supplier_action(supplier: Optional[UKBusinessEntity]) -> str:
        """Recommend supplier action."""
        category = BusinessIntelligence._categorize_supplier(supplier)

        if category == "registered_company":
            return "add_to_supplier_database"
        elif category == "vat_registered":
            return "verify_vat_details"
        else:
            return "request_business_details"

    @staticmethod
    def _calculate_vat_reclaim_deadline(invoice_date: Optional[datetime]) -> Optional[str]:
        """Calculate VAT reclaim deadline."""
        if not invoice_date:
            return None

        try:
            # 4 years for VAT reclaim
            deadline = invoice_date + timedelta(days=4 * 365)
            return deadline.isoformat()
        except:
            return None


@dataclass
class ProcessingInsights:
    """Processing insights and technical metadata."""
    extraction_summary: Dict[str, Any] = field(default_factory=dict)
    confidence_breakdown: Dict[str, float] = field(default_factory=dict)
    improvement_opportunities: List[str] = field(default_factory=list)
    raw_data_references: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_invoice_data_and_context(
            cls,
            invoice_data: UKInvoiceData,
            raw_text: Optional[str],
            job_context: Dict[str, Any]
    ) -> 'ProcessingInsights':
        """Create processing insights from invoice data."""

        # Determine extraction methods used
        extraction_methods = []
        if invoice_data.extraction_confidence > 0:
            extraction_methods.append("pattern_matching")
        if invoice_data.raw_zone_assignments:
            extraction_methods.append("zone_analysis")
        if invoice_data.raw_entity_tags:
            extraction_methods.append("entity_recognition")

        # Confidence breakdown
        confidence_breakdown = {
            "invoice_number": 0.9 if invoice_data.invoice_number else 0.0,
            "dates": 0.8 if invoice_data.invoice_date else 0.0,
            "supplier": 0.6 if invoice_data.supplier and invoice_data.supplier.name else 0.0,
            "amounts": 0.7 if invoice_data.total_amount else 0.0,
            "vat": 0.5 if invoice_data.vat_amount else 0.0,
            "line_items": 0.4 if invoice_data.line_items else 0.0
        }

        # Improvement opportunities
        improvement_opportunities = []
        if not invoice_data.supplier or not invoice_data.supplier.name:
            improvement_opportunities.append("supplier_detection")
        if not invoice_data.line_items:
            improvement_opportunities.append("line_item_extraction")
        if invoice_data.extraction_confidence < 0.7:
            improvement_opportunities.append("extraction_confidence")

        # Raw data references
        raw_data_references = {}
        if raw_text:
            raw_data_references["text_sample"] = raw_text[:500]
        if invoice_data.raw_zone_assignments:
            raw_data_references["zone_count"] = len(invoice_data.raw_zone_assignments)
        if invoice_data.raw_entity_tags:
            raw_data_references["entity_types"] = invoice_data.raw_entity_tags.get("entity_types", [])

        return cls(
            extraction_summary={
                "methods_used": extraction_methods,
                "pages_processed": invoice_data.page_count,
                "extraction_quality": "good" if invoice_data.extraction_confidence > 0.7 else
                "partial" if invoice_data.extraction_confidence > 0.4 else
                "poor",
                "uk_invoice_detected": cls._is_uk_invoice(invoice_data)
            },
            confidence_breakdown=confidence_breakdown,
            improvement_opportunities=improvement_opportunities,
            raw_data_references=raw_data_references
        )

    @staticmethod
    def _is_uk_invoice(invoice_data: UKInvoiceData) -> bool:
        """Determine if appears to be UK invoice."""
        indicators = 0

        if invoice_data.currency and invoice_data.currency.upper() == "GBP":
            indicators += 1

        if invoice_data.vat_number and invoice_data.vat_number.startswith("GB"):
            indicators += 1

        if (invoice_data.supplier and
                invoice_data.supplier.address and
                hasattr(invoice_data.supplier.address, 'country') and
                invoice_data.supplier.address.country and
                "united kingdom" in invoice_data.supplier.address.country.lower()):
            indicators += 1

        return indicators >= 2


@dataclass
class UKInvoiceResponse:
    """Consolidated UK invoice response with all data in unified structure."""

    metadata: InvoiceProcessingMetadata
    invoice: UKInvoiceDataEnhanced
    validation: ValidationResults
    business_intelligence: BusinessIntelligence
    processing_insights: ProcessingInsights
    transformed: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        entities_dict = {}
        if isinstance(self.invoice.entities, dict):
            for key, entity in self.invoice.entities.items():
                if isinstance(entity, UKBusinessEntityEnhanced):
                    entities_dict[key] = {
                        "identification": entity.identification,
                        "address": dataclasses.asdict(entity.address),
                        "contact": dataclasses.asdict(entity.contact),
                        "verification": entity.verification
                    }
                else:
                    entities_dict[key] = entity  # Fallback if already dict
        else:
            # Handle case where entities is already processed
            entities_dict = self.invoice.entities

        return {
            "metadata": {
                "processing": {
                    "job_id": self.metadata.job_id,
                    "user_id": self.metadata.user_id,
                    "status": self.metadata.status,
                    "processing_timestamp": self.metadata.processing_timestamp.isoformat(),
                    "pipeline_version": self.metadata.pipeline_version,
                    "uk_specialized": self.metadata.uk_specialized
                },
                "source": {
                    "filename": self.metadata.source_filename,
                    "page_count": self.metadata.page_count
                }
            },
            "invoice": {
                "legal": self.invoice.legal,
                "entities": entities_dict,  # Use processed entities
                "transaction": {
                    "line_items": [
                        {
                            "id": item.id,
                            "position": item.position,
                            "description": item.description,
                            "parsed_description": item.parsed_description,
                            "quantity": item.quantity,
                            "price": item.price,
                            "vat": item.vat,
                            "totals": item.totals,
                            "extraction": item.extraction
                        }
                        for item in self.invoice.transaction.get("line_items", [])
                    ],
                    "summary": self.invoice.transaction.get("summary", {}),
                    "payment": self.invoice.transaction.get("payment", {}),
                    "references": self.invoice.transaction.get("references", {})
                }
            },
            "validation": {
                "hmrc_compliance": self.validation.hmrc_compliance,
                "quality_scores": self.validation.quality_scores,
                "issues": self.validation.issues,
                "suggestions": self.validation.suggestions
            },
            "business_intelligence": {
                "accounting": self.business_intelligence.accounting,
                "cash_flow": self.business_intelligence.cash_flow,
                "supplier_insights": self.business_intelligence.supplier_insights,
                "vat_optimization": self.business_intelligence.vat_optimization
            },
            "processing_insights": {
                "extraction_summary": self.processing_insights.extraction_summary,
                "confidence_breakdown": self.processing_insights.confidence_breakdown,
                "improvement_opportunities": self.processing_insights.improvement_opportunities,
                "raw_data_references": self.processing_insights.raw_data_references
            },
            "transformed": self.transformed
        }

    @classmethod
    def from_legacy_format(
            cls,
            legacy_data: Dict[str, Any],
            job_context: Dict[str, Any],
            raw_text: Optional[str] = None
    ) -> 'UKInvoiceResponse':
        """Convert from legacy scattered format to consolidated format."""

        # Extract UKInvoiceData from legacy format
        invoice_data = cls._extract_invoice_data_from_legacy(legacy_data)

        # Extract HMRC compliance
        hmrc_compliance = None
        if "hmrc_compliance" in legacy_data:
            hmrc_compliance = HMRCComplianceResult(
                passed=legacy_data["hmrc_compliance"].get("passed", False),
                missing_required_fields=legacy_data["hmrc_compliance"].get("missing_required_fields", []),
                validation_errors=legacy_data["hmrc_compliance"].get("validation_errors", []),
                warnings=legacy_data["hmrc_compliance"].get("warnings", []),
                tax_point_valid=legacy_data["hmrc_compliance"].get("tax_point_valid", False),
                vat_number_valid=legacy_data["hmrc_compliance"].get("vat_number_valid", False),
                currency_valid=legacy_data["hmrc_compliance"].get("currency_valid", False)
            )

        # Build metadata
        metadata = InvoiceProcessingMetadata(
            job_id=job_context.get("job_id", legacy_data.get("job_id", "unknown")),
            user_id=job_context.get("user_id", legacy_data.get("user_id", "unknown")),
            status=legacy_data.get("status", "unknown"),
            source_filename=invoice_data.source_filename,
            page_count=invoice_data.page_count
        )

        # Build enhanced invoice data
        enhanced_invoice = UKInvoiceDataEnhanced.from_uk_invoice_data(invoice_data)

        # Build validation results
        validation = ValidationResults.from_hmrc_compliance_and_invoice(hmrc_compliance, invoice_data)

        # Build business intelligence
        business_intelligence = BusinessIntelligence.from_invoice_data(invoice_data)

        # Build processing insights
        processing_insights = ProcessingInsights.from_invoice_data_and_context(
            invoice_data, raw_text, job_context
        )

        # Build transformed data
        transformed = {}
        if "mtd_compatible" in legacy_data:
            transformed["mtd_compatible"] = legacy_data["mtd_compatible"]

        return cls(
            metadata=metadata,
            invoice=enhanced_invoice,
            validation=validation,
            business_intelligence=business_intelligence,
            processing_insights=processing_insights,
            transformed=transformed
        )

    @staticmethod
    def _extract_invoice_data_from_legacy(legacy_data: Dict[str, Any]) -> UKInvoiceData:
        """Extract UKInvoiceData from legacy format."""

        extracted_data = legacy_data.get("extracted_data", {})

        # Parse dates
        invoice_date = None
        if extracted_data.get("invoice_date"):
            try:
                invoice_date = datetime.fromisoformat(extracted_data["invoice_date"].replace('Z', '+00:00'))
            except:
                pass

        tax_point_date = None
        if extracted_data.get("tax_point_date"):
            try:
                tax_point_date = datetime.fromisoformat(extracted_data["tax_point_date"].replace('Z', '+00:00'))
            except:
                pass

        due_date = None
        if extracted_data.get("due_date"):
            try:
                due_date = datetime.fromisoformat(extracted_data["due_date"].replace('Z', '+00:00'))
            except:
                pass

        # Parse amounts
        net_amount = Decimal(str(extracted_data.get("amounts", {}).get("net", 0))) if extracted_data.get("amounts",
                                                                                                         {}).get(
            "net") else None
        vat_amount = Decimal(str(extracted_data.get("amounts", {}).get("vat", 0))) if extracted_data.get("amounts",
                                                                                                         {}).get(
            "vat") else None
        total_amount = Decimal(str(extracted_data.get("amounts", {}).get("total", 0))) if extracted_data.get("amounts",
                                                                                                             {}).get(
            "total") else None

        # Build supplier
        supplier_data = extracted_data.get("supplier", {})
        supplier_address = UKAddress(
            raw_address=supplier_data.get("address", ""),
            postcode=extracted_data.get("supplier_postcode")  # If available in other formats
        )

        supplier_contact = ContactInfo(
            email=supplier_data.get("contact", {}).get("email"),
            phone=supplier_data.get("contact", {}).get("phone")
        )

        supplier = UKBusinessEntity(
            name=supplier_data.get("name"),
            vat_number=supplier_data.get("vat_number"),
            address=supplier_address,
            contact=supplier_contact
        )

        # Build customer
        customer_data = extracted_data.get("customer", {})
        customer_address = UKAddress(
            raw_address=customer_data.get("address", "")
        )

        customer_contact = ContactInfo(
            email=customer_data.get("contact", {}).get("email"),
            phone=customer_data.get("contact", {}).get("phone")
        )

        customer = UKBusinessEntity(
            name=customer_data.get("name"),
            vat_number=customer_data.get("vat_number"),
            address=customer_address,
            contact=customer_contact
        )

        # Build HMRC compliance
        hmrc_compliance_data = legacy_data.get("hmrc_compliance", {})
        hmrc_compliance = HMRCComplianceResult(
            passed=hmrc_compliance_data.get("passed", False),
            missing_required_fields=hmrc_compliance_data.get("missing_required_fields", []),
            validation_errors=hmrc_compliance_data.get("validation_errors", []),
            warnings=hmrc_compliance_data.get("warnings", []),
            tax_point_valid=hmrc_compliance_data.get("tax_point_valid", False),
            vat_number_valid=hmrc_compliance_data.get("vat_number_valid", False),
            currency_valid=hmrc_compliance_data.get("currency_valid", False)
        )

        return UKInvoiceData(
            invoice_number=extracted_data.get("invoice_number"),
            invoice_date=invoice_date,
            tax_point_date=tax_point_date,
            vat_number=extracted_data.get("vat_number"),
            vat_number_validated=extracted_data.get("vat_number_validated", False),
            supplier=supplier,
            customer=customer,
            net_amount=net_amount,
            vat_amount=vat_amount,
            total_amount=total_amount,
            currency=extracted_data.get("amounts", {}).get("currency", "GBP"),
            line_items=[],  # Would need proper parsing
            due_date=due_date,
            source_filename=legacy_data.get("metadata", {}).get("source_file"),
            page_count=1,
            hmrc_compliance=hmrc_compliance,
            extraction_confidence=extracted_data.get("extraction_confidence", 0.0),
            data_completeness_score=extracted_data.get("data_completeness", 0.0)
        )