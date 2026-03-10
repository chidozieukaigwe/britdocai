"""
Production-grade test suite for UK Invoice Processing Models.
Comprehensive testing of data models, validation logic, and business rules.
"""
import json
import re
from dataclasses import asdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.unit

# Import models from your file
# Assuming models.py is in the same directory
try:
    from uk_invoice_processing.models.models import (BusinessIntelligence,
                                                     ContactInfo,
                                                     ContactInfoEnhanced,
                                                     HMRCComplianceResult,
                                                     InvoiceLineItem,
                                                     InvoiceLineItemEnhanced,
                                                     InvoiceProcessingMetadata,
                                                     ProcessingInsights,
                                                     UKAddress,
                                                     UKAddressEnhanced,
                                                     UKBusinessEntity,
                                                     UKBusinessEntityEnhanced,
                                                     UKInvoiceData,
                                                     UKInvoiceDataEnhanced,
                                                     UKInvoiceResponse,
                                                     ValidationResults,
                                                     VATRate, VATRateType)
except ImportError:
    # For testing environment
    pass


class TestVATRate:
    """Test VAT rate models and validation."""

    def test_vat_rate_creation(self):
        """Test creating valid VAT rates."""
        # Standard rate
        standard_rate = VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard UK VAT rate",
        )
        assert standard_rate.rate_type == VATRateType.STANDARD
        assert standard_rate.percentage == Decimal("20.0")

        # Reduced rate
        reduced_rate = VATRate(
            rate_type=VATRateType.REDUCED,
            percentage=Decimal("5.0"),
            description="Reduced UK VAT rate",
        )
        assert reduced_rate.rate_type == VATRateType.REDUCED

        # Zero rate
        zero_rate = VATRate(
            rate_type=VATRateType.ZERO,
            percentage=Decimal("0.0"),
            description="Zero-rated goods",
        )
        assert zero_rate.rate_type == VATRateType.ZERO

    def test_vat_rate_validation(self):
        """Test VAT rate validation logic."""
        # Valid standard rate
        VATRate(VATRateType.STANDARD, Decimal("20.0"), "Standard rate")

        # Invalid standard rate should raise error
        with pytest.raises(ValueError):
            VATRate(VATRateType.STANDARD, Decimal("19.0"), "Wrong rate")

        # Valid reduced rate
        VATRate(VATRateType.REDUCED, Decimal("5.0"), "Reduced rate")

        # Invalid reduced rate
        with pytest.raises(ValueError):
            VATRate(VATRateType.REDUCED, Decimal("6.0"), "Wrong rate")

        # Zero, exempt, out_of_scope, reverse_charge should all be 0%
        for rate_type in [
            VATRateType.ZERO,
            VATRateType.EXEMPT,
            VATRateType.OUT_OF_SCOPE,
            VATRateType.REVERSE_CHARGE,
        ]:
            rate = VATRate(rate_type, Decimal("0.0"), "Test")
            assert rate.percentage == Decimal("0.0")

            with pytest.raises(ValueError):
                VATRate(rate_type, Decimal("1.0"), "Should fail")


class TestUKAddress:
    """Test UK address parsing and validation."""

    @pytest.fixture
    def valid_address(self):
        """Create a valid UK address fixture."""
        return UKAddress(
            building_number="123",
            street="Main Street",
            town_city="London",
            postcode="SW1A 1AA",
            country="United Kingdom",
        )

    def test_address_creation(self, valid_address):
        """Test basic address creation."""
        assert valid_address.building_number == "123"
        assert valid_address.street == "Main Street"
        assert valid_address.town_city == "London"
        assert valid_address.country == "United Kingdom"

    def test_postcode_cleaning(self):
        """Test postcode cleaning and formatting."""
        test_cases = [
            ("sw1a1aa", "SW1A 1AA"),  # Lowercase, no space
            ("SW1A1AA", "SW1A 1AA"),  # Uppercase, no space
            ("sw1a 1aa", "SW1A 1AA"),  # Lowercase with space
            ("EC1A 1BB", "EC1A 1BB"),  # Already correct
            ("W1A 0AX", "W1A 0AX"),  # Another correct format
            ("  m1 1aa  ", "M1 1AA"),  # Extra spaces
        ]

        for input_postcode, expected in test_cases:
            address = UKAddress(postcode=input_postcode)
            assert address.postcode == expected

    def test_postcode_validation(self):
        """Test postcode format validation."""
        valid_postcodes = [
            "SW1A 1AA",  # Standard London
            "EC1A 1BB",  # London
            "M1 1AA",  # Manchester
            "B33 8TH",  # Birmingham
            "GIR 0AA",  # Girobank
            "BF1 3AD",  # British Forces
        ]

        invalid_postcodes = [
            "12345",  # Too short
            "SW1A1",  # Invalid format
            "ABC 123",  # Wrong pattern
            "SW1A 1AAA",  # Too long
            "",  # Empty
            None,  # None
        ]

        for postcode in valid_postcodes:
            address = UKAddress(postcode=postcode)
            assert address.postcode_valid == True

        for postcode in invalid_postcodes:
            if postcode:  # Skip None/empty for creation
                address = UKAddress(postcode=postcode)
                assert address.postcode_valid == False

    def test_address_to_string(self):
        """Test address string formatting."""
        # Full address
        address = UKAddress(
            building_number="10",
            street="Downing Street",
            locality="Westminster",
            town_city="London",
            county="Greater London",
            postcode="SW1A 2AA",
            country="United Kingdom",
        )

        expected = "10 Downing Street, Westminster, London, Greater London, SW1A 2AA"
        assert address.to_string() == expected

        # Partial address
        address2 = UKAddress(
            building_name="Buckingham Palace", town_city="London", postcode="SW1A 1AA"
        )

        expected2 = "Buckingham Palace, London, SW1A 1AA"
        assert address2.to_string() == expected2


class TestContactInfo:
    """Test contact information validation."""

    def test_email_validation(self):
        """Test email validation."""
        contact = ContactInfo()

        # Valid emails
        valid_emails = [
            "test@example.com",
            "user.name@domain.co.uk",
            "user+tag@example.org",
            "user@sub.domain.com",
        ]

        for email in valid_emails:
            contact.email = email
            assert contact.validate_email() == True

        # Invalid emails
        invalid_emails = [
            "not-an-email",
            "@no-username.com",
            "no-domain@",
            "spaces in@email.com",
        ]

        for email in invalid_emails:
            contact.email = email
            assert contact.validate_email() == False

    def test_phone_validation(self):
        """Test UK phone number validation."""
        contact = ContactInfo()

        # Valid UK phone numbers
        valid_phones = [
            "+441234567890",  # International format
            "01234567890",  # National format
            "02079460000",  # London number
            "01632960000",  # Other area
            "+44 (0) 1234 567890",  # With formatting
        ]

        for phone in valid_phones:
            contact.phone = phone
            assert contact.validate_phone() == True

        # Invalid phones
        invalid_phones = [
            "12345",  # Too short
            "not-a-phone",  # Non-numeric
            "44 1234567890",  # Missing +
            "",  # Empty
            None,  # None
        ]

        for phone in invalid_phones:
            if phone:
                contact.phone = phone
                assert contact.validate_phone() == False


class TestUKBusinessEntity:
    """Test UK business entity functionality."""

    @pytest.fixture
    def sample_company(self):
        """Create a sample company fixture."""
        address = UKAddress(
            building_number="1",
            street="Victoria Street",
            town_city="London",
            postcode="SW1H 0ET",
            country="United Kingdom",
        )

        contact = ContactInfo(email="info@company.com", phone="02071234567")

        return UKBusinessEntity(
            name="Test Company Ltd",
            trading_name="Test Trading",
            company_number="01234567",  # 8 digits
            vat_number="GB123456789",
            address=address,
            contact=contact,
            entity_type="LTD",
        )

    def test_entity_creation(self, sample_company):
        """Test business entity creation."""
        assert sample_company.name == "Test Company Ltd"
        assert sample_company.trading_name == "Test Trading"
        assert sample_company.entity_type == "LTD"
        assert sample_company.is_vat_registered() == True

    def test_vat_number_cleaning(self):
        """Test VAT number cleaning."""
        test_cases = [
            ("123456789", "GB123456789"),  # No GB prefix
            ("GB123456789", "GB123456789"),  # Already has GB
            ("gb123456789", "GB123456789"),  # Lowercase
            ("GB 123 456 789", "GB123456789"),  # With spaces
        ]

        for input_vat, expected in test_cases:
            entity = UKBusinessEntity(vat_number=input_vat)
            assert entity.vat_number == expected

    def test_company_number_cleaning(self):
        """Test Companies House number cleaning."""
        test_cases = [
            ("01234567", "01234567"),  # Standard 8-digit
            ("01234567 ", "01234567"),  # Trailing space
            ("01 23 45 67", "01234567"),  # With spaces
            ("CRN01234567", "01234567"),  # With prefix
            ("CompanyNo01234567", "01234567"),  # With longer prefix
        ]

        for input_crn, expected in test_cases:
            entity = UKBusinessEntity(company_number=input_crn)
            assert entity.company_number == expected

    def test_vat_registration_check(self):
        """Test VAT registration validation."""
        # Valid VAT numbers (these will get GB prefix added automatically)
        valid_vats = [
            "123456789",  # 9 digits - will become GB123456789
            "123456789012",  # 12 digits - will become GB123456789012
            "GD001",  # Government - will become GBGD001
            "HA001",  # Health authority - will become GBHA001
            "GB123456789",  # Already has GB prefix
            "GB123456789012",  # Already has GB prefix (12 digits)
            "GBGD001",  # Already has GBGD prefix
            "GBHA001",  # Already has GBHA prefix
        ]

        for vat in valid_vats:
            entity = UKBusinessEntity(vat_number=vat)
            # All of these should be valid after cleaning
            assert (
                entity.is_vat_registered() == True
            ), f"Should be valid: {vat} -> {entity.vat_number}"

        # Invalid VAT numbers (even after cleaning)
        invalid_vats = [
            "123",  # Too short - becomes GB123 (not 9, 12, or GD/HA format)
            "ABCDEFGHI",  # Non-numeric - becomes GBABCDEFGHI (no digits)
            "12345678",  # 8 digits - becomes GB12345678 (not 9 or 12)
            "1234567890",  # 10 digits - becomes GB1234567890 (not 9 or 12)
            "12345678901",  # 11 digits - becomes GB12345678901 (not 9 or 12)
            "GD12",  # GD with 2 digits - becomes GBGD12 (needs 3 digits after GD)
            "HA1234",  # HA with 4 digits - becomes GBHA1234 (needs 3 digits after HA)
            "GB123",  # Already has GB but too short
            "GBABCDEFGHI",  # Already has GB but non-numeric
            "",  # Empty string
            "   ",  # Only spaces
        ]

        for vat in invalid_vats:
            entity = UKBusinessEntity(vat_number=vat)
            assert (
                entity.is_vat_registered() == False
            ), f"Should be invalid: {vat} -> {entity.vat_number}"

        # Test None separately
        entity_none = UKBusinessEntity(vat_number=None)
        assert entity_none.is_vat_registered() == False

        # Test that cleaning works
        test_cases = [
            ("123456789", "GB123456789"),
            ("gb123456789", "GB123456789"),
            ("GB 123 456 789", "GB123456789"),
            ("gd001", "GBGD001"),
            ("ha001", "GBHA001"),
        ]

        for input_vat, expected_cleaned in test_cases:
            entity = UKBusinessEntity(vat_number=input_vat)
            assert (
                entity.vat_number == expected_cleaned
            ), f"Cleaning failed: {input_vat} -> {entity.vat_number}"


class TestInvoiceLineItem:
    """Test invoice line item calculations and validation."""

    @pytest.fixture
    def vat_rate_standard(self):
        """Create standard VAT rate fixture."""
        return VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard rate",
        )

    @pytest.fixture
    def valid_line_item(self, vat_rate_standard):
        """Create a valid line item fixture."""
        return InvoiceLineItem(
            line_number=1,
            description="Test Product",
            quantity=Decimal("2"),
            unit_price=Decimal("100.00"),
            net_amount=Decimal("200.00"),
            vat_rate=vat_rate_standard,
            vat_amount=Decimal("40.00"),
            line_total=Decimal("240.00"),
            unit_of_measure="each",
        )

    def test_line_item_creation(self, valid_line_item, vat_rate_standard):
        """Test line item creation."""
        assert valid_line_item.line_number == 1
        assert valid_line_item.description == "Test Product"
        assert valid_line_item.quantity == Decimal("2")
        assert valid_line_item.unit_price == Decimal("100.00")
        assert valid_line_item.net_amount == Decimal("200.00")
        assert valid_line_item.vat_amount == Decimal("40.00")
        assert valid_line_item.line_total == Decimal("240.00")
        assert valid_line_item.vat_rate == vat_rate_standard

    def test_line_item_calculation_validation(self, vat_rate_standard):
        """Test automatic calculation validation."""
        # Valid calculations
        InvoiceLineItem(
            line_number=1,
            description="Valid Item",
            quantity=Decimal("3"),
            unit_price=Decimal("50.00"),
            net_amount=Decimal("150.00"),  # 3 * 50 = 150
            vat_rate=vat_rate_standard,
            vat_amount=Decimal("30.00"),  # 150 * 20% = 30
            line_total=Decimal("180.00"),  # 150 + 30 = 180
        )

        # Test net amount mismatch
        with pytest.raises(ValueError, match="Net amount mismatch"):
            InvoiceLineItem(
                line_number=2,
                description="Invalid Net",
                quantity=Decimal("2"),
                unit_price=Decimal("100.00"),
                net_amount=Decimal("250.00"),  # Should be 200
                vat_rate=vat_rate_standard,
                vat_amount=Decimal("40.00"),
                line_total=Decimal("240.00"),
            )

        # Test VAT amount mismatch
        with pytest.raises(ValueError, match="VAT amount mismatch"):
            InvoiceLineItem(
                line_number=3,
                description="Invalid VAT",
                quantity=Decimal("1"),
                unit_price=Decimal("100.00"),
                net_amount=Decimal("100.00"),
                vat_rate=vat_rate_standard,
                vat_amount=Decimal("25.00"),  # Should be 20
                line_total=Decimal("125.00"),
            )

        # Test line total mismatch
        with pytest.raises(ValueError, match="Line total mismatch"):
            InvoiceLineItem(
                line_number=4,
                description="Invalid Total",
                quantity=Decimal("1"),
                unit_price=Decimal("100.00"),
                net_amount=Decimal("100.00"),
                vat_rate=vat_rate_standard,
                vat_amount=Decimal("20.00"),
                line_total=Decimal("130.00"),  # Should be 120
            )

    def test_line_item_with_tolerance(self, vat_rate_standard):
        """Test line items with calculation tolerance."""
        # Should pass with small rounding differences
        InvoiceLineItem(
            line_number=1,
            description="Rounded Item",
            quantity=Decimal("1.333"),
            unit_price=Decimal("75.25"),
            net_amount=Decimal("100.31"),  # 1.333 * 75.25 = 100.30825 ≈ 100.31
            vat_rate=vat_rate_standard,
            vat_amount=Decimal("20.06"),  # 100.31 * 20% = 20.062 ≈ 20.06
            line_total=Decimal("120.37"),  # 100.31 + 20.06 = 120.37
        )


class TestHMRCComplianceResult:
    """Test HMRC compliance result functionality."""

    @pytest.fixture
    def compliant_result(self):
        """Create a compliant result fixture."""
        return HMRCComplianceResult(
            passed=True,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[{"field": "postcode", "message": "Format validated"}],
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=True,
        )

    @pytest.fixture
    def non_compliant_result(self):
        """Create a non-compliant result fixture."""
        return HMRCComplianceResult(
            passed=False,
            missing_required_fields=["vat_number", "supplier_address"],
            validation_errors=[
                {"field": "vat_number", "message": "Invalid format"},
                {"field": "total_amount", "message": "Doesn't match line items"},
            ],
            warnings=[{"field": "currency", "message": "Assuming GBP"}],
            tax_point_valid=False,
            vat_number_valid=False,
            currency_valid=True,
        )

    def test_compliance_result_creation(self, compliant_result):
        """Test compliance result creation."""
        assert compliant_result.passed == True
        assert compliant_result.tax_point_valid == True
        assert compliant_result.vat_number_valid == True
        assert compliant_result.currency_valid == True
        assert len(compliant_result.missing_required_fields) == 0
        assert len(compliant_result.validation_errors) == 0

    def test_compliance_score_calculation(self):
        """Test compliance score calculation."""
        # Perfect compliance
        perfect = HMRCComplianceResult(
            passed=True,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[],  # Less than 3 warnings
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=True,
        )
        assert perfect._calculate_score() == 100.0

        # Partial compliance
        partial = HMRCComplianceResult(
            passed=False,
            missing_required_fields=["vat_number"],
            validation_errors=[{"field": "total", "message": "error"}],
            warnings=[{"field": "postcode", "message": "warning"}],
            tax_point_valid=True,
            vat_number_valid=False,
            currency_valid=True,
        )
        score = partial._calculate_score()
        assert 0 <= score <= 100

        # All failures
        failed = HMRCComplianceResult(
            passed=False,
            missing_required_fields=["field1", "field2"],
            validation_errors=[{"error": "major"}],
            warnings=[{"warn": "1"}, {"warn": "2"}, {"warn": "3"}],  # Exactly 3
            tax_point_valid=False,
            vat_number_valid=False,
            currency_valid=False,
        )
        assert failed._calculate_score() == 0.0

    def test_to_dict_serialization(self, compliant_result):
        """Test dictionary serialization."""
        result_dict = compliant_result.to_dict()

        assert "passed" in result_dict
        assert "missing_required_fields" in result_dict
        assert "validation_errors" in result_dict
        assert "warnings" in result_dict
        assert "tax_point_valid" in result_dict
        assert "vat_number_valid" in result_dict
        assert "currency_valid" in result_dict
        assert "overall_score" in result_dict

        # Check types
        assert isinstance(result_dict["missing_required_fields"], list)
        assert isinstance(result_dict["validation_errors"], list)
        assert isinstance(result_dict["overall_score"], float)


class TestUKInvoiceData:
    """Test complete UK invoice data model."""

    @pytest.fixture
    def vat_rate_standard(self):
        """Create standard VAT rate fixture."""
        return VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard rate",
        )

    @pytest.fixture
    def vat_rate_reduced(self):
        """Create reduced VAT rate fixture."""
        return VATRate(
            rate_type=VATRateType.REDUCED,
            percentage=Decimal("5.0"),
            description="Reduced rate",
        )

    @pytest.fixture
    def sample_supplier(self):
        """Create sample supplier fixture."""
        address = UKAddress(
            building_number="1",
            street="Supplier Street",
            town_city="London",
            postcode="SW1A 1AA",
            country="United Kingdom",
        )

        contact = ContactInfo(email="supplier@example.com", phone="02071234567")

        return UKBusinessEntity(
            name="Supplier Company Ltd",
            vat_number="GB123456789",
            address=address,
            contact=contact,
        )

    @pytest.fixture
    def sample_customer(self):
        """Create sample customer fixture."""
        address = UKAddress(
            building_number="123",
            street="Customer Road",
            town_city="Manchester",
            postcode="M1 1AA",
            country="United Kingdom",
        )

        return UKBusinessEntity(name="Customer Company Ltd", address=address)

    @pytest.fixture
    def sample_line_items(self, vat_rate_standard, vat_rate_reduced):
        """Create sample line items fixture."""
        return [
            InvoiceLineItem(
                line_number=1,
                description="Product A",
                quantity=Decimal("2"),
                unit_price=Decimal("100.00"),
                net_amount=Decimal("200.00"),
                vat_rate=vat_rate_standard,
                vat_amount=Decimal("40.00"),
                line_total=Decimal("240.00"),
            ),
            InvoiceLineItem(
                line_number=2,
                description="Service B",
                quantity=Decimal("1"),
                unit_price=Decimal("200.00"),
                net_amount=Decimal("200.00"),
                vat_rate=vat_rate_reduced,
                vat_amount=Decimal("10.00"),
                line_total=Decimal("210.00"),
            ),
        ]

    @pytest.fixture
    def complete_invoice(self, sample_supplier, sample_customer, sample_line_items):
        """Create a complete invoice fixture."""
        return UKInvoiceData(
            invoice_number="INV-2023-001",
            invoice_date=datetime(2023, 10, 1),
            tax_point_date=datetime(2023, 10, 1),
            supplier=sample_supplier,
            customer=sample_customer,
            line_items=sample_line_items,
            currency="GBP",
        )

    def test_invoice_creation(self, complete_invoice):
        """Test invoice creation and basic properties."""
        assert complete_invoice.invoice_number == "INV-2023-001"
        assert complete_invoice.currency == "GBP"
        assert len(complete_invoice.line_items) == 2
        assert complete_invoice.supplier.name == "Supplier Company Ltd"
        assert complete_invoice.customer.name == "Customer Company Ltd"

    def test_invoice_amount_calculation(self, complete_invoice):
        """Test automatic amount calculations."""
        complete_invoice._calculate_amounts()

        # Net amount should be sum of line item nets
        assert complete_invoice.net_amount == Decimal("400.00")  # 200 + 200

        # VAT amount should be sum of line item VATs
        assert complete_invoice.vat_amount == Decimal("50.00")  # 40 + 10

        # Total should be net + VAT
        assert complete_invoice.total_amount == Decimal("450.00")  # 400 + 50

        # VAT rates present should include both rates
        assert len(complete_invoice.vat_rates_present) == 2
        rate_types = {rate.rate_type for rate in complete_invoice.vat_rates_present}
        assert VATRateType.STANDARD in rate_types
        assert VATRateType.REDUCED in rate_types

    def test_invoice_post_init(self, complete_invoice):
        """Test post-initialization calculations."""
        # These should be calculated automatically
        assert complete_invoice.net_amount == Decimal("400.00")
        assert complete_invoice.vat_amount == Decimal("50.00")
        assert complete_invoice.total_amount == Decimal("450.00")
        assert len(complete_invoice.vat_rates_present) == 2

    def test_data_completeness_calculation(self):
        """Test data completeness score calculation."""
        # Empty invoice
        empty_invoice = UKInvoiceData()
        assert empty_invoice.data_completeness_score == 0.0

        # Partially complete invoice
        partial_invoice = UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(name="Supplier Ltd"),
            total_amount=Decimal("100.00"),
        )

        # 4 out of 8 fields = 50%
        assert partial_invoice.data_completeness_score == 50.0

        # Complete invoice
        complete = UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(name="S", address=UKAddress(street="Test")),
            customer=UKBusinessEntity(name="C"),
            total_amount=Decimal("100"),
            vat_amount=Decimal("20"),
            net_amount=Decimal("80"),
        )
        # 8 out of 8 fields = 100%
        assert complete.data_completeness_score == 100.0

    def test_to_mtd_format(self, complete_invoice):
        """Test MTD format conversion."""
        mtd_data = complete_invoice.to_mtd_format()

        # Check structure
        assert "invoice" in mtd_data
        assert "supplier" in mtd_data
        assert "customer" in mtd_data
        assert "financials" in mtd_data
        assert "lineItems" in mtd_data
        assert "compliance" in mtd_data
        assert "metadata" in mtd_data

        # Check specific fields
        assert mtd_data["invoice"]["invoiceNumber"] == "INV-2023-001"
        assert mtd_data["invoice"]["currency"] == "GBP"
        assert mtd_data["supplier"]["name"] == "Supplier Company Ltd"
        assert len(mtd_data["lineItems"]) == 2

        # Check financials
        assert mtd_data["financials"]["netAmount"] == 400.0
        assert mtd_data["financials"]["vatAmount"] == 50.0
        assert mtd_data["financials"]["totalAmount"] == 450.0

    def test_to_dict_serialization(self, complete_invoice):
        """Test dictionary serialization."""
        invoice_dict = complete_invoice.to_dict()

        # Check structure
        assert "invoice_number" in invoice_dict
        assert "invoice_date" in invoice_dict
        assert "supplier" in invoice_dict
        assert "customer" in invoice_dict
        assert "line_items" in invoice_dict
        assert "amounts" in invoice_dict
        assert "hmrc_compliance" in invoice_dict

        # Check ISO format dates
        if complete_invoice.invoice_date:
            assert "T" in invoice_dict["invoice_date"]  # ISO format includes T

        # Check amounts are converted to float
        amounts = invoice_dict["amounts"]
        if amounts["net"]:
            assert isinstance(amounts["net"], float)
        if amounts["vat"]:
            assert isinstance(amounts["vat"], float)

    def test_invoice_with_payment_info(self):
        """Test invoice with payment information."""
        invoice = UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime(2023, 10, 1),
            total_amount=Decimal("120.00"),
            amount_paid=Decimal("50.00"),
            payment_terms="Net 30",
            due_date=datetime(2023, 10, 31),
            payment_method="Bank Transfer",
        )

        invoice._calculate_amounts()
        assert invoice.amount_due == Decimal("70.00")  # 120 - 50
        assert invoice.payment_terms == "Net 30"
        assert invoice.due_date.year == 2023
        assert invoice.due_date.month == 10
        assert invoice.payment_method == "Bank Transfer"


class TestEnhancedModels:
    """Test enhanced model conversions."""

    @pytest.fixture
    def sample_invoice(self):
        """Create a sample invoice for enhancement tests."""
        address = UKAddress(
            building_number="1",
            street="Test Street",
            town_city="London",
            postcode="SW1A 1AA",
        )

        supplier = UKBusinessEntity(
            name="Test Supplier Ltd", vat_number="GB123456789", address=address
        )

        vat_rate = VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard",
        )

        line_item = InvoiceLineItem(
            line_number=1,
            description="Test Item",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            net_amount=Decimal("100.00"),
            vat_rate=vat_rate,
            vat_amount=Decimal("20.00"),
            line_total=Decimal("120.00"),
        )

        return UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            supplier=supplier,
            customer=UKBusinessEntity(name="Customer Ltd"),
            line_items=[line_item],
            total_amount=Decimal("120.00"),
        )

    def test_uk_address_enhanced_conversion(self):
        """Test UKAddress to UKAddressEnhanced conversion."""
        address = UKAddress(
            building_number="123",
            street="Main St",
            town_city="London",
            postcode="SW1A 1AA",
        )

        enhanced = UKAddressEnhanced.from_uk_address(address)

        assert enhanced.components["building_number"] == "123"
        assert enhanced.components["street"] == "Main St"
        assert enhanced.components["town_city"] == "London"
        assert enhanced.components["postcode"] == "SW1A 1AA"
        assert enhanced.formatted is not None
        assert enhanced.validated == address.postcode_valid

    def test_contact_info_enhanced_conversion(self):
        """Test ContactInfo to ContactInfoEnhanced conversion."""
        contact = ContactInfo(email="test@example.com", phone="02071234567")

        enhanced = ContactInfoEnhanced.from_contact_info(contact)

        assert enhanced.email == "test@example.com"
        assert enhanced.phone == "02071234567"
        assert enhanced.email_valid == contact.validate_email()
        assert enhanced.phone_valid == contact.validate_phone()

    def test_business_entity_enhanced_conversion(self):
        """Test UKBusinessEntity to enhanced conversion."""
        entity = UKBusinessEntity(
            name="Test Ltd", vat_number="GB123456789", company_number="01234567"
        )

        enhanced = UKBusinessEntityEnhanced.from_uk_business_entity(entity)

        assert enhanced.identification["name"] == "Test Ltd"
        assert enhanced.identification["vat_number"] == "GB123456789"
        assert enhanced.identification["company_number"] == "01234567"
        assert enhanced.identification["vat_registered"] == True

    def test_invoice_line_item_enhanced_conversion(self):
        """Test InvoiceLineItem to enhanced conversion."""
        vat_rate = VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard",
        )

        item = InvoiceLineItem(
            line_number=1,
            description="Test Product",
            quantity=Decimal("3"),
            unit_price=Decimal("33.33"),
            net_amount=Decimal("99.99"),
            vat_rate=vat_rate,
            vat_amount=Decimal("20.00"),
            line_total=Decimal("119.99"),
        )

        enhanced = InvoiceLineItemEnhanced.from_invoice_line_item(item, 1)

        assert enhanced.id == "line_1"
        assert enhanced.position == 1
        assert enhanced.description == "Test Product"
        assert enhanced.quantity["value"] == 3.0
        assert enhanced.price["unit"] == 33.33
        assert enhanced.vat["rate"] == 20.0
        assert enhanced.totals["net"] == 99.99
        assert enhanced.totals["gross"] == 119.99

    def test_invoice_data_enhanced_conversion(self, sample_invoice):
        """Test UKInvoiceData to enhanced conversion."""
        enhanced = UKInvoiceDataEnhanced.from_uk_invoice_data(sample_invoice)

        # Check structure
        assert "legal" in asdict(enhanced)
        assert "entities" in asdict(enhanced)
        assert "transaction" in asdict(enhanced)

        # Check legal section
        assert enhanced.legal["identification"]["invoice_number"] == "INV-001"

        # Check entities
        assert "supplier" in enhanced.entities
        assert "customer" in enhanced.entities
        assert (
            enhanced.entities["supplier"].identification["name"] == "Test Supplier Ltd"
        )

        # Check transaction
        assert len(enhanced.transaction["line_items"]) == 1
        assert enhanced.transaction["summary"]["item_count"] == 1


class TestValidationResults:
    """Test validation results generation."""

    @pytest.fixture
    def sample_hmrc_compliance(self):
        """Create sample HMRC compliance result."""
        return HMRCComplianceResult(
            passed=True,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[{"field": "postcode", "message": "Format warning"}],
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=True,
        )

    @pytest.fixture
    def sample_invoice_for_validation(self):
        """Create sample invoice for validation tests."""
        return UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(
                name="Supplier Ltd",
                vat_number="GB123456789",
                address=UKAddress(postcode="SW1A 1AA"),
            ),
            total_amount=Decimal("120.00"),
            vat_amount=Decimal("20.00"),
            net_amount=Decimal("100.00"),
            extraction_confidence=0.85,
            data_completeness_score=75.0,
        )

    def test_validation_results_creation(
        self, sample_hmrc_compliance, sample_invoice_for_validation
    ):
        """Test validation results creation."""
        validation = ValidationResults.from_hmrc_compliance_and_invoice(
            sample_hmrc_compliance, sample_invoice_for_validation
        )

        # Check structure
        assert "hmrc_compliance" in asdict(validation)
        assert "quality_scores" in asdict(validation)
        assert "issues" in asdict(validation)
        assert "suggestions" in asdict(validation)

        # Check HMRC compliance
        assert validation.hmrc_compliance["status"] == "compliant"
        assert validation.hmrc_compliance["score"] > 0

        # Check quality scores
        scores = validation.quality_scores
        assert "extraction_confidence" in scores
        assert "data_completeness" in scores
        assert "calculation_accuracy" in scores
        assert "supplier_verification" in scores

        # Check issues structure
        assert "critical" in validation.issues
        assert "warnings" in validation.issues
        assert "info" in validation.issues

    def test_calculation_accuracy(self):
        """Test calculation accuracy scoring."""
        # Create invoice with correct calculations
        invoice = UKInvoiceData(
            net_amount=Decimal("100.00"),
            vat_amount=Decimal("20.00"),
            total_amount=Decimal("120.00"),  # 100 + 20 = 120
        )

        validation = ValidationResults()
        accuracy = validation._calculate_calculation_accuracy(invoice)
        assert accuracy == 100.0  # Perfect calculation

        # Create invoice with incorrect total
        invoice2 = UKInvoiceData(
            net_amount=Decimal("100.00"),
            vat_amount=Decimal("20.00"),
            total_amount=Decimal("125.00"),  # Should be 120
        )

        accuracy2 = validation._calculate_calculation_accuracy(invoice2)
        assert accuracy2 < 100.0  # Less than perfect

    def test_supplier_verification_score(self):
        """Test supplier verification scoring."""
        # No supplier
        invoice = UKInvoiceData()
        validation = ValidationResults()
        score = validation._calculate_supplier_verification_score(invoice)
        assert score == 0.0

        # Supplier with all details
        supplier = UKBusinessEntity(
            name="Test Ltd",
            vat_number="GB123456789",
            company_number="01234567",
            address=UKAddress(postcode="SW1A 1AA"),
        )
        invoice2 = UKInvoiceData(supplier=supplier)
        score2 = validation._calculate_supplier_verification_score(invoice2)
        assert score2 == 100.0  # All points

        # Supplier with partial details
        supplier3 = UKBusinessEntity(name="Partial Ltd")
        invoice3 = UKInvoiceData(supplier=supplier3)
        score3 = validation._calculate_supplier_verification_score(invoice3)
        assert 0 < score3 < 100.0


class TestBusinessIntelligence:
    """Test business intelligence generation."""

    @pytest.fixture
    def sample_invoice_for_bi(self):
        """Create sample invoice for business intelligence tests."""
        return UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime(2023, 10, 1),
            due_date=datetime(2023, 10, 31),
            supplier=UKBusinessEntity(
                name="Office Supplies Ltd", vat_number="GB123456789"
            ),
            line_items=[
                InvoiceLineItem(
                    line_number=1,
                    description="Office paper",
                    quantity=Decimal("5"),
                    unit_price=Decimal("20.00"),
                    net_amount=Decimal("100.00"),
                    vat_rate=VATRate(
                        rate_type=VATRateType.STANDARD,
                        percentage=Decimal("20.0"),
                        description="Standard",
                    ),
                    vat_amount=Decimal("20.00"),
                    line_total=Decimal("120.00"),
                )
            ],
            total_amount=Decimal("120.00"),
            vat_amount=Decimal("20.00"),
            net_amount=Decimal("100.00"),
            is_vat_invoice=True,
        )

    def test_business_intelligence_creation(self, sample_invoice_for_bi):
        """Test business intelligence creation."""
        bi = BusinessIntelligence.from_invoice_data(sample_invoice_for_bi)

        # Check structure
        assert "accounting" in asdict(bi)
        assert "cash_flow" in asdict(bi)
        assert "supplier_insights" in asdict(bi)
        assert "vat_optimization" in asdict(bi)

        # Check accounting
        assert bi.accounting["ready_for_export"] == True
        assert bi.accounting["expense_category"] == "office_supplies"
        assert bi.accounting["suggested_accounting_code"] == "EX001"

        # Check cash flow
        assert bi.cash_flow["days_until_due"] == 30  # Oct 1 to Oct 31
        assert bi.cash_flow["payment_priority"] == 3  # 30 days

        # Check supplier insights
        assert bi.supplier_insights["category"] == "vat_registered"

        # Check VAT optimization
        assert bi.vat_optimization["reclaimable_amount"] == 20.0

    def test_expense_categorization(self):
        """Test expense category prediction."""
        # Office supplies
        office_invoice = UKInvoiceData(
            line_items=[
                InvoiceLineItem(
                    line_number=1,
                    description="Paper and pens for office use",
                    quantity=Decimal("1"),
                    unit_price=Decimal("100.00"),
                    net_amount=Decimal("100.00"),
                    vat_rate=VATRate(VATRateType.STANDARD, Decimal("20.0"), ""),
                    vat_amount=Decimal("20.00"),
                    line_total=Decimal("120.00"),
                )
            ]
        )

        bi = BusinessIntelligence.from_invoice_data(office_invoice)
        assert bi.accounting["expense_category"] == "office_supplies"

        # Software
        software_invoice = UKInvoiceData(
            line_items=[
                InvoiceLineItem(
                    line_number=1,
                    description="Software license subscription",
                    quantity=Decimal("1"),
                    unit_price=Decimal("200.00"),
                    net_amount=Decimal("200.00"),
                    vat_rate=VATRate(VATRateType.STANDARD, Decimal("20.0"), ""),
                    vat_amount=Decimal("40.00"),
                    line_total=Decimal("240.00"),
                )
            ]
        )

        bi2 = BusinessIntelligence.from_invoice_data(software_invoice)
        assert bi2.accounting["expense_category"] == "software"

        # Consulting
        consulting_invoice = UKInvoiceData(
            line_items=[
                InvoiceLineItem(
                    line_number=1,
                    description="Professional consulting services",
                    quantity=Decimal("10"),
                    unit_price=Decimal("50.00"),
                    net_amount=Decimal("500.00"),
                    vat_rate=VATRate(VATRateType.STANDARD, Decimal("20.0"), ""),
                    vat_amount=Decimal("100.00"),
                    line_total=Decimal("600.00"),
                )
            ]
        )

        bi3 = BusinessIntelligence.from_invoice_data(consulting_invoice)
        assert bi3.accounting["expense_category"] == "consulting"

    def test_payment_priority_calculation(self):
        """Test payment priority calculation."""
        # Due in 5 days
        assert BusinessIntelligence._calculate_payment_priority(5) == 1

        # Due in 10 days
        assert BusinessIntelligence._calculate_payment_priority(10) == 2

        # Due in 25 days
        assert BusinessIntelligence._calculate_payment_priority(25) == 3

        # Due in 45 days
        assert BusinessIntelligence._calculate_payment_priority(45) == 4

        # Due in 90 days
        assert BusinessIntelligence._calculate_payment_priority(90) == 5

        # No due date
        assert BusinessIntelligence._calculate_payment_priority(None) is None

    def test_ready_for_export_check(self):
        """Test ready for export check."""
        # Complete invoice
        complete = UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(name="Supplier Ltd"),
            total_amount=Decimal("100.00"),
        )
        assert BusinessIntelligence._is_ready_for_export(complete) == True

        # Missing invoice number
        incomplete1 = UKInvoiceData(
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(name="Supplier Ltd"),
            total_amount=Decimal("100.00"),
        )
        assert BusinessIntelligence._is_ready_for_export(incomplete1) == False

        # Missing supplier name
        incomplete2 = UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            total_amount=Decimal("100.00"),
        )
        assert BusinessIntelligence._is_ready_for_export(incomplete2) == False


class TestProcessingInsights:
    """Test processing insights generation."""

    @pytest.fixture
    def sample_invoice_for_insights(self):
        """Create sample invoice for processing insights tests."""
        return UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(name="Supplier Ltd"),
            total_amount=Decimal("100.00"),
            vat_amount=Decimal("20.00"),
            line_items=[
                InvoiceLineItem(
                    line_number=1,
                    description="Test",
                    quantity=Decimal("1"),
                    unit_price=Decimal("100.00"),
                    net_amount=Decimal("100.00"),
                    vat_rate=VATRate(VATRateType.STANDARD, Decimal("20.0"), ""),
                    vat_amount=Decimal("20.00"),
                    line_total=Decimal("120.00"),
                )
            ],
            extraction_confidence=0.75,
            page_count=2,
            raw_zone_assignments={"zone1": "value1"},
            raw_entity_tags={"entity_types": ["date", "amount"]},
        )

    def test_processing_insights_creation(self, sample_invoice_for_insights):
        """Test processing insights creation."""
        raw_text = "Invoice INV-001 for Supplier Ltd"
        job_context = {"job_id": "123", "user_id": "user1"}

        insights = ProcessingInsights.from_invoice_data_and_context(
            sample_invoice_for_insights, raw_text, job_context
        )

        # Check structure
        assert "extraction_summary" in asdict(insights)
        assert "confidence_breakdown" in asdict(insights)
        assert "improvement_opportunities" in asdict(insights)
        assert "raw_data_references" in asdict(insights)

        # Check extraction summary
        summary = insights.extraction_summary
        assert "methods_used" in summary
        assert "pages_processed" in summary
        assert "extraction_quality" in summary
        assert "uk_invoice_detected" in summary

        # Check confidence breakdown
        breakdown = insights.confidence_breakdown
        assert "invoice_number" in breakdown
        assert "dates" in breakdown
        assert "supplier" in breakdown
        assert "amounts" in breakdown

        # Check raw data references
        references = insights.raw_data_references
        if raw_text:
            assert "text_sample" in references
        if sample_invoice_for_insights.raw_zone_assignments:
            assert "zone_count" in references
        if sample_invoice_for_insights.raw_entity_tags:
            assert "entity_types" in references

    def test_uk_invoice_detection(self):
        """Test UK invoice detection logic."""
        # Clearly UK invoice
        uk_invoice = UKInvoiceData(
            currency="GBP",
            vat_number="GB123456789",
            supplier=UKBusinessEntity(address=UKAddress(country="United Kingdom")),
        )
        assert ProcessingInsights._is_uk_invoice(uk_invoice) == True

        # Probably UK (2 indicators)
        probable_uk = UKInvoiceData(
            currency="GBP",
            supplier=UKBusinessEntity(address=UKAddress(country="United Kingdom")),
        )
        assert ProcessingInsights._is_uk_invoice(probable_uk) == True

        # Possibly UK (1 indicator)
        possible_uk = UKInvoiceData(
            currency="GBP",
            supplier=UKBusinessEntity(address=UKAddress(country="USA")),  # Not UK
        )
        assert ProcessingInsights._is_uk_invoice(possible_uk) == False

        # Not UK
        not_uk = UKInvoiceData(
            currency="USD",
            vat_number="US123456789",  # Not GB
            supplier=UKBusinessEntity(address=UKAddress(country="USA")),
        )
        assert ProcessingInsights._is_uk_invoice(not_uk) == False


class TestUKInvoiceResponse:
    """Test complete UK invoice response."""

    @pytest.fixture
    def sample_invoice(self):
        """Create a sample invoice for enhancement tests."""
        address = UKAddress(
            building_number="1",
            street="Test Street",
            town_city="London",
            postcode="SW1A 1AA",
        )

        supplier = UKBusinessEntity(
            name="Test Supplier Ltd", vat_number="GB123456789", address=address
        )

        vat_rate = VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard",
        )

        line_item = InvoiceLineItem(
            line_number=1,
            description="Test Item",
            quantity=Decimal("2"),
            unit_price=Decimal("50.00"),
            net_amount=Decimal("100.00"),
            vat_rate=vat_rate,
            vat_amount=Decimal("20.00"),
            line_total=Decimal("120.00"),
        )

        return UKInvoiceData(
            invoice_number="INV-001",
            invoice_date=datetime.now(),
            supplier=supplier,
            customer=UKBusinessEntity(name="Customer Ltd"),
            line_items=[line_item],
            total_amount=Decimal("120.00"),
        )

    @pytest.fixture
    def sample_invoice_response(self, sample_invoice):
        """Create sample invoice response."""
        metadata = InvoiceProcessingMetadata(
            job_id="job123",
            user_id="user456",
            status="success",
            source_filename="invoice.pdf",
            page_count=1,
        )

        invoice_enhanced = UKInvoiceDataEnhanced.from_uk_invoice_data(sample_invoice)

        hmrc_compliance = HMRCComplianceResult(
            passed=True,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[],
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=True,
        )

        validation = ValidationResults.from_hmrc_compliance_and_invoice(
            hmrc_compliance, sample_invoice
        )

        business_intelligence = BusinessIntelligence.from_invoice_data(sample_invoice)

        processing_insights = ProcessingInsights.from_invoice_data_and_context(
            sample_invoice, "Sample raw text", {"job_id": "123"}
        )

        return UKInvoiceResponse(
            metadata=metadata,
            invoice=invoice_enhanced,
            validation=validation,
            business_intelligence=business_intelligence,
            processing_insights=processing_insights,
            transformed={"export": "ready"},
        )

    def test_invoice_response_creation(self, sample_invoice_response):
        """Test invoice response creation."""
        response = sample_invoice_response

        # Check all components exist
        assert response.metadata is not None
        assert response.invoice is not None
        assert response.validation is not None
        assert response.business_intelligence is not None
        assert response.processing_insights is not None
        assert response.transformed is not None

        # Check metadata
        assert response.metadata.job_id == "job123"
        assert response.metadata.user_id == "user456"
        assert response.metadata.status == "success"
        assert response.metadata.uk_specialized == True

    def test_invoice_response_to_dict(self, sample_invoice_response):
        """Test invoice response serialization to dictionary."""
        response_dict = sample_invoice_response.to_dict()

        # Check top-level structure
        assert "metadata" in response_dict
        assert "invoice" in response_dict
        assert "validation" in response_dict
        assert "business_intelligence" in response_dict
        assert "processing_insights" in response_dict
        assert "transformed" in response_dict

        # Check metadata structure
        metadata = response_dict["metadata"]
        assert "processing" in metadata
        assert "source" in metadata

        # Check processing metadata
        processing = metadata["processing"]
        assert processing["job_id"] == "job123"
        assert processing["user_id"] == "user456"
        assert processing["status"] == "success"
        assert processing["uk_specialized"] == True

        # Check invoice structure
        invoice = response_dict["invoice"]
        assert "legal" in invoice
        assert "entities" in invoice
        assert "transaction" in invoice

        # Check entities are properly serialized
        entities = invoice["entities"]
        assert "supplier" in entities
        assert "customer" in entities
        assert "identification" in entities["supplier"]
        assert "address" in entities["supplier"]
        assert "contact" in entities["supplier"]

        # Check transaction line items
        transaction = invoice["transaction"]
        assert "line_items" in transaction
        assert len(transaction["line_items"]) == 1

        # Check validation structure
        validation = response_dict["validation"]
        assert "hmrc_compliance" in validation
        assert "quality_scores" in validation
        assert "issues" in validation
        assert "suggestions" in validation

        # Check business intelligence
        bi = response_dict["business_intelligence"]
        assert "accounting" in bi
        assert "cash_flow" in bi
        assert "supplier_insights" in bi
        assert "vat_optimization" in bi

        # Check processing insights
        insights = response_dict["processing_insights"]
        assert "extraction_summary" in insights
        assert "confidence_breakdown" in insights
        assert "improvement_opportunities" in insights
        assert "raw_data_references" in insights

    def test_response_json_serialization(self, sample_invoice_response):
        """Test that response can be serialized to JSON."""
        response_dict = sample_invoice_response.to_dict()

        # This should not raise any exceptions
        json_str = json.dumps(response_dict, default=str)

        # Should be valid JSON
        parsed = json.loads(json_str)
        assert isinstance(parsed, dict)

        # Check some key fields survived JSON serialization
        assert parsed["metadata"]["processing"]["job_id"] == "job123"

        # Check that dates are strings in JSON
        if parsed["invoice"]["legal"]["identification"]["invoice_date"]:
            date_str = parsed["invoice"]["legal"]["identification"]["invoice_date"]
            assert isinstance(date_str, str)


class TestEdgeCasesAndErrorHandling:
    """Test edge cases and error handling."""

    def test_empty_strings(self):
        """Test handling of empty strings."""
        # Address with empty strings
        address = UKAddress(
            building_number="", street="", town_city="London", postcode=""
        )
        assert address.to_string() == "London"  # Should skip empty fields

        # Contact with empty strings
        contact = ContactInfo(email="", phone="")
        assert contact.validate_email() == False
        assert contact.validate_phone() == False

    def test_none_values(self):
        """Test handling of None values."""
        # Create invoice with None values
        invoice = UKInvoiceData(
            invoice_number=None, invoice_date=None, supplier=None, line_items=[]
        )

        # Should handle gracefully
        assert invoice.invoice_number is None
        assert invoice.invoice_date is None
        assert invoice.supplier is None
        assert invoice.data_completeness_score == 0.0

        # Calculate amounts with None values
        invoice._calculate_amounts()  # Should not crash
        assert invoice.net_amount is None
        assert invoice.total_amount is None

    def test_decimal_precision(self):
        """Test Decimal precision handling."""
        # Very precise amounts
        item = InvoiceLineItem(
            line_number=1,
            description="Precise Item",
            quantity=Decimal("1.333333"),
            unit_price=Decimal("33.333333"),
            net_amount=Decimal("44.444444"),
            vat_rate=VATRate(VATRateType.STANDARD, Decimal("20.0"), ""),
            vat_amount=Decimal("8.888889"),
            line_total=Decimal("53.333333"),
        )

        # Should calculate correctly within tolerance
        assert item.net_amount == Decimal("44.444444")

        # Test with rounding
        InvoiceLineItem(
            line_number=2,
            description="Rounded",
            quantity=Decimal("1"),
            unit_price=Decimal("33.33"),
            net_amount=Decimal("33.33"),
            vat_rate=VATRate(VATRateType.STANDARD, Decimal("20.0"), ""),
            vat_amount=Decimal("6.67"),  # 33.33 * 20% = 6.666 ≈ 6.67
            line_total=Decimal("40.00"),  # 33.33 + 6.67 = 40.00
        )

    def test_invalid_date_strings(self):
        """Test handling of invalid date strings."""
        # This would be handled by the parser, not the model
        # Models expect datetime objects, not strings
        invoice = UKInvoiceData(
            invoice_number="INV-001",
            # invoice_date="2023-13-45"  # This would fail at parsing stage
        )
        assert invoice.invoice_date is None

    def test_malformed_postcodes(self):
        """Test handling of malformed postcodes."""
        test_cases = [
            "SW1A",  # Too short
            "SW1A 1AA 1AA",  # Too long
            "12345",  # Numbers only
            "ABCDEFG",  # Letters only
            "SW1A-1AA",  # Wrong separator
        ]

        for postcode in test_cases:
            address = UKAddress(postcode=postcode)
            assert address.postcode_valid == False


class TestIntegrationScenarios:
    """Test integration scenarios and real-world use cases."""

    def test_complete_invoice_processing_pipeline(self):
        """Test complete invoice processing pipeline."""
        # 1. Create raw invoice data
        supplier_address = UKAddress(
            building_number="1",
            street="Victoria Street",
            town_city="London",
            postcode="SW1H 0ET",
            country="United Kingdom",
        )

        supplier = UKBusinessEntity(
            name="Widgets UK Ltd",
            trading_name="Quality Widgets",
            company_number="01234567",
            vat_number="GB123456789",
            address=supplier_address,
            contact=ContactInfo(email="sales@widgets-uk.com", phone="02079460000"),
            entity_type="LTD",
        )

        customer = UKBusinessEntity(
            name="Customer Corp",
            address=UKAddress(
                building_name="Customer House",
                street="Business Avenue",
                town_city="Manchester",
                postcode="M1 1AA",
            ),
        )

        # 2. Create line items with different VAT rates
        line_items = [
            InvoiceLineItem(
                line_number=1,
                description="Premium Widgets",
                quantity=Decimal("10"),
                unit_price=Decimal("50.00"),
                net_amount=Decimal("500.00"),
                vat_rate=VATRate(VATRateType.STANDARD, Decimal("20.0"), "Standard"),
                vat_amount=Decimal("100.00"),
                line_total=Decimal("600.00"),
                unit_of_measure="each",
            ),
            InvoiceLineItem(
                line_number=2,
                description="Energy-saving Widgets",
                quantity=Decimal("5"),
                unit_price=Decimal("40.00"),
                net_amount=Decimal("200.00"),
                vat_rate=VATRate(VATRateType.REDUCED, Decimal("5.0"), "Reduced"),
                vat_amount=Decimal("10.00"),
                line_total=Decimal("210.00"),
                unit_of_measure="each",
            ),
        ]

        # 3. Create complete invoice
        invoice = UKInvoiceData(
            invoice_number="INV-WIDGET-2023-001",
            invoice_date=datetime(2023, 10, 15),
            tax_point_date=datetime(2023, 10, 15),
            order_number="PO-12345",
            reference="Customer Ref: ABC123",
            supplier=supplier,
            customer=customer,
            line_items=line_items,
            payment_terms="Net 30 days",
            due_date=datetime(2023, 11, 14),
            payment_method="Bank Transfer",
            currency="GBP",
            is_vat_invoice=True,
            vat_scheme="Standard",
            extraction_confidence=0.92,
            source_filename="widget_invoice_20231015.pdf",
            page_count=2,
        )

        # 4. Verify automatic calculations
        assert invoice.net_amount == Decimal("700.00")  # 500 + 200
        assert invoice.vat_amount == Decimal("110.00")  # 100 + 10
        assert invoice.total_amount == Decimal("810.00")  # 700 + 110

        # 5. Verify VAT rates extraction
        assert len(invoice.vat_rates_present) == 2
        rate_types = {rate.rate_type for rate in invoice.vat_rates_present}
        assert VATRateType.STANDARD in rate_types
        assert VATRateType.REDUCED in rate_types

        # 6. Verify data completeness
        assert invoice.data_completeness_score == 100.0

        # 7. Convert to MTD format
        mtd_data = invoice.to_mtd_format()
        assert mtd_data["invoice"]["invoiceNumber"] == "INV-WIDGET-2023-001"
        assert mtd_data["financials"]["totalAmount"] == 810.0
        assert len(mtd_data["lineItems"]) == 2

        # 8. Create enhanced version
        enhanced = UKInvoiceDataEnhanced.from_uk_invoice_data(invoice)
        assert enhanced.entities["supplier"].identification["name"] == "Widgets UK Ltd"
        assert len(enhanced.transaction["line_items"]) == 2

        # 9. Generate business intelligence
        bi = BusinessIntelligence.from_invoice_data(invoice)
        assert bi.accounting["ready_for_export"] == True
        assert bi.cash_flow["days_until_due"] == 30  # Oct 15 to Nov 14
        assert bi.supplier_insights["category"] == "registered_company"

        # 10. Create complete response
        metadata = InvoiceProcessingMetadata(
            job_id="widget_123",
            user_id="user_456",
            status="success",
            source_filename="widget_invoice_20231015.pdf",
            page_count=2,
            pipeline_version="2.0",
            uk_specialized=True,
        )

        # Create mock HMRC compliance
        hmrc_compliance = HMRCComplianceResult(
            passed=True,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[{"field": "customer_vat", "message": "Not provided"}],
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=True,
        )

        invoice.hmrc_compliance = hmrc_compliance

        validation = ValidationResults.from_hmrc_compliance_and_invoice(
            hmrc_compliance, invoice
        )

        processing_insights = ProcessingInsights.from_invoice_data_and_context(
            invoice,
            "Raw OCR text would go here",
            {"job_id": "widget_123", "extraction_time": 2.5},
        )

        response = UKInvoiceResponse(
            metadata=metadata,
            invoice=enhanced,
            validation=validation,
            business_intelligence=bi,
            processing_insights=processing_insights,
            transformed={"mtd_format": mtd_data},
        )

        # 11. Verify complete response
        response_dict = response.to_dict()
        assert response_dict["metadata"]["processing"]["status"] == "success"
        assert (
            response_dict["invoice"]["legal"]["identification"]["invoice_number"]
            == "INV-WIDGET-2023-001"
        )
        assert (
            response_dict["business_intelligence"]["accounting"]["ready_for_export"]
            == True
        )

        # 12. Verify JSON serialization
        json_str = json.dumps(response_dict, default=str)
        assert '"invoice_number": "INV-WIDGET-2023-001"' in json_str

    def test_minimal_invoice_processing(self):
        """Test processing of minimal invoice data."""
        # Minimal valid invoice
        invoice = UKInvoiceData(
            invoice_number="MIN-001",
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(name="Supplier"),
            total_amount=Decimal("100.00"),
        )

        # Should still work
        assert invoice.invoice_number == "MIN-001"
        assert invoice.data_completeness_score == 50.0  # Half complete

        # Convert to enhanced
        enhanced = UKInvoiceDataEnhanced.from_uk_invoice_data(invoice)
        assert enhanced.legal["identification"]["invoice_number"] == "MIN-001"

        # Generate BI
        bi = BusinessIntelligence.from_invoice_data(invoice)
        assert bi.accounting["ready_for_export"] == True
        assert bi.accounting["expense_category"] == "general_expenses"

    def test_invoice_with_foreign_currency(self):
        """Test invoice with foreign currency."""
        invoice = UKInvoiceData(
            invoice_number="FOREIGN-001",
            invoice_date=datetime.now(),
            supplier=UKBusinessEntity(
                name="US Supplier Inc", address=UKAddress(country="USA")
            ),
            currency="USD",
            total_amount=Decimal("1000.00"),
        )

        # Should still process
        assert invoice.currency == "USD"

        # HMRC compliance would flag currency issue
        hmrc_compliance = HMRCComplianceResult(
            passed=False,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[{"field": "currency", "message": "Non-GBP currency"}],
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=False,  # False for non-GBP
        )

        invoice.hmrc_compliance = hmrc_compliance

        # UK detection should be false
        insights = ProcessingInsights.from_invoice_data_and_context(
            invoice, "Foreign invoice", {}
        )
        assert insights.extraction_summary["uk_invoice_detected"] == False
