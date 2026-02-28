# user_management/services/email_service.py
import os
import smtplib
import logging
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional, Dict, Any, List
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape
import asyncio
from concurrent.futures import ThreadPoolExecutor

from ocr_engine.config.factory import get_config

logger = logging.getLogger("user_management.services.email")


class EmailTemplate:
    """Email template configuration"""

    def __init__(self, name: str, subject: str, template_file: str):
        self.name = name
        self.subject = subject
        self.template_file = template_file

    def render(self, context: Dict[str, Any]) -> str:
        """Render template with context"""
        try:
            config = get_config()
            templates_dir = Path(config.email.email_templates_dir)

            # Ensure templates directory exists
            templates_dir.mkdir(parents=True, exist_ok=True)

            # Setup Jinja2 environment
            env = Environment(
                loader=FileSystemLoader(templates_dir),
                autoescape=select_autoescape(['html', 'xml'])
            )

            # Load and render template
            template = env.get_template(self.template_file)
            return template.render(**context)

        except Exception as e:
            logger.error(f"Failed to render email template {self.name}: {e}")
            raise


class EmailTemplates:
    """Available email templates"""

    # User-related emails
    VERIFICATION = EmailTemplate(
        name="verification",
        subject="Verify Your Email Address",
        template_file="verification.html"
    )

    PASSWORD_RESET = EmailTemplate(
        name="password_reset",
        subject="Reset Your Password",
        template_file="password_reset.html"
    )

    WELCOME = EmailTemplate(
        name="welcome",
        subject="Welcome to OCR MVP!",
        template_file="welcome.html"
    )

    PASSWORD_CHANGED = EmailTemplate(
        name="password_changed",
        subject="Your Password Has Been Changed",
        template_file="password_changed.html"
    )

    ACCOUNT_LOCKED = EmailTemplate(
        name="account_locked",
        subject="Account Security Alert",
        template_file="account_locked.html"
    )

    ACCOUNT_UNLOCKED = EmailTemplate(
        name="account_unlocked",
        subject="Account Access Restored",
        template_file="account_unlocked.html"
    )

    QUOTA_WARNING = EmailTemplate(
        name="quota_warning",
        subject="Quota Usage Warning",
        template_file="quota_warning.html"
    )

    QUOTA_EXCEEDED = EmailTemplate(
        name="quota_exceeded",
        subject="Quota Exceeded",
        template_file="quota_exceeded.html"
    )


class EmailService:
    """Production-ready email service with templating and async support"""

    def __init__(self, config=None):
        """
        Initialize email service.

        Args:
            config: Optional AppConfig instance. If None, will use get_config()
        """
        self.config = config or get_config()
        self.email_config = self.config.email

        # Thread pool for synchronous operations
        self.thread_pool = ThreadPoolExecutor(max_workers=4)

        # Initialize Jinja2 environment
        self._setup_templates()

        # Rate limiting tracking
        self.sent_emails = {}

        logger.info(f"Email service initialized. Test mode: {self.email_config.email_test_mode}")

        # Log MailDev status if enabled
        if self.email_config.is_maildev_enabled:
            logger.info(f"MailDev enabled. Web UI: http://localhost:{self.email_config.maildev_web_port}")

    def _setup_templates(self):
        """Setup template environment"""
        try:
            templates_dir = Path(self.email_config.email_templates_dir)
            # Ensure the configured templates directory exists (may be relative to cwd)
            templates_dir.mkdir(parents=True, exist_ok=True)

            # Fallback directory: package-provided templates under src/templates/emails
            try:
                fallback_dir = Path(__file__).resolve().parents[2] / 'templates' / 'emails'
                if fallback_dir.exists():
                    loader = FileSystemLoader([templates_dir, fallback_dir])
                else:
                    loader = FileSystemLoader(templates_dir)
            except Exception:
                loader = FileSystemLoader(templates_dir)

            self.jinja_env = Environment(
                loader=loader,
                autoescape=select_autoescape(['html', 'xml'])
            )

            # Add custom filters if needed
            self.jinja_env.filters['format_date'] = lambda d: d.strftime('%B %d, %Y') if d else ''

        except Exception as e:
            logger.error(f"Failed to setup email templates: {e}")
            self.jinja_env = None

    def _check_rate_limit(self, recipient: str) -> bool:
        """Check if email rate limit is exceeded for recipient"""
        now = datetime.now()
        hour_ago = now - timedelta(hours=1)

        # Clean old entries
        self.sent_emails = {
            k: v for k, v in self.sent_emails.items()
            if v > hour_ago
        }

        # Count emails sent to this recipient in the last hour
        recipient_count = sum(
            1 for email_time in self.sent_emails.values()
            if email_time > hour_ago
        )

        return recipient_count < self.email_config.emails_per_hour

    def _record_email_sent(self, recipient: str):
        """Record email sent for rate limiting"""
        self.sent_emails[recipient] = datetime.now()

    def _get_actual_recipient(self, recipient: str) -> str:
        """Get actual recipient address (handles test mode)"""
        if self.email_config.email_test_mode and self.email_config.test_email_recipient:
            logger.debug(f"Test mode: Redirecting email from {recipient} to {self.email_config.test_email_recipient}")
            return self.email_config.test_email_recipient
        return recipient

    def _create_email_message(
            self,
            to_email: str,
            subject: str,
            html_body: str,
            text_body: Optional[str] = None
    ) -> MIMEMultipart:
        """Create MIME email message"""
        message = MIMEMultipart('alternative')
        message['Subject'] = subject
        message['From'] = f"{self.email_config.from_name} <{self.email_config.from_email}>"
        message['To'] = to_email
        message['Reply-To'] = self.email_config.support_email

        # Add headers for better deliverability
        message['X-Mailer'] = 'OCR MVP Email Service'
        message['X-Priority'] = '3'
        message['X-MSMail-Priority'] = 'Normal'

        # Create plain text version if not provided
        if not text_body:
            # Simple HTML to text conversion (for MVP)
            import re
            text_body = re.sub(r'<[^>]+>', '', html_body)
            text_body = re.sub(r'\s+', ' ', text_body).strip()

        # Attach both HTML and plain text versions
        message.attach(MIMEText(text_body, 'plain'))
        message.attach(MIMEText(html_body, 'html'))

        return message

    # In EmailService class, update the _send_smtp_email method:

    def _send_smtp_email(self, message: MIMEMultipart) -> bool:
        """Send email via SMTP (with MailDev support)"""
        try:
            # For MailDev, use simpler configuration
            if self.email_config.is_maildev_enabled:
                logger.debug(
                    f"Sending email via MailDev at {self.email_config.smtp_host}:{self.email_config.smtp_port}")
                server = smtplib.SMTP(
                    self.email_config.smtp_host,
                    self.email_config.smtp_port,
                    timeout=10
                )
                # MailDev doesn't require authentication
                if self.email_config.smtp_username and self.email_config.smtp_password:
                    server.login(
                        self.email_config.smtp_username,
                        self.email_config.smtp_password
                    )
            else:
                # Original SMTP logic for production
                if self.email_config.use_ssl:
                    server = smtplib.SMTP_SSL(
                        self.email_config.smtp_host,
                        self.email_config.smtp_port,
                        timeout=10
                    )
                else:
                    server = smtplib.SMTP(
                        self.email_config.smtp_host,
                        self.email_config.smtp_port,
                        timeout=10
                    )

                # Start TLS if required
                if self.email_config.use_tls and not self.email_config.use_ssl:
                    server.starttls()

                # Login if credentials provided
                if self.email_config.smtp_username and self.email_config.smtp_password:
                    server.login(
                        self.email_config.smtp_username,
                        self.email_config.smtp_password
                    )

            # Send email
            server.send_message(message)
            server.quit()

            # Log MailDev web interface URL if enabled
            if self.email_config.is_maildev_enabled:
                logger.info(f"Email sent via MailDev. View at: http://localhost:{self.email_config.maildev_web_port}")

            return True

        except Exception as e:
            logger.error(f"Failed to send email: {e}", exc_info=True)
            return False

    def _render_template(
            self,
            template: EmailTemplate,
            context: Dict[str, Any]
    ) -> str:
        """Render email template with context"""
        try:
            if self.jinja_env is None:
                raise ValueError("Template environment not initialized")

            template_obj = self.jinja_env.get_template(template.template_file)
            return template_obj.render(**context)

        except Exception as e:
            logger.error(f"Failed to render template {template.name}: {e}")
            # Fallback to simple template
            return self._create_fallback_content(template, context)

    def _create_fallback_content(
            self,
            template: EmailTemplate,
            context: Dict[str, Any]
    ) -> str:
        """Create fallback email content when template fails"""
        base_context = {
            'app_name': 'OCR MVP',
            'support_email': self.email_config.support_email,
            'frontend_url': self.config.frontend_url,
            'year': datetime.now().year
        }
        context.update(base_context)

        if template.name == "verification":
            return f"""
            <html>
            <body>
                <h2>Verify Your Email</h2>
                <p>Hello {context.get('full_name', 'User')},</p>
                <p>Please verify your email address by clicking the link below:</p>
                <p><a href="{context.get('verification_url')}">Verify Email</a></p>
                <p>This link will expire in 24 hours.</p>
                <p>If you didn't create an account, you can ignore this email.</p>
                <br>
                <p>Best regards,<br>OCR MVP Team</p>
            </body>
            </html>
            """
        elif template.name == "password_reset":
            return f"""
            <html>
            <body>
                <h2>Reset Your Password</h2>
                <p>Hello {context.get('full_name', 'User')},</p>
                <p>You requested to reset your password. Click the link below:</p>
                <p><a href="{context.get('reset_url')}">Reset Password</a></p>
                <p>This link will expire in 1 hour.</p>
                <p>If you didn't request this, you can ignore this email.</p>
                <br>
                <p>Best regards,<br>OCR MVP Team</p>
            </body>
            </html>
            """
        # Add more fallbacks as needed
        return "<html><body><p>Email content</p></body></html>"

    async def send_email(
            self,
            to_email: str,
            subject: str,
            html_body: str,
            text_body: Optional[str] = None
    ) -> bool:
        """
        Send email asynchronously.

        Args:
            to_email: Recipient email address
            subject: Email subject
            html_body: HTML email content
            text_body: Plain text email content (optional)

        Returns:
            True if email sent successfully, False otherwise
        """
        try:
            # Check configuration
            if not self.email_config.is_configured:
                logger.warning("Email service not configured, skipping email send")
                return False

            # Check rate limit
            if not self._check_rate_limit(to_email):
                logger.warning(f"Rate limit exceeded for {to_email}")
                return False

            # Handle test mode
            actual_recipient = self._get_actual_recipient(to_email)

            # Create email message
            message = self._create_email_message(
                actual_recipient,
                subject,
                html_body,
                text_body
            )

            # Send email in thread pool (SMTP is blocking)
            loop = asyncio.get_event_loop()
            success = await loop.run_in_executor(
                self.thread_pool,
                self._send_smtp_email,
                message
            )

            if success:
                self._record_email_sent(to_email)
                logger.info(f"Email sent successfully to {to_email}", extra={
                    "recipient": to_email,
                    "actual_recipient": actual_recipient if actual_recipient != to_email else None,
                    "subject": subject,
                    "action": "email_sent"
                })
            else:
                logger.error(f"Failed to send email to {to_email}")

            return success

        except Exception as e:
            logger.error(f"Unexpected error sending email to {to_email}: {e}", exc_info=True)
            return False

    async def send_templated_email(
            self,
            to_email: str,
            template: EmailTemplate,
            context: Dict[str, Any]
    ) -> bool:
        """
        Send templated email.

        Args:
            to_email: Recipient email address
            template: EmailTemplate instance
            context: Template context variables

        Returns:
            True if email sent successfully, False otherwise
        """
        try:
            # Add common context variables
            base_context = {
                'app_name': 'OCR MVP',
                'support_email': self.email_config.support_email,
                'frontend_url': self.config.frontend_url,
                'current_year': datetime.now().year,
                'recipient_email': to_email
            }
            context.update(base_context)

            # Render template
            html_body = self._render_template(template, context)

            # Send email
            return await self.send_email(
                to_email=to_email,
                subject=template.subject,
                html_body=html_body
            )

        except Exception as e:
            logger.error(f"Failed to send templated email {template.name} to {to_email}: {e}")
            return False

    # Specific email methods for common use cases

    async def send_verification_email(
            self,
            to_email: str,
            full_name: str,
            verification_token: str,
            verification_url: str
    ) -> bool:
        """
        Send email verification email.

        Args:
            to_email: Recipient email
            full_name: User's full name
            verification_token: Verification token
            verification_url: Full verification URL

        Returns:
            True if email sent successfully
        """
        if not self.email_config.email_verification_enabled:
            logger.debug("Email verification disabled, skipping")
            return True

        context = {
            'full_name': full_name,
            'verification_token': verification_token,
            'verification_url': verification_url,
            'expiry_hours': 24
        }

        return await self.send_templated_email(
            to_email=to_email,
            template=EmailTemplates.VERIFICATION,
            context=context
        )

    async def send_password_reset_email(
            self,
            to_email: str,
            full_name: str,
            reset_token: str,
            reset_url: str
    ) -> bool:
        """
        Send password reset email.

        Args:
            to_email: Recipient email
            full_name: User's full name
            reset_token: Password reset token
            reset_url: Full reset URL

        Returns:
            True if email sent successfully
        """
        if not self.email_config.password_reset_enabled:
            logger.debug("Password reset emails disabled, skipping")
            return True

        context = {
            'full_name': full_name,
            'reset_token': reset_token,
            'reset_url': reset_url,
            'expiry_minutes': 60
        }

        return await self.send_templated_email(
            to_email=to_email,
            template=EmailTemplates.PASSWORD_RESET,
            context=context
        )

    async def send_welcome_email(
            self,
            to_email: str,
            full_name: str
    ) -> bool:
        """
        Send welcome email to new user.

        Args:
            to_email: Recipient email
            full_name: User's full name

        Returns:
            True if email sent successfully
        """
        context = {
            'full_name': full_name,
            'dashboard_url': f"{self.config.frontend_url}/dashboard",
            'documentation_url': f"{self.config.frontend_url}/docs",
            'quota_limit': 100,  # Default quota
        }

        return await self.send_templated_email(
            to_email=to_email,
            template=EmailTemplates.WELCOME,
            context=context
        )

    async def send_password_changed_email(
            self,
            to_email: str,
            full_name: str,
            changed_at: datetime
    ) -> bool:
        """
        Send notification when password is changed.

        Args:
            to_email: Recipient email
            full_name: User's full name
            changed_at: When password was changed

        Returns:
            True if email sent successfully
        """
        context = {
            'full_name': full_name,
            'changed_at': changed_at,
            'changed_at_formatted': changed_at.strftime('%B %d, %Y at %H:%M UTC'),
            'support_contact': self.email_config.support_email
        }

        return await self.send_templated_email(
            to_email=to_email,
            template=EmailTemplates.PASSWORD_CHANGED,
            context=context
        )

    async def send_quota_warning_email(
            self,
            to_email: str,
            full_name: str,
            current_usage: int,
            quota_limit: int,
            percentage: float
    ) -> bool:
        """
        Send quota usage warning email.

        Args:
            to_email: Recipient email
            full_name: User's full name
            current_usage: Current usage
            quota_limit: Quota limit
            percentage: Usage percentage

        Returns:
            True if email sent successfully
        """
        context = {
            'full_name': full_name,
            'current_usage': current_usage,
            'quota_limit': quota_limit,
            'percentage': percentage,
            'upgrade_url': f"{self.config.frontend_url}/billing/upgrade"
        }

        return await self.send_templated_email(
            to_email=to_email,
            template=EmailTemplates.QUOTA_WARNING,
            context=context
        )

    # Health check and utility methods

    async def test_connection(self) -> Dict[str, Any]:
        """
        Test email service connection.

        Returns:
            Dictionary with connection status and details
        """
        try:
            # Test SMTP connection
            if self.email_config.use_ssl:
                server = smtplib.SMTP_SSL(
                    self.email_config.smtp_host,
                    self.email_config.smtp_port,
                    timeout=10
                )
            else:
                server = smtplib.SMTP(
                    self.email_config.smtp_host,
                    self.email_config.smtp_port,
                    timeout=10
                )

            if self.email_config.use_tls and not self.email_config.use_ssl:
                server.starttls()

            # Try to login if credentials provided
            if self.email_config.smtp_username and self.email_config.smtp_password:
                server.login(
                    self.email_config.smtp_username,
                    self.email_config.smtp_password
                )

            server.quit()

            return {
                "healthy": True,
                "message": "Email service connection successful",
                "host": self.email_config.smtp_host,
                "port": self.email_config.smtp_port,
                "configured": self.email_config.is_configured,
                "test_mode": self.email_config.email_test_mode
            }

        except Exception as e:
            return {
                "healthy": False,
                "message": f"Email service connection failed: {str(e)}",
                "error": str(e),
                "host": self.email_config.smtp_host,
                "port": self.email_config.smtp_port
            }

    async def health_check(self) -> Dict[str, Any]:
        """Comprehensive health check"""
        connection_status = await self.test_connection()

        return {
            **connection_status,
            "config": {
                "from_email": self.email_config.from_email,
                "templates_dir": self.email_config.email_templates_dir,
                "features": {
                    "verification_enabled": self.email_config.email_verification_enabled,
                    "password_reset_enabled": self.email_config.password_reset_enabled
                },
                "rate_limit": self.email_config.emails_per_hour
            }
        }


_email_service_instance = None

def get_email_service() -> EmailService:
    """Dependency injection for EmailService - singleton pattern"""
    global _email_service_instance
    if _email_service_instance is None:
        _email_service_instance = EmailService()
    return _email_service_instance