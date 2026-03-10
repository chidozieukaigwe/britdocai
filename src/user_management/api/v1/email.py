# Add to your FastAPI app or create a new file
import logging

from fastapi import APIRouter, HTTPException

from user_management.services.email_service import EmailService

logger = logging.getLogger("user_management.api.v1.email")

router = APIRouter(prefix="/email", tags=["email"])


@router.get("/health")
async def email_health_check():
    """Check email service health"""
    service = EmailService()
    health = await service.health_check()

    # Add MailDev-specific info
    if service.email_config.is_maildev_enabled:
        health["maildev"] = {
            "enabled": True,
            "web_ui": f"http://localhost:{service.email_config.maildev_web_port}",
            "smtp_port": service.email_config.maildev_smtp_port,
            "smtp_host": service.email_config.smtp_host,
        }

    return health
