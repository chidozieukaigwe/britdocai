# start_celery_worker.py
# !/usr/bin/env python
"""
Entry point script for Celery workers in container environment.
"""
import os
import sys
import logging
import time
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Configure logging
logging.basicConfig(
    level=os.environ.get('CELERY_LOG_LEVEL', 'INFO'),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('/app/logs/celery.log')
    ]
)
logger = logging.getLogger(__name__)


def wait_for_services():
    """Wait for dependent services to be ready"""
    import socket
    import time

    services = {
        'redis': (os.environ.get('REDIS_HOST', 'redis'), 6379),
        'mongodb': (os.environ.get('MONGODB_HOST', 'mongodb'), 27017),
        'minio': (os.environ.get('MINIO_HOST', 'minio'), 9000),
    }

    for service_name, (host, port) in services.items():
        logger.info(f"Waiting for {service_name} at {host}:{port}...")
        max_retries = 30
        for i in range(max_retries):
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(2)
                result = sock.connect_ex((host, port))
                sock.close()
                if result == 0:
                    logger.info(f"{service_name} is ready")
                    break
            except Exception as e:
                logger.debug(f"Connection attempt {i + 1}/{max_retries} to {service_name} failed: {e}")

            if i < max_retries - 1:
                time.sleep(2)
        else:
            logger.error(f"{service_name} not ready after {max_retries * 2} seconds")
            return False

    return True


def main():
    """Start the Celery worker with initialized dependencies"""
    logger.info("Starting Celery worker...")
    logger.info(f"Worker name: {os.environ.get('CELERY_WORKER_NAME', 'unknown')}")
    logger.info(f"Concurrency: {os.environ.get('CELERY_CONCURRENCY', '2')}")

    # Check required environment variables
    required_vars = [
        "REDIS_URL",
        "S3_BUCKET_NAME",
        "APP_DOCUMENT_ENCRYPTION_KEY",
        "MINIO_ROOT_USER",
        "MINIO_ROOT_PASSWORD",
    ]

    missing_vars = [var for var in required_vars if not os.environ.get(var)]
    if missing_vars:
        logger.error(f"Missing required environment variables: {missing_vars}")
        sys.exit(1)

    # Wait for dependent services
    if not wait_for_services():
        logger.error("Dependent services not ready, exiting")
        sys.exit(1)

    # Initialize dependencies
    try:
        from celery_dependencies import initialize_dependencies
        initialize_dependencies()
        logger.info("Dependencies initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize dependencies: {e}")
        sys.exit(1)

    # Start Celery worker
    from celery.bin.worker import worker
    from pdf_processing_tasks import app

    worker_obj = worker(app=app)

    # Parse command line arguments
    options = {
        'loglevel': os.environ.get('CELERY_LOG_LEVEL', 'INFO'),
        'queues': os.environ.get('CELERY_QUEUES', 'pdf_processing,maintenance'),
        'concurrency': os.environ.get('CELERY_CONCURRENCY', '2'),
        'hostname': os.environ.get('CELERY_WORKER_NAME', f'worker_{os.getpid()}'),
        'pool': 'prefork',
        'autoscale': os.environ.get('CELERY_AUTOSCALE', None),  # e.g., "10,3"
        'max_tasks_per_child': os.environ.get('CELERY_MAX_TASKS_PER_CHILD', '100'),
        'time_limit': os.environ.get('CELERY_TIME_LIMIT', '1800'),
    }

    # Remove None values
    options = {k: v for k, v in options.items() if v is not None}

    logger.info(f"Starting worker with options: {options}")

    try:
        worker_obj.run(**options)
    except KeyboardInterrupt:
        logger.info("Worker stopped by user")
    except Exception as e:
        logger.error(f"Worker failed: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()