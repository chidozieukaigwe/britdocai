# scripts/setup_test_db.py
"""
Setup test database with initial data
"""
import os
import sys
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient


async def setup_test_database():
    """Create test database and collections"""
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
    db_name = os.getenv("MONGODB_DB", "ocr_test")

    print(f"Connecting to MongoDB: {mongodb_uri}")
    client = AsyncIOMotorClient(mongodb_uri)
    db = client[db_name]

    # Create indexes if needed
    await db.users.create_index("email", unique=True)
    await db.users.create_index("status")
    await db.documents.create_index("user_id")

    # Clean existing test data (optional)
    if os.getenv("CLEAN_TEST_DB", "true").lower() == "true":
        print("Cleaning existing test data...")
        await db.users.delete_many({"email": {"$regex": "test_.*@example.com"}})
        await db.email_verification_tokens.delete_many({})
        await db.password_reset_tokens.delete_many({})
        await db.refresh_tokens.delete_many({})

    print("Test database setup complete")
    client.close()


if __name__ == "__main__":
    asyncio.run(setup_test_database())