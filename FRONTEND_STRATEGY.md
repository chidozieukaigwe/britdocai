# Frontend Strategy Document for BritDocAI

## Overview

This document provides a complete strategy for implementing a Next.js frontend for BritDocAI, addressing all architectural considerations, deployment options, and technical implementation details.

---

## What You Need to Know

### Your Backend Is Perfect for Frontend Separation

Your FastAPI backend has:
- ✅ **Clear REST API** - Well-defined endpoints with proper HTTP semantics
- ✅ **JWT Authentication** - Standard, modern approach
- ✅ **CORS Support** - Ready for cross-origin requests
- ✅ **Health Checks** - Proper monitoring endpoints
- ✅ **Error Handling** - Consistent error responses
- ✅ **Async/Await** - Non-blocking, high-performance

**This design is explicitly optimized for separate frontend deployment.**

---

## The Three Options

### 1️⃣ SEPARATE REPOSITORY (RECOMMENDED) ✅

**What it is:**
- Independent Next.js repository
- Separate from backend codebase
- Independent deployment pipeline
- Own docker configuration

**Your Setup:**
```
britdocai/                    ← Backend (keep as is)
britdocai-frontend/           ← New frontend repo
```

**Why This:**
- ✅ **Your stated preference** ("separate codebase entirely")
- ✅ Aligns with your backend architecture
- ✅ Industry standard for SaaS
- ✅ Maximum flexibility and autonomy
- ✅ Different deployment cadences
- ✅ Can use Vercel's optimizations

**Deploy To:**
- **Frontend:** Vercel, Netlify, Cloudflare Pages
- **Backend:** Stay where it is (Docker, AWS, etc.)

**Effort:** ~8 weeks for full implementation

---

### 2️⃣ MONOREPO STRUCTURE (Alternative)

**What it is:**
- Both frontend and backend in single repo
- Separate `apps/` directories
- Shared tooling and CI/CD
- One git repository

**Your Setup:**
```
britdocai/
├── apps/backend/      ← Move your code here
├── apps/frontend/     ← Next.js app
└── docker-compose.yaml
```

**Why Consider:**
- ✅ Shared TypeScript types
- ✅ Atomic commits
- ✅ Single deployment
- ✅ Code reuse

**When to Use:**
- Small team (<5 people)
- Need for tight integration
- Want shared code

**Tools:**
- Turborepo
- pnpm workspaces
- nx

**Effort:** ~8 weeks for full implementation

---

### 3️⃣ EMBEDDED IN BACKEND (NOT RECOMMENDED) ❌

**What it is:**
- Frontend built as static files
- Served from FastAPI
- Single docker image
- Coupled deployments

**Your Setup:**
```
britdocai/
├── app/
├── src/
└── frontend-dist/   ← Built Next.js files served by FastAPI
```

**Why NOT This:**
- ❌ Can't deploy independently
- ❌ Can't use Vercel/Netlify
- ❌ Wastes server resources
- ❌ Single point of failure
- ❌ Poor scaling characteristics
- ❌ Blocks frontend development

**This approach defeats the purpose of your well-architected API.**

---

## Recommendation: SEPARATE REPOSITORY

Based on your requirements:
- You said "my preference" is separate codebase ✅
- Your backend is designed for this ✅
- You want maximum flexibility ✅
- You have REST API ready ✅

**Proceed with SEPARATE REPOSITORY approach.**

---

## Implementation Path

### Phase 1: Initialize Frontend (Day 1)

```bash
npx create-next-app@latest britdocai-frontend \
  --typescript \
  --tailwind \
  --eslint \
  --app
```

**Time:** 30 minutes
**Deliverable:** Working Next.js project

### Phase 2: Connect to Backend (Days 2-3)

Create API client:
```typescript
// lib/api/client.ts
const apiClient = axios.create({
  baseURL: 'http://localhost:8000'
});

// Add JWT interceptor
// Handle token refresh
```

**Time:** 4 hours
**Deliverable:** Type-safe API integration

### Phase 3: Authentication (Days 4-5)

```typescript
// Pages:
// - /auth/login
// - /auth/register
// - Protected routes with middleware
```

**Time:** 8 hours
**Deliverable:** Working authentication flow

### Phase 4: Core Features (Days 6-14)

```typescript
// Pages:
// - /dashboard (main hub)
// - /dashboard/upload (invoice upload)
// - /dashboard/jobs (processing history)
// - /dashboard/jobs/[id] (job detail with results)
// - /dashboard/billing (usage + invoices)
```

**Time:** 40 hours
**Deliverable:** Full invoice processing UI

### Phase 5: Polish & Deploy (Days 15-20)

```bash
# Error handling
# Loading states  
# Toast notifications
# Testing
# Docker setup
# Deploy to Vercel
```

**Time:** 20 hours
**Deliverable:** Production-ready application

**Total Effort:** ~8 weeks

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────┐
│                    CLIENT BROWSER                       │
│                    JavaScript/React                     │
│                   (Single Page App)                     │
└────────────────────────┬────────────────────────────────┘
                         │
                         │ HTTP/REST API
                         │ (JSON payloads)
                         │
        ┌────────────────▼───────────────────┐
        │   VERCEL / NETLIFY                 │
        │   Next.js Production Server        │
        │   Static Assets (CSS, JS)          │
        │   Server Components                │
        │   API Routes (Optional)            │
        └────────────────┬───────────────────┘
                         │
                         │ REST API Calls
                         │ (Backend API)
                         │
    ┌────────────────────▼────────────────────────┐
    │        AWS / DIGITALOCEAN / VPS            │
    │      FastAPI Backend (Docker)              │
    │      - Authentication                      │
    │      - Invoice Processing                  │
    │      - Database Operations                 │
    │      - Business Logic                      │
    │      - Audit Logging                       │
    └────────────────────┬────────────────────────┘
                         │
        ┌────────────────┼────────────────────┐
        │                │                    │
        ▼                ▼                    ▼
    MongoDB          Redis              MinIO
    Database         Cache              Storage
```

---

## File Structure

### Frontend (`britdocai-frontend/`)

```
app/
├── layout.tsx                 # Root layout with providers
├── page.tsx                   # Home/landing page
├── auth/
│   ├── login/page.tsx
│   ├── register/page.tsx
│   └── layout.tsx
├── (dashboard)/               # Protected routes
│   ├── layout.tsx             # Dashboard layout
│   ├── page.tsx               # Dashboard home
│   ├── upload/page.tsx        # Invoice upload
│   ├── jobs/page.tsx          # Job list
│   ├── jobs/[id]/page.tsx     # Job detail
│   └── billing/page.tsx       # Billing/usage

lib/
├── api/
│   ├── client.ts              # Axios instance + interceptors
│   └── hooks.ts               # React Query hooks
├── auth/
│   ├── jwt.ts                 # JWT utilities
│   └── permissions.ts         # Permission checks
├── types/
│   ├── api.ts                 # API response types
│   └── models.ts              # Data models
└── utils/
    ├── cn.ts                  # Class merging
    └── validation.ts          # Form validation

components/
├── auth/
│   ├── LoginForm.tsx
│   └── RegisterForm.tsx
├── invoice/
│   ├── InvoiceUploader.tsx
│   └── ExtractionResults.tsx
├── layout/
│   ├── Header.tsx
│   ├── Sidebar.tsx
│   └── Footer.tsx
└── common/
    ├── LoadingSpinner.tsx
    └── ErrorBoundary.tsx
```

### Backend (No Changes Needed!)

Your existing FastAPI setup works perfectly.
Just update CORS:

```python
# app/main.py
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",        # Dev
        "https://app.britdocai.com",    # Production
    ],
)
```

---

## Deployment

### Local Development

```bash
# Terminal 1: Backend
cd britdocai
docker-compose up

# Terminal 2: Frontend
cd britdocai-frontend
npm run dev
```

Access:
- Frontend: http://localhost:3000
- Backend: http://localhost:8000
- API Docs: http://localhost:8000/docs

### Production

#### Option A: Separate Cloud Providers (Recommended)

```bash
# Frontend: Deploy to Vercel
npm install -g vercel
vercel deploy --prod

# Backend: Keep existing deployment
# (Docker, Kubernetes, AWS, etc.)
```

**Benefits:**
- Frontend scales independently
- Use Vercel's global CDN
- Best performance
- Different providers for each layer

#### Option B: Docker Compose

```bash
# Both in docker-compose.prod.yml
docker-compose -f docker-compose.prod.yml up -d
```

**Benefits:**
- Single orchestration
- Simpler management
- Lower cost at small scale

---

## Dependencies

### Core

```json
{
  "next": "^14.0",
  "react": "^18.0",
  "typescript": "^5.0",
  "axios": "^1.6",
  "@tanstack/react-query": "^5.0"
}
```

### Styling & Components

```json
{
  "tailwindcss": "^3.0",
  "clsx": "^2.0",
  "tailwind-merge": "^2.0"
}
```

### Forms

```json
{
  "react-hook-form": "^7.0",
  "zod": "^3.0",
  "@hookform/resolvers": "^3.0"
}
```

### State Management

```json
{
  "zustand": "^4.0"
}
```

**Total Packages:** ~20 dependencies (lightweight!)

---

## Security Considerations

### Frontend Security

1. **Token Storage**
   ```typescript
   // Avoid localStorage for tokens
   // Use httpOnly cookies instead (via backend)
   // Or keep in memory with careful refresh
   ```

2. **Input Validation**
   ```typescript
   // Use Zod for all form inputs
   const loginSchema = z.object({
     email: z.string().email(),
     password: z.string().min(8),
   });
   ```

3. **Environment Variables**
   ```bash
   # Public (frontend)
   NEXT_PUBLIC_API_URL=...
   
   # Private (backend only)
   API_SECRET=...
   ```

### Backend CORS Update

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "https://app.britdocai.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## Testing Strategy

### Frontend Testing

```typescript
// lib/__tests__/api/hooks.test.ts
import { renderHook } from '@testing-library/react';
import { useUploadInvoice } from '@/lib/api/hooks';

test('uploads invoice', async () => {
  const { result } = renderHook(() => useUploadInvoice());
  // Test implementation
});
```

### End-to-End Testing

```typescript
// e2e/login.spec.ts
test('user can login', async ({ page }) => {
  await page.goto('/auth/login');
  await page.fill('[name="email"]', 'user@example.com');
  await page.fill('[name="password"]', 'password123');
  await page.click('button[type="submit"]');
  await page.waitForNavigation();
  expect(page.url()).toContain('/dashboard');
});
```

---

## Monitoring & Analytics

### What to Track

```typescript
// Frontend metrics
- Page load times
- API response times
- Error rates
- User flows
- Invoice processing times
```

### Tools

- **Vercel Analytics** (if deploying there)
- **Sentry** (for error tracking)
- **LogRocket** (for session replay)
- **Datadog** (comprehensive monitoring)

---

## Cost Analysis

### Monthly Cost (Separate Repos)

```
Frontend (Vercel):        $0 - $100
Backend (Current):        $20 - $100
Database:                 $10 - $50
Storage (MinIO):          $5 - $20
──────────────────────────────────
TOTAL:                    $35 - $270/month
```

### Scaling Costs

| Users | Frontend | Backend | Total |
|-------|----------|---------|-------|
| 100 | $0 | $20 | $20 |
| 1,000 | $20 | $50 | $70 |
| 10,000 | $50 | $200 | $250 |
| 100,000 | $200 | $1000 | $1200 |

---

## Timeline Summary

| Phase | Duration | Effort | Deliverable |
|-------|----------|--------|-------------|
| Setup | 1 day | 4 hrs | Running Next.js |
| API Integration | 2 days | 4 hrs | Type-safe API client |
| Auth | 2 days | 8 hrs | Login/Register |
| Core Features | 9 days | 40 hrs | Full UI for processing |
| Polish & Deploy | 6 days | 20 hrs | Production-ready |
| **Total** | **20 days** | **76 hrs** | **Ready to launch** |

---

## Decision Checklist

- [x] Backend is production-ready
- [x] API is well-designed
- [x] CORS can be configured
- [x] Authentication is standardized (JWT)
- [x] Separate repo is preferred
- [x] Independent scaling desired
- [x] Use Vercel for frontend
- [x] Keep backend separate

**Status: Ready to proceed with separate repository approach** ✅

---

## Next Actions

1. **Today:** Review this strategy document
2. **Tomorrow:** Create `britdocai-frontend` repository
3. **This Week:** Follow `FRONTEND_QUICK_START.md`
4. **This Month:** Implement core features
5. **Next Month:** Deploy to production

---

## Resources

1. **Getting Started:** `FRONTEND_QUICK_START.md`
2. **Detailed Architecture:** `FRONTEND_ARCHITECTURE.md`
3. **Option Comparison:** `FRONTEND_OPTIONS_SUMMARY.md`
4. **Backend API:** `README.md` (API Endpoints section)
5. **Full Codebase:** `CODEBASE_ANALYSIS.md`

---

**Your frontend is ready to be built. Let's go! 🚀**

