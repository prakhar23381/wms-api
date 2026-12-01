from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.views import exception_handler


class Conflict(APIException):
    """The request is valid but conflicts with current warehouse state (HTTP 409)."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current warehouse state."
    default_code = "conflict"

    def __init__(self, detail=None, code=None, field=None):
        super().__init__(detail, code)
        self.field = field


def api_exception_handler(exc, context):
    """Normalise every error to {detail, code, field_errors}."""
    response = exception_handler(exc, context)
    if response is None:
        return None

    data = response.data
    field_errors = {}
    code = getattr(exc, "default_code", "error")
    if isinstance(exc, ValidationError) and isinstance(data, dict):
        non_field = data.pop("non_field_errors", None) or data.pop("detail", None)
        field_errors = {k: [str(m) for m in (v if isinstance(v, list) else [v])] for k, v in data.items()}
        detail = str(non_field[0]) if isinstance(non_field, list) and non_field else (
            str(non_field) if non_field else "Please correct the highlighted fields."
        )
        code = "validation_error"
    elif isinstance(data, dict) and "detail" in data:
        detail = str(data["detail"])
        codes = exc.get_codes() if hasattr(exc, "get_codes") else None
        if isinstance(codes, str):
            code = codes
    elif isinstance(data, list) and data:
        detail = str(data[0])
    else:
        detail = str(data)

    if isinstance(exc, Conflict) and exc.field:
        field_errors = {exc.field: [detail]}

    response.data = {"detail": detail, "code": code, "field_errors": field_errors}
    return response
