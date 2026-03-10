import inspect

from fastapi.params import Depends as FastAPIDepends

from business_operations.api.v1.dependencies import require_api_quota
from orchestrator.api.v1 import pipeline_orchestrator_api as pipeline
from user_management.auth.auth import get_current_active_user


def test_process_invoice_has_required_dependencies():
    """Ensure the pipeline `process_invoice` route declares the required dependencies:
    - get_current_active_user (authentication)
    - require_api_quota (route-level quota reservation)
    """
    fn = pipeline.process_invoice
    sig = inspect.signature(fn)

    found_current = False
    found_quota = False

    for param in sig.parameters.values():
        default = param.default
        if isinstance(default, FastAPIDepends):
            dep = default.dependency
            if dep is get_current_active_user:
                found_current = True
            if dep is require_api_quota:
                found_quota = True

    assert found_current, "process_invoice route must depend on get_current_active_user"
    assert found_quota, "process_invoice route must depend on require_api_quota"
