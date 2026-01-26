# celery_beat_schedule.py
"""
Schedule configuration for Celery Beat.
"""
from celery.schedules import crontab

# Define your periodic tasks here
beat_schedule = {
    # Clean up failed jobs every day at 2 AM
    'cleanup-failed-jobs': {
        'task': 'pdf_processing_tasks.cleanup_failed_jobs',
        'schedule': crontab(hour=2, minute=0),
        'args': (24,),  # Clean up jobs older than 24 hours
    },

    # Clean up temporary files every Sunday at 3 AM
    'cleanup-temp-files': {
        'task': 'pdf_processing_tasks.cleanup_old_temporary_files',
        'schedule': crontab(hour=3, minute=0, day_of_week=0),  # Sunday
        'args': (7,),  # Clean up files older than 7 days
    },

    # Health check every 15 minutes
    'health-check': {
        'task': 'pdf_processing_tasks.health_check',
        'schedule': 900.0,  # Every 15 minutes in seconds
    },

    # Test storage connection every hour
    'test-storage-connection': {
        'task': 'pdf_processing_tasks.test_storage_connection',
        'schedule': 3600.0,  # Every hour in seconds
    },
}