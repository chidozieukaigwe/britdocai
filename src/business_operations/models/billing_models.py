# DEPRECATED: This module previously contained BillingInvoice/InvoiceItem models.
# The canonical BillingInvoice model used across billing and usage tracking is now
# defined in `src/business_operations/models/usage_models.py` as `BillingInvoice`.
#
# Keep this file as a placeholder for now to avoid accidental imports; remove
# entirely after confirming no external references remain.

from typing import Any

raise ImportError("billing_models is deprecated. Use business_operations.models.usage_models.BillingInvoice instead.")
