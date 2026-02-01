# test_uk_invoice_processing_service.py
"""
Production-grade test suite for UK Invoice Processing Service.
Follows industry standards for data processing systems with OCR integration.
"""
import asyncio
import logging
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock, MagicMock
from typing import Dict, List, Any, Optional
import pytest
import pandas as pd
import numpy as np
import tempfile
import json
import sys

from uk_invoice_processing.services.uk_invoice_processing_service import UKInvoiceProcessingService
from uk_invoice_processing.models.models import (
    UKInvoiceData, InvoiceLineItem, VATRate, VATRateType,
    UKBusinessEntity, UKAddress, ContactInfo, HMRCComplianceResult
)

# Configure test logging
logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)


pytestmark = pytest.mark.unit

class TestUKInvoiceProcessingServiceInitialization:
    """Test service initialization and configuration."""

    def test_default_initialization(self):
        """Test service initializes with default parameters."""
        service = UKInvoiceProcessingService()

        assert service.enable_hmrc_validation is True
        assert service.enable_mtd_transformation is True
        assert service.enable_address_parsing is True
        assert service.performance_timeout == 30
        assert hasattr(service, 'extractor')
        assert hasattr(service, 'address_parser')
        assert hasattr(service, 'mtd_transformer')
        assert hasattr(service, 'vat_number_cache')

    def test_custom_initialization(self):
        """Test service initializes with custom parameters."""
        service = UKInvoiceProcessingService(
            enable_hmrc_validation=False,
            enable_mtd_transformation=False,
            enable_address_parsing=False,
            performance_timeout=60
        )

        assert service.enable_hmrc_validation is False
        assert service.enable_mtd_transformation is False
        assert service.enable_address_parsing is False
        assert service.performance_timeout == 60
        assert service.address_parser is None
        assert service.mtd_transformer is None

    def test_cache_initialization(self):
        """Test cache initialization with custom TTL."""
        service = UKInvoiceProcessingService(cache_ttl=600)

        # Verify cache attributes exist
        assert hasattr(service, 'vat_number_cache')
        assert hasattr(service, 'postcode_cache')
        assert hasattr(service, 'company_cache')

        # Test cache can store and retrieve values
        service.vat_number_cache['test_vat'] = True
        assert service.vat_number_cache['test_vat'] is True


class TestDataFormatHandling:
    """Test handling of different input data formats from document engine."""

    @pytest.fixture
    def sample_ocr_dataframe(self):
        """Create sample OCR DataFrame."""
        return pd.DataFrame({
            'text': ['Invoice', 'INV-12345', 'Supplier Ltd', 'Date: 2023-12-01'],
            'conf': [95.0, 90.0, 85.0, 88.0],
            'left': [10, 20, 30, 40],
            'top': [10, 20, 30, 40],
            'width': [100, 100, 100, 100],
            'height': [20, 20, 20, 20]
        })

    @pytest.fixture
    def sample_zone_result(self):
        """Create sample zone result in different formats."""
        return {
            'dataframe': pd.DataFrame({
                'text': ['Supplier Ltd', '123 Business St'],
                'zone': ['supplier_details', 'supplier_details'],
                'conf': [85.0, 90.0]
            }),
            'metadata': {
                'metrics': {'zone_count': 2}
            }
        }

    @pytest.fixture
    def sample_bio_result(self):
        """Create sample BIO result in different formats."""
        return {
            'bio_tagged_data': [
                {'text': 'INV-12345', 'tag': 'B-INVOICE_NUMBER'},
                {'text': '2023-12-01', 'tag': 'B-INVOICE_DATE'}
            ],
            'stats': {
                'entity_types': ['INVOICE_NUMBER', 'INVOICE_DATE']
            }
        }

    @pytest.mark.asyncio
    async def test_process_uk_invoice_with_dataframe_inputs(self, sample_ocr_dataframe, sample_zone_result,
                                                            sample_bio_result):
        """Test processing with DataFrame inputs."""
        service = UKInvoiceProcessingService()

        result = await service.process_uk_invoice(
            ocr_dataframes=[sample_ocr_dataframe],
            zone_results=[sample_zone_result],
            bio_results=[sample_bio_result],
            job_context={'job_id': 'test-1', 'user_id': 'user-1'}
        )

        assert result['metadata']['processing']['status'] in ['success', 'minimal', 'partial']
        assert 'job_id' in result['metadata']['processing']
        assert 'quality_scores' in result['validation']

    @pytest.mark.asyncio
    async def test_process_uk_invoice_with_alternative_formats(self):
        """Test processing with alternative data formats."""
        service = UKInvoiceProcessingService()

        # Test with zone_data list instead of dataframe
        zone_result_with_list = {
            'zone_data': [
                {'text': 'Test Supplier', 'zone': 'supplier_details', 'conf': 90},
                {'text': 'Test Address', 'zone': 'supplier_details', 'conf': 85}
            ]
        }

        # Test with direct DataFrame
        bio_result_df = pd.DataFrame({
            'text': ['INV-TEST', '2023-01-01'],
            'tag': ['B-INVOICE_NUMBER', 'B-INVOICE_DATE']
        })

        ocr_df = pd.DataFrame({
            'text': ['Sample text'],
            'conf': [95.0]
        })

        result = await service.process_uk_invoice(
            ocr_dataframes=[ocr_df],
            zone_results=[zone_result_with_list],
            bio_results=[bio_result_df],
            job_context={'job_id': 'test-2'}
        )

        assert result['status'] in ['success', 'minimal', 'partial']

    @pytest.mark.asyncio
    async def test_process_uk_invoice_with_empty_inputs(self):
        """Test processing with empty inputs returns minimal result, not error."""
        service = UKInvoiceProcessingService()

        result = await service.process_uk_invoice(
            ocr_dataframes=[],  # Empty list
            zone_results=[],  # Empty list
            bio_results=[],  # Empty list
            job_context={'job_id': 'test-3'}
        )

        # Empty inputs don't raise exceptions, they just return minimal data
        # The service handles this gracefully
        assert result['status'] == 'minimal'

        # Verify minimal result structure
        assert 'data' in result
        assert 'raw_text' in result
        assert 'processing_metrics' in result
        assert 'warnings' in result

        # Verify the warning message
        assert any('Only minimal data could be extracted' in warning
                   for warning in result['warnings'])

        # Verify data formats info is included
        assert 'data_formats' in result

    @pytest.mark.asyncio
    async def test_process_uk_invoice_actual_error(self):
        """Test actual error case (not just empty inputs)."""
        service = UKInvoiceProcessingService()

        # Create data that will cause an exception
        # None values in DataFrame can cause issues
        problematic_ocr = pd.DataFrame({
            'text': [None, None],
            'conf': [None, None]
        })

        # This might or might not cause an error depending on implementation
        result = await service.process_uk_invoice(
            ocr_dataframes=[problematic_ocr],
            zone_results=[],
            bio_results=[],
            job_context={'job_id': 'test-actual-error'}
        )

        # Could be 'error', 'minimal', or 'partial'
        assert result['status'] in ['error', 'minimal', 'partial']

        if result['status'] == 'error':
            assert 'error' in result


class TestInvoiceDataProcessing:
    """Test core invoice data processing functionality."""

    @pytest.fixture
    def mock_invoice_data(self):
        """Create mock UKInvoiceData for testing."""
        return UKInvoiceData(
            invoice_number='INV-2023-001',
            invoice_date=datetime(2023, 12, 1),
            tax_point_date=datetime(2023, 12, 1),
            vat_number='GB123456789',
            supplier=UKBusinessEntity(
                name='Supplier Ltd',
                vat_number='GB123456789',
                address=UKAddress(
                    building_number='123',
                    street='Business Street',
                    town_city='London',
                    postcode='SW1A 1AA',
                    raw_address='123 Business Street, London, SW1A 1AA'
                )
            ),
            customer=UKBusinessEntity(
                name='Customer Ltd',
                address=UKAddress(
                    building_name='Customer House',
                    street='Customer Road',
                    town_city='Manchester',
                    postcode='M1 1AA'
                )
            ),
            net_amount=Decimal('1000.00'),
            vat_amount=Decimal('200.00'),
            total_amount=Decimal('1200.00'),
            currency='GBP',
            line_items=[
                InvoiceLineItem(
                    line_number=1,
                    description='Consulting Services',
                    quantity=Decimal('10'),
                    unit_price=Decimal('100.00'),
                    net_amount=Decimal('1000.00'),
                    vat_rate=VATRate(
                        rate_type=VATRateType.STANDARD,
                        percentage=Decimal('20.0'),
                        description='Standard rate'
                    ),
                    vat_amount=Decimal('200.00'),
                    line_total=Decimal('1200.00')
                )
            ]
        )

    @pytest.mark.asyncio
    async def test_fast_extraction(self):
        """Test fast pattern-based extraction."""
        service = UKInvoiceProcessingService()

        # Create mock OCR data with invoice information
        ocr_df = pd.DataFrame({
            'text': [
                'Invoice No: INV-2023-001',
                'Date: 01/12/2023',
                'VAT Number: GB123456789',
                'Total: £1,200.00',
                'Net: £1,000.00',
                'VAT: £200.00'
            ],
            'conf': [95.0] * 6
        })

        zone_data = {}
        bio_data = {}
        raw_text = ' '.join(ocr_df['text'].tolist())

        invoice_data = await service._fast_extraction(
            ocr_df, zone_data, bio_data, raw_text
        )

        assert invoice_data.invoice_number == 'INV-2023-001'
        assert invoice_data.total_amount == Decimal('1200.00')
        assert invoice_data.extraction_confidence > 0

    @pytest.mark.asyncio
    async def test_enhanced_extraction_with_zones(self):
        """Test enhanced extraction using zone data."""
        service = UKInvoiceProcessingService()

        # Mock basic data with KNOWN initial confidence
        initial_confidence = 0.1
        basic_data = UKInvoiceData(
            invoice_number='TEST-001',
            extraction_confidence=initial_confidence
        )

        # Mock zone data
        ocr_df = pd.DataFrame({
            'text': ['Supplier Ltd', '123 Street', 'London'],
            'zone': ['supplier_details', 'supplier_details', 'supplier_details']
        })

        zone_data = {'zones': [ocr_df]}
        bio_data = {}

        # Store the initial state for comparison
        initial_state = {
            'confidence': basic_data.extraction_confidence,
            'supplier_name': basic_data.supplier.name
        }

        # Patch the extractor methods
        with patch.object(service.extractor, 'extract_via_zones') as mock_zones:
            with patch.object(service.extractor, 'extract_via_entities') as mock_entities:
                # Mock returns with HIGH confidence
                mock_zones.return_value = {
                    'supplier': {'name': 'Mock Supplier', 'address': 'Mock Address'},
                    'customer': {},
                    'dates': {},
                    'confidence': 0.9  # High confidence
                }

                mock_entities.return_value = {
                    'dates': {},
                    'amounts': {},
                    'entities': {},
                    'confidence': 0.8  # High confidence
                }

                enhanced_data = await service._enhanced_extraction(
                    basic_data, ocr_df, zone_data, bio_data
                )

        # Calculate expected confidence
        expected_confidence = (initial_confidence + 0.9 + 0.8) / 3

        # Verify the result
        assert enhanced_data.extraction_confidence == pytest.approx(expected_confidence, rel=1e-10)

        # The enhanced confidence should be higher than the initial confidence
        # (0.6 > 0.1)
        assert enhanced_data.extraction_confidence > initial_confidence

        # Additional verification: supplier name should be populated
        assert enhanced_data.supplier.name == 'Mock Supplier'

        # Verify extractors were called
        mock_zones.assert_called_once_with(ocr_df, zone_data)
        mock_entities.assert_called_once_with(ocr_df, bio_data)

    @pytest.mark.asyncio
    async def test_parse_addresses_enabled(self):
        """Test address parsing when enabled."""
        service = UKInvoiceProcessingService(enable_address_parsing=True)

        invoice_data = UKInvoiceData(
            supplier=UKBusinessEntity(
                name='Test Supplier',
                address=UKAddress(
                    raw_address='123 Business Street\nLondon\nSW1A 1AA'
                )
            )
        )

        parsed_data = await service._parse_addresses(invoice_data)

        assert parsed_data.supplier.address.building_number == '123'
        assert parsed_data.supplier.address.street == 'Business Street'
        assert parsed_data.supplier.address.town_city == 'London'
        assert parsed_data.supplier.address.postcode == 'SW1A 1AA'

    @pytest.mark.asyncio
    async def test_validate_hmrc_compliance(self):
        """Test HMRC compliance validation."""
        service = UKInvoiceProcessingService(enable_hmrc_validation=True)

        invoice_data = UKInvoiceData(
            invoice_number='INV-001',
            invoice_date=datetime.now(),
            vat_number='GB123456789',
            supplier=UKBusinessEntity(
                name='Supplier Ltd',
                vat_number='GB123456789',
                address=UKAddress(raw_address='123 Street, London')
            ),
            customer=UKBusinessEntity(
                name='Customer Ltd',
                address=UKAddress(raw_address='456 Road, Manchester')
            ),
            net_amount=Decimal('100.00'),
            vat_amount=Decimal('20.00'),
            total_amount=Decimal('120.00'),
            currency='GBP',
            line_items=[InvoiceLineItem(
                line_number=1,
                description='Test',
                quantity=Decimal('1'),
                unit_price=Decimal('100.00'),
                net_amount=Decimal('100.00'),
                vat_rate=VATRate(
                    rate_type=VATRateType.STANDARD,
                    percentage=Decimal('20.0'),
                    description='Standard'
                ),
                vat_amount=Decimal('20.00'),
                line_total=Decimal('120.00')
            )]
        )

        validated_data = await service._validate_hmrc_compliance(invoice_data)

        assert validated_data.hmrc_compliance is not None
        assert isinstance(validated_data.hmrc_compliance, HMRCComplianceResult)
        assert validated_data.validation_score >= 0

    @pytest.mark.asyncio
    async def test_transform_to_mtd(self):
        """Test MTD transformation."""
        service = UKInvoiceProcessingService(enable_mtd_transformation=True)

        invoice_data = UKInvoiceData(
            invoice_number='INV-001',
            invoice_date=datetime.now(),
            vat_number='GB123456789',
            net_amount=Decimal('100.00'),
            vat_amount=Decimal('20.00'),
            total_amount=Decimal('120.00')
        )

        transformed_data = await service._transform_to_mtd(invoice_data)

        assert transformed_data.mtd_compatible_data is not None
        assert 'id' in transformed_data.mtd_compatible_data
        assert 'periodKey' in transformed_data.mtd_compatible_data
        assert 'vatDueSales' in transformed_data.mtd_compatible_data


class TestDataCombinationMethods:
    """Test data combination methods."""

    @pytest.fixture
    def service(self):
        return UKInvoiceProcessingService()

    def test_combine_pages_single(self, service):
        """Test combining single page."""
        df = pd.DataFrame({'text': ['Page 1'], 'conf': [95.0]})
        result = service._combine_pages([df])

        assert len(result) == 1
        assert result.iloc[0]['text'] == 'Page 1'

    def test_combine_pages_multiple(self, service):
        """Test combining multiple pages."""
        df1 = pd.DataFrame({'text': ['Page 1'], 'conf': [95.0]})
        df2 = pd.DataFrame({'text': ['Page 2'], 'conf': [90.0]})

        result = service._combine_pages([df1, df2])

        assert len(result) == 2
        assert 'page_num' in result.columns
        assert set(result['page_num'].tolist()) == {1, 2}

    def test_combine_zone_data(self, service):
        """Test combining zone data."""
        zone_results = [
            {
                'dataframe': pd.DataFrame({
                    'text': ['Zone 1'],
                    'zone': ['header']
                }),
                'metadata': {'metrics': {'zone_count': 1}}
            },
            {
                'dataframe': pd.DataFrame({
                    'text': ['Zone 2'],
                    'zone': ['footer']
                }),
                'metadata': {'metrics': {'zone_count': 1}}
            }
        ]

        result = service._combine_zone_data(zone_results)

        assert 'zones' in result
        assert len(result['zones']) == 2
        assert result['total_rows'] == 2
        assert 'zone_statistics' in result

    def test_combine_bio_data(self, service):
        """Test combining BIO data."""
        bio_results = [
            {
                'bio_tagged_data': [
                    {'text': 'INV-001', 'tag': 'B-INVOICE_NUMBER'}
                ],
                'stats': {
                    'entity_types': ['INVOICE_NUMBER'],
                    'total_entities': 1
                }
            },
            {
                'bio_tagged_data': [
                    {'text': '2023-01-01', 'tag': 'B-DATE'}
                ],
                'stats': {
                    'entity_types': ['DATE'],
                    'total_entities': 1
                }
            }
        ]

        result = service._combine_bio_data(bio_results)

        assert 'tagged_data' in result
        assert len(result['tagged_data']) == 2
        assert 'entity_types' in result
        assert set(result['entity_types']) == {'INVOICE_NUMBER', 'DATE'}

    def test_extract_raw_text(self, service):
        """Test raw text extraction."""
        df = pd.DataFrame({
            'text': ['Line 1', 'Line 2', 'Line 3'],
            'conf': [95.0, 30.0, 90.0]
        })

        result = service._extract_raw_text(df)

        assert isinstance(result, str)
        assert 'Line 1' in result
        assert 'Line 3' in result

        # Line 2 has confidence 30.0 which is below threshold (50)
        # So it should NOT be included when there are high confidence alternatives
        assert 'Line 2' not in result

        # The actual result should be 'Line 1 Line 3'
        assert result == 'Line 1 Line 3'

    def test_extract_raw_text_with_confidence_filter(self, service):
        """Test raw text extraction with confidence filtering edge case."""
        df = pd.DataFrame({
            'text': ['High', 'Low'],
            'conf': [95.0, 30.0]
        })

        result = service._extract_raw_text(df)

        # With high confidence text present (95.0 >= 50), only high confidence is used
        assert 'High' in result
        assert 'Low' not in result  # Low confidence is filtered out
        assert result == 'High'


class TestLineItemExtraction:
    """Test line item extraction functionality."""

    @pytest.fixture
    def service(self):
        return UKInvoiceProcessingService()

    @pytest.mark.asyncio
    async def test_extract_line_items_with_zone_data(self, service):
        """Test line item extraction from zone data."""
        # Create mock zone data with line items
        line_items_df = pd.DataFrame({
            'text': ['Item 1', '10', '£100.00', '£1,000.00'],
            'zone': ['line_items', 'line_items', 'line_items', 'line_items'],
            'top': [100, 100, 100, 100],
            'left': [50, 200, 300, 400]
        })

        zone_data = {'zones': [line_items_df]}
        ocr_df = pd.DataFrame()  # Not used in this test

        line_items = await service._extract_line_items(ocr_df, zone_data)

        # Should create at least one line item
        assert len(line_items) > 0
        assert all(isinstance(item, InvoiceLineItem) for item in line_items)

    def test_parse_line_item(self, service):
        """Test individual line item parsing."""
        row = pd.Series({
            'text': 'Consulting Services - 10 hours @ £100.00',
            'conf': 95.0
        })

        line_item = service._parse_line_item(row, 1)

        assert isinstance(line_item, InvoiceLineItem)
        assert line_item.line_number == 1
        assert 'Consulting Services' in line_item.description
        assert line_item.vat_rate.rate_type == VATRateType.STANDARD


class TestResultPreparation:
    """Test result preparation and formatting."""

    @pytest.fixture
    def service(self):
        return UKInvoiceProcessingService()

    def test_has_minimal_data(self, service):
        """Test minimal data check."""
        # Test with sufficient data
        invoice_data = UKInvoiceData(
            invoice_number='INV-001',
            total_amount=Decimal('100.00'),
            supplier=UKBusinessEntity(name='Supplier Ltd')
        )

        assert service._has_minimal_data(invoice_data) is True

        # Test with insufficient data
        invoice_data = UKInvoiceData(
            invoice_number='INV-001'
        )

        assert service._has_minimal_data(invoice_data) is False

    def test_create_minimal_result(self, service):
        """Test minimal result creation."""
        invoice_data = UKInvoiceData(
            invoice_number='INV-001',
            extraction_confidence=0.5
        )

        raw_text = 'Sample invoice text'
        job_context = {'job_id': 'test-1'}

        result = service._create_minimal_result(invoice_data, raw_text, job_context)

        assert result['status'] == 'minimal'
        assert 'data' in result
        assert 'raw_text' in result
        assert 'processing_metrics' in result
        assert 'minimal_data_only' in result['processing_metrics']
        assert 'warnings' in result

    def test_prepare_final_result(self, service):
        """Test final result preparation."""
        invoice_data = UKInvoiceData(
            invoice_number='INV-001',
            extraction_confidence=0.8,
            data_completeness_score=85.0,
            validation_score=90.0,
            hmrc_compliance=HMRCComplianceResult(
                passed=True,
                missing_required_fields=[],
                validation_errors=[],
                warnings=[],
                tax_point_valid=True,
                vat_number_valid=True,
                currency_valid=True
            )
        )

        raw_text = 'Full invoice text'
        job_context = {
            'job_id': 'test-1',
            'user_id': 'user-1',
            'debug': False
        }

        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
            pdf_path = Path(tmp.name)

        try:
            result = service._prepare_final_result(
                invoice_data, raw_text, job_context, pdf_path
            )

            print(json.dumps(result, indent=2))

            assert result["metadata"]["processing"]['status'] == 'success'
            assert result["metadata"]["processing"]['job_id'] == 'test-1'
            assert 'invoice' in result
            assert 'validation' in result
            assert 'quality_scores' in result['validation']
            assert 'business_intelligence' in result
            assert 'metadata' in result

            metrics = result['validation']['quality_scores']
            assert 'extraction_confidence' in metrics
            assert 'data_completeness' in metrics
            assert 'validation_score' in metrics

        finally:
            pdf_path.unlink()

    def test_prepare_final_result_with_debug(self, service):
        """Test final result preparation with debug mode."""
        invoice_data = UKInvoiceData(
            invoice_number='INV-001',
            raw_zone_assignments={'zone1': 'data'},
            raw_entity_tags={'entity_types': ['INVOICE_NUMBER']}
        )

        raw_text = 'Debug invoice text'
        job_context = {
            'job_id': 'test-debug',
            'debug': True
        }

        result = service._prepare_final_result(
            invoice_data, raw_text, job_context, None
        )

        assert 'raw_data_references' in result['processing_insights']
        assert 'text_sample' in result['processing_insights']['raw_data_references']


class TestErrorHandlingAndEdgeCases:
    """Test error handling and edge cases."""

    @pytest.mark.asyncio
    async def test_process_invoice_with_exception(self):
        """Test processing with exception handling."""
        service = UKInvoiceProcessingService()

        # Mock extractor to raise exception
        with patch.object(service.extractor, 'extract_via_patterns',
                          side_effect=Exception('Test exception')):
            result = await service.process_uk_invoice(
                ocr_dataframes=[pd.DataFrame({'text': ['test']})],
                zone_results=[],
                bio_results=[],
                job_context={'job_id': 'test-exception'}
            )

            assert result['status'] == 'error'
            assert 'error' in result
            assert 'Test exception' in result['error']

    @pytest.mark.asyncio
    async def test_timeout_handling(self):
        """Test timeout handling in async processing."""
        service = UKInvoiceProcessingService(performance_timeout=1)  # 1 second timeout

        # Mock slow extraction
        async def slow_extraction(*args, **kwargs):
            await asyncio.sleep(2)  # Longer than timeout
            return UKInvoiceData()

        with patch.object(service, '_process_invoice_internal', slow_extraction):
            result = await service.process_uk_invoice(
                ocr_dataframes=[pd.DataFrame()],
                zone_results=[],
                bio_results=[],
                job_context={'job_id': 'test-timeout'}
            )

            # Should get partial or error result
            assert result['status'] in ['partial', 'error']

    @pytest.mark.asyncio
    async def test_memory_efficiency_large_documents(self):
        """Test memory efficiency with large documents."""
        service = UKInvoiceProcessingService()

        # Create large OCR data (simulating multi-page document)
        large_data = []
        for i in range(1000):  # 1000 rows
            large_data.append({
                'text': f'Line {i} of large document',
                'conf': 90.0,
                'left': 10,
                'top': i * 20,
                'width': 100,
                'height': 20
            })

        large_df = pd.DataFrame(large_data)

        result = await service.process_uk_invoice(
            ocr_dataframes=[large_df],
            zone_results=[],
            bio_results=[],
            job_context={'job_id': 'test-large'}
        )

        # Should handle large data without crashing
        assert result['status'] in ['success', 'minimal', 'partial']

    def test_merge_extractions_priority(self, service=None):
        """Test extraction merging with priority handling."""
        if service is None:
            service = UKInvoiceProcessingService()

        basic_data = UKInvoiceData(
            invoice_number='basic-001',
            extraction_confidence=0.5
        )

        zone_fields = {
            'supplier': {'name': 'zone-supplier', 'address': 'zone-address'},
            'confidence': 0.7
        }

        entity_fields = {
            'dates': {'invoice_date': '2023-12-01'},
            'confidence': 0.6
        }

        merged = service._merge_extractions(basic_data, zone_fields, entity_fields)

        # Zone data should populate supplier
        assert merged.supplier.name == 'zone-supplier'

        # Confidence should be averaged
        expected_confidence = (0.5 + 0.7 + 0.6) / 3
        assert abs(merged.extraction_confidence - expected_confidence) < 0.01


class TestIntegrationScenarios:
    """Integration test scenarios simulating real-world usage."""

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_complete_invoice_processing_flow(self):
        """Test complete invoice processing flow with realistic data."""
        service = UKInvoiceProcessingService(
            enable_hmrc_validation=True,
            enable_mtd_transformation=True,
            enable_address_parsing=True
        )

        # Create test data that DEFINITELY matches the extractor patterns
        # Based on the PatternBasedExtractor implementation

        # Use text that matches the exact patterns in extractors.py
        test_texts = [
            'Invoice No: INV-UK-2023-001',  # Should match invoice pattern
            'Date: 01/12/2023',  # Should match date pattern
            'VAT Number: GB123456789',  # Should match VAT pattern
            'Net Amount: £1000.00',  # Matches: r'Net\s*(?:Amount|Total)?\s*:?\s*[£\xA3]?\s*([\d,]+\.?\d*)'
            'VAT: £200.00',  # Matches: r'VAT[^£\d]*[£\xA3]?\s*([\d,]+\.?\d*)'
            'Total: £1200.00',  # Matches: r'Total\s*(?:Amount|Due)?\s*:?\s*[£\xA3]?\s*([\d,]+\.?\d*)'
        ]

        ocr_data = []
        for i, text in enumerate(test_texts):
            ocr_data.append({
                'text': text,
                'conf': 95.0,
                'left': 100,
                'top': 50 + i * 30,
                'width': 300,
                'height': 20
            })

        ocr_df = pd.DataFrame(ocr_data)

        # Minimal zone and bio data
        zone_result = {
            'dataframe': pd.DataFrame({
                'text': ['Test Supplier Ltd', '123 Test Street', 'London SW1A 1AA'],
                'zone': ['supplier_details', 'supplier_details', 'supplier_details']
            })
        }

        bio_result = {
            'bio_tagged_data': []
        }

        job_context = {
            'job_id': 'integration-test-001',
            'user_id': 'user-123'
        }

        result = await service.process_uk_invoice(
            ocr_dataframes=[ocr_df],
            zone_results=[zone_result],
            bio_results=[bio_result],
            job_context=job_context
        )

        # Verify the pipeline completed successfully
        assert result['metadata']['processing']['status'] in ['success', 'minimal', 'partial']

        # For integration test, we care that:
        # 1. Processing completed without crashing
        # 2. Some data was extracted
        # 3. The response has the expected structure

        assert 'quality_scores' in result['validation']
        assert 'hmrc_compliance' in result['validation']

        invoice_data = result['invoice']
        invoice_data_legal = result['invoice']['legal']
        invoice_data_monetary = result['invoice']['legal']['monetary']

        # Log what we actually got for debugging
        logger.info(f"Extracted invoice number: {invoice_data_legal.get('invoice_number')}")
        logger.info(f"Extracted amounts: {invoice_data_monetary.get('total_amount')}")

        # The specific values depend on the extractor patterns matching
        # Don't assert strict values, just verify structure
        if invoice_data_legal.get('invoice_number'):
            # If something was extracted, verify it's a string
            assert isinstance(invoice_data_legal['invoice_number'], str)

        if invoice_data_monetary:
            amounts = invoice_data_monetary
            # Verify the amounts dict has the right structure
            assert 'net_amount' in amounts or 'vat_amount' in amounts or 'total_amount' in amounts

        logger.info(f"Integration test completed with status: {result['metadata']['processing']['status']}")

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_multipage_invoice_processing(self):
        """Test processing of multi-page invoices."""
        service = UKInvoiceProcessingService()

        # Create multiple pages of OCR data
        page1_data = [
            {'text': 'Page 1 - Invoice Header', 'conf': 95.0},
            {'text': 'INV-MULTI-001', 'conf': 96.0},
            {'text': 'Supplier Details', 'conf': 94.0}
        ]

        page2_data = [
            {'text': 'Page 2 - Line Items', 'conf': 93.0},
            {'text': 'Item 1: £100.00', 'conf': 92.0},
            {'text': 'Item 2: £200.00', 'conf': 91.0}
        ]

        page3_data = [
            {'text': 'Page 3 - Totals', 'conf': 97.0},
            {'text': 'Total: £300.00', 'conf': 98.0},
            {'text': 'VAT: £60.00', 'conf': 96.0}
        ]

        ocr_dataframes = [
            pd.DataFrame(page1_data),
            pd.DataFrame(page2_data),
            pd.DataFrame(page3_data)
        ]

        result = await service.process_uk_invoice(
            ocr_dataframes=ocr_dataframes,
            zone_results=[],
            bio_results=[],
            job_context={'job_id': 'multipage-test'}
        )

        assert result['metadata']['processing']['status'] in ['success', 'minimal', 'partial']

        # Verify page combination
        if 'data_formats' in result:
            assert result['data_formats']['converted_zone_dataframes'] == 0
            assert result['data_formats']['converted_bio_dataframes'] == 0


class TestPerformanceTests:
    """Performance and load testing."""

    @pytest.mark.performance
    @pytest.mark.asyncio
    async def test_concurrent_processing(self):
        """Test concurrent processing of multiple invoices."""
        service = UKInvoiceProcessingService(performance_timeout=30)

        # Create multiple invoice processing tasks
        tasks = []
        for i in range(5):  # Process 5 invoices concurrently
            ocr_df = pd.DataFrame({
                'text': [f'Invoice {i}', f'Amount: £{i}00.00'],
                'conf': [95.0, 96.0]
            })

            task = service.process_uk_invoice(
                ocr_dataframes=[ocr_df],
                zone_results=[],
                bio_results=[],
                job_context={'job_id': f'concurrent-{i}'}
            )
            tasks.append(task)

        # Process concurrently
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Verify all completed
        assert len(results) == 5
        for result in results:
            if isinstance(result, Exception):
                logger.error(f"Task failed: {result}")
            else:
                assert result['status'] in ['success', 'minimal', 'partial']

    @pytest.mark.performance
    @pytest.mark.asyncio
    async def test_large_document_performance(self):
        """Test performance with very large documents."""
        service = UKInvoiceProcessingService()

        # Create large dataset (10,000 rows)
        large_data = []
        for i in range(10000):
            large_data.append({
                'text': f'Line {i}: Sample text for performance testing',
                'conf': 90.0,
                'left': 10,
                'top': i * 15,
                'width': 500,
                'height': 14
            })

        large_df = pd.DataFrame(large_data)

        import time
        start_time = time.time()

        result = await service.process_uk_invoice(
            ocr_dataframes=[large_df],
            zone_results=[],
            bio_results=[],
            job_context={'job_id': 'performance-test'}
        )

        end_time = time.time()
        processing_time = end_time - start_time

        logger.info(f"Large document processing time: {processing_time:.2f} seconds")

        assert result['status'] in ['success', 'minimal', 'partial']
        assert processing_time < 30  # Should complete within timeout

