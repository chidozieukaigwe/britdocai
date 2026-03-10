"""
Production-grade tests for MTD Data Transformer.
These tests follow industry best practices for financial data processing.
"""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List
from unittest.mock import MagicMock, Mock, patch

import pytest

from uk_invoice_processing.models.models import (ContactInfo,
                                                 HMRCComplianceResult,
                                                 InvoiceLineItem, UKAddress,
                                                 UKBusinessEntity,
                                                 UKInvoiceData, VATRate,
                                                 VATRateType)
from uk_invoice_processing.transformers.mtd_data_transformer import \
    MTDDataTransformer

pytestmark = pytest.mark.unit


class TestMTDDataTransformer:
    """Main test class for MTD Data Transformer."""

    @pytest.fixture
    def transformer(self) -> MTDDataTransformer:
        """Create transformer instance for testing."""
        return MTDDataTransformer()

    @pytest.fixture
    def sample_invoice_data(self) -> UKInvoiceData:
        """Create a realistic UK VAT invoice for testing."""
        # Create VAT rates
        standard_vat = VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard UK VAT Rate",
        )

        zero_vat = VATRate(
            rate_type=VATRateType.ZERO,
            percentage=Decimal("0.0"),
            description="Zero rated",
        )

        # Create business entities
        supplier = UKBusinessEntity(
            name="Test Supplier Ltd",
            trading_name="Test Supplies",
            company_number="12345678",
            vat_number="GB123456789",
            address=UKAddress(
                building_number="123",
                street="High Street",
                town_city="London",
                postcode="SW1A 1AA",
                postcode_valid=True,
            ),
            contact=ContactInfo(email="supplier@example.com", phone="+441234567890"),
        )

        customer = UKBusinessEntity(
            name="Test Customer Ltd",
            trading_name="Test Customer",
            company_number="87654321",
            vat_number="GB987654321",
            address=UKAddress(
                building_name="Customer House",
                street="Business Avenue",
                town_city="Manchester",
                postcode="M1 1AB",
                postcode_valid=True,
            ),
            contact=ContactInfo(email="customer@example.com", phone="+441987654321"),
        )

        # Create line items
        line_items = [
            InvoiceLineItem(
                line_number=1,
                description="Product A - Premium Service",
                quantity=Decimal("2"),
                unit_price=Decimal("100.00"),
                net_amount=Decimal("200.00"),
                vat_rate=standard_vat,
                vat_amount=Decimal("40.00"),
                line_total=Decimal("240.00"),
                unit_of_measure="each",
            ),
            InvoiceLineItem(
                line_number=2,
                description="Product B - Zero Rated",
                quantity=Decimal("1"),
                unit_price=Decimal("50.00"),
                net_amount=Decimal("50.00"),
                vat_rate=zero_vat,
                vat_amount=Decimal("0.00"),
                line_total=Decimal("50.00"),
                unit_of_measure="each",
            ),
        ]

        # Create HMRC compliance result
        compliance = HMRCComplianceResult(
            passed=True,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[
                {
                    "field": "tax_point_date",
                    "message": "Using invoice date as tax point",
                }
            ],
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=True,
        )

        # Create complete invoice
        invoice_date = datetime(2024, 1, 15)
        return UKInvoiceData(
            invoice_number="INV-2024-001",
            invoice_date=invoice_date,
            tax_point_date=invoice_date,
            vat_number="GB123456789",
            vat_number_validated=True,
            supplier=supplier,
            customer=customer,
            net_amount=Decimal("250.00"),
            vat_amount=Decimal("40.00"),
            total_amount=Decimal("290.00"),
            currency="GBP",
            line_items=line_items,
            hmrc_compliance=compliance,
            data_completeness_score=95.0,
            extraction_confidence=92.5,
        )

    @pytest.fixture
    def minimal_invoice_data(self) -> UKInvoiceData:
        """Create minimal invoice for edge case testing."""
        return UKInvoiceData(
            invoice_number="MIN-001",
            invoice_date=datetime(2024, 1, 1),
            supplier=UKBusinessEntity(name="Minimal Supplier"),
            customer=UKBusinessEntity(name="Minimal Customer"),
            net_amount=Decimal("100.00"),
            vat_amount=Decimal("20.00"),
            total_amount=Decimal("120.00"),
        )

    def test_transform_basic_structure(self, transformer, sample_invoice_data):
        """Test basic transformation structure and required fields."""
        result = transformer.transform(sample_invoice_data)

        # Check required MTD fields are present
        required_fields = [
            "id",
            "periodKey",
            "vatDueSales",
            "vatDueAcquisitions",
            "totalVatDue",
            "vatReclaimedCurrPeriod",
            "netVatDue",
            "totalValueSalesExVAT",
            "totalValuePurchasesExVAT",
            "finalised",
            "source",
            "submissionTimestamp",
        ]

        for field in required_fields:
            assert field in result, f"Missing required field: {field}"

        # Validate field types
        assert isinstance(result["id"], str)
        assert isinstance(result["periodKey"], str)
        assert isinstance(result["vatDueSales"], float)
        assert isinstance(result["totalVatDue"], float)
        assert result["finalised"] is True
        assert result["source"] == "ocr_pipeline"

    def test_period_key_generation(self, transformer):
        """Test period key generation with various dates."""
        test_cases = [
            (datetime(2024, 1, 15), "2024-01"),
            (datetime(2024, 12, 31), "2024-12"),
            (datetime(2023, 6, 1), "2023-06"),
            (None, None),  # Will use current date
        ]

        for date, expected in test_cases:
            if date:
                result = transformer._generate_period_key(date)
                assert result == expected
            else:
                result = transformer._generate_period_key(None)
                current = datetime.now()
                expected_current = f"{current.year}-{current.month:02d}"
                assert result == expected_current

    def test_box_calculations(self, transformer, sample_invoice_data):
        """Test VAT box calculations."""
        result = transformer.transform(sample_invoice_data)

        # Box 1: VAT due on sales
        assert result["vatDueSales"] == 40.0

        # Box 2: VAT due on acquisitions (should be 0 for UK invoices)
        assert result["vatDueAcquisitions"] == 0.0

        # Box 3: Total VAT due
        assert result["totalVatDue"] == 40.0

        # Box 4: VAT reclaimed (0 for sales invoices)
        assert result["vatReclaimedCurrPeriod"] == 0.0

        # Box 5: Net VAT to pay
        assert result["netVatDue"] == 40.0

        # Box 6: Total sales excluding VAT
        assert result["totalValueSalesExVAT"] == 250.0

        # Box 7-9: Should be 0 for standard UK invoices
        assert result["totalValuePurchasesExVAT"] == 0.0
        assert result["totalValueGoodsSuppliedExVAT"] == 0.0
        assert result["totalAcquisitionsExVAT"] == 0.0

    def test_box_calculations_purchase_invoice(self, transformer):
        """Test VAT box calculations for purchase invoices."""
        # Create a purchase invoice
        purchase_invoice = UKInvoiceData(
            invoice_number="PUR-001",
            invoice_date=datetime(2024, 1, 1),
            net_amount=Decimal("500.00"),
            vat_amount=Decimal("100.00"),
            total_amount=Decimal("600.00"),
            is_vat_invoice=True,
        )

        # Mock purchase invoice by setting appropriate fields
        # Note: In real implementation, you'd need a field to distinguish sales/purchases
        result = transformer.transform(purchase_invoice)

        # For purchase invoices, Box 4 might be different
        # Current implementation always returns 0 for Box 4
        assert result["vatReclaimedCurrPeriod"] == 0.0

    def test_line_items_transformation(self, transformer, sample_invoice_data):
        """Test line items are transformed correctly."""
        result = transformer.transform(sample_invoice_data)

        assert "lineItems" in result
        line_items = result["lineItems"]

        assert len(line_items) == 2

        # Test first line item
        item1 = line_items[0]
        assert item1["itemNumber"] == 1
        assert item1["description"] == "Product A - Premium Service"
        assert item1["quantity"] == 2.0
        assert item1["unitPrice"] == 100.0
        assert item1["netAmount"] == 200.0
        assert item1["vatAmount"] == 40.0
        assert item1["lineTotal"] == 240.0

        # Test VAT rate information
        assert "vatRate" in item1
        assert item1["vatRate"]["rateType"] == "STANDARD"
        assert item1["vatRate"]["percentage"] == 20.0

    def test_validation_data_inclusion(self, transformer):
        """Test validation data is included in transformation."""
        # Create invoice with missing fields to test completeness calculation
        invoice_date = datetime(2024, 1, 15)

        # Supplier with minimal info
        supplier = UKBusinessEntity(
            name="Test Supplier Ltd"
            # No address provided
        )

        invoice = UKInvoiceData(
            invoice_number="TEST-001",
            invoice_date=invoice_date,
            supplier=supplier,
            # Customer with minimal info
            customer=UKBusinessEntity(name="Test Customer"),
            # Provide only some financial amounts
            total_amount=Decimal("290.00"),
            vat_amount=Decimal("40.00"),
            # net_amount will be calculated automatically
            vat_number_validated=True,
            hmrc_compliance=HMRCComplianceResult(
                passed=False,  # Not fully compliant
                missing_required_fields=["supplier_address", "tax_point_date"],
                validation_errors=[],
                warnings=[{"field": "currency", "message": "Assuming GBP"}],
                tax_point_valid=False,
                vat_number_valid=True,
                currency_valid=True,
            ),
        )

        result = transformer.transform(invoice)

        assert "validation" in result
        validation = result["validation"]

        # Check all validation fields
        assert validation["hmrcCompliant"] is False
        assert validation["vatNumberValid"] is True

        # Completeness should be less than 100 due to missing fields
        completeness = validation["dataCompleteness"]
        assert completeness < 100.0
        assert completeness > 0.0  # Should have some completeness

        print(f"Data completeness score: {completeness}")

    def test_missing_data_handling(self, transformer, minimal_invoice_data):
        """Test transformation with minimal data."""
        result = transformer.transform(minimal_invoice_data)

        # Should still have all required fields
        assert "id" in result
        assert "periodKey" in result
        assert "totalVatDue" in result

        # Line items should not be present if not in original data
        assert "lineItems" not in result

        # Validation data should have defaults
        assert "validation" in result
        assert result["validation"]["hmrcCompliant"] is False

    def test_zero_amounts_handling(self, transformer):
        """Test transformation with zero amounts."""
        zero_invoice = UKInvoiceData(
            invoice_number="ZERO-001",
            invoice_date=datetime(2024, 1, 1),
            net_amount=Decimal("0.00"),
            vat_amount=Decimal("0.00"),
            total_amount=Decimal("0.00"),
            supplier=UKBusinessEntity(name="Zero Supplier"),
            customer=UKBusinessEntity(name="Zero Customer"),
        )

        result = transformer.transform(zero_invoice)

        # All amounts should be 0
        assert result["vatDueSales"] == 0.0
        assert result["totalVatDue"] == 0.0
        assert result["netVatDue"] == 0.0
        assert result["totalValueSalesExVAT"] == 0.0

    def test_edge_case_dates(self, transformer):
        """Test edge cases with dates."""
        edge_cases = [
            (datetime(2024, 2, 29), "2024-02"),  # Leap year
            (datetime(2023, 12, 31), "2023-12"),  # Year end
            (datetime(2024, 1, 1), "2024-01"),  # Year start
        ]

        for date, expected_period in edge_cases:
            invoice = UKInvoiceData(
                invoice_number=f"EDGE-{date.strftime('%Y%m%d')}",
                invoice_date=date,
                net_amount=Decimal("100.00"),
                vat_amount=Decimal("20.00"),
            )

            result = transformer.transform(invoice)
            assert result["periodKey"] == expected_period

    def test_create_submission_multiple_invoices(
        self, transformer, sample_invoice_data
    ):
        """Test creating submission with multiple invoices."""
        # Create multiple invoices
        invoices = [
            sample_invoice_data,
            UKInvoiceData(
                invoice_number="INV-2024-002",
                invoice_date=datetime(2024, 1, 20),
                net_amount=Decimal("300.00"),
                vat_amount=Decimal("60.00"),
                total_amount=Decimal("360.00"),
                supplier=UKBusinessEntity(name="Supplier 2"),
                customer=UKBusinessEntity(name="Customer 2"),
            ),
        ]

        submission = transformer.create_submission(invoices)

        # Check submission structure
        assert "submissionId" in submission
        assert "submissionDate" in submission
        assert "periodKey" in submission
        assert "invoices" in submission
        assert "totals" in submission
        assert "metadata" in submission

        # Check totals calculation
        totals = submission["totals"]
        assert totals["totalNetAmount"] == 550.0  # 250 + 300
        assert totals["totalVatAmount"] == 100.0  # 40 + 60
        assert totals["totalAmount"] == 650.0  # 290 + 360
        assert totals["invoiceCount"] == 2

        # Check metadata
        metadata = submission["metadata"]
        assert metadata["invoiceCount"] == 2
        assert metadata["processingMethod"] == "ocr_pipeline"
        assert metadata["softwareVersion"] == "1.0.0"

    def test_create_submission_empty_list(self, transformer):
        """Test creating submission with empty invoice list."""
        submission = transformer.create_submission([])

        assert submission["submissionId"] is not None
        assert submission["invoices"] == []

        totals = submission["totals"]
        assert totals["totalNetAmount"] == 0.0
        assert totals["totalVatAmount"] == 0.0
        assert totals["totalAmount"] == 0.0
        assert totals["invoiceCount"] == 0

    def test_create_submission_single_invoice(self, transformer, sample_invoice_data):
        """Test creating submission with single invoice."""
        submission = transformer.create_submission([sample_invoice_data])

        assert len(submission["invoices"]) == 1
        assert submission["metadata"]["invoiceCount"] == 1

    @patch.object(uuid, "uuid4")
    def test_id_generation(self, mock_uuid, transformer, sample_invoice_data):
        """Test UUID generation for transactions."""
        mock_uuid.return_value = uuid.UUID("12345678-1234-5678-1234-567812345678")

        result = transformer.transform(sample_invoice_data)

        assert result["id"] == "12345678-1234-5678-1234-567812345678"

    def test_timestamp_format(self, transformer, sample_invoice_data):
        """Test submission timestamp is in ISO format."""
        result = transformer.transform(sample_invoice_data)

        timestamp = result["submissionTimestamp"]
        # Try to parse as ISO format
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        assert isinstance(parsed, datetime)

    def test_hmrc_api_compatibility(self, transformer, sample_invoice_data):
        """Test output structure matches HMRC VAT API expectations."""
        result = transformer.transform(sample_invoice_data)

        # Check HMRC VAT return structure compatibility
        # Based on HMRC API specification
        required_api_fields = [
            "periodKey",
            "vatDueSales",
            "vatDueAcquisitions",
            "totalVatDue",
            "vatReclaimedCurrPeriod",
            "netVatDue",
            "totalValueSalesExVAT",
            "totalValuePurchasesExVAT",
            "totalValueGoodsSuppliedExVAT",
            "totalAcquisitionsExVAT",
        ]

        for field in required_api_fields:
            assert field in result, f"Missing HMRC API field: {field}"
            assert (
                result[field] is not None
            ), f"HMRC API field {field} should not be None"

    def test_data_type_consistency(self, transformer, sample_invoice_data):
        """Test all numeric fields are floats (required by JSON serialization)."""
        result = transformer.transform(sample_invoice_data)

        numeric_fields = [
            "vatDueSales",
            "vatDueAcquisitions",
            "totalVatDue",
            "vatReclaimedCurrPeriod",
            "netVatDue",
            "totalValueSalesExVAT",
            "totalValuePurchasesExVAT",
            "totalValueGoodsSuppliedExVAT",
            "totalAcquisitionsExVAT",
        ]

        for field in numeric_fields:
            value = result[field]
            assert isinstance(
                value, (int, float)
            ), f"Field {field} should be numeric, got {type(value)}"
            # Convert to float for consistency
            result[field] = float(value)

    def test_large_amounts_handling(self, transformer):
        """Test transformation with very large amounts."""
        large_invoice = UKInvoiceData(
            invoice_number="LARGE-001",
            invoice_date=datetime(2024, 1, 1),
            net_amount=Decimal("9999999.99"),
            vat_amount=Decimal("1999999.998"),  # Will be rounded
            total_amount=Decimal("11999999.988"),
            supplier=UKBusinessEntity(name="Large Corp"),
            customer=UKBusinessEntity(name="Big Customer"),
        )

        result = transformer.transform(large_invoice)

        # Test handling of large numbers
        assert result["vatDueSales"] == 1999999.998
        assert result["totalVatDue"] == 1999999.998
        assert result["totalValueSalesExVAT"] == 9999999.99

    def test_decimal_precision(self, transformer):
        """Test decimal precision handling."""
        precise_invoice = UKInvoiceData(
            invoice_number="PRECISE-001",
            invoice_date=datetime(2024, 1, 1),
            net_amount=Decimal("123.456"),
            vat_amount=Decimal("24.6912"),
            total_amount=Decimal("148.1472"),
            supplier=UKBusinessEntity(name="Precise Ltd"),
            customer=UKBusinessEntity(name="Exact Inc"),
        )

        result = transformer.transform(precise_invoice)

        # Check floating point conversion preserves reasonable precision
        assert abs(result["vatDueSales"] - 24.6912) < 0.0001
        assert abs(result["totalVatDue"] - 24.6912) < 0.0001
        assert abs(result["totalValueSalesExVAT"] - 123.456) < 0.0001

    def test_null_values_robustness(self, transformer):
        """Test robustness with null/None values."""
        null_invoice = UKInvoiceData()

        result = transformer.transform(null_invoice)

        # Should still produce valid structure
        assert "id" in result
        assert "periodKey" in result
        assert result["vatDueSales"] == 0.0
        assert result["totalVatDue"] == 0.0

    def test_mtd_compliance_flags(self, transformer, sample_invoice_data):
        """Test MTD compliance-specific flags."""
        result = transformer.transform(sample_invoice_data)

        assert result["finalised"] is True
        assert result["source"] == "ocr_pipeline"

    @pytest.mark.parametrize(
        "net_amount,vat_amount,expected_box6,expected_box1",
        [
            (100.0, 20.0, 100.0, 20.0),
            (0.0, 0.0, 0.0, 0.0),
            (999.99, 199.998, 999.99, 199.998),
        ],
    )
    def test_parametrized_calculations(
        self, transformer, net_amount, vat_amount, expected_box6, expected_box1
    ):
        """Parametrized test for amount calculations."""
        invoice = UKInvoiceData(
            invoice_number="PARAM-001",
            invoice_date=datetime(2024, 1, 1),
            net_amount=Decimal(str(net_amount)),
            vat_amount=Decimal(str(vat_amount)),
            supplier=UKBusinessEntity(name="Test"),
            customer=UKBusinessEntity(name="Test"),
        )

        result = transformer.transform(invoice)

        assert abs(result["totalValueSalesExVAT"] - expected_box6) < 0.001
        assert abs(result["vatDueSales"] - expected_box1) < 0.001

    def test_thread_safety(self, transformer, sample_invoice_data):
        """Test transformer can handle concurrent calls."""
        import threading

        results = []
        errors = []

        def transform_invoice():
            try:
                result = transformer.transform(sample_invoice_data)
                results.append(result["id"])
            except Exception as e:
                errors.append(str(e))

        # Create multiple threads
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=transform_invoice)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify all transformations succeeded
        assert len(errors) == 0
        assert len(results) == 10
        # All should have unique IDs
        assert len(set(results)) == 10

    def test_memory_efficiency(self, transformer, sample_invoice_data):
        """Test memory usage doesn't leak with repeated calls."""
        import gc
        import sys

        # Get initial memory usage
        gc.collect()
        initial_objects = len(gc.get_objects())

        # Perform many transformations
        for _ in range(1000):
            transformer.transform(sample_invoice_data)

        # Force garbage collection
        gc.collect()
        final_objects = len(gc.get_objects())

        # Allow some overhead but check for major leaks
        # Objects might increase due to Python's internal caching
        assert final_objects - initial_objects < 1000, "Possible memory leak detected"


class TestMTDDataTransformerIntegration:
    """Integration tests for MTD Data Transformer."""

    @pytest.fixture
    def transformer(self) -> MTDDataTransformer:
        """Create transformer instance for testing."""
        return MTDDataTransformer()

    @pytest.fixture
    def sample_invoice_data(self) -> UKInvoiceData:
        """Create a realistic UK VAT invoice for testing."""
        # Create VAT rates
        standard_vat = VATRate(
            rate_type=VATRateType.STANDARD,
            percentage=Decimal("20.0"),
            description="Standard UK VAT Rate",
        )

        zero_vat = VATRate(
            rate_type=VATRateType.ZERO,
            percentage=Decimal("0.0"),
            description="Zero rated",
        )

        # Create business entities
        supplier = UKBusinessEntity(
            name="Test Supplier Ltd",
            trading_name="Test Supplies",
            company_number="12345678",
            vat_number="GB123456789",
            address=UKAddress(
                building_number="123",
                street="High Street",
                town_city="London",
                postcode="SW1A 1AA",
                postcode_valid=True,
            ),
            contact=ContactInfo(email="supplier@example.com", phone="+441234567890"),
        )

        customer = UKBusinessEntity(
            name="Test Customer Ltd",
            trading_name="Test Customer",
            company_number="87654321",
            vat_number="GB987654321",
            address=UKAddress(
                building_name="Customer House",
                street="Business Avenue",
                town_city="Manchester",
                postcode="M1 1AB",
                postcode_valid=True,
            ),
            contact=ContactInfo(email="customer@example.com", phone="+441987654321"),
        )

        # Create line items
        line_items = [
            InvoiceLineItem(
                line_number=1,
                description="Product A - Premium Service",
                quantity=Decimal("2"),
                unit_price=Decimal("100.00"),
                net_amount=Decimal("200.00"),
                vat_rate=standard_vat,
                vat_amount=Decimal("40.00"),
                line_total=Decimal("240.00"),
                unit_of_measure="each",
            ),
            InvoiceLineItem(
                line_number=2,
                description="Product B - Zero Rated",
                quantity=Decimal("1"),
                unit_price=Decimal("50.00"),
                net_amount=Decimal("50.00"),
                vat_rate=zero_vat,
                vat_amount=Decimal("0.00"),
                line_total=Decimal("50.00"),
                unit_of_measure="each",
            ),
        ]

        # Create HMRC compliance result
        compliance = HMRCComplianceResult(
            passed=True,
            missing_required_fields=[],
            validation_errors=[],
            warnings=[
                {
                    "field": "tax_point_date",
                    "message": "Using invoice date as tax point",
                }
            ],
            tax_point_valid=True,
            vat_number_valid=True,
            currency_valid=True,
        )

        # Create complete invoice
        invoice_date = datetime(2024, 1, 15)
        return UKInvoiceData(
            invoice_number="INV-2024-001",
            invoice_date=invoice_date,
            tax_point_date=invoice_date,
            vat_number="GB123456789",
            vat_number_validated=True,
            supplier=supplier,
            customer=customer,
            net_amount=Decimal("250.00"),
            vat_amount=Decimal("40.00"),
            total_amount=Decimal("290.00"),
            currency="GBP",
            line_items=line_items,
            hmrc_compliance=compliance,
            data_completeness_score=95.0,
            extraction_confidence=92.5,
        )

    def test_end_to_end_invoice_processing(self):
        """Test complete invoice processing pipeline."""
        from uk_invoice_processing.transformers.mtd_data_transformer import \
            MTDDataTransformer

        transformer = MTDDataTransformer()

        # Create complete invoice with all fields
        invoice_date = datetime(2024, 1, 15)
        supplier_address = UKAddress(
            building_number="1",
            street="Victoria Street",
            town_city="London",
            postcode="SW1H 0ET",
            postcode_valid=True,
        )

        supplier = UKBusinessEntity(
            name="HM Revenue & Customs",
            vat_number="GB888800000",
            address=supplier_address,
        )

        invoice = UKInvoiceData(
            invoice_number="GOV-2024-001",
            invoice_date=invoice_date,
            tax_point_date=invoice_date,
            vat_number="GB888800000",
            vat_number_validated=True,
            supplier=supplier,
            customer=UKBusinessEntity(name="Test Business"),
            net_amount=Decimal("1000.00"),
            vat_amount=Decimal("200.00"),
            total_amount=Decimal("1200.00"),
            currency="GBP",
            hmrc_compliance=HMRCComplianceResult(
                passed=True,
                missing_required_fields=[],
                validation_errors=[],
                warnings=[],
                tax_point_valid=True,
                vat_number_valid=True,
                currency_valid=True,
            ),
            data_completeness_score=100.0,
        )

        # Transform
        result = transformer.transform(invoice)

        # Validate against HMRC requirements
        assert result["periodKey"] == "2024-01"
        assert result["vatDueSales"] == 200.0
        assert result["totalVatDue"] == 200.0
        assert result["totalValueSalesExVAT"] == 1000.0
        assert result["finalised"] is True
        assert result["validation"]["hmrcCompliant"] is True

    def test_json_serialization(self, transformer, sample_invoice_data):
        """Test the transformed data can be serialized to JSON."""
        import json

        result = transformer.transform(sample_invoice_data)

        # This should not raise any exceptions
        json_string = json.dumps(result, indent=2)

        # Verify it can be loaded back
        loaded = json.loads(json_string)
        assert loaded["vatDueSales"] == result["vatDueSales"]
        assert loaded["periodKey"] == result["periodKey"]

    def test_batch_processing_performance(self, transformer):
        """Test performance of batch processing."""
        import time

        # Create multiple invoices
        invoices = []
        for i in range(100):
            invoice = UKInvoiceData(
                invoice_number=f"PERF  {i}",
                invoice_date=datetime(2024, 1, 1),
                net_amount=Decimal("100.00"),
                vat_amount=Decimal("20.00"),
                supplier=UKBusinessEntity(name=f"Supplier {i}"),
                customer=UKBusinessEntity(name=f"Customer {i}"),
            )
            invoices.append(invoice)

        # Time the batch creation
        start_time = time.time()
        submission = transformer.create_submission(invoices)
        end_time = time.time()

        # Should complete in reasonable time
        processing_time = end_time - start_time
        assert processing_time < 5.0, f"Batch processing too slow: {processing_time}s"

        # Verify all invoices processed
        assert len(submission["invoices"]) == 100
        assert submission["totals"]["invoiceCount"] == 100
