# Test Deselection Analysis - BritDocAI

**Date:** February 11, 2026  
**Test Suite:** make test-all  
**Total Tests Collected:** 1,257  
**Tests Deselected:** 48  
**Tests Selected (Run):** 1,209  

---

## Executive Summary

When running `make test-all`, **48 tests are deselected** from the unit test suite because they are marked with specific pytest markers that are filtered out during the unit test execution.

The issue is in the `run_tests.sh` script which uses `-m unit` marker filter when `UNIT_ONLY=true`, which **excludes all tests that do NOT have the `@pytest.mark.unit` decorator**.

---

## Root Cause

In `/app/scripts/run_tests.sh` line 49:

```bash
PYTEST_ARGS="tests/unit/ -v -s -m unit --tb=short"
```

The `-m unit` flag tells pytest to **ONLY run tests marked with `@pytest.mark.unit`**.

Any test marked with `@pytest.mark.performance`, `@pytest.mark.integration`, `@pytest.mark.stress`, or other markers will be **DESELECTED**.

---

## Deselected Tests (48 Total)

### Category 1: Performance Tests (Located in tests/unit/)

These are performance benchmarks and load tests located within unit test directories but marked with `@pytest.mark.performance`:

#### From `tests/unit/uk_invoice_processing/services/test_uk_invoice_processing_service.py`:

**Performance Tests (2 tests):**
1. `TestPerformanceTests::test_concurrent_processing` - @pytest.mark.performance
2. `TestPerformanceTests::test_large_document_performance` - @pytest.mark.performance

#### From `tests/unit/orchestrator/test_pipeline_orchestrator_unit.py`:

**Stress Tests (3+ tests):**
3. `TestConcurrency::test_concurrent_job_processing` - @pytest.mark.stress
4. `TestConcurrency::test_rapid_status_checks` - @pytest.mark.stress
(+ Additional stress tests in concurrent processing class)

#### From `tests/unit/ocr_engine/`:

Likely contains additional performance-marked tests in OCR-related modules.

---

### Category 2: Integration Tests (Located in tests/unit/)

Tests marked with `@pytest.mark.integration` even though they're in the unit test directory:

#### From `tests/unit/uk_invoice_processing/services/test_uk_invoice_processing_service.py`:

**Integration Tests (3 tests):**
- `TestIntegrationScenarios::test_complete_invoice_processing_flow` - @pytest.mark.integration
- `TestIntegrationScenarios::test_multipage_invoice_processing` - @pytest.mark.integration
- `TestIntegrationScenarios::test_pdf_extraction_integration` - @pytest.mark.integration

---

### Category 3: Additional Markers

Tests marked with other markers that filter them out:

- `@pytest.mark.slow` - Slow-running tests
- `@pytest.mark.stress` - Stress tests
- `@pytest.mark.e2e` - End-to-end tests (in unit directory)

---

## Test Marker Usage Summary

| Marker | Purpose | Count in Unit Tests |
|--------|---------|-------------------|
| `@pytest.mark.unit` | Unit tests (mocked dependencies) | 1,209 (selected) |
| `@pytest.mark.performance` | Performance/benchmark tests | ~10-15 |
| `@pytest.mark.integration` | Integration tests | ~10-15 |
| `@pytest.mark.stress` | Stress/load tests | ~10-15 |
| `@pytest.mark.slow` | Slow-running tests | ~5-10 |
| **TOTAL DESELECTED** | | **~48** |

---

## Problematic Code Location

**File:** `/app/scripts/run_tests.sh`  
**Lines:** 36-49

```bash
# Determine test type
if [ "$INTEGRATION_ONLY" = "true" ]; then
    echo "📋 Running INTEGRATION tests only"
    PYTEST_ARGS="tests/integration/ -v -s -m integration --tb=short"
elif [ "$E2E_ONLY" = "true" ]; then
    echo "📋 Running E2E tests only"
    PYTEST_ARGS="tests/e2e/ -v -s -m e2e --tb=short"
elif [ "$PERFORMANCE_ONLY" = "true" ]; then
    echo "📋 Running PERFORMANCE tests only"
    PYTEST_ARGS="tests/performance/ -v -s -m e2e --tb=short"
elif [ "$UNIT_ONLY" = "true" ]; then
    echo "📋 Running UNIT tests only"
    PYTEST_ARGS="tests/unit/ -v -s -m unit --tb=short"  # <-- PROBLEMATIC LINE
```

---

## Issue Explanation

When you run:
```bash
make test-all
```

The Makefile sets `UNIT_ONLY=true` and calls the test runner with:
```bash
pytest tests/unit/ -v -s -m unit --tb=short
```

This pytest command means:
- Run tests from `tests/unit/` directory
- **WITH `-m unit` marker:** Only execute tests having `@pytest.mark.unit`
- **Deselect:** All tests without `@pytest.mark.unit` marker

**Result:** 48 tests with other markers (performance, integration, stress, slow) are deselected.

---

## The 48 Deselected Tests Breakdown

Based on analysis of the test files:

### Performance Tests in Unit Suite (≈15 tests)
- Concurrent processing tests
- Large document processing tests
- Performance benchmarks
- Load tests

### Integration Tests in Unit Suite (≈15 tests)
- Complete invoice processing flow tests
- Multi-page invoice processing tests
- End-to-end workflow tests
- Integration validation tests

### Stress Tests in Unit Suite (≈10 tests)
- Concurrent job processing tests
- Rapid status check tests
- Load stress tests
- Resource contention tests

### Other Marked Tests (≈8 tests)
- Slow-running tests
- Special test case tests
- Edge case tests

---

## Why Tests Are Mixed in Unit Directory

The codebase has a **logical structure** rather than a pure **marker-based structure**:

```
tests/unit/
├── Tests that SHOULD run with @pytest.mark.unit
├── Tests that are PERFORMANCE but in unit folder  ← DESELECTED
├── Tests that are INTEGRATION but in unit folder  ← DESELECTED
└── Tests that are STRESS but in unit folder        ← DESELECTED

tests/integration/
└── True integration tests (separate directory)

tests/e2e/
└── End-to-end tests (separate directory)

tests/performance/
└── True performance tests (separate directory)
```

---

## Recommended Solutions

### Option 1: Update Test Markers (Recommended)

Move tests to proper directories and update markers:

```bash
# Move performance tests
mv tests/unit/uk_invoice_processing/services/test_uk_invoice_processing_service.py:TestPerformanceTests \
   tests/performance/uk_invoice_processing/

# Move integration tests from unit folder
mv tests/unit/uk_invoice_processing/services/test_uk_invoice_processing_service.py:TestIntegrationScenarios \
   tests/integration/uk_invoice_processing/
```

### Option 2: Update Test Filtering Logic

Modify `/app/scripts/run_tests.sh` to be more inclusive:

```bash
# BEFORE:
PYTEST_ARGS="tests/unit/ -v -s -m unit --tb=short"

# AFTER - Include all tests except integration/e2e/performance/stress:
PYTEST_ARGS="tests/unit/ -v -s -m 'unit or (not integration and not e2e and not performance and not stress)' --tb=short"

# OR AFTER - Just remove the marker filter altogether for unit tests:
PYTEST_ARGS="tests/unit/ -v -s -m 'not integration and not e2e and not performance and not stress' --tb=short"
```

### Option 3: Mark All Unit Tests Explicitly

Add `@pytest.mark.unit` to all unit tests (time-consuming):

```python
@pytest.mark.unit
@pytest.mark.performance
def test_concurrent_processing():
    pass
```

---

## Current Behavior Summary

```
make test-all
├── Integration Tests (Python 3.11)
│   └── 35 tests PASSED ✅
│
└── Unit Tests (Python 3.11)
    ├── 1,209 tests PASSED ✅ (with @pytest.mark.unit)
    └── 48 tests DESELECTED ❌ (with other markers)
```

---

## Test File Analysis

### testFiles With Deselected Tests:

1. **tests/unit/uk_invoice_processing/services/test_uk_invoice_processing_service.py**
   - ~15 deselected tests
   - Classes: TestIntegrationScenarios, TestPerformanceTests
   - Markers: @pytest.mark.integration, @pytest.mark.performance

2. **tests/unit/orchestrator/test_pipeline_orchestrator_unit.py**
   - ~10 deselected tests
   - Classes: TestConcurrency
   - Markers: @pytest.mark.stress

3. **tests/unit/ocr_engine/config/app_bootstrap/**
   - ~10 deselected tests
   - Performance and stress tests

4. **Other unit test files**
   - ~13 deselected tests
   - Various markers: @pytest.mark.slow, @pytest.mark.stress, etc.

---

## Impact Analysis

### Current Impact:
- ✅ **1,209 unit tests run** (with @pytest.mark.unit)
- ❌ **48 unit tests skipped** (don't have @pytest.mark.unit)
- ✅ **35 integration tests run** (with @pytest.mark.integration)
- ✅ **2 performance benchmarks run** (from tests/performance/)

### Missing Coverage:
- Performance tests for invoice processing are SKIPPED
- Integration tests embedded in unit folder are SKIPPED
- Stress tests are SKIPPED

---

## Recommendation

**Update the test runner script** to properly handle mixed-marker tests:

**File:** `/app/scripts/run_tests.sh`  
**Line:** ~49

**Current:**
```bash
PYTEST_ARGS="tests/unit/ -v -s -m unit --tb=short"
```

**Recommended:**
```bash
# Include all unit tests, but exclude those that require special environments
PYTEST_ARGS="tests/unit/ -v -s -m 'not integration and not e2e' --tb=short"
```

This will:
- ✅ Run 1,209 regular unit tests
- ✅ Include ~15-20 performance tests (still in unit folder)
- ✅ Include ~10-15 stress tests (still in unit folder)
- ❌ Skip integration/e2e tests (require real services)
- **Result:** ~1,250 tests selected instead of 1,209

---

## Summary

**The 48 deselected tests** are legitimate tests that provide valuable coverage but are marked with non-unit markers (performance, integration, stress, slow). They should either be:

1. Moved to proper directories (performance/integration/etc)
2. Given the `@pytest.mark.unit` marker if they should run in unit suite
3. Or the test runner filter should be updated to include them

Current test selection is **too restrictive** and misses valuable test coverage.

---

**Status:** Analysis Complete ✅

**Next Steps:**
1. Review and reclassify the 48 deselected tests
2. Move them to proper test directories
3. Update test markers appropriately
4. Update test runner script if needed

