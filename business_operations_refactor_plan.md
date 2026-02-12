## Plan: Business operations refactor

TL;DR — Implement an always-on billing & quota system (BILLING_ENABLED=true) that: (1) adds a minimal `Subscription` model and `SubscriptionService` to atomically reserve monthly document quota and record overages, (2) wires/enforces usage tracking in the PDF pipeline and blocks Free-tier uploads immediately, (3) enables rudimentary API-key auth with per-tier rate limiting re-using existing `RateLimiter`, and (4) invoices accumulated overages monthly (Option A). Work is split into short sprints with regression checkpoints after each sprint.

### High-level changes (targets)
- New files to add:
  - `src/business_operations/models/subscription_models.py` (Subscription, OverageRecord optional)
  - `src/business_operations/services/subscription_service.py` (check_and_reserve, record_overage)
  - `src/orchestrator/api/v1/api_key_auth.py` (API key dependency)
