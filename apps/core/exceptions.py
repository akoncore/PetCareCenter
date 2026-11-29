"""Stable REST error envelopes; never serialize unhandled exceptions."""
from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler as drf_exception_handler


class SlotConflict(APIException):
    status_code = 409
    default_code = "slot_conflict"
    default_detail = "This slot is unavailable. Please choose another time."


class EmailExists(APIException):
    status_code = 409
    default_code = "email_exists"
    default_detail = "An account with this email already exists."


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    codes = {400: "validation_error", 401: "not_authenticated", 403: "permission_denied",
             404: "not_found", 409: "conflict", 429: "throttled"}
    code = getattr(exc, "default_code", codes.get(response.status_code, "error"))
    if response.status_code == 400:
        code = "validation_error"
    fields = {}

    def flatten(value, path):
        if isinstance(value, dict):
            for key, child in value.items():
                flatten(child, f"{path}.{key}" if path else str(key))
        elif isinstance(value, (list, tuple)):
            for child in value:
                flatten(child, path)
        else:
            fields.setdefault(path or "non_field_errors", []).append(str(value))

    data = response.data
    if isinstance(data, dict) and set(data) == {"detail"}:
        detail = str(data["detail"])
    else:
        flatten(data, "")
        detail = "Please correct the indicated fields."
    response.data = {"code": code, "detail": detail, "fields": fields}
    return response
