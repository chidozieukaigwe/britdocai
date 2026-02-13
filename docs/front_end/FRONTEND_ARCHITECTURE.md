# BritDocAI Frontend Architecture - Strategic Recommendations

## Executive Summary

Based on comprehensive analysis of the BritDocAI backend architecture, **we recommend implementing the frontend as a SEPARATE, INDEPENDENT codebase** with a monorepo structure. This approach maximizes flexibility, maintainability, and scalability while leveraging your well-architected REST API.

---

## 🎯 Option 1: SEPARATE CODEBASE (RECOMMENDED) ✅

### Architecture
```
britdocai/                          (Original backend repo)
├── app/
├── src/
├── tests/
├── docker-compose.yaml
├── Dockerfile
└── README.md

britdocai-frontend/                 (New frontend repo)
├── app/                            (Next.js)
├── public/
├── components/
├── pages/
├── lib/
│   ├── api/                        (API client layer)
│   ├── auth/                       (JWT handling)
│   └── types/                      (Generated from backend)
├── docker-compose.yml
├── Dockerfile
├── next.config.js
├── tailwind.config.js
└── README.md
```

### Advantages ✅

1. **Independent Scaling**
   - Backend and frontend can scale independently
   - Different deployment cadences
   - Different tech stacks if needed in future

2. **Technology Freedom**
   - Next.js can evolve independently
   - Can upgrade/downgrade without backend constraints
   - Can experiment with new frontend tech

3. **Team Autonomy**
   - Frontend team works independently
   - No conflicts with backend development
   - Separate CI/CD pipelines

4. **Development Speed**
   - Frontend development doesn't block backend
   - Parallel development workflows
   - Separate test suites and deployments

5. **Repository Management**
   - Easier to clone/onboard (smaller repos)
   - Better git history for each layer
   - Clearer responsibility boundaries

6. **Deployment Flexibility**
   - Deploy frontend to CDN (Vercel, Netlify)
   - Backend can run independently
   - Can use different infrastructure providers

7. **API-First Benefits**
   - Clear API contract between layers
   - Can develop/test backend independently
   - API is properly documented

### Setup Structure

```bash
# Root directory for monorepo (optional)
britdocai-platform/
├── backend/                    (this repository)
├── frontend/                   (new Next.js app)
└── docker-compose.prod.yml     (orchestrates both)
```

### Deployment Model

```
┌─────────────────────────────────────┐
│      Frontend (Next.js)             │
│    Hosted on Vercel/Netlify         │
│    Static + SSR components          │
└──────────────┬──────────────────────┘
               │ HTTP/REST API
               ▼
┌─────────────────────────────────────┐
│   Backend API (FastAPI)             │
│   Docker container or K8s           │
│   Port 8000                         │
└─────────────────────────────────────┘
```

### Implementation

**Step 1: Initialize Next.js Frontend**
```bash
# Create new frontend repo
npx create-next-app@latest britdocai-frontend \
  --typescript \
  --tailwind \
  --eslint \
  --app

cd britdocai-frontend
```

**Step 2: Create API Client Layer**
```typescript
// lib/api/client.ts
import axios from 'axios';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const apiClient = axios.create({
  baseURL: API_URL,
  withCredentials: true,
});

// Add JWT token to requests
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Handle token refresh on 401
apiClient.interceptors.response.use(
  response => response,
  async error => {
    if (error.response?.status === 401) {
      // Handle token refresh
    }
    return Promise.reject(error);
  }
);

export default apiClient;
```

**Step 3: Create Type-Safe API Hooks**
```typescript
// lib/api/hooks.ts
import { useMutation, useQuery } from '@tanstack/react-query';
import apiClient from './client';

export const useLogin = () => {
  return useMutation({
    mutationFn: (credentials: { email: string; password: string }) =>
      apiClient.post('/api/auth/login', credentials),
  });
};

export const useProcessInvoice = () => {
  return useMutation({
    mutationFn: (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      return apiClient.post('/api/v1/pipeline/process-invoice', formData);
    },
  });
};

export const useJobStatus = (jobId: string) => {
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: () => apiClient.get(`/api/v1/pipeline/jobs/${jobId}/status`),
    refetchInterval: 2000, // Poll every 2 seconds
  });
};
```

**Step 4: Create Environment Config**
```bash
# .env.local
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_APP_TITLE=BritDocAI
```

---

## 🏢 Option 2: MONOREPO STRUCTURE (Alternative)

If you want everything in one repository but still keep frontend/backend separate:

### Structure
```
britdocai/
├── apps/
│   ├── backend/                (FastAPI app)
│   │   ├── app/
│   │   ├── src/
│   │   ├── tests/
│   │   └── pyproject.toml
│   │
│   └── frontend/               (Next.js app)
│       ├── app/
│       ├── pages/
│       ├── components/
│       ├── lib/
│       ├── package.json
│       └── next.config.js
│
├── packages/                   (Shared code)
│   ├── types/                  (Shared TypeScript types)
│   └── constants/              (Shared constants)
│
├── docker-compose.yaml
├── docker-compose.prod.yml
└── README.md
```

### Tools for Monorepo
- **Turborepo** - Fast build system for monorepos
- **pnpm workspaces** - Efficient package management
- **nx** - Powerful monorepo framework

### Advantages
- Single git repository
- Shared types between frontend/backend
- Easier for small teams
- Atomic commits across layers

### Disadvantages
- Larger repository size
- More complex CI/CD
- Potential for tighter coupling
- Harder to split later if needed

---

## 🔌 Option 3: EMBEDDED FRONTEND (Not Recommended)

Serve frontend from backend:

```python
# app/main.py
from fastapi.staticfiles import StaticFiles

app.mount("/", StaticFiles(directory="frontend/out", html=True), name="frontend")
```

### Disadvantages ❌
- Couples frontend and backend deployments
- Can't deploy independently
- Can't use Vercel/Netlify optimizations
- Wastes server resources on static content
- Harder to scale frontend separately
- **NOT RECOMMENDED FOR SAAS PLATFORMS**

---

## 📊 Comparison Matrix

| Factor | Separate Repo | Monorepo | Embedded |
|--------|---------------|----------|----------|
| **Independence** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | ❌ |
| **Deployment Flexibility** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | ❌ |
| **Scalability** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ | ⭐ |
| **Development Speed** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ | ⭐⭐ |
| **Team Autonomy** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | ❌ |
| **Ease of Setup** | ⭐⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ |
| **Shared Code** | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ |

---

## 🎯 RECOMMENDED APPROACH: Separate Repo + Monorepo CLI

**Best of both worlds:**

```
britdocai-platform/                (optional wrapper)
├── Makefile                        (orchestrate both)
├── docker-compose.prod.yml
└── README.md

britdocai/                         (backend)
└── (keep as is)

britdocai-frontend/                (frontend)
├── Next.js app
├── Dockerfile
└── docker-compose.yml
```

### Makefile for Orchestration
```makefile
# Makefile in root britdocai-platform/

.PHONY: dev prod build test

dev:
	docker-compose -f backend/docker-compose.yaml up & \
	cd frontend && npm run dev

prod:
	docker-compose -f docker-compose.prod.yml up

build:
	docker build -t britdocai-backend:latest ./backend
	docker build -t britdocai-frontend:latest ./frontend

test:
	make -C backend test
	make -C frontend test

clean:
	docker-compose -f docker-compose.prod.yml down -v
```

---

## 🚀 Frontend Architecture Recommendations

### Technology Stack

```typescript
// Frontend Technology Stack for BritDocAI
{
  "framework": "Next.js 14+ (App Router)",
  "language": "TypeScript",
  "styling": "Tailwind CSS",
  "ui_components": "shadcn/ui or Headless UI",
  "state_management": "React Query + Zustand",
  "form_handling": "React Hook Form + Zod",
  "api_client": "Axios + React Query",
  "auth": "next-auth or custom JWT",
  "testing": "Vitest + Testing Library",
  "deployment": "Vercel or Docker"
}
```

### Folder Structure

```
britdocai-frontend/
├── app/                            # Next.js App Router
│   ├── layout.tsx
│   ├── page.tsx
│   ├── (auth)/
│   │   ├── login/page.tsx
│   │   ├── register/page.tsx
│   │   └── layout.tsx
│   ├── (dashboard)/
│   │   ├── layout.tsx
│   │   ├── page.tsx                # Dashboard
│   │   ├── upload/page.tsx         # Invoice upload
│   │   ├── jobs/page.tsx           # Processing history
│   │   ├── jobs/[id]/page.tsx      # Job detail
│   │   ├── billing/page.tsx        # Billing info
│   │   └── settings/page.tsx       # User settings
│   └── api/                        # Optional: API routes (middleware)
│       └── auth/[...nextauth]/route.ts
│
├── components/
│   ├── auth/
│   │   ├── LoginForm.tsx
│   │   └── RegisterForm.tsx
│   ├── invoice/
│   │   ├── InvoiceUploader.tsx
│   │   ├── InvoicePreview.tsx
│   │   └── ExtractionResults.tsx
│   ├── jobs/
│   │   ├── JobList.tsx
│   │   ├── JobCard.tsx
│   │   └── JobProgress.tsx
│   ├── billing/
│   │   ├── UsageSummary.tsx
│   │   └── InvoiceList.tsx
│   ├── layout/
│   │   ├── Header.tsx
│   │   ├── Sidebar.tsx
│   │   └── Footer.tsx
│   └── common/
│       ├── LoadingSpinner.tsx
│       ├── ErrorBoundary.tsx
│       └── ConfirmDialog.tsx
│
├── lib/
│   ├── api/
│   │   ├── client.ts              # Axios instance
│   │   ├── hooks.ts               # React Query hooks
│   │   ├── auth.ts
│   │   ├── pipeline.ts
│   │   └── billing.ts
│   ├── auth/
│   │   ├── jwt.ts                 # JWT utilities
│   │   └── permissions.ts
│   ├── types/
│   │   ├── api.ts                 # API response types
│   │   ├── models.ts              # Data models
│   │   └── common.ts
│   ├── utils/
│   │   ├── cn.ts                  # Tailwind merge
│   │   ├── formatters.ts
│   │   └── validation.ts
│   └── constants/
│       └── config.ts
│
├── hooks/
│   ├── useAuth.ts
│   ├── useJob.ts
│   └── useBilling.ts
│
├── styles/
│   ├── globals.css
│   └── variables.css
│
├── public/
│   ├── logo.svg
│   └── icons/
│
├── __tests__/
│   ├── components/
│   ├── lib/
│   └── hooks/
│
├── .env.local
├── .env.example
├── package.json
├── tsconfig.json
├── next.config.js
├── tailwind.config.js
├── Dockerfile
└── README.md
```

### Key Pages to Implement

1. **Authentication**
   - `/auth/login` - Login page
   - `/auth/register` - Registration page
   - `/auth/reset-password` - Password reset

2. **Dashboard**
   - `/dashboard` - Main dashboard with stats
   - `/dashboard/upload` - Invoice upload page
   - `/dashboard/jobs` - Processing history
   - `/dashboard/jobs/[id]` - Job detail with results

3. **Billing**
   - `/dashboard/billing` - Usage summary
   - `/dashboard/billing/invoices` - Invoice history

4. **Settings**
   - `/dashboard/settings/profile` - Profile settings
   - `/dashboard/settings/billing` - Billing settings

---

## 🔗 API Integration Points

### Backend API Endpoints Frontend Will Use

```typescript
// Authentication
POST   /api/auth/register
POST   /api/auth/login
POST   /api/auth/refresh
POST   /api/auth/logout

// Pipeline
POST   /api/v1/pipeline/process-invoice     // Upload PDF
GET    /api/v1/pipeline/jobs/{job_id}/status
GET    /api/v1/pipeline/jobs/{job_id}/result

// Business Operations
GET    /api/v1/business/usage/my-usage
GET    /api/v1/business/billing/my-invoices

// System
GET    /health
GET    /
```

### React Query Hook Examples

```typescript
// lib/api/hooks.ts

// Auth hooks
export const useLogin = () => {
  return useMutation({
    mutationFn: async (credentials: LoginRequest) => {
      const response = await apiClient.post('/api/auth/login', credentials);
      // Store tokens
      localStorage.setItem('access_token', response.data.access_token);
      localStorage.setItem('refresh_token', response.data.refresh_token);
      return response.data;
    },
  });
};

// Pipeline hooks
export const useUploadInvoice = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      return (await apiClient.post('/api/v1/pipeline/process-invoice', formData)).data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['jobs'] });
    },
  });
};

export const useJobStatus = (jobId: string, enabled = true) => {
  return useQuery({
    queryKey: ['job', jobId, 'status'],
    queryFn: async () => {
      return (await apiClient.get(`/api/v1/pipeline/jobs/${jobId}/status`)).data;
    },
    enabled,
    refetchInterval: 2000, // Poll every 2 seconds
  });
};

export const useJobResult = (jobId: string, enabled = true) => {
  return useQuery({
    queryKey: ['job', jobId, 'result'],
    queryFn: async () => {
      return (await apiClient.get(`/api/v1/pipeline/jobs/${jobId}/result`)).data;
    },
    enabled,
    staleTime: Infinity, // Don't refetch completed results
  });
};

// Billing hooks
export const useUsageSummary = (billingCycle?: string) => {
  return useQuery({
    queryKey: ['usage', billingCycle],
    queryFn: async () => {
      const params = billingCycle ? { billing_cycle: billingCycle } : {};
      return (await apiClient.get('/api/v1/business/usage/my-usage', { params })).data;
    },
  });
};

export const useInvoices = (limit = 10) => {
  return useQuery({
    queryKey: ['invoices', limit],
    queryFn: async () => {
      return (await apiClient.get('/api/v1/business/billing/my-invoices', {
        params: { limit },
      })).data;
    },
  });
};
```

---

## 🐳 Docker Configuration

### Frontend Dockerfile
```dockerfile
# frontend/Dockerfile
FROM node:20-alpine AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM node:20-alpine
WORKDIR /app
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/public ./public
COPY --from=builder /app/package*.json ./
RUN npm ci --only=production
EXPOSE 3000
CMD ["npm", "start"]
```

### Frontend docker-compose.yml
```yaml
version: '3.8'
services:
  frontend:
    build:
      context: .
      dockerfile: Dockerfile
    ports:
      - "3000:3000"
    environment:
      - NEXT_PUBLIC_API_URL=http://localhost:8000
      - NODE_ENV=development
    volumes:
      - .:/app
      - /app/node_modules
      - /app/.next
    depends_on:
      - backend

  backend:
    extends:
      file: ../backend/docker-compose.yaml
      service: ocr-api
```

---

## 🔐 Security Considerations

### CORS Configuration (Backend)

```python
# app/main.py
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",      # Development
        "https://app.britdocai.com",  # Production
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### JWT Token Handling (Frontend)

```typescript
// lib/auth/jwt.ts
export const getAccessToken = (): string | null => {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem('access_token');
};

export const setAccessToken = (token: string) => {
  localStorage.setItem('access_token', token);
};

export const removeAccessToken = () => {
  localStorage.removeItem('access_token');
};

// Handle token expiration
export const isTokenExpired = (token: string): boolean => {
  try {
    const payload = JSON.parse(atob(token.split('.')[1]));
    return Date.now() >= payload.exp * 1000;
  } catch {
    return true;
  }
};
```

### Protected Routes (Frontend)

```typescript
// lib/auth/protected.tsx
import { redirect } from 'next/navigation';
import { getAccessToken } from './jwt';

export function withAuth(Component: React.ComponentType) {
  return function ProtectedComponent() {
    const token = getAccessToken();
    
    if (!token) {
      redirect('/auth/login');
    }
    
    return <Component />;
  };
}
```

---

## 📈 Deployment Strategy

### Development
```bash
# Terminal 1: Backend
cd britdocai
docker-compose up

# Terminal 2: Frontend
cd britdocai-frontend
npm install
npm run dev
```

### Production - Option A: Separate Deployments
```bash
# Backend: Deploy to AWS ECS/K8s/VPS
docker build -t britdocai-backend:latest .
docker push your-registry/britdocai-backend:latest

# Frontend: Deploy to Vercel
vercel deploy --prod
```

### Production - Option B: Docker Compose
```bash
# Build and deploy both
docker-compose -f docker-compose.prod.yml build
docker-compose -f docker-compose.prod.yml up -d
```

---

## 🎯 Development Workflow

### Week 1-2: Foundation
- Set up Next.js project
- Configure API client
- Build auth pages (login, register)
- Implement JWT token management

### Week 3-4: Core Features
- Build invoice upload page
- Build job processing display
- Implement polling for job status
- Build results display

### Week 5-6: Billing & Settings
- Build usage summary page
- Build billing/invoices page
- Build settings pages
- Implement profile management

### Week 7-8: Polish & Testing
- Add comprehensive error handling
- Add loading states
- Add success/error notifications
- Write tests
- Performance optimization

---

## 📋 Checklist for Frontend Setup

- [ ] Create Next.js project with TypeScript
- [ ] Install and configure Tailwind CSS
- [ ] Install React Query and Axios
- [ ] Set up API client with interceptors
- [ ] Implement JWT token management
- [ ] Build authentication pages
- [ ] Build dashboard layout
- [ ] Build invoice upload functionality
- [ ] Build job status tracking
- [ ] Build results display
- [ ] Build billing pages
- [ ] Add error boundaries and error handling
- [ ] Add loading states
- [ ] Add toast notifications
- [ ] Write unit tests
- [ ] Configure Docker
- [ ] Set up CI/CD
- [ ] Deploy to staging
- [ ] Performance testing

---

## 🚀 Quick Start Command

```bash
# Create new frontend repo
npx create-next-app@latest britdocai-frontend \
  --typescript \
  --tailwind \
  --eslint \
  --app \
  --no-src-dir \
  --import-alias '@/*'

cd britdocai-frontend

# Install additional dependencies
npm install axios @tanstack/react-query zustand react-hook-form zod

# Start development
npm run dev
```

---

## Summary & Recommendation

### ✅ **Use Separate Repository**

**Why:** 
- Your backend API is well-designed and production-ready
- Clear REST API contract enables independent frontend development
- Separate repos allow different deployment strategies
- Team autonomy and faster development cycles
- Can leverage Vercel's optimization for Next.js
- Aligns with modern SaaS architecture patterns

### Alternative Consideration
If your team is very small (<3 people), consider **monorepo** with proper boundaries between `apps/backend` and `apps/frontend`.

### Do NOT Use
Embedded frontend in backend - this couples deployments and wastes server resources.

---

## Next Steps

1. Create new `britdocai-frontend` repository
2. Initialize Next.js with TypeScript
3. Set up API client layer with Axios + React Query
4. Build authentication flow
5. Implement invoice upload and processing flow
6. Deploy to Vercel for frontend, keep backend separate
7. Monitor and iterate based on user feedback


