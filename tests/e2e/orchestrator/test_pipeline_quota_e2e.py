import pytest
import os
from fastapi import status

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_process_invoice_quota_enforcement(authenticated_async_client, test_user_data, test_mongodb_client, sample_invoice_pdf, clean_test_environment):
    user_id = test_user_data["user_id"]

    # Ensure clean state
    await test_mongodb_client.subscriptions.delete_many({"user_id": user_id})
    await test_mongodb_client.quota_limits.delete_many({"user_id": user_id})

    # Create subscription with free tier and 0 document quota
    await test_mongodb_client.subscriptions.insert_one({
        "user_id": user_id,
        "tier": "free",
        "monthly_quota_documents": 0,
        "monthly_api_credits": 0
    })

    # Upload PDF - expect 402 payment required for free tier exceeding quota
    with open(str(sample_invoice_pdf), 'rb') as f:
        files = {'file': ('test_invoice.pdf', f.read(), 'application/pdf')}
        response = await authenticated_async_client.post('/api/v1/pipeline/process-invoice', files=files)
        assert response.status_code == status.HTTP_402_PAYMENT_REQUIRED

    # Now upgrade to paid tier with 0 quota (simulate paid tier allowing overage)
    await test_mongodb_client.subscriptions.update_one({"user_id": user_id}, {"$set": {"tier": "starter", "monthly_quota_documents": 0}})

    # Ensure API overage policy allows paid tiers to proceed when credits are 0
    os.environ['API_OVERAGE_POLICY'] = 'allow_overage'

    # Upload PDF again - expect processing to start (200)
    with open(str(sample_invoice_pdf), 'rb') as f:
        files = {'file': ('test_invoice.pdf', f.read(), 'application/pdf')}
        response = await authenticated_async_client.post('/api/v1/pipeline/process-invoice', files=files)
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert 'job_id' in data

    # Cleanup any env changes
    try:
        del os.environ['API_OVERAGE_POLICY']
    except KeyError:
        pass
