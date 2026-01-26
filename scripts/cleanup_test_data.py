# scripts/cleanup_tests.py
"""
Clean up test data after tests
"""
import os
import sys
import asyncio
from datetime import datetime, timedelta
from motor.motor_asyncio import AsyncIOMotorClient


async def cleanup_test_data():
    """Remove test data created during tests"""
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    db_name = os.getenv("MONGODB_DB", "ocr_test")

    print("Cleaning up test data...")
    client = AsyncIOMotorClient(mongodb_uri)
    db = client[db_name]

    # Delete test users (created in last hour)
    one_hour_ago = datetime.now() - timedelta(hours=1)

    result = await db.users.delete_many({
        "email": {"$regex": "test_.*@example.com"},
        "created_at": {"$lt": one_hour_ago}
    })
    print(f"Deleted {result.deleted_count} test users")

    # Clean up old tokens
    await db.email_verification_tokens.delete_many({
        "created_at": {"$lt": one_hour_ago}
    })
    await db.password_reset_tokens.delete_many({
        "created_at": {"$lt": one_hour_ago}
    })

    client.close()
    print("Cleanup complete")


if __name__ == "__main__":
    asyncio.run(cleanup_test_data())