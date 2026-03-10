#!/bin/bash
# scripts/run_integration_tests.sh - Fixed for Docker networking

set -e
set -o pipefail

echo "🔍 Starting Test Runner"
echo "Python version: $(python --version)"
echo "==================================="

# Detect if running inside Docker
if [ -f /.dockerenv ] || [ -f /run/.containerenv ]; then
    echo "🐳 Running inside Docker container"
    INSIDE_DOCKER=true
    # Inside Docker, use service names
    DEFAULT_API_URL="http://test-api:8000"
else
    echo "💻 Running on host machine"
    INSIDE_DOCKER=false
    # On host, use localhost with mapped port
    DEFAULT_API_URL="http://localhost:8001"
fi

# Use the appropriate URL
API_URL=${API_URL:-$DEFAULT_API_URL}
MAX_WAIT=${MAX_WAIT:-180}
WAIT_INTERVAL=${WAIT_INTERVAL:-5}
INTEGRATION_ONLY=${INTEGRATION_ONLY:-"false"}  # Default to integration tests for this script
UNIT_ONLY=${UNIT_ONLY:-"false"}
E2E_ONLY=${E2E_ONLY:-"false"}
PERFORMANCE_ONLY=${PERFORMANCE_ONLY:-"false"}
TRUE_E2E_ONLY=${TRUE_E2E:-"false"}

echo "Detected environment:"
echo "  Inside Docker: $INSIDE_DOCKER"
echo "  Using API_URL: $API_URL"
echo "  Container hostname: $(hostname)"

# Determine test type
if [ "$INTEGRATION_ONLY" = "true" ]; then
    echo "📋 Running INTEGRATION tests only"
    PYTEST_ARGS="tests/integration/ -v -s -m integration --tb=short"
elif [ "$TRUE_E2E_ONLY" = "true" ]; then
    echo "📋 Running TRUE_E2E tests only"
    # TRUE_E2E runs in a separate folder and uses the 'true_e2e' marker for clarity
    PYTEST_ARGS="tests/true_e2e/ -v -s -m true_e2e --tb=short"
elif [ "$E2E_ONLY" = "true" ]; then
    echo "📋 Running E2E tests only"
    PYTEST_ARGS="tests/e2e/ -v -s -m e2e --tb=short"
elif [ "$PERFORMANCE_ONLY" = "true" ]; then
    echo "📋 Running PERFORMANCE tests only"
    PYTEST_ARGS="tests/performance/ -v -s -m performance --tb=short"
elif [ "$UNIT_ONLY" = "true" ]; then
    echo "📋 Running UNIT tests only"
    PYTEST_ARGS="tests/unit/ -v -s -m unit --tb=short"
    # Skip service checks for unit tests
    CHECK_MONGODB=false
    CHECK_REDIS=false
else
    echo "📋 Running ALL tests"
    PYTEST_ARGS="tests/ -v -s --tb=short"
fi

echo "Environment:"
echo "  API_URL: $API_URL"
echo "  INTEGRATION_ONLY: $INTEGRATION_ONLY"
echo "  TRUE_E2E_ONLY: $TRUE_E2E_ONLY"
echo "  E2E_ONLY: $E2E_ONLY"
echo "  UNIT_ONLY: $UNIT_ONLY"
echo "  PYTEST_ARGS: $PYTEST_ARGS"

# Enhanced wait function that works in both Docker and host environments
wait_for_service() {
    local service_url=$1
    local service_name=$2
    local elapsed=0
    local host
    local port

    echo "⏳ Waiting for $service_name to be ready at $service_url..."

    # Extract host and port from URL
    if [[ $service_url =~ http://([^:/]+)(:([0-9]+))? ]]; then
        host=${BASH_REMATCH[1]}
        port=${BASH_REMATCH[3]:-80}
    else
        echo "❌ Invalid URL format: $service_url"
        return 1
    fi

    echo "  Host: $host, Port: $port"
    echo "  Inside Docker: $INSIDE_DOCKER"

    # Special handling for Docker networking
    if [ "$INSIDE_DOCKER" = "true" ]; then
        echo "  🐳 Inside Docker container:"
        echo "    - Using Docker service networking"
        echo "    - Testing connectivity to $host:$port"

        # Try to ping the host first (Docker service name)
        if command -v ping >/dev/null 2>&1; then
            echo "    - Pinging $host..."
            if ping -c 1 -W 2 "$host" >/dev/null 2>&1; then
                echo "    ✅ Host $host is reachable"
            else
                echo "    ⚠️  Cannot ping $host, trying anyway..."
            fi
        fi
    fi

    while [ $elapsed -lt $MAX_WAIT ]; do
        # Method 1: Try basic TCP connection
        if command -v nc >/dev/null 2>&1; then
            if timeout 2 nc -z -w 2 "$host" "$port" 2>/dev/null; then
                echo "  ✅ Port $port is open on $host"
                # Port is open, now try HTTP
            else
                echo "  ⏳ Port $port not yet open on $host"
            fi
        fi

        # Method 2: Try curl to health endpoint
        if curl -f -s --max-time 3 "${service_url}/health" > /dev/null 2>&1; then
            echo "✅ $service_name is ready after ${elapsed}s (health check passed)"
            # Also try to get response to verify
            HEALTH_RESPONSE=$(curl -s --max-time 3 "${service_url}/health" || echo "{}")
            echo "  Health response: $HEALTH_RESPONSE"
            return 0
        fi

        # Method 3: Try root endpoint
        if curl -f -s --max-time 3 "${service_url}/" > /dev/null 2>&1; then
            echo "✅ $service_name is ready after ${elapsed}s (root endpoint)"
            return 0
        fi

        # Show progress
        if [ $((elapsed % 10)) -eq 0 ]; then
            echo "   Still waiting for $service_name... (${elapsed}s/${MAX_WAIT}s)"

            # Debug output every 30 seconds
            if [ $((elapsed % 30)) -eq 0 ]; then
                echo "   🔍 Debug connection attempt to ${service_url}/health:"
                timeout 3 curl -v "${service_url}/health" 2>&1 | \
                    grep -E "(Failed to connect|Connection refused|Connection timed out|Connected to|HTTP)" | \
                    head -5 || true

                # Show network info
                if [ "$INSIDE_DOCKER" = "true" ]; then
                    echo "   📡 Network info:"
                    if command -v ip >/dev/null 2>&1; then
                        ip addr show | grep "inet " | head -3
                    fi
                    echo "   🌐 Route to $host:"
                    if command -v traceroute >/dev/null 2>&1; then
                        timeout 2 traceroute -n -m 3 "$host" 2>/dev/null || true
                    fi
                fi
            fi
        fi

        sleep $WAIT_INTERVAL
        elapsed=$((elapsed + WAIT_INTERVAL))
    done

    echo "❌ Timeout waiting for $service_name after ${MAX_WAIT}s"

    # Final diagnostic information
    echo "🔧 Final diagnostic information:"

    # Network diagnostic
    echo "  Network status:"
    if command -v netstat >/dev/null 2>&1; then
        netstat -tuln | head -10 || true
    fi

    # Try different diagnostic methods
    echo "  Testing connectivity to $host:$port:"

    # 1. Try telnet-style connection
    if command -v bash >/dev/null 2>&1; then
        echo "  - Testing TCP connection..."
        timeout 2 bash -c "echo > /dev/tcp/$host/$port" 2>/dev/null && \
            echo "    ✅ TCP connection successful" || \
            echo "    ❌ TCP connection failed"
    fi

    # 2. Check if we can resolve the host
    echo "  - Host resolution:"
    if command -v getent >/dev/null 2>&1; then
        getent hosts "$host" || echo "    ❌ Cannot resolve $host"
    fi

    # 3. Try ping
    if command -v ping >/dev/null 2>&1; then
        echo "  - Pinging $host..."
        ping -c 2 -W 2 "$host" 2>&1 | grep -E "(packets transmitted|time=)" || \
            echo "    ❌ Ping failed"
    fi

    return 1
}

# Only wait for services if running e2e,integration and performance tests
if [ "$TRUE_E2E_ONLY" = "true" ] || [ "$PERFORMANCE_ONLY" = "true" ] || [ "$E2E_ONLY" = "true" ] || [ "$INTEGRATION_ONLY" = "true" ] || [ "$UNIT_ONLY" = "false" ]; then
    echo "⏳ Checking services for integration tests..."

    # Wait for API
    wait_for_service "$API_URL" "API"

    # Additional service checks if inside Docker
    if [ "$INSIDE_DOCKER" = "true" ]; then
        echo "🐳 Additional Docker service checks:"

        # Check MongoDB
        if [ "${CHECK_MONGODB:-true}" = "true" ]; then
            echo "  Checking MongoDB (test-mongodb:27017)..."
            if timeout 5 nc -z -w 2 test-mongodb 27017 2>/dev/null; then
                echo "  ✅ MongoDB is reachable"
            else
                echo "  ⚠️  MongoDB not reachable"
            fi
        fi

        # Check Redis
        if [ "${CHECK_REDIS:-true}" = "true" ]; then
            echo "  Checking Redis (test-redis:6379)..."
            if timeout 5 nc -z -w 2 test-redis 6379 2>/dev/null; then
                echo "  ✅ Redis is reachable"
            else
                echo "  ⚠️  Redis not reachable"
            fi
        fi

        # Check MinIO
        echo "  Checking MinIO (test-minio:9000)..."
        if timeout 5 nc -z -w 2 test-minio 9000 2>/dev/null; then
            echo "  ✅ MinIO is reachable"
        else
            echo "  ⚠️  MinIO not reachable"
        fi
    fi
else
    echo "⏭️  Skipping service checks for unit tests"
fi

# Clear Python cache to avoid import conflicts
echo "Clearing Python cache..."
find /app -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find /app -type f -name "*.pyc" -delete 2>/dev/null || true
find /app -type f -name "*.pyo" -delete 2>/dev/null || true

# Run tests
echo "🧪 Running tests: pytest $PYTEST_ARGS"
echo "==================================="

# Set environment variable for tests
export API_URL="$API_URL"
export TEST_MODE=true

# Use eval to preserve quoted marker expressions in PYTEST_ARGS
eval pytest $PYTEST_ARGS
EXIT_CODE=$?

echo "==================================="
if [ $EXIT_CODE -eq 0 ]; then
    echo "✅ Tests passed!"
else
    echo "❌ Tests failed with exit code: $EXIT_CODE"
fi

exit $EXIT_CODE
