import inspect

from fastapi.params import Depends as FastAPIDepends

from orchestrator.api.v1 import pipeline_orchestrator_api as pipeline
from user_management.auth.auth import get_current_active_user


def _has_dependency(fn, dep_callable):
    sig = inspect.signature(fn)
    for param in sig.parameters.values():
        default = param.default
        if isinstance(default, FastAPIDepends):
            if default.dependency is dep_callable:
                return True
    return False


def test_pipeline_job_routes_protected():
    # Ensure job status and result endpoints require get_current_active_user
    assert _has_dependency(
        pipeline.get_job_status, get_current_active_user
    ), "get_job_status must depend on get_current_active_user"
    assert _has_dependency(
        pipeline.get_job_result, get_current_active_user
    ), "get_job_result must depend on get_current_active_user"
