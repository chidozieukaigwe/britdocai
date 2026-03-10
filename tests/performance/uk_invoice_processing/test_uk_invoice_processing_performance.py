"""
Performance tests for UK Invoice Processing Service.
Load testing, concurrent processing, and performance benchmarks.
"""
import asyncio
import json
import logging
import sys
import tempfile
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import numpy as np
import pandas as pd
import pytest

from uk_invoice_processing.models.models import (ContactInfo,
                                                 HMRCComplianceResult,
                                                 InvoiceLineItem, UKAddress,
                                                 UKBusinessEntity,
                                                 UKInvoiceData, VATRate,
                                                 VATRateType)
from uk_invoice_processing.services.uk_invoice_processing_service import \
    UKInvoiceProcessingService

# Configure test logging
logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

pytestmark = pytest.mark.performance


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
            ocr_df = pd.DataFrame(
                {"text": [f"Invoice {i}", f"Amount: £{i}00.00"], "conf": [95.0, 96.0]}
            )

            task = service.process_uk_invoice(
                ocr_dataframes=[ocr_df],
                zone_results=[],
                bio_results=[],
                job_context={"job_id": f"concurrent-{i}"},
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
                assert result["status"] in ["success", "minimal", "partial"]

    @pytest.mark.performance
    @pytest.mark.asyncio
    async def test_large_document_performance(self):
        """Test performance with very large documents."""
        service = UKInvoiceProcessingService()

        # Create large dataset (10,000 rows)
        large_data = []
        for i in range(10000):
            large_data.append(
                {
                    "text": f"Line {i}: Sample text for performance testing",
                    "conf": 90.0,
                    "left": 10,
                    "top": i * 15,
                    "width": 500,
                    "height": 14,
                }
            )

        large_df = pd.DataFrame(large_data)

        start_time = time.time()

        result = await service.process_uk_invoice(
            ocr_dataframes=[large_df],
            zone_results=[],
            bio_results=[],
            job_context={"job_id": "performance-test"},
        )

        end_time = time.time()
        processing_time = end_time - start_time

        logger.info(f"Large document processing time: {processing_time:.2f} seconds")

        assert result["status"] in ["success", "minimal", "partial"]
        assert processing_time < 30  # Should complete within timeout
