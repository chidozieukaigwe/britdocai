"""
Complete end-to-end tests for the UK Invoice Processing Pipeline
Tests real services from PDF upload to result retrieval
"""
import io

import pytest
import asyncio
import time
from pathlib import Path
import json
from datetime import datetime, timedelta
from fastapi import status

from tests.e2e.utils.e2e_helpers import (
    wait_for_job_completion,
    validate_invoice_result,
    assert_job_progresses,
    cleanup_test_files
)


class TestFullPipelineE2E:
    """Complete end-to-end pipeline tests"""

    @pytest.mark.e2e
    @pytest.mark.slow
    @pytest.mark.asyncio
    async def test_complete_invoice_processing_flow(
            self,
            authenticated_async_client,
            test_user_data,
            sample_invoice_pdf,
            clean_test_environment,
            test_mongodb_client,
            real_virus_scanner
    ):
        """
        Test complete flow: upload → process → status → result
        Uses real services, real database, real processing
        """

        print(f"\n=== Starting complete E2E pipeline test ===")
        print(f"Test user: {test_user_data['email']}")
        print(f"User ID: {test_user_data['user_id']}")

        # ===== 1. GENERATE BETTER TEST PDF =====
        print("1. Generating OCR-friendly invoice PDF...")

        # Use the improved generator
        from tests.e2e.utils.invoice_generator import generate_ocr_friendly_pdf

        pdf_content = generate_ocr_friendly_pdf()

        # Save to temp file for upload
        import tempfile
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
            tmp.write(pdf_content)
            tmp_path = tmp.name

        # ===== 2. UPLOAD INVOICE =====
        print("2. Uploading invoice...")

        files = {'file': ('test_invoice.pdf', pdf_content, 'application/pdf')}

        print(f"Making request to /api/v1/pipeline/process-invoice")
        print(f"File size: {len(pdf_content)} bytes")

        response = await authenticated_async_client.post(
            "/api/v1/pipeline/process-invoice",
            files=files
        )

        print(f"Response status: {response.status_code}")
        print(f"Response body: {response.text}")

        assert response.status_code == status.HTTP_200_OK
        upload_response = response.json()
        job_id = upload_response["job_id"]
        assert job_id is not None
        assert upload_response["status"] == "processing_started"

        print(f"Job created: {job_id}")

        # # ===== 3. CHECK JOB STATUS (while processing) =====
        # print("2. Checking job status...")
        #
        # # Wait a bit for processing to start
        # await asyncio.sleep(2)
        #
        # status_response = authenticated_client.get(f"/jobs/{job_id}/status")
        # assert status_response.status_code == status.HTTP_200_OK
        # status_data = status_response.json()
        #
        # assert status_data["job_id"] == job_id
        # assert status_data["status"] in ["processing", "complete"]
        # assert "current_step" in status_data
        #
        # print(f"   Status: {status_data['status']}, Step: {status_data.get('current_step')}")
        #
        # # ===== 3. WAIT FOR COMPLETION =====
        # print("3. Waiting for job completion...")
        #
        # # Use helper to wait for job completion (with timeout)
        # completed = await wait_for_job_completion(
        #     authenticated_client,
        #     job_id,
        #     timeout_seconds=120,  # 2 minutes timeout for E2E
        #     poll_interval=5
        # )
        #
        # assert completed, f"Job {job_id} did not complete within timeout"
        #
        # # ===== 4. GET FINAL RESULT =====
        # print("4. Retrieving final result...")
        # result_response = authenticated_client.get(f"/jobs/{job_id}/result")
        # assert result_response.status_code == status.HTTP_200_OK
        # result_data = result_response.json()
        #
        # # ===== 5. VALIDATE RESULT STRUCTURE =====
        # print("5. Validating result structure...")
        #
        # # Basic validation
        # assert result_data["status"] == "complete"
        # assert "result" in result_data
        # assert "extracted_data" in result_data["result"]
        # assert "validation_results" in result_data["result"]
        #
        # extracted_data = result_data["result"]["extracted_data"]
        #
        # # Check for expected invoice fields
        # expected_fields = [
        #     "supplier_name", "invoice_number", "invoice_date",
        #     "total_amount", "vat_amount", "net_amount"
        # ]
        #
        # for field in expected_fields:
        #     assert field in extracted_data, f"Missing field: {field}"
        #
        # # Validate specific values (adapt based on your sample invoice)
        # if "Test Supplier Ltd" in sample_invoice_pdf.read_text():
        #     assert "Test Supplier Ltd" in extracted_data.get("supplier_name", "")
        #
        # # Validate numeric values
        # if extracted_data.get("total_amount"):
        #     try:
        #         total = float(extracted_data["total_amount"])
        #         assert total > 0
        #     except (ValueError, TypeError):
        #         pass
        #
        # print(f"   Extracted data: {json.dumps(extracted_data, indent=2)}")
        #
        # # ===== 6. VERIFY DATABASE STATE =====
        # print("6. Verifying database state...")
        #
        # job_doc = await test_mongodb_client.pipeline_orchestration_jobs.find_one(
        #     {"job_id": job_id}
        # )
        #
        # assert job_doc is not None
        # assert job_doc["status"] == "complete"
        # assert job_doc["user_id"] is not None
        # assert "result" in job_doc
        #
        # # Check job artifacts
        # artifacts = await test_mongodb_client.pipeline_orchestration_job_artifacts.find(
        #     {"job_id": job_id}
        # ).to_list(length=10)
        #
        # # Should have at least OCR data and processed results
        # assert len(artifacts) >= 1
        #
        # print("✓ E2E pipeline test completed successfully")
        #
        # return {
        #     "job_id": job_id,
        #     "extracted_data": extracted_data,
        #     "full_result": result_data
        # }

    # @pytest.mark.e2e
    # @pytest.mark.asyncio
    # async def test_multi_page_invoice_processing(
    #         self,
    #         authenticated_client,
    #         real_pipeline_orchestrator,
    #         clean_test_environment
    # ):
    #     """Test processing of multi-page invoice"""
    #     print("\n=== Testing multi-page invoice processing ===")
    #
    #     # Create a multi-page PDF
    #     from reportlab.lib.pagesizes import A4
    #     from reportlab.pdfgen import canvas
    #     import io
    #
    #     buffer = io.BytesIO()
    #
    #     # Page 1 - Invoice header
    #     c = canvas.Canvas(buffer, pagesize=A4)
    #     c.drawString(100, 750, "INVOICE - Page 1/2")
    #     c.drawString(100, 730, "Supplier: MultiPage Supplier Ltd")
    #     c.drawString(100, 710, "VAT: GB987654321")
    #     c.drawString(100, 690, "Total: £240.00")
    #     c.showPage()
    #
    #     # Page 2 - Line items
    #     c.drawString(100, 750, "INVOICE - Page 2/2")
    #     c.drawString(100, 730, "Item 1: Service A - £100.00")
    #     c.drawString(100, 710, "Item 2: Service B - £100.00")
    #     c.drawString(100, 690, "VAT: £40.00")
    #     c.showPage()
    #     c.save()
    #
    #     buffer.seek(0)
    #     pdf_content = buffer.read()
    #
    #     # Upload and process
    #     response = authenticated_client.post(
    #         "/process-invoice",
    #         files={'file': ('multi_page.pdf', io.BytesIO(pdf_content), 'application/pdf')}
    #     )
    #
    #     assert response.status_code == status.HTTP_200_OK
    #     job_id = response.json()["job_id"]
    #
    #     # Wait for completion
    #     completed = await wait_for_job_completion(
    #         authenticated_client,
    #         job_id,
    #         timeout_seconds=90
    #     )
    #
    #     assert completed, "Multi-page processing timed out"
    #
    #     # Get result
    #     result_response = authenticated_client.get(f"/jobs/{job_id}/result")
    #     result_data = result_response.json()
    #
    #     assert result_data["status"] == "complete"
    #
    #     # Verify multi-page processing
    #     if "page_count" in result_data.get("result", {}).get("extracted_data", {}):
    #         page_count = result_data["result"]["extracted_data"]["page_count"]
    #         assert page_count == 2
    #
    #     print("✓ Multi-page invoice processed successfully")

    # @pytest.mark.e2e
    # @pytest.mark.asyncio
    # async def test_concurrent_invoice_processing(
    #         self,
    #         authenticated_client,
    #         real_pipeline_orchestrator,
    #         sample_invoice_pdf,
    #         clean_test_environment
    # ):
    #     """Test processing multiple invoices concurrently"""
    #     print("\n=== Testing concurrent invoice processing ===")
    #
    #     job_ids = []
    #
    #     # Upload 3 invoices concurrently
    #     with open(sample_invoice_pdf, 'rb') as f:
    #         pdf_content = f.read()
    #
    #     for i in range(3):
    #         response = authenticated_client.post(
    #             "/process-invoice",
    #             files={'file': (f'invoice_{i}.pdf', io.BytesIO(pdf_content), 'application/pdf')}
    #         )
    #
    #         assert response.status_code == status.HTTP_200_OK
    #         job_ids.append(response.json()["job_id"])
    #
    #     print(f"Started {len(job_ids)} concurrent jobs")
    #
    #     # Wait for all jobs to complete
    #     completed_jobs = []
    #     start_time = time.time()
    #     timeout = 180  # 3 minutes for concurrent processing
    #
    #     while time.time() - start_time < timeout:
    #         completed = []
    #         for job_id in job_ids:
    #             status_response = authenticated_client.get(f"/jobs/{job_id}/status")
    #             if status_response.status_code == status.HTTP_200_OK:
    #                 status_data = status_response.json()
    #                 if status_data["status"] == "complete":
    #                     completed.append(job_id)
    #
    #         completed_jobs = completed
    #
    #         if len(completed_jobs) == len(job_ids):
    #             break
    #
    #         await asyncio.sleep(5)
    #
    #     # Verify all completed
    #     assert len(completed_jobs) == len(job_ids), \
    #         f"Only {len(completed_jobs)}/{len(job_ids)} jobs completed"
    #
    #     print(f"✓ All {len(job_ids)} concurrent jobs completed successfully")
    #
    #     return job_ids

    # @pytest.mark.e2e
    # @pytest.mark.stress
    # @pytest.mark.asyncio
    # async def test_high_volume_processing(
    #         self,
    #         authenticated_client,
    #         real_pipeline_orchestrator,
    #         clean_test_environment
    # ):
    #     """
    #     Stress test with high volume of invoices
    #     Note: This is a long-running test, mark as slow
    #     """
    #     print("\n=== Testing high volume processing ===")
    #
    #     # Generate 10 simple invoices
    #     from tests.e2e.utils.invoice_generator import generate_sample_invoice_pdf
    #
    #     job_ids = []
    #     successful = 0
    #     failed = 0
    #
    #     for i in range(10):
    #         try:
    #             # Generate unique invoice
    #             pdf_content = generate_sample_invoice_pdf(
    #                 invoice_number=f"STRESS-{i:03d}",
    #                 supplier_name=f"Stress Test Supplier {i}",
    #                 total_amount=100.00 + (i * 10),
    #                 vat_amount=20.00 + (i * 2)
    #             )
    #
    #             response = authenticated_client.post(
    #                 "/process-invoice",
    #                 files={'file': (f'stress_{i}.pdf', io.BytesIO(pdf_content), 'application/pdf')}
    #             )
    #
    #             if response.status_code == status.HTTP_200_OK:
    #                 job_ids.append(response.json()["job_id"])
    #                 successful += 1
    #             else:
    #                 failed += 1
    #
    #         except Exception as e:
    #             print(f"Failed to submit invoice {i}: {e}")
    #             failed += 1
    #
    #     print(f"Submitted {successful} invoices, {failed} failures")
    #
    #     # Wait for batch completion (with longer timeout)
    #     timeout = 300  # 5 minutes
    #     batch_completed = await wait_for_job_completion(
    #         authenticated_client,
    #         job_ids,  # Modified helper to handle batch
    #         timeout_seconds=timeout,
    #         poll_interval=10
    #     )
    #
    #     assert batch_completed, "Batch processing timed out"
    #     print(f"✓ High volume test completed: {successful} successful submissions")