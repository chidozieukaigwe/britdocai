# BritDocAI Frontend - Quick Start Guide

> Step-by-step guide to initialize and set up the Next.js frontend for BritDocAI

## Prerequisites

- Node.js 18+ and npm/pnpm/yarn
- Backend API running on `http://localhost:8000`
- Git

## 1. Create Next.js Project

```bash
# Navigate to your projects directory
cd ~/projects

# Create new Next.js project
npx create-next-app@latest britdocai-frontend \
  --typescript \
  --tailwind \
  --eslint \
  --app \
  --no-src-dir \
  --import-alias '@/*'

# Navigate into project
cd britdocai-frontend
```

## 2. Install Dependencies

```bash
# Core dependencies
npm install axios @tanstack/react-query zustand

# Form handling
npm install react-hook-form zod @hookform/resolvers

# UI components (optional but recommended)
npm install clsx tailwind-merge

# Dev dependencies
npm install --save-dev @types/node typescript

# Testing (optional)
npm install --save-dev vitest @testing-library/react @testing-library/jest-dom
```

## 3. Create Environment Configuration

```bash
# Copy example env
cp .env.example .env.local
```

Create `.env.example`:
```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_APP_NAME=BritDocAI
NEXT_PUBLIC_APP_DESCRIPTION=UK Invoice Processing OCR Platform
```

Create `.env.local`:
```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_APP_NAME=BritDocAI
```

## 4. Create API Client Layer

```bash
mkdir -p lib/api lib/auth lib/types lib/utils
```

### Create API Client (`lib/api/client.ts`)

```typescript
import axios, { AxiosError, AxiosInstance } from 'axios';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const apiClient: AxiosInstance = axios.create({
  baseURL: API_URL,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor - add JWT token
apiClient.interceptors.request.use(
  (config) => {
    if (typeof window !== 'undefined') {
      const token = localStorage.getItem('access_token');
      if (token) {
        config.headers.Authorization = `Bearer ${token}`;
      }
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor - handle 401 and refresh token
apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as any;

    // Handle 401 Unauthorized
    if (error.response?.status === 401 && !originalRequest._retry) {
      originalRequest._retry = true;

      try {
        const refreshToken = localStorage.getItem('refresh_token');
        if (refreshToken) {
          const response = await axios.post(`${API_URL}/api/auth/refresh`, {
            refresh_token: refreshToken,
          });

          const { access_token, refresh_token: newRefreshToken } = response.data;
          localStorage.setItem('access_token', access_token);
          localStorage.setItem('refresh_token', newRefreshToken);

          // Retry original request
          originalRequest.headers.Authorization = `Bearer ${access_token}`;
          return apiClient(originalRequest);
        }
      } catch (refreshError) {
        // Refresh failed, redirect to login
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        if (typeof window !== 'undefined') {
          window.location.href = '/auth/login';
        }
      }
    }

    return Promise.reject(error);
  }
);

export default apiClient;
```

### Create Types (`lib/types/api.ts`)

```typescript
// Auth
export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string;
  role: 'admin' | 'internal' | 'end_user';
  status: 'active' | 'pending' | 'suspended' | 'deleted';
  created_at: string;
  email_verified: boolean;
}

// Pipeline
export interface ProcessInvoiceResponse {
  job_id: string;
  status: string;
  created_at: string;
}

export interface JobStatus {
  job_id: string;
  status: string;
  progress: number;
  current_step: string;
  steps_completed: number;
  total_steps: number;
  started_at: string;
  updated_at: string;
  error?: string;
}

export interface InvoiceData {
  invoice_number?: string;
  invoice_date?: string;
  vat_number?: string;
  supplier_name?: string;
  buyer_name?: string;
  net_amount?: number;
  vat_amount?: number;
  total_amount?: number;
  line_items?: LineItem[];
  extraction_confidence: number;
  raw_ocr_text: string;
}

export interface LineItem {
  description: string;
  quantity: number;
  unit_price: number;
  amount: number;
  vat_rate?: string;
}

export interface JobResult {
  job_id: string;
  status: string;
  data?: InvoiceData;
  error?: string;
  processing_time_ms?: number;
  metadata?: Record<string, any>;
}

// Billing
export interface UsageSummary {
  user_id: string;
  billing_cycle: string;
  usage: Record<string, number>;
  totals: {
    pages_processed: number;
    documents_processed: number;
    total_cost: number;
  };
}

export interface BillingInvoice {
  _id: string;
  invoice_number: string;
  billing_cycle: string;
  period_start: string;
  period_end: string;
  total_amount: number;
  currency: string;
  status: 'draft' | 'sent' | 'paid' | 'overdue';
  created_at: string;
  due_date: string;
}
```

### Create React Query Hooks (`lib/api/hooks.ts`)

```typescript
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import apiClient from './client';
import {
  LoginRequest,
  LoginResponse,
  ProcessInvoiceResponse,
  JobStatus,
  JobResult,
  UsageSummary,
  BillingInvoice,
} from '@/lib/types/api';

// Auth Hooks
export const useLogin = () => {
  return useMutation({
    mutationFn: async (credentials: LoginRequest) => {
      const response = await apiClient.post<LoginResponse>('/api/auth/login', credentials);
      localStorage.setItem('access_token', response.data.access_token);
      localStorage.setItem('refresh_token', response.data.refresh_token);
      return response.data;
    },
  });
};

export const useLogout = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      await apiClient.post('/api/auth/logout');
    },
    onSuccess: () => {
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      queryClient.clear();
    },
  });
};

export const useRegister = () => {
  return useMutation({
    mutationFn: async (data: {
      email: string;
      password: string;
      full_name: string;
    }) => {
      const response = await apiClient.post('/api/auth/register', data);
      return response.data;
    },
  });
};

// Pipeline Hooks
export const useUploadInvoice = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append('file', file);
      const response = await apiClient.post<ProcessInvoiceResponse>(
        '/api/v1/pipeline/process-invoice',
        formData,
        {
          headers: {
            'Content-Type': 'multipart/form-data',
          },
        }
      );
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['jobs'] });
    },
  });
};

export const useJobStatus = (jobId: string, options = {}) => {
  return useQuery({
    queryKey: ['job', jobId, 'status'],
    queryFn: async () => {
      const response = await apiClient.get<JobStatus>(
        `/api/v1/pipeline/jobs/${jobId}/status`
      );
      return response.data;
    },
    refetchInterval: 2000, // Poll every 2 seconds
    ...options,
  });
};

export const useJobResult = (jobId: string, options = {}) => {
  return useQuery({
    queryKey: ['job', jobId, 'result'],
    queryFn: async () => {
      const response = await apiClient.get<JobResult>(
        `/api/v1/pipeline/jobs/${jobId}/result`
      );
      return response.data;
    },
    staleTime: Infinity, // Don't refetch completed results
    ...options,
  });
};

// Billing Hooks
export const useUsageSummary = (billingCycle?: string) => {
  return useQuery({
    queryKey: ['usage', billingCycle],
    queryFn: async () => {
      const response = await apiClient.get<UsageSummary>('/api/v1/business/usage/my-usage', {
        params: billingCycle ? { billing_cycle: billingCycle } : undefined,
      });
      return response.data;
    },
  });
};

export const useInvoices = (limit = 10) => {
  return useQuery({
    queryKey: ['invoices', limit],
    queryFn: async () => {
      const response = await apiClient.get<{ invoices: BillingInvoice[] }>(
        '/api/v1/business/billing/my-invoices',
        {
          params: { limit },
        }
      );
      return response.data;
    },
  });
};
```

### Create Auth Utilities (`lib/auth/jwt.ts`)

```typescript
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

export const isTokenExpired = (token: string): boolean => {
  try {
    const payload = JSON.parse(atob(token.split('.')[1]));
    return Date.now() >= payload.exp * 1000;
  } catch {
    return true;
  }
};

export const decodeToken = (token: string) => {
  try {
    return JSON.parse(atob(token.split('.')[1]));
  } catch {
    return null;
  }
};
```

## 5. Create Layout and Basic Pages

### Root Layout (`app/layout.tsx`)

```typescript
import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: process.env.NEXT_PUBLIC_APP_NAME || 'BritDocAI',
  description: process.env.NEXT_PUBLIC_APP_DESCRIPTION || 'UK Invoice Processing',
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
```

### Home Page (`app/page.tsx`)

```typescript
'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { getAccessToken } from '@/lib/auth/jwt';
import { useRouter } from 'next/navigation';

export default function Home() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const router = useRouter();

  useEffect(() => {
    const token = getAccessToken();
    setIsAuthenticated(!!token);
  }, []);

  if (isAuthenticated) {
    router.push('/dashboard');
    return null;
  }

  return (
    <main className="min-h-screen flex items-center justify-center bg-gradient-to-br from-slate-900 to-slate-800">
      <div className="text-center">
        <h1 className="text-5xl font-bold text-white mb-4">BritDocAI</h1>
        <p className="text-xl text-slate-300 mb-8">
          Automated UK Invoice Processing with VAT Compliance
        </p>
        <div className="space-x-4">
          <Link
            href="/auth/login"
            className="inline-block px-8 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition"
          >
            Login
          </Link>
          <Link
            href="/auth/register"
            className="inline-block px-8 py-3 bg-slate-600 text-white rounded-lg hover:bg-slate-700 transition"
          >
            Register
          </Link>
        </div>
      </div>
    </main>
  );
}
```

### Login Page (`app/auth/login/page.tsx`)

```typescript
'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { useLogin } from '@/lib/api/hooks';

export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const router = useRouter();
  const { mutate: login, isPending } = useLogin();

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    login(
      { email, password },
      {
        onSuccess: () => {
          router.push('/dashboard');
        },
        onError: (error: any) => {
          setError(error.response?.data?.detail || 'Login failed');
        },
      }
    );
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-900">
      <div className="bg-slate-800 p-8 rounded-lg shadow-xl w-full max-w-md">
        <h1 className="text-3xl font-bold text-white mb-6">Login to BritDocAI</h1>

        {error && <div className="bg-red-500 text-white p-3 rounded mb-4">{error}</div>}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-slate-300 mb-2">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-4 py-2 bg-slate-700 text-white rounded border border-slate-600 focus:outline-none focus:border-blue-500"
              required
            />
          </div>

          <div>
            <label className="block text-slate-300 mb-2">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-4 py-2 bg-slate-700 text-white rounded border border-slate-600 focus:outline-none focus:border-blue-500"
              required
            />
          </div>

          <button
            type="submit"
            disabled={isPending}
            className="w-full py-2 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:bg-slate-600 transition"
          >
            {isPending ? 'Logging in...' : 'Login'}
          </button>
        </form>

        <p className="text-slate-400 mt-4 text-center">
          Don't have an account?{' '}
          <Link href="/auth/register" className="text-blue-400 hover:text-blue-300">
            Register
          </Link>
        </p>
      </div>
    </div>
  );
}
```

## 6. Set Up Query Provider

### Create Provider (`app/providers.tsx`)

```typescript
'use client';

import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 minutes
      gcTime: 1000 * 60 * 10, // 10 minutes
    },
  },
});

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      {children}
    </QueryClientProvider>
  );
}
```

### Update Root Layout

```typescript
import { Providers } from './providers';

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
```

## 7. Run Development Server

```bash
npm run dev
```

Visit `http://localhost:3000` to see your frontend!

## 8. CORS Configuration (Backend)

Make sure your backend allows requests from the frontend:

```python
# app/main.py - Update CORS configuration
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",           # Development
        "http://localhost:3001",           # Alternative dev
        "https://app.britdocai.com",       # Production
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

## 9. Directory Structure Check

After completing these steps, your structure should look like:

```
britdocai-frontend/
├── app/
│   ├── auth/
│   │   └── login/
│   │       └── page.tsx
│   ├── layout.tsx
│   ├── page.tsx
│   ├── globals.css
│   └── providers.tsx
├── lib/
│   ├── api/
│   │   ├── client.ts
│   │   └── hooks.ts
│   ├── auth/
│   │   └── jwt.ts
│   └── types/
│       └── api.ts
├── .env.local
├── .env.example
├── next.config.js
├── tailwind.config.js
├── tsconfig.json
├── package.json
└── README.md
```

## 10. Build for Production

```bash
npm run build
npm start
```

## Next: Build More Features

1. **Invoice Upload Page** - Build form with file upload
2. **Job Status Dashboard** - Display processing status
3. **Results Display** - Show extracted invoice data
4. **Billing Dashboard** - Display usage and invoices
5. **Settings Page** - User profile management

## Troubleshooting

### API Connection Issues

```bash
# Check if backend is running
curl http://localhost:8000/health

# Check CORS headers
curl -H "Origin: http://localhost:3000" http://localhost:8000/health -v
```

### Token Issues

```typescript
// Debug token in console
localStorage.getItem('access_token');
```

### Build Errors

```bash
# Clear Next.js cache and rebuild
rm -rf .next
npm run build
```

---

For more details, see `FRONTEND_ARCHITECTURE.md`

