"""
Utilities for E2E testing
"""
import asyncio
import json
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Union


async def wait_for_job_completion_async(
    client, job_id: str, timeout_seconds: int = 180, poll_interval: int = 5
) -> bool:
    """Wait for job completion with detailed logging."""
    import time

    start_time = time.time()
    last_status = None

    print(f"   Waiting for job {job_id} to complete (timeout: {timeout_seconds}s)...")

    while time.time() - start_time < timeout_seconds:
        try:
            response = await client.get(f"/api/v1/pipeline/jobs/{job_id}/status")
            if response.status_code == 200:
                status_data = response.json()
                current_status = status_data["status"]
                current_step = status_data.get("current_step", "unknown")

                # Log status changes
                if current_status != last_status:
                    print(f"   Status: {current_status} (step: {current_step})")
                    last_status = current_status

                if current_status == "complete":
                    print(f"   ✓ Job completed successfully")
                    return True
                elif current_status == "failed":
                    print(
                        f"   ✗ Job failed: {status_data.get('error', 'Unknown error')}"
                    )
                    return True  # Failed is also a terminal state

            else:
                print(f"   Error checking status: {response.status_code}")

        except Exception as e:
            print(f"   Exception checking status: {e}")

        await asyncio.sleep(poll_interval)

    print(f"   ✗ Timeout waiting for job {job_id}")
    return False


async def wait_for_job_completion(
    client,
    job_id: Union[str, List[str]],
    timeout_seconds: int = 120,
    poll_interval: int = 5,
) -> bool:
    """
    Wait for job(s) to complete
    """
    if isinstance(job_id, str):
        job_ids = [job_id]
    else:
        job_ids = job_id

    start_time = time.time()
    completed_jobs = set()

    while time.time() - start_time < timeout_seconds:
        for jid in job_ids:
            if jid in completed_jobs:
                continue

            try:
                response = client.get(f"/jobs/{jid}/status")
                if response.status_code == 200:
                    status_data = response.json()
                    if status_data["status"] == "complete":
                        completed_jobs.add(jid)
                    elif status_data["status"] == "failed":
                        # Job failed, count as "completed" for test purposes
                        completed_jobs.add(jid)
            except Exception:
                pass

        if len(completed_jobs) == len(job_ids):
            return True

        await asyncio.sleep(poll_interval)

    print(f"Timeout waiting for jobs. Completed: {len(completed_jobs)}/{len(job_ids)}")
    return False


def validate_invoice_result(
    result_data: dict, expected_fields: List[str] = None
) -> dict:
    """
    Validate invoice extraction result
    """
    if expected_fields is None:
        expected_fields = [
            "supplier_name",
            "invoice_number",
            "invoice_date",
            "total_amount",
            "vat_amount",
            "net_amount",
        ]

    validation_result = {
        "valid": True,
        "missing_fields": [],
        "invalid_fields": [],
        "warnings": [],
    }

    if "status" not in result_data or result_data["status"] != "complete":
        validation_result["valid"] = False
        validation_result["warnings"].append("Job not complete")
        return validation_result

    if "result" not in result_data:
        validation_result["valid"] = False
        validation_result["warnings"].append("No result in response")
        return validation_result

    extracted_data = result_data["result"].get("extracted_data", {})

    # Check required fields
    for field in expected_fields:
        if field not in extracted_data or not extracted_data[field]:
            validation_result["missing_fields"].append(field)

    if validation_result["missing_fields"]:
        validation_result["valid"] = False

    # Validate specific fields
    if "total_amount" in extracted_data:
        total = extracted_data["total_amount"]
        try:
            # Clean and parse
            cleaned = str(total).replace("£", "").replace(",", "").strip()
            float(cleaned)
        except (ValueError, TypeError):
            validation_result["invalid_fields"].append("total_amount")
            validation_result["valid"] = False

    if "invoice_date" in extracted_data:
        date_str = extracted_data["invoice_date"]
        # Simple date format check
        date_patterns = [
            r"\d{4}-\d{2}-\d{2}",  # YYYY-MM-DD
            r"\d{2}/\d{2}/\d{4}",  # DD/MM/YYYY
            r"\d{2}-\d{2}-\d{4}",  # DD-MM-YYYY
        ]

        if not any(re.match(pattern, str(date_str)) for pattern in date_patterns):
            validation_result["warnings"].append("Date format may be unusual")

    return validation_result


def validate_uk_vat_number(vat_number: str) -> bool:
    """Validate UK VAT number format"""
    if not vat_number:
        return False

    vat_str = str(vat_number).upper().strip()

    # UK VAT number patterns
    patterns = [
        r"^GB\d{9}$",  # Standard 9-digit
        r"^GB\d{12}$",  # 12-digit
        r"^GBGD\d{3}$",  # Government departments
        r"^GBHA\d{3}$",  # Health authorities
        r"^GB\d{3} \d{3} \d{3}$",  # With spaces
        r"^\d{9}$",  # Just digits (might be extracted without GB)
    ]

    return any(re.match(pattern, vat_str) for pattern in patterns)


def validate_uk_date_format(date_str: str) -> bool:
    """Validate UK date format"""
    try:
        # Try to parse with different formats
        from datetime import datetime

        formats = [
            "%d/%m/%Y",  # 01/01/2024
            "%d-%m-%Y",  # 01-01-2024
            "%Y-%m-%d",  # 2024-01-01
            "%d %b %Y",  # 01 Jan 2024
            "%B %d, %Y",  # January 01, 2024
        ]

        for fmt in formats:
            try:
                datetime.strptime(str(date_str), fmt)
                return True
            except ValueError:
                continue

        return False
    except Exception:
        return False


def assert_job_progresses(client, job_id: str, timeout: int = 60):
    """Assert that job progresses through expected states"""
    states_seen = set()
    start_time = time.time()

    while time.time() - start_time < timeout:
        response = client.get(f"/jobs/{job_id}/status")
        if response.status_code == 200:
            status_data = response.json()
            current_state = status_data.get("status")
            current_step = status_data.get("current_step", "")

            if current_state:
                states_seen.add(current_state)

            # Job should eventually complete or fail
            if current_state in ["complete", "failed"]:
                break

        time.sleep(2)

    # Should have seen at least "processing" state
    assert (
        "processing" in states_seen or "complete" in states_seen
    ), f"Job didn't progress through expected states. States seen: {states_seen}"

    return states_seen


def cleanup_test_files(file_paths: List[str]):
    """Clean up test files"""
    import os

    for path in file_paths:
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass


def validate_consolidated_response_structure(
    response_data: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Validate the structure of a consolidated UK invoice response.

    Returns a dictionary with validation results.
    """
    validation_results = {
        "passed": True,
        "errors": [],
        "warnings": [],
        "sections_present": {},
        "uk_specific_checks": {},
    }

    try:
        # Check top-level structure
        required_sections = [
            "metadata",
            "invoice",
            "validation",
            "business_intelligence",
            "processing_insights",
            "transformed",
        ]

        for section in required_sections:
            if section in response_data:
                validation_results["sections_present"][section] = True
            else:
                validation_results["sections_present"][section] = False
                validation_results["errors"].append(
                    f"Missing required section: {section}"
                )
                validation_results["passed"] = False

        # If basic structure is wrong, skip detailed validation
        if not validation_results["passed"]:
            return validation_results

        # Validate metadata
        metadata = response_data["metadata"]
        if "processing" not in metadata:
            validation_results["errors"].append("Missing 'processing' in metadata")
            validation_results["passed"] = False

        if "source" not in metadata:
            validation_results["warnings"].append("Missing 'source' in metadata")

        # Validate invoice structure
        invoice = response_data["invoice"]
        required_invoice_sections = ["legal", "entities", "transaction"]

        for section in required_invoice_sections:
            if section not in invoice:
                validation_results["errors"].append(
                    f"Missing invoice section: {section}"
                )
                validation_results["passed"] = False

        # Validate UK-specific fields if present
        if "legal" in invoice and "vat_information" in invoice["legal"]:
            vat_info = invoice["legal"]["vat_information"]

            # Check for UK VAT number format
            vat_number = vat_info.get("vat_number")
            if vat_number and not vat_number.upper().startswith("GB"):
                validation_results["warnings"].append(
                    f"VAT number may not be UK format: {vat_number}"
                )

            # Check currency
            if "monetary" in invoice["legal"]:
                currency = invoice["legal"]["monetary"].get("currency")
                if currency and currency.upper() != "GBP":
                    validation_results["warnings"].append(
                        f"Currency is not GBP: {currency}"
                    )

        # Validate validation section
        validation_section = response_data["validation"]
        required_validation_parts = ["hmrc_compliance", "quality_scores", "issues"]

        for part in required_validation_parts:
            if part not in validation_section:
                validation_results["errors"].append(f"Missing validation part: {part}")
                validation_results["passed"] = False

        # Validate business intelligence
        business_intel = response_data["business_intelligence"]
        required_bi_parts = [
            "accounting",
            "cash_flow",
            "supplier_insights",
            "vat_optimization",
        ]

        for part in required_bi_parts:
            if part not in business_intel:
                validation_results["warnings"].append(
                    f"Missing business intelligence part: {part}"
                )

        # Validate processing insights
        processing = response_data["processing_insights"]
        if "extraction_summary" not in processing:
            validation_results["errors"].append(
                "Missing extraction_summary in processing_insights"
            )
            validation_results["passed"] = False

        # Check for UK specialization flag
        if (
            metadata.get("processing", {}).get("uk_specialized") is not True
            and response_data.get("response_format") != "consolidated"
        ):
            validation_results["warnings"].append("Response may not be UK-specialized")

    except Exception as e:
        validation_results["passed"] = False
        validation_results["errors"].append(f"Validation error: {str(e)}")

    return validation_results


async def validate_consolidated_response(
    async_client, job_id: str, expected_format: str = "consolidated"
) -> Dict[str, Any]:
    """
    Get and validate a consolidated response for a job.

    Returns the validated response data and validation results.
    """
    # Get response in consolidated format
    response = await async_client.get(
        f"/api/v1/pipeline/jobs/{job_id}/result", params={"format": expected_format}
    )

    if response.status_code != 200:
        return {
            "valid": False,
            "error": f"Failed to get response: HTTP {response.status_code}",
            "response_data": None,
            "validation_results": None,
        }

    response_data = response.json()

    # Validate structure
    validation_results = validate_consolidated_response_structure(response_data)

    return {
        "valid": validation_results["passed"],
        "response_data": response_data,
        "validation_results": validation_results,
    }
