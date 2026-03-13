# BritDocAI - Comprehensive Codebase Analysis

## Executive Summary

**BritDocAI** is an **Enterprise-Grade OCR (Optical Character Recognition) SaaS Platform** specifically designed for **UK invoice processing and VAT compliance**. It's a production-ready, full-stack application built with modern Python technologies for automated document extraction, processing, and business intelligence.

**Primary Use Case:** Automated extraction and validation of UK invoices with VAT (Value Added Tax) compliance, targeting UK business operations for accounting, billing, and regulatory compliance.

---

## 🎯 Core Purpose & Business Model

### What It Does:

1. **Accepts invoice PDFs** from users
2. **Converts PDFs to images** using advanced PDF processing
3. **Performs OCR** using Tesseract to extract text from document images
4. **Intelligently extracts invoice data** including:
   - Invoice numbers and dates
   - VAT numbers (UK-specific format: GB followed by digits)
   - Amounts (Net, VAT, Total/Gross)
   - Supplier/buyer information
   - Line items and descriptions
5. **Validates data** against HMRC (Her Majesty's Revenue and Customs) standards
6. **Transforms data** to MTD (Making Tax Digital) compatible format
7. **Provides business intelligence** and processing metrics
8. **Tracks usage and generates billing** for SaaS customers

### Target Users:

- **UK Businesses** needing automated invoice processing
- **Accountants & Bookkeepers** managing multiple client invoices
- **Finance Teams** requiring VAT compliance tracking
- **Multi-tenant enterprises** with document processing needs

---

## 🏗️ Architecture Overview

### Technology Stack:

**Backend:**

- FastAPI (async, production-ready HTTP API framework)
- Python 3.11 primary (3.9 compatibility supported)
- MongoDB (async via Motor) - document storage
- Redis - caching layer
- PostgreSQL-compatible databases (mentioned in configs)

**Document Processing:**

- Tesseract OCR - text extraction from images
- PDF2Image - PDF to image conversion
- OpenCV (cv2) - image processing
- PyPDF2 - PDF manipulation

**Infrastructure:**

- Docker & Docker Compose (containerized deployment)
- MinIO - S3-compatible object storage
- ClamAV - virus/malware scanning

**Security & Compliance:**

- JWT authentication (Python-Jose)
- Password hashing (Passlib)
- AES-256 encryption (cryptography library)
- Pydantic v2 for data validation
- Audit logging with timestamping

**Monitoring:**

- Sentry - error tracking and metrics (primary)

Legacy BetterStack helpers for local experimentation were previously used for metrics collection; these are deprecated in favor of Sentry and may be removed from the repository.

---

## 📁 Project Structure

### Core Directories:

```
britdocai/
├── app/                              # FastAPI application entry point
│   ├── main.py                      # Application bootstrap
│   └── middleware/                  # Cross-cutting concerns
│       ├── audit_middleware.py      # Request/response logging
│       ├── rate_limiting.py         # API rate limiting
│       └── security_headers.py      # HTTP security headers
│
├── src/                             # Business logic (clean architecture)
│   ├── orchestrator/                # Pipeline coordination
│   │   ├── pipeline_orchestrator.py # Main processing pipeline
│   │   ├── job_manager.py          # Job lifecycle management
│   │   ├── pdf_extractor.py        # PDF→Text extraction
│   │   └── api/v1/                 # REST endpoints
│   │
│   ├── ocr_engine/                 # OCR processing subsystem
│   │   ├── ocr/                    # Core OCR logic
│   │   │   ├── ocr_engine.py       # Tesseract wrapper
│   │   │   ├── ocr_cleaner.py      # Text cleaning & quality
│   │   │   └── ...
│   │   ├── pdf_processor/          # PDF handling
│   │   ├── config/                 # Configuration & bootstrap
│   │   └── utils/                  # Utilities (sanitizers, scanners)
│   │
│   ├── uk_invoice_processing/      # UK-specific invoice logic
│   │   ├── extractors/             # Data extraction strategies
│   │   │   └── extractors.py       # Multiple extraction methods
│   │   ├── models/                 # Invoice data models
│   │   ├── services/               # Business logic
│   │   ├── transformers/           # Data transformation (MTD)
│   │   └── validators/             # HMRC validation
│   │
│   ├── user_management/            # Authentication & users
│   │   ├── auth/                   # JWT, password hashing
│   │   ├── models/                 # User, roles, permissions
│   │   ├── services/               # User service logic
│   │   ├── admin/                  # Admin-only endpoints
│   │   └── api/v1/                 # Auth endpoints
│   │
│   ├── business_operations/        # Billing & usage tracking
│   │   ├── services/
│   │   │   ├── billing_service.py      # Invoice generation
│   │   │   └── usage_tracking_service.py # Usage analytics
│   │   ├── models/                 # Usage records, billing invoices
│   │   └── api/v1/                 # Billing endpoints
│   │
│   ├── audit_compliance/           # Compliance & audit logging
│   │   ├── models/                 # AuditLog model
│   │   └── services/
│   │       ├── audit_service.py       # Log recording
│   │       └── compliance_service.py  # GDPR, SOX, retention
│   │
│   ├── data_encryption/            # Document encryption
│   │   └── services/
│   │       └── document_encryption_service.py # AES-256 encryption
│   │
│   └── services/                   # Shared services
│       ├── database.py             # MongoDB wrapper
│       ├── cache.py                # Redis wrapper
│       └── storage.py              # File storage (MinIO/S3)
│
├── tests/                          # Comprehensive test suite
│   ├── unit/                       # Unit tests
│   ├── integration/                # Integration tests
│   ├── e2e/                        # End-to-end tests
│   ├── performance/                # Performance/load tests
│   └── fixtures/                   # Test data
│
├── docs/                           # Documentation
│   ├── API.md                      # API reference
│   ├── DEPLOYMENT.md               # Deployment guide
│   └── DEVELOPMENT.md              # Developer guide
│
├── scripts/                        # Utility scripts
├── Dockerfile                      # Production container
├── Dockerfile.test                 # Test container
├── docker-compose.yaml             # Local development
├── docker-compose.test.yml         # Test environment
└── docker-compose.prod.yml         # Production deployment
```

---

## 🔄 Data Flow & Processing Pipeline

### Typical User Journey:

1. **User Authentication**
   - User registers → email verification
   - JWT token issued
   - Permissions assigned (ADMIN, INTERNAL, END_USER roles)

2. **Document Upload**
   - User uploads PDF invoice
   - Virus scan (ClamAV)
   - File path sanitization
   - Job created in MongoDB with status: "pending"

3. **Background Processing** (asynchronous via asyncio)
   - **PDF Extraction:** PDF → images (high DPI, optimized)
   - **OCR:** Tesseract processes each image → raw text + confidence scores
   - **Text Cleaning:** Removes artifacts, corrects common OCR errors
   - **Zone Analysis:** Identifies document regions (header, body, footer)
   - **Entity Recognition:** BIO (Begin-Inside-Outside) tagging
   - **Data Extraction:** Multiple strategies applied:
     - Pattern-based (regex for VAT numbers, amounts)
     - Zone-aware (header vs. body)
     - Entity-tagged (uses NER results)
     - Layout-based (document structure analysis)

4. **UK-Specific Processing**
   - Extract invoice number, date
   - Extract VAT number (validates UK format)
   - Extract amounts (Net, VAT, Gross)
   - Parse supplier/buyer addresses (UK-specific parsing)
   - Extract line items
   - Validate against HMRC standards
   - Transform to MTD format

5. **Result Storage & Delivery**
   - Structured invoice data stored in MongoDB
   - Raw text cached in Redis
   - Results returned to user via API
   - Job status updated to "complete"

6. **Usage Tracking & Billing**
   - Pages processed tracked
   - Usage cost calculated
   - Billing cycle tracked (monthly/quarterly/annual)
   - Invoice generated at cycle end

7. **Audit Logging**
   - Every action logged (login, upload, export, delete)
   - IP address, user agent recorded
   - GDPR compliance metadata tracked

---

## 🔐 Security & Compliance Features

### Authentication & Authorization:

- **JWT-based authentication** with refresh tokens
- **Role-based access control (RBAC):**
  - ADMIN: Full system access
  - INTERNAL: Business team access
  - END_USER: Limited to own documents
- **Permission matrix:** Granular permissions (USER_READ, DOCUMENT_UPLOAD, etc.)
- **Password hashing:** Passlib with secure algorithms
- **Rate limiting:** API endpoint protection

### Data Security:

- **AES-256 encryption** for sensitive documents
- **File virus scanning** (ClamAV integration)
- **Path sanitization:** Prevents directory traversal
- **Input validation:** Pydantic v2 with field constraints
- **CORS protection:** Configurable origins

### Compliance & Audit:

- **GDPR Support:**
  - Right to be forgotten (data deletion)
  - Data export (user data download)
  - Consent tracking
  - Data retention policies (configurable, default 30 days)

- **SOX Compliance:**
  - Immutable audit logs
  - User action tracking
  - Error/failure logging
  - Timestamp validation

- **Audit Logging:**
  - All sensitive actions logged: login, logout, registration, document operations
  - Tracks: user, email, role, IP, user agent, resource ID, action status
  - Retention: Configurable (default 365 days)
  - Database: MongoDB with unique indexes

---

## 📊 Key Business Models

### AuditLog

```python
{
  _id: ObjectId,
  user_id: str,
  user_email: str,
  user_role: UserRole (ADMIN|INTERNAL|END_USER),
  action: str (e.g., "user:login", "document:upload"),
  resource_id: str,  # document_id, user_id affected
  resource_type: str,  # "document", "user"
  ip_address: str,
  user_agent: str,
  timestamp: datetime,
  details: Dict,  # metadata
  status: str ("success"|"failed"|"pending"),
  error_message: Optional[str]
}
```

### UKInvoiceData

```python
{
  invoice_number: str,
  invoice_date: date,
  vat_number: str,  # GB-prefixed
  supplier_name: str,
  buyer_name: str,
  addresses: {supplier, buyer},
  line_items: [
    {description, quantity, unit_price, amount, vat_rate}
  ],
  amounts: {
    net: Decimal,
    vat: Decimal,
    total: Decimal
  },
  extraction_confidence: float,
  raw_ocr_text: str,
  processing_metadata: {
    processing_time_ms: int,
    ocr_confidence: float,
    pages_processed: int,
    ...
  }
}
```

### UsageRecord

```python
{
  _id: ObjectId,
  user_id: str,
  usage_type: str (DOCUMENT_PROCESSING|PAGE_PROCESSING|API_CALL|STORAGE),
  quantity: float,
  unit_cost: float,
  total_cost: float,
  billing_cycle: str,  # "2024-01"
  timestamp: datetime,
  resource_id: str,  # job_id, document_id
  metadata: Dict
}
```

### BillingInvoice

```python
{
  _id: ObjectId,
  user_id: str,
  invoice_number: str,
  billing_cycle: str,
  period_start: datetime,
  period_end: datetime,
  total_amount: float,
  currency: str,
  status: str,  # "draft"|"sent"|"paid"|"overdue"
  usage_records: [str],  # References to usage records
  created_at: datetime,
  due_date: datetime
}
```

---

## 🔌 API Endpoints

### Pipeline/Processing

- `POST /api/v1/pipeline/process` - Upload and process invoice
- `GET /api/v1/pipeline/status/{job_id}` - Get processing status
- `GET /api/v1/pipeline/result/{job_id}` - Get extracted data

### Authentication

- `POST /api/v1/auth/register` - Register new user
- `POST /api/v1/auth/login` - Login (JWT token)
- `POST /api/v1/auth/refresh` - Refresh token

### Business Operations

- `GET /api/v1/business/usage/my-usage` - Get usage summary
- `GET /api/v1/business/billing/my-invoices` - Get billing invoices

### Admin (ADMIN role only)

- User management endpoints
- System statistics
- Audit log access

### Health

- `GET /health` - Service health check
- `GET /` - API info endpoint

---

## 🧪 Testing Strategy

### Test Pyramid (48 tests in audit_models alone):

1. **Unit Tests** (`tests/unit/`)
   - Individual component testing
   - Mocked dependencies
   - Edge cases, boundary conditions
   - Example: 48 tests for AuditLog model covering:
     - Model creation and validation
     - Serialization (JSON, dict, MongoDB)
     - Field validation (emails, status values, etc.)
     - Security (injection prevention, unicode handling)
     - Performance (serialization speed, memory usage)
     - Compliance (GDPR, SOX requirements)

2. **Integration Tests** (`tests/integration/`)
   - Service-to-service testing
   - Database interactions
   - External API calls

3. **E2E Tests** (`tests/e2e/`)
   - Full user workflows
   - API endpoint testing
   - Real database/cache

4. **Performance Tests** (`tests/performance/`)
   - Load testing
   - OCR performance benchmarks
   - Memory profiling

---

## 🚀 Deployment & DevOps

### Docker Strategy:

- **Dockerfile** - Production image (optimized)
- **Dockerfile.test** - Test image with additional test tools
- **docker-compose.yaml** - Local development (all services)
- **docker-compose.test.yml** - Test environment
- **docker-compose.prod.yml** - Production deployment

### Services:

- **ocr-api** - Main FastAPI application
- **mongodb** - Document database
- **redis** - Cache layer
- **minio** - S3-compatible object storage
- **test-runner** - Test execution container

### Infrastructure Requirements:

- Tesseract OCR (installed in container)
- Language files for multiple languages
- ClamAV daemon (for virus scanning)
- Storage backend (MinIO/S3)

---

## 🎓 Code Quality & Best Practices

### Architecture Patterns:

- **Dependency Injection** - Services use DI containers
- **Repository Pattern** - Database access abstraction
- **Service Layer** - Business logic separation
- **Async/Await** - Non-blocking I/O operations
- **Middleware** - Cross-cutting concerns (auth, audit, rate-limiting)

### Code Organization:

- Clean separation of concerns
- Each domain has its own package
- Models, services, APIs clearly separated
- Configuration management (factory pattern)
- Comprehensive error handling

### Data Validation:

- Pydantic v2 for model validation
- Field validators with custom logic
- Type hints throughout
- Email validation (EmailStr)
- Decimal precision for financial data

---

## 📈 Scalability & Performance Features

1. **Async Processing**
   - Background job processing via asyncio
   - Non-blocking database queries (Motor)
   - Concurrent document processing

2. **Caching**
   - Redis for result caching
   - TTL-based cache invalidation
   - Expensive operation optimization

3. **Rate Limiting**
   - Per-user API rate limits
   - Quota enforcement (pages/month per user)
   - Usage tracking

4. **Monitoring**
   - Sentry for error tracking
   - Metrics (OpenMetrics-compatible)
   - Health check endpoints
   - Structured logging

---

## 🔧 Configuration Management

### Environment Variables:

```
ENVIRONMENT=development|staging|production
DB_CONNECTION_STRING=mongodb://...
REDIS_URL=redis://...
TESSERACT_PATH=/usr/bin/tesseract
ENCRYPTION_KEY=...
GDPR_COMPLIANCE_ENABLED=true
AUDIT_LOG_RETENTION_DAYS=365
COMPLIANCE_RETENTION_DAYS=30
API_RATE_LIMIT=1000/hour
```

### Feature Flags:

- HMRC validation enable/disable
- MTD transformation enable/disable
- Address parsing enable/disable
- GDPR compliance mode

---

## 💼 Business Intelligence & Analytics

### Metrics Tracked:

- Pages processed per user
- Processing time per document
- OCR confidence scores
- Extraction success rates
- Error rates by type
- Cost per document

### Reporting:

- Usage summaries by billing cycle
- Invoice generation
- Cost attribution
- Compliance reports

---

## 🎯 Key Differentiators

1. **UK-Specific:** Built specifically for UK VAT compliance (HMRC validation)
2. **Enterprise-Ready:** Full audit trail, encryption, GDPR/SOX compliance
3. **Production-Grade:** Comprehensive testing, error handling, monitoring
4. **Multi-Tenant:** User isolation, quota enforcement, billing per user
5. **Async-First:** Non-blocking operations, background processing
6. **Extensible:** Plugin architecture for extractors, transformers, validators

---

## 🚧 Development Workflow

### Running Tests:

```bash
# Run all tests
make test-all

# Run specific test file
make test-file TEST_FILE=tests/unit/audit_compliance/models/test_audit_models.py

# Run test suites
make test-unit          # Unit tests
make test-integration   # Integration tests
make test-e2e          # End-to-end tests
make test-performance  # Performance tests
```

### Local Development:

```bash
docker-compose up              # Start all services
docker-compose logs -f ocr-api # Watch API logs
make test-shell               # Enter test container bash
```

---

## 📝 Summary

**BritDocAI** is a **sophisticated, enterprise-grade OCR and invoice processing platform** purpose-built for the UK market. It combines:

- **Advanced OCR & document processing** (Tesseract, PDF conversion, image analysis)
- **Intelligent data extraction** (pattern matching, zone analysis, entity recognition)
- **UK business compliance** (VAT validation, HMRC standards, MTD transformation)
- **Enterprise security** (encryption, audit logging, GDPR/SOX compliance)
- **Scalable SaaS architecture** (async processing, multi-tenancy, usage tracking/billing)
- **Production-ready infrastructure** (Docker, comprehensive testing, monitoring)

The codebase demonstrates **professional software engineering practices** with clean architecture, comprehensive testing, and enterprise-grade considerations for security and compliance.
