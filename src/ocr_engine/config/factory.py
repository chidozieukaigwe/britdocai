# config/factory.py (Simplified)
from typing import Dict, Any, Optional, List
from enum import Enum
import os
from pathlib import Path
from dotenv import load_dotenv
from ocr_engine.utils.secrets import read_secret
from pydantic import BaseModel, Field, validator, ConfigDict, field_validator
import boto3
from botocore.client import Config as AWSConfig

# Load environment variables
load_dotenv()


class Environment(str, Enum):
    DEVELOPMENT = "development"
    STAGING = "staging"
    PRODUCTION = "production"
    TESTING = "testing"


class CloudProvider(str, Enum):
    AWS = "aws"
    AZURE = "azure"
    GCP = "gcp"
    LOCAL = "local"


class StorageConfig(BaseModel):
    """Complete storage configuration"""

    # Infrastructure connection
    provider: CloudProvider = Field(
        default_factory=lambda: CloudProvider(
            os.getenv("STORAGE_PROVIDER", "local").lower()
        )
    )
    bucket_name: str = Field(
        default_factory=lambda: os.getenv("STORAGE_BUCKET", "brit_doc_ai")
    )
    storage_training_data_bucket: Optional[str] = Field(
        default_factory=lambda: os.getenv("STORAGE_TRAINING_DATA_BUCKET")
    )

    storage_original_docs_bucket: Optional[str] = Field(
        default_factory=lambda: os.getenv("STORAGE_ORIGINAL_DOCS_BUCKET")
    )

    storage_docs_data_bucket: Optional[str] = Field(
        default_factory=lambda: os.getenv("STORAGE_DOCS_DATA_BUCKET")
    )

    storage_docs_data_results_bucket: Optional[str] = Field(
        default_factory=lambda: os.getenv("STORAGE_DOCS_DATA_RESULTS_BUCKET")
    )

    region: Optional[str] = Field(
        default_factory=lambda: read_secret('AWS_REGION')
    )
    access_key_id: Optional[str] = Field(
        default_factory=lambda: read_secret('AWS_ACCESS_KEY_ID')
    )
    secret_access_key: Optional[str] = Field(
        default_factory=lambda: read_secret('AWS_SECRET_ACCESS_KEY')
    )
    endpoint_url: Optional[str] = Field(
        default_factory=lambda: read_secret('STORAGE_ENDPOINT_URL')
    )

    # Application organization
    base_path: str = Field(
        default_factory=lambda: os.getenv("STORAGE_BASE_PATH", "documents")
    )
    max_file_size_mb: int = Field(
        default_factory=lambda: int(
            os.getenv("STORAGE_MAX_FILE_SIZE_MB", "100"))
    )
    allowed_extensions: List[str] = Field(
        default_factory=lambda: os.getenv(
            "STORAGE_ALLOWED_EXTENSIONS",
            ".pdf,.png,.jpg,.jpeg,.tiff"
        ).split(",")
    )
    presigned_url_expiry: int = Field(
        default_factory=lambda: int(
            os.getenv("STORAGE_PRESIGNED_URL_EXPIRY", "3600"))
    )
    enable_multipart_uploads: bool = Field(
        default_factory=lambda: os.getenv(
            "STORAGE_ENABLE_MULTIPART_UPLOADS", "true").lower() == "true"
    )
    chunk_size_mb: int = Field(
        default_factory=lambda: int(os.getenv("STORAGE_CHUNK_SIZE_MB", "5"))
    )

    # Pydantic V2 model config
    model_config = ConfigDict(
        extra="ignore",
        validate_assignment=True
    )

    @field_validator('provider', check_fields=True)
    def parse_provider(cls, v):
        if isinstance(v, str):
            try:
                return CloudProvider(v.lower())
            except ValueError:
                return CloudProvider.LOCAL
        return v

    @field_validator('bucket_name')
    def validate_bucket_name(cls, v):
        if not v:
            raise ValueError("Storage bucket name is required")
        return v

    @property
    def client(self):
        """Get storage client based on provider"""
        if self.provider == CloudProvider.AWS:
            return boto3.client(
                's3',
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                region_name=self.region,
                config=AWSConfig(signature_version='s3v4')
            )
        elif self.provider == CloudProvider.LOCAL:
            return boto3.client(
                's3',
                endpoint_url=self.endpoint_url,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
                config=AWSConfig(signature_version='s3v4')
            )
        else:
            raise NotImplementedError(
                f"Provider {self.provider} not implemented")


class DatabaseConfig(BaseModel):
    """MongoDB configuration"""

    uri: str = Field(default_factory=lambda: read_secret('MONGODB_URI') or "")
    database_name: str = Field(
        default_factory=lambda: os.getenv("MONGODB_DB", "ocr_mvp"))
    max_pool_size: int = Field(default_factory=lambda: int(
        os.getenv("MONGODB_MAX_POOL_SIZE", "100")))
    min_pool_size: int = Field(default_factory=lambda: int(
        os.getenv("MONGODB_MIN_POOL_SIZE", "10")))
    max_idle_time_ms: int = Field(default_factory=lambda: int(
        os.getenv("MONGODB_MAX_IDLE_TIME_MS", "30000")))

    model_config = ConfigDict(extra="ignore")

    @field_validator('uri')
    def validate_mongodb_uri(cls, v):
        if not v:
            raise ValueError("MongoDB URI is required")
        if not v.startswith(('mongodb://', 'mongodb+srv://')):
            raise ValueError(
                'MongoDB URI must start with mongodb:// or mongodb+srv://')
        return v


class CacheConfig(BaseModel):
    """Redis cache configuration"""

    url: str = Field(default_factory=lambda: read_secret('REDIS_URL') or "")
    default_ttl: int = Field(default_factory=lambda: int(
        os.getenv("REDIS_TTL", "3600")))
    key_prefix: str = Field(default_factory=lambda: os.getenv(
        "REDIS_KEY_PREFIX", "ocr_mvp:"))
    max_connections: int = Field(default_factory=lambda: int(
        os.getenv("REDIS_MAX_CONNECTIONS", "50")))
    redis_password: str = Field(
        default_factory=lambda: read_secret('REDIS_PASSWORD') or "")
    redis_username: str = Field(
        default_factory=lambda: os.getenv("REDIS_USERNAME", ""))

    model_config = ConfigDict(extra="ignore")

    @field_validator('url')
    def validate_redis_url(cls, v):
        if not v:
            raise ValueError("Redis URL is required")
        if not v.startswith('redis://'):
            raise ValueError('Redis URL must start with redis://')
        return v


class OCRConfig(BaseModel):
    """OCR processing configuration"""

    tesseract_languages: List[str] = Field(
        default_factory=lambda: os.getenv(
            "TESSERACT_LANGUAGES", "deu,eng").split(",")
    )
    tesseract_timeout: int = Field(default_factory=lambda: int(
        os.getenv("TESSERACT_TIMEOUT", "30")))
    tessdata_prefix: Optional[str] = Field(
        default_factory=lambda: os.getenv("TESSDATA_PREFIX"))
    tesseract_psm: int = Field(
        default_factory=lambda: int(os.getenv("TESSERACT_PSM", "4")))
    tesseract_oem: int = Field(
        default_factory=lambda: int(os.getenv("TESSERACT_OEM", "3")))
    batch_size: int = Field(default_factory=lambda: int(
        os.getenv("OCR_BATCH_SIZE", "100")))
    max_concurrent_processes: int = Field(
        default_factory=lambda: int(
            os.getenv("OCR_MAX_CONCURRENT_PROCESSES", "4"))
    )

    model_config = ConfigDict(extra="ignore")


class APIConfig(BaseModel):
    """API configuration"""

    title: str = "OCR SaaS MVP API"
    version: str = "1.0.0"
    cors_origins: List[str] = Field(
        default_factory=lambda: os.getenv("CORS_ORIGINS", "*").split(",")
    )
    token_expire_minutes: int = Field(default_factory=lambda: int(
        os.getenv("TOKEN_EXPIRE_MINUTES", "1440")))
    refresh_token_expire_days: int = Field(
        default_factory=lambda: int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7")))
    rate_limit_per_minute: int = Field(
        default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MINUTE", "100"))
    )
    api_key_header: Optional[str] = Field(
        default_factory=lambda: os.getenv("API_KEY_HEADER"))
    algorithm: str = Field(default_factory=lambda: os.getenv(
        "API_TOKEN_ALGORITHM", "HS256"))

    model_config = ConfigDict(extra="ignore")


class MonitoringConfig(BaseModel):
    """Monitoring and logging configuration"""
    sentry_dsn: Optional[str] = Field(
        default_factory=lambda: read_secret('SENTRY_DSN') or os.getenv("SENTRY_DSN"))
    log_level: str = Field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper())
    enable_metrics: bool = Field(default_factory=lambda: os.getenv(
        "ENABLE_METRICS", "true").lower() == "true")
    metrics_port: int = Field(default_factory=lambda: int(
        os.getenv("METRICS_PORT", "9090")))
    # Optional token to protect /metrics endpoint. If set, requests must send
    # Authorization: Bearer <token> or X-METRICS-AUTH: <token>
    metrics_auth_token: Optional[str] = Field(
        default_factory=lambda: read_secret('METRICS_AUTH_TOKEN') or os.getenv('METRICS_AUTH_TOKEN') or ''
    )
    enable_json_logging: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_JSON_LOGGING", "false").lower() == "true"
    )
    log_file: Optional[str] = Field(
        default_factory=lambda: os.getenv("LOG_FILE"))
    log_rotation_size: int = Field(default_factory=lambda: int(
        os.getenv("LOG_ROTATION_SIZE", "10485760")))
    log_backup_count: int = Field(
        default_factory=lambda: int(os.getenv("LOG_BACKUP_COUNT", "5")))

    model_config = ConfigDict(extra="ignore")

    @field_validator('log_level')
    def validate_log_level(cls, v):
        valid_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        if v.upper() not in valid_levels:
            raise ValueError(f'Log level must be one of {valid_levels}')
        return v.upper()


class AuditComplianceConfig(BaseModel):
    """Compliance configuration"""
    data_retention_days: int = Field(default_factory=lambda: int(
        os.getenv("COMPLIANCE_RETENTION_DAYS", "30")))
    gdpr_compliance_enabled: bool = Field(default_factory=lambda: os.getenv(
        "GDPR_COMPLIANCE_ENABLED", "true").lower() == "true")
    auto_delete_expired_data: bool = Field(default_factory=lambda: os.getenv(
        "AUTODELETE_EXPIRED_DATA", "true").lower() == "true")
    audit_log_retention_days: int = Field(default_factory=lambda: int(
        os.getenv("AUDIT_LOG_RETENTION_DAYS", "365")))
    log_sensitive_actions: bool = Field(default_factory=lambda: os.getenv(
        "LOG_SENSITIVE_ACTIONS", "true").lower() == "true")

# Add to factory.py after MonitoringConfig class


class EmailConfig(BaseModel):
    """Email service configuration"""

    # SMTP Configuration
    smtp_host: str = Field(default_factory=lambda: os.getenv(
        "SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = Field(default_factory=lambda: int(
        os.getenv("SMTP_PORT", "587")))
    smtp_username: str = Field(
        default_factory=lambda: os.getenv("SMTP_USERNAME", ""))
    smtp_password: str = Field(
        default_factory=lambda: read_secret('SMTP_PASSWORD') or os.getenv("SMTP_PASSWORD", ""))
    use_tls: bool = Field(default_factory=lambda: os.getenv(
        "SMTP_USE_TLS", "true").lower() == "true")
    use_ssl: bool = Field(default_factory=lambda: os.getenv(
        "SMTP_USE_SSL", "false").lower() == "true")

    # Email Content
    from_email: str = Field(default_factory=lambda: os.getenv(
        "FROM_EMAIL", "noreply@yourdomain.com"))
    from_name: str = Field(default_factory=lambda: os.getenv(
        "FROM_NAME", "OCR MVP Service"))
    support_email: str = Field(default_factory=lambda: os.getenv(
        "SUPPORT_EMAIL", "support@yourdomain.com"))

    # MailDev Configuration
    maildev_enabled: bool = Field(
        default_factory=lambda: os.getenv(
            "MAILDEV_ENABLED", "true").lower() == "true"
    )
    maildev_web_port: int = Field(
        default_factory=lambda: int(os.getenv("MAILDEV_WEB_PORT", "1080"))
    )
    maildev_smtp_port: int = Field(
        default_factory=lambda: int(os.getenv("MAILDEV_SMTP_PORT", "1025"))
    )

    # Templates
    email_templates_dir: str = Field(
        default_factory=lambda: os.getenv(
            "EMAIL_TEMPLATES_DIR", "templates/emails")
    )

    # Features
    email_verification_enabled: bool = Field(
        default_factory=lambda: os.getenv(
            "EMAIL_VERIFICATION_ENABLED", "true").lower() == "true"
    )
    password_reset_enabled: bool = Field(
        default_factory=lambda: os.getenv(
            "PASSWORD_RESET_ENABLED", "true").lower() == "true"
    )

    # Rate limiting
    emails_per_hour: int = Field(default_factory=lambda: int(
        os.getenv("EMAILS_PER_HOUR", "100")))

    # Testing
    email_test_mode: bool = Field(
        default_factory=lambda: os.getenv(
            "EMAIL_TEST_MODE", "false").lower() == "true"
    )
    test_email_recipient: Optional[str] = Field(
        default_factory=lambda: os.getenv("TEST_EMAIL_RECIPIENT")
    )

    model_config = ConfigDict(extra="ignore")

    @property
    def is_maildev_enabled(self) -> bool:
        """Check if MailDev is enabled"""
        # Get environment from global config
        from ocr_engine.config.factory import get_config
        config = get_config()

        return self.maildev_enabled and config.environment in [
            Environment.DEVELOPMENT,
            Environment.TESTING
        ]

    @property
    def is_configured(self) -> bool:
        """Check if email service is properly configured"""
        # In development with MailDev, minimal config is needed
        if self.is_maildev_enabled:
            return True
        return all([
            self.smtp_host,
            self.smtp_username,
            self.smtp_password,
            self.from_email
        ])


class SpaCyModelConfig(BaseModel):
    """
    SpaCy Natural Language Processing Model Management Configuration

    Critical configuration for loading, caching, and managing NLP models
    used for document understanding, entity extraction, and text processing.
    """

    # Core functionality
    enabled: bool = Field(
        default_factory=lambda: os.getenv(
            "SPACY_ENABLED", "true").lower() in ("true", "1", "yes", "on")
    )
    auto_download: bool = Field(
        default_factory=lambda: os.getenv(
            "SPACY_AUTO_DOWNLOAD", "true").lower() in ("true", "1", "yes", "on")
    )

    # Model selection and warmup
    warmup_models: List[str] = Field(
        default_factory=lambda: os.getenv(
            "SPACY_WARMUP_MODELS",
            "en_core_web_sm"
        ).split(",")
    )
    required_models: List[str] = Field(
        default_factory=lambda: os.getenv(
            "SPACY_REQUIRED_MODELS",
            "en_core_web_sm"
        ).split(",")
    )

    # Memory and resource management
    max_memory_mb: int = Field(
        default_factory=lambda: int(os.getenv("SPACY_MAX_MEMORY_MB", "3072"))
    )
    max_cached_models: int = Field(
        default_factory=lambda: int(os.getenv("SPACY_MAX_CACHED_MODELS", "5"))
    )
    # Performance and timeouts
    warmup_timeout_seconds: int = Field(
        default_factory=lambda: int(
            os.getenv("SPACY_WARMUP_TIMEOUT_SECONDS", "180"))
    )

    # Validation and compatibility
    validate_versions: bool = Field(
        default_factory=lambda: os.getenv(
            "SPACY_VALIDATE_VERSIONS", "true").lower() in ("true", "1", "yes", "on")
    )

    model_config = ConfigDict(extra="ignore", validate_assignment=True)

    @field_validator('warmup_models', 'required_models')
    def filter_empty_strings(cls, v):
        """Filter out empty strings from lists"""
        return [item.strip() for item in v if item.strip()]

    @field_validator('max_memory_mb')
    def validate_max_memory(cls, v):
        """Validate memory allocation"""
        if v < 512:
            raise ValueError("Minimum memory allocation is 512MB")
        if v > 16384:  # 16GB max
            raise ValueError("Maximum memory allocation is 16384MB (16GB)")
        return v

    @property
    def effective_warmup_models(self) -> List[str]:
        """
        Get warmup models considering environment-specific overrides

        Returns:
            List of model names to warm up
        """
        base_models = self.warmup_models.copy()

        # Add development-only models if in development environment
        # (This will be used by the initializer based on environment)
        return base_models

    @property
    def is_critical_component(self) -> bool:
        """
        Determine if SpaCy is critical for this environment

        Returns:
            True if SpaCy is required for production functionality
        """
        # In production, SpaCy is critical if required_models are specified
        return len(self.required_models) > 0


class VirusScannerConfig(BaseModel):
    """Virus scanner configuration"""
    enabled: bool = Field(
        default_factory=lambda: os.getenv(
            "VIRUS_SCANNER_ENABLED", "true").lower() in ("true", "1", "yes", "on")
    )
    scanner_path: str = Field(
        default_factory=lambda: os.getenv("CLAMAV_PATH", "/usr/bin/clamscan")
    )

    timeout: int = Field(
        default_factory=lambda: int(os.getenv("VIRUS_SCAN_TIMEOUT", "30"))
    )


class PipelineOrchestratorConfig(BaseModel):
    """
    Pipeline Orchestrator Configuration
    """
    enabled_review_queue: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_REVIEW_QUEUE", "false").lower() in ("false", "0", "no", "off")
    )
    enable_ml_training: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_ML_TRAINING", "false").lower() in ("false", "0", "no", "off")
    )
    validation_profile: str = Field(
        default_factory=lambda: os.getenv("VALIDATION_PROFILE", "strict")
    )
    pipeline_max_workers: int = Field(
        default_factory=lambda: int(os.getenv("PIPELINE_MAX_WORKERS", "4"))
    )
    pipeline_max_memory_mb: int = Field(
        default_factory=lambda: int(os.getenv("PIPELINE_MAX_MEMORY_MB", "512"))
    ),

    enable_hmrc_validation: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_HMRC_VALIDATION", "true").lower() in ("true", "1", "yes", "on")
    )

    enable_mtd_transformation: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_MTD_TRANSFORMATION", "true").lower() in ("true", "1", "yes", "on")
    )

    enable_address_parsing: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_ADDRESS_PARSING", "true").lower() in ("true", "1", "yes", "on")
    )

    uk_invoice_timeout: int = Field(
        default_factory=lambda: int(os.getenv("UK_INVOICE_TIMEOUT", "30"))
    )

    uk_invoice_cache_ttl: int = Field(
        default_factory=lambda: int(os.getenv("UK_INVOICE_CACHE_TTL", "300"))
    )


class BillingConfig(BaseModel):
    """Billing and overage related configuration"""

    # API overage policy controls whether API overages are allowed or hard-limited.
    # Acceptable values: 'allow_overage'|'allow' or 'hard_limit'|'deny'
    api_overage_policy: str = Field(
        default_factory=lambda: (
            os.getenv('API_OVERAGE_POLICY', 'allow_overage') or '').lower()
    )

    # Billing overage policy: only 'next_invoice' (deferred invoicing) is supported.
    billing_overage_policy: str = Field(
        default_factory=lambda: 'next_invoice'
    )

    # Payment gateway selection (placeholder|stripe|<other>)
    payment_gateway: str = Field(
        default_factory=lambda: (
            os.getenv('PAYMENT_GATEWAY', 'stripe') or '').lower()
    )

    # Billing feature toggle: enable/disable billing behavior and quota enforcement
    billing_enabled: bool = Field(
        default_factory=lambda: os.getenv(
            'BILLING_ENABLED', 'true').lower() in ('true', '1', 'yes', 'on')
    )

    # Celery / worker configuration used by billing tasks (optional)
    celery_broker_url: Optional[str] = Field(
        default_factory=lambda: read_secret('CELERY_BROKER_URL') or os.getenv('CELERY_BROKER_URL', '')
    )
    celery_backend_url: Optional[str] = Field(
        default_factory=lambda: read_secret('CELERY_BACKEND_URL') or os.getenv('CELERY_BACKEND_URL', '')
    )
    celery_beat_schedule_json: Optional[str] = Field(
        default_factory=lambda: os.getenv('CELERY_BEAT_SCHEDULE_JSON', '')
    )

    # Billing retry behavior for payment attempts (max retries and backoff seconds)
    billing_max_retries: int = Field(
        default_factory=lambda: int(os.getenv('BILLING_MAX_RETRIES', '3'))
    )
    billing_retry_backoff_seconds: int = Field(
        default_factory=lambda: int(
            os.getenv('BILLING_RETRY_BACKOFF_SECONDS', '60'))
    )

    # Rate limit / tier map environment override (JSON string). Parsed elsewhere.
    rate_limit_tier_map: Optional[str] = Field(
        default_factory=lambda: os.getenv('RATE_LIMIT_TIER_MAP', '')
    )

    # Optional test helper: allow tests to set explicit billing cycle
    test_billing_cycle: Optional[str] = Field(
        default_factory=lambda: os.getenv('TEST_BILLING_CYCLE', '')
    )

    # Stripe specific configuration
    stripe_secret_key: Optional[str] = Field(
        default_factory=lambda: read_secret('STRIPE_SECRET_KEY') or ''
    )
    stripe_publishable_key: Optional[str] = Field(
        default_factory=lambda: read_secret('STRIPE_PUBLISHABLE_KEY') or ''
    )
    stripe_webhook_secret: Optional[str] = Field(
        default_factory=lambda: read_secret('STRIPE_WEBHOOK_SECRET') or ''
    )
    stripe_api_version: Optional[str] = Field(
        default_factory=lambda: os.getenv('STRIPE_API_VERSION', '')
    )

    # Internal admin token protecting billing admin endpoints (X-INTERNAL-TOKEN)
    internal_api_token: Optional[str] = Field(
        default_factory=lambda: read_secret('INTERNAL_API_TOKEN') or ''
    )

    model_config = ConfigDict(extra="ignore")


class AppConfig(BaseModel):
    """Main application configuration"""

    # Environment
    environment: Environment = Field(
        default_factory=lambda: Environment(
            os.getenv("APP_ENV", "development").lower()
        )
    )
    debug: bool = Field(
        default_factory=lambda: os.getenv(
            "DEBUG", "false").lower() in ("true", "1", "yes", "on")
    )
    secret_key: str = Field(
        default_factory=lambda: read_secret('SECRET_KEY') or "")

    # Service URLs
    api_url: str = Field(default_factory=lambda: os.getenv(
        "API_URL", "http://localhost:8000"))
    frontend_url: str = Field(default_factory=lambda: os.getenv(
        "FRONTEND_URL", "http://localhost:3000"))

    # Feature flags
    enable_cache: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_CACHE", "true").lower() in ("true", "1", "yes", "on")
    )
    enable_async_processing: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_ASYNC_PROCESSING", "true").lower() in ("true", "1", "yes", "on")
    )
    enable_webhook: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_WEBHOOK", "false").lower() in ("true", "1", "yes", "on")
    )
    # Page-count gating feature flag (controls enforcement of per-tier/page limits)
    enable_page_count_gating: bool = Field(
        default_factory=lambda: os.getenv(
            "ENABLE_PAGE_COUNT_GATING", "true").lower() in ("true", "1", "yes", "on")
    )
    # Billing feature flag - enable billing behavior and quota enforcement
    billing_enabled: bool = Field(
        default_factory=lambda: os.getenv(
            "BILLING_ENABLED", "true").lower() in ("true", "1", "yes", "on")
    )

    # Nested configurations
    storage: StorageConfig = Field(default_factory=StorageConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    ocr: OCRConfig = Field(default_factory=OCRConfig)
    api: APIConfig = Field(default_factory=APIConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)
    email: EmailConfig = Field(default_factory=EmailConfig)
    spacy_model: SpaCyModelConfig = Field(default_factory=SpaCyModelConfig)
    virus_scanner: VirusScannerConfig = Field(
        default_factory=VirusScannerConfig)
    billing: BillingConfig = Field(default_factory=BillingConfig)

    model_config = ConfigDict(extra="ignore", validate_assignment=True)

    def __init__(self, **kwargs):
        """Custom initialization"""
        super().__init__(**kwargs)

        # Auto-set debug based on environment if not explicitly provided
        if 'debug' not in kwargs:
            self.debug = self.environment == Environment.DEVELOPMENT

    @field_validator('secret_key')
    def validate_secret_key(cls, v):
        if len(v) < 32:
            raise ValueError('Secret key must be at least 32 characters')
        return v

    @field_validator('debug')
    def validate_debug_mode(cls, v, info):
        environment = info.data.get('environment')
        if environment == Environment.PRODUCTION and v:
            raise ValueError('Debug mode cannot be enabled in production')
        return v

    # Helper methods
    def is_development(self) -> bool:
        return self.environment == Environment.DEVELOPMENT

    def is_production(self) -> bool:
        return self.environment == Environment.PRODUCTION

    def is_testing(self) -> bool:
        return self.environment == Environment.TESTING

    def is_staging(self) -> bool:
        return self.environment == Environment.STAGING

    def should_log_debug(self) -> bool:
        return self.debug or self.is_development()


# Singleton configuration instance
_config: Optional[AppConfig] = None


def get_config() -> AppConfig:
    """Get or create configuration instance"""
    global _config
    if _config is None:
        _config = AppConfig()
    return _config


def reload_config() -> AppConfig:
    """Reload configuration from environment"""
    global _config
    _config = AppConfig()
    return _config
