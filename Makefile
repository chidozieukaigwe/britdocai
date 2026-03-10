# Makefile - Recommended approach

# === BUILD COMMANDS ===
.PHONY: build
build:
	docker-compose -f docker-compose.test.yml build

# === TEST COMMANDS ===
# Start test services in background
.PHONY: test-up
test-up: build
	docker-compose -f docker-compose.test.yml up -d
	@echo "Waiting for services to be ready..."
	@sleep 15
	@echo "Services started. Use 'make test-run' to run tests."

# Stop test services
.PHONY: test-down
test-down:
	docker-compose -f docker-compose.test.yml down

# Run integration tests (assumes services are running)
.PHONY: test-run
test-run:
	docker-compose -f docker-compose.test.yml run --rm test-runner

# Run Python 3.9 compatibility tests
.PHONY: test-run-39
test-run-39:
	docker-compose -f docker-compose.test.yml run --rm test-python39

# Complete integration test workflow
.PHONY: test-integration
test-integration: build test-up
	@echo "=== Running integration tests ==="
	docker-compose -f docker-compose.test.yml run --rm \
		-e INTEGRATION_ONLY=true \
		-e E2E_ONLY=false \
		-e UNIT_ONLY=false \
		test-runner
	@echo "=== Tests complete, stopping services ==="
	docker-compose -f docker-compose.test.yml down

# Complete unit test workflow
.PHONY: test-unit
test-unit: build
	@echo "=== Running unit tests with Python 3.11 ==="
	docker-compose -f docker-compose.test.yml run --rm \
		-e INTEGRATION_ONLY=false \
		-e E2E_ONLY=false \
		-e PERFORMANCE_ONLY=false\
		-e UNIT_ONLY=true \
		test-runner
	@echo "=== Tests complete, stopping services ==="
	docker-compose -f docker-compose.test.yml down

# Complete e2e test workflow
.PHONY: test-e2e
test-e2e: build test-up
	@echo "=== Running e2e tests with Python 3.11 ==="
	docker-compose -f docker-compose.test.yml run --rm \
		-e E2E_ONLY=true \
		-e INTEGRATION_ONLY=false \
		-e UNIT_ONLY=false \
		test-runner
	@echo "=== Tests complete, stopping services ==="
	docker-compose -f docker-compose.test.yml down

# Complete true e2e test workflow (opt-in strict e2e)
.PHONY: test-true-e2e
test-true-e2e: clean-test build test-up
	@echo "=== Running TRUE_E2E_ONLY tests with Python 3.11 ==="
	docker-compose -f docker-compose.test.yml run --rm \
		-e TRUE_E2E_ONLY=true \
		-e E2E_ONLY=false \
		-e INTEGRATION_ONLY=false \
		-e UNIT_ONLY=false \
		test-runner pytest -v -s -m true_e2e --tb=short tests/true_e2e/
	@echo "=== Tests complete, stopping services ==="
	docker-compose -f docker-compose.test.yml down

# Complete performance test workflow
.PHONY: test-performance
test-performance: build test-up
	@echo "=== Running e2e tests with Python 3.11 ==="
	docker-compose -f docker-compose.test.yml run --rm \
		-e E2E_ONLY=false \
		-e INTEGRATION_ONLY=false \
		-e UNIT_ONLY=false \
		-e PERFORMANCE_ONLY=true\
		test-runner
	@echo "=== Tests complete, stopping services ==="
	docker-compose -f docker-compose.test.yml down

# Complete Python 3.9 compatibility test workflow
.PHONY: test-compatibility
test-compatibility: build test-up
	@echo "=== Running Python 3.9 compatibility tests ==="
	docker-compose -f docker-compose.test.yml run --rm test-python39
	docker-compose -f docker-compose.test.yml down

# One command to run everything
.PHONY: test-all
test-all: build test-up
	@echo "=== Running all tests ==="
	@echo "1. Integration tests (Python 3.11)..."
	@docker-compose -f docker-compose.test.yml run --rm -e INTEGRATION_ONLY=true -e E2E_ONLY=false -e PERFORMANCE_ONLY=false -e UNIT_ONLY=false test-runner || echo "Integration tests failed"
	@echo "\n2. Performance tests (Python 3.11)..."
	@docker-compose -f docker-compose.test.yml run --rm -e PERFORMANCE_ONLY=true -e INTEGRATION_ONLY=false -e E2E_ONLY=false -e UNIT_ONLY=false test-runner || echo "Performance tests failed"
	@echo "\n3. E2E tests (Python 3.11)..."
	@docker-compose -f docker-compose.test.yml run --rm -e E2E_ONLY=true -e INTEGRATION_ONLY=false -e PERFORMANCE_ONLY=false -e UNIT_ONLY=false test-runner || echo "E2E tests failed"
	@echo "\n3.5. TRUE_E2E tests (Python 3.11)..."
	@docker-compose -f docker-compose.test.yml run --rm -e TRUE_E2E=true -e E2E_ONLY=true -e INTEGRATION_ONLY=false -e PERFORMANCE_ONLY=false -e UNIT_ONLY=false test-runner || echo "TRUE_E2E tests failed"
	@echo "\n4. Unit tests (Python 3.9)..."
	@docker-compose -f docker-compose.test.yml run --rm test-python39 || echo "Python 3.9 tests failed"
	@docker-compose -f docker-compose.test.yml down

# === TEST SPECIFIC FILE ===
.PHONY: test-file
test-file: build test-up
ifndef TEST_FILE
	$(error TEST_FILE is not set. Usage: make test-file TEST_FILE=tests/path/to/test_file.py)
endif
	@echo "=== Running tests from: $(TEST_FILE) ==="
	docker-compose -f docker-compose.test.yml run --rm test-runner pytest -v -s --tb=short --capture=no $(TEST_FILE)

# === DEBUG COMMANDS ===
.PHONY: test-logs
test-logs:
	docker-compose -f docker-compose.test.yml logs -f

.PHONY: test-shell
test-shell:
	docker-compose -f docker-compose.test.yml run --rm test-runner /bin/bash

.PHONY: test-status
test-status:
	docker-compose -f docker-compose.test.yml ps

# === CLEANUP COMMANDS ===
.PHONY: clean
clean:
	docker-compose -f docker-compose.test.yml down -v
	docker system prune -f --volumes

.PHONY: clean-test
clean-test:
	docker-compose -f docker-compose.test.yml down -v

# === ALIASES (for backward compatibility) ===
docker-test-build: build
docker-test-integration: test-integration
docker-test-unit-compatibility: test-compatibility
docker-test-unit: test-unit
docker-test-all: test-all
docker-test-clean: clean

# === LOCAL DEV: Push metrics to BetterStack (local only) ===
.PHONY: push-metrics-local
push-metrics-local:
	@echo "Running local metrics push using monitoring/betterstack/local_vector_push.py"
	@INGEST_HOST=$$(sed -n 's/^BETTERSTACK_LOCAL_INGEST_HOST=//p' .env) \
	INGEST_TOKEN=$$(sed -n 's/^BETTERSTACK_LOCAL_SOURCE_TOKEN=//p' .env) \
	METRICS_AUTH_TOKEN=$$(sed -n 's/^METRICS_AUTH_TOKEN=//p' .env) \
	/Users/chido/Desktop/britdocai/.venv/bin/python monitoring/betterstack/local_vector_push.py --metrics-url http://localhost:8000/metrics --ingest-host "$${INGEST_HOST}" --source-token "$${INGEST_TOKEN}"
