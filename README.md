# BritDocAI - UK Invoice Processing OCR Platform

> **Enterprise-Grade OCR SaaS for Automated UK Invoice Extraction and VAT Compliance**

![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-modern-green)
![MongoDB](https://img.shields.io/badge/MongoDB-async-green)
![License](https://img.shields.io/badge/License-MIT-blue)

## 🎯 Overview

**BritDocAI** is a production-ready, full-stack OCR SaaS platform specifically designed for automated extraction and validation of UK invoices with VAT compliance. It combines advanced document processing with enterprise-grade security, audit logging, and billing functionality.

### Key Features:

- ✅ **Automated Invoice Processing** - PDF to structured data extraction
- ✅ **UK VAT Compliance** - HMRC validation and MTD transformation
- ✅ **Multi-Tenant SaaS** - User isolation, quotas, and billing
- ✅ **Enterprise Security** - Encryption, audit logs, GDPR compliance
- ✅ **Production-Ready** - Comprehensive testing, monitoring, error handling
- ✅ **Async Processing** - Non-blocking operations for scalability
- ✅ **REST API** - FastAPI with JWT authentication

---

## 🚀 Quick Start

### Prerequisites

- Docker & Docker Compose
- Python 3.11+
- Make

### Local Development

```bash
# Clone the repository
git clone https://github.com/your-org/britdocai.git
cd britdocai

# Start all services (MongoDB, Redis, MinIO, API)
docker-compose up

# Access API
curl http://localhost:8000/health

# View API documentation
open http://localhost:8000/docs
```

### Running Tests

```bash
# Run all tests
make test-all

# Run specific test suite
make test-unit              # Unit tests
make test-integration       # Integration tests
make test-e2e              # End-to-end tests
make test-performance      # Performance tests

# Run specific test file
make test-file TEST_FILE=tests/unit/audit_compliance/models/test_audit_models.py

# Run tests in watch mode
make test-shell             # Enter test container
pytest tests/ --watch
```

---

## 📋 What It Does

### Processing Pipeline

```
PDF Upload
    ↓
Virus Scan (ClamAV)
    ↓
PDF → Images (high DPI)
    ↓
OCR (Tesseract) → Raw Text
    ↓
Text Cleaning & Quality Analysis
    ↓
Multiple Extraction Strategies:
  - Pattern-based (regex)
  - Zone-aware (document regions)
  - Entity-tagged (NER)
  - Layout-based (structure)
    ↓
UK-Specific Processing:
  - Invoice number extraction
  - VAT number validation (GB prefix)
  - Amount extraction (Net, VAT, Total)
  - Address parsing
  - Line item extraction
    ↓
HMRC Validation & MTD Transformation
    ↓
Result Storage & API Response
    ↓
Usage Tracking & Billing
```

### Business Model

BritDocAI is a **multi-tenant SaaS platform** with:

- **Usage-based billing** (tracks pages processed, documents processed)
- **Monthly/quarterly/annual billing cycles**
- **Per-user quotas** (pages per month)
- **Comprehensive audit trail** (every action logged)
- **GDPR compliance** (data export, deletion, retention policies)

---

## 🏗️ Architecture

### Technology Stack

| Component            | Technology             | Purpose                         |
| -------------------- | ---------------------- | ------------------------------- |
| **Web Framework**    | FastAPI                | REST API, async/await           |
| **Database**         | MongoDB (Motor)        | Document storage                |
| **Cache**            | Redis                  | Result caching, session storage |
| **Object Storage**   | MinIO (S3-compatible)  | Document/file storage           |
| **OCR**              | Tesseract              | Text extraction from images     |
| **PDF Processing**   | PDF2Image, PyPDF2      | PDF handling                    |
| **Image Processing** | OpenCV                 | Image manipulation              |
| **Authentication**   | JWT (Python-Jose)      | Secure API access               |
| **Encryption**       | AES-256 (cryptography) | Data encryption                 |
| **Virus Scanning**   | ClamAV                 | File security                   |
| **Monitoring**       | Sentry (metrics)       | Error tracking, metrics         |
| **Containerization** | Docker, Docker Compose | Deployment                      |

### Project Structure

```
britdocai/
├── app/                          # FastAPI application entry
│   ├── main.py                  # App bootstrap
│   └── middleware/              # Cross-cutting concerns
│       ├── audit_middleware.py
│       ├── rate_limiting.py
│       └── security_headers.py
│
├── src/                         # Business logic
│   ├── orchestrator/            # Pipeline coordination
│   │   ├── pipeline_orchestrator.py
│   │   ├── job_manager.py
│   │   ├── pdf_extractor.py
│   │   └── api/v1/
│   │
│   ├── ocr_engine/              # OCR processing
│   │   ├── ocr/
│   │   ├── pdf_processor/
│   │   ├── config/
│   │   └── utils/
│   │
│   ├── uk_invoice_processing/   # UK-specific logic
│   │   ├── extractors/
│   │   ├── models/
│   │   ├── services/
│   │   ├── transformers/
│   │   └── validators/
│   │
│   ├── user_management/         # Auth & users
│   │   ├── auth/
│   │   ├── models/
│   │   ├── services/
│   │   └── api/v1/
│   │
│   ├── business_operations/     # Billing & usage
│   │   ├── services/
│   │   ├── models/
│   │   └── api/v1/
│   │
│   ├── audit_compliance/        # Compliance & audit
│   │   ├── models/
│   │   └── services/
│   │
│   ├── data_encryption/         # Data security
│   │   └── services/
│   │
│   └── services/                # Shared services
│       ├── database.py
│       ├── cache.py
│       └── storage.py
│
├── tests/                       # Test suite
│   ├── unit/
│   ├── integration/
│   ├── e2e/
│   ├── performance/
│   └── fixtures/
│
├── docs/                        # Documentation
│   ├── API.md
│   ├── DEPLOYMENT.md
│   └── DEVELOPMENT.md
│
├── docker-compose.yaml          # Local development
├── docker-compose.test.yml      # Test environment
├── docker-compose.prod.yml      # Production
├── Dockerfile                   # Production image
├── Dockerfile.test              # Test image
├── Makefile                     # Build commands
├── pyproject.toml               # Poetry config
└── CODEBASE_ANALYSIS.md         # Detailed analysis
```

---

## 🔌 API Endpoints

### Authentication

```
POST   /api/v1/auth/register          # Register new user
POST   /api/v1/auth/login             # Login (returns JWT)
POST   /api/v1/auth/refresh           # Refresh token
```

### Pipeline/Processing

```
POST   /api/v1/pipeline/process       # Upload & process invoice
GET    /api/v1/pipeline/status/{job_id}      # Get processing status
GET    /api/v1/pipeline/result/{job_id}      # Get extracted data
```

### Business Operations

```
GET    /api/v1/business/usage/my-usage        # Get usage summary
GET    /api/v1/business/billing/my-invoices   # Get billing invoices
```

### System

```
GET    /health                        # Health check
GET    /                              # API info
```

### Admin (ADMIN role only)

```
GET    /api/v1/admin/users            # List users
GET    /api/v1/admin/audit-logs       # View audit logs
```

Full API documentation available at `/docs` (Swagger UI) or `/redoc` (ReDoc)

---

## 🔐 Security & Compliance

### Authentication & Authorization

- **JWT-based** with refresh tokens
- **Role-based access control (RBAC):**
  - `ADMIN` - Full system access
  - `INTERNAL` - Business team access
  - `END_USER` - Limited to own documents
- **Permission matrix** for granular access control
- **Rate limiting** on API endpoints
- **Password hashing** with secure algorithms

### Data Security

- **AES-256 encryption** for sensitive documents
- **File virus scanning** (ClamAV)
- **Path sanitization** (prevents directory traversal)
- **Input validation** (Pydantic v2)
- **CORS protection**

### Compliance

- **GDPR:**
  - Right to be forgotten (data deletion)
  - Data export functionality
  - Configurable data retention (default: 30 days)

- **SOX Compliance:**
  - Immutable audit logs
  - User action tracking
  - Error/failure logging
  - Timestamp validation

- **Audit Logging:**
  - All sensitive actions logged (login, logout, upload, etc.)
  - Tracks: user, email, role, IP, user agent, action status
  - Retention: Configurable (default: 365 days)
  - Database: MongoDB with indexes

---

## 📊 Data Models

### AuditLog

Tracks all user actions for compliance and debugging.

```python
{
  _id: ObjectId,
  user_id: str,
  user_email: str,
  user_role: UserRole,
  action: str,                    # e.g., "user:login", "document:upload"
  resource_id: Optional[str],     # document_id, user_id affected
  resource_type: Optional[str],   # "document", "user"
  ip_address: Optional[str],
  user_agent: Optional[str],
  timestamp: datetime,
  details: Dict,                  # metadata
  status: str,                    # "success", "failed", "pending"
  error_message: Optional[str]
}
```

### UKInvoiceData

Extracted invoice information with UK-specific fields.

```python
{
  invoice_number: str,
  invoice_date: date,
  vat_number: str,                # GB-prefixed
  supplier_name: str,
  buyer_name: str,
  addresses: {supplier, buyer},
  line_items: List[InvoiceLineItem],
  amounts: {
    net: Decimal,
    vat: Decimal,
    total: Decimal
  },
  extraction_confidence: float,
  raw_ocr_text: str,
  processing_metadata: Dict
}
```

### UsageRecord

Tracks user consumption for billing.

```python
{
  _id: ObjectId,
  user_id: str,
  usage_type: UsageType,          # DOCUMENT_PROCESSING, PAGE_PROCESSING, etc.
  quantity: float,
  unit_cost: float,
  total_cost: float,
  billing_cycle: str,             # "2024-01"
  timestamp: datetime,
  resource_id: Optional[str],
  metadata: Dict
}
```

### BillingInvoice

Generated invoices for billing cycles.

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
  status: str,                    # "draft", "sent", "paid", "overdue"
  usage_records: List[str],
  created_at: datetime,
  due_date: datetime
}
```

---

## 🧪 Testing

### Test Coverage

The codebase features **comprehensive test coverage** across:

1. **Unit Tests** (`tests/unit/`)
   - Component isolation
   - Edge cases and boundary conditions
   - Example: 48 tests for AuditLog covering model validation, serialization, security, compliance

2. **Integration Tests** (`tests/integration/`)
   - Service-to-service interactions
   - Database operations
   - External API calls

3. **E2E Tests** (`tests/e2e/`)
   - Full user workflows
   - Real database/cache
   - API endpoint testing

4. **Performance Tests** (`tests/performance/`)
   - Load testing
   - OCR performance benchmarks
   - Memory profiling

### Running Tests

```bash
# All tests
make test-all

# Specific suites
make test-unit
make test-integration
make test-e2e
make test-performance

# Specific file
make test-file TEST_FILE=tests/unit/audit_compliance/models/test_audit_models.py

# Watch mode
pytest tests/ -v --watch

# Coverage report
pytest --cov=src tests/
```

---

## 🚀 Deployment

### Local Development

```bash
# Start all services
docker-compose up

# View logs
docker-compose logs -f ocr-api

# Stop services
docker-compose down
```

### Testing Environment

```bash
# Run in test environment
make test-unit
docker-compose -f docker-compose.test.yml up
```

### Production Deployment

```bash
# Build production image
docker build -f Dockerfile -t britdocai:latest .

# Deploy with production compose file
docker-compose -f docker-compose.prod.yml up -d
```

### Environment Variables

```bash
# Application
ENVIRONMENT=development|staging|production
API_TITLE=BritDocAI
API_VERSION=0.1.0

# Database
MONGODB_CONNECTION_STRING=mongodb://user:pass@host:27017/britdocai
REDIS_URL=redis://host:6379/0

# OCR
TESSERACT_PATH=/usr/bin/tesseract
TESSDATA_PREFIX=/usr/share/tesseract-ocr/4.00/tessdata

# Security
ENCRYPTION_KEY=<base64-encoded-256-bit-key>
JWT_SECRET=<strong-secret-key>
JWT_ALGORITHM=HS256

# Compliance
GDPR_COMPLIANCE_ENABLED=true
AUDIT_LOG_RETENTION_DAYS=365
COMPLIANCE_RETENTION_DAYS=30

# Monitoring
SENTRY_DSN=https://xxx@xxx.ingest.sentry.io/xxx
```

---

## 🎓 Development Guide

### Setting Up Development Environment

```bash
# Install dependencies
poetry install

# Run in development
python -m app.main

# Code formatting
black src/ tests/

# Type checking
mypy src/

# Linting
pylint src/
```

### Key Architectural Patterns

- **Dependency Injection** - Services registered in container
- **Repository Pattern** - Database access abstraction
- **Service Layer** - Business logic separation
- **Async/Await** - Non-blocking I/O
- **Middleware** - Cross-cutting concerns (auth, audit, rate-limiting)
- **Factory Pattern** - Configuration management

### Code Quality Standards

- **Type Hints** - Full type annotations
- **Pydantic v2** - Data validation
- **Field Validators** - Custom validation logic
- **Error Handling** - Comprehensive exception handling
- **Logging** - Structured logging throughout
- **Testing** - Minimum 80% coverage

---

## 📚 Documentation

- **[CODEBASE_ANALYSIS.md](docs/CODEBASE_ANALYSIS.md)** - Detailed technical analysis
- **[docs/API.md](./docs/API.md)** - REST API reference
- **[docs/DEPLOYMENT.md](./docs/DEPLOYMENT.md)** - Deployment guide
- **[docs/DEVELOPMENT.md](./docs/DEVELOPMENT.md)** - Developer guide

---

## 💼 Business Intelligence

### Metrics Tracked

- Pages processed per user
- Processing time per document
- OCR confidence scores
- Extraction success rates
- Error rates by type
- Cost per document

### Reporting

- Usage summaries by billing cycle
- Invoice generation
- Cost attribution
- Compliance reports
- SLA tracking

---

## 🎯 Key Differentiators

1. **UK-Specific** - Built for UK VAT compliance (HMRC validation)
2. **Enterprise-Ready** - Full audit trail, encryption, GDPR/SOX compliance
3. **Production-Grade** - Comprehensive testing, error handling, monitoring
4. **Multi-Tenant** - User isolation, quota enforcement, billing
5. **Async-First** - Non-blocking operations, background processing
6. **Extensible** - Plugin architecture for extractors, transformers, validators

---

## 🛠️ Troubleshooting

### Common Issues

**Tesseract not found**

```bash
# Install in container
apt-get update && apt-get install -y tesseract-ocr

# Or set TESSERACT_PATH environment variable
export TESSERACT_PATH=/usr/bin/tesseract
```

**MongoDB connection refused**

```bash
# Ensure MongoDB is running
docker-compose up mongodb

# Check connection string
MONGODB_CONNECTION_STRING=mongodb://localhost:27017/britdocai
```

**Redis connection timeout**

```bash
# Ensure Redis is running
docker-compose up redis

# Check Redis is accessible
redis-cli ping
```

**Tests failing in Docker**

```bash
# Rebuild test image
docker-compose -f docker-compose.test.yml build --no-cache

# Run tests
make test-unit
```

---

## 📈 Performance

### Scalability Features

- **Async Processing** - Non-blocking operations via asyncio
- **Background Jobs** - Asynchronous document processing
- **Caching** - Redis for result caching
- **Connection Pooling** - Database/cache connection optimization
- **Rate Limiting** - Per-user API rate limits
- **Quota Enforcement** - Pages per month per user

### Typical Performance Metrics

- **Document Processing** - 2-5 seconds (PDF → structured data)
- **OCR Confidence** - 90%+ for clear invoices
- **API Response Time** - <100ms for cache hits
- **Concurrent Requests** - Supports 1000+ concurrent users

---

## 🤝 Contributing

### Code Standards

1. Follow PEP 8 style guide
2. Add type hints to all functions
3. Write tests for new features (minimum 80% coverage)
4. Update documentation
5. Use semantic commit messages

### Pull Request Process

1. Fork the repository
2. Create feature branch (`feature/your-feature`)
3. Write tests and code
4. Run full test suite (`make test-all`)
5. Update documentation
6. Submit PR with description

---

## 📄 License

MIT License - see LICENSE file for details

---

## 📞 Support

- **Issues** - GitHub Issues
- **Documentation** - See docs/ directory
- **API Docs** - Available at `/docs` endpoint
- **Email** - support@britdocai.com

---

## 🙏 Acknowledgments

- Tesseract OCR team for excellent OCR engine
- FastAPI for modern Python web framework
- MongoDB team for flexible document database
- Open source community

---

## 📊 Status

- ✅ MVP Complete
- ✅ Production Ready
- ✅ Comprehensive Testing
- ✅ GDPR/SOX Compliant
- 🚀 Ready for Deployment

---

**Last Updated:** February 2026

**Version:** 0.1.0 - MVP Release

## 🛡️ Developer: pre-commit

We run `pre-commit` locally and in CI to keep the codebase formatted and linted.

Local setup:

```bash
# (recommended in your venv)
pip install pre-commit
pre-commit install          # installs the git hook for local commits
# Run across the repo once to apply any auto-fixes
pre-commit run --all-files
```

CI:

- The repository includes a GitHub Actions workflow at `.github/workflows/pre-commit.yml` which runs `pre-commit run --all-files` on pushes and pull requests.
- We recommend protecting the default branch and requiring this workflow to pass in branch protection rules so formatting/linting regressions are blocked at merge time.

Notes:

- If the first run modifies many files, run `pre-commit run --all-files` locally and commit before pushing to reduce CI churn.
- For auto-committing fixes on PRs, consider using `pre-commit.ci` (optional external service) or a CI job that commits back fixes when safe.
