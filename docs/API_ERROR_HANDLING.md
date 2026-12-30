# Unified JSON API Error Handling (#3408)

All JSON endpoints, API routes (`/api/*`), and JSON-negotiated HTTP error handlers return one consistent envelope so the frontend does not need per-blueprint special cases.

## Standard JSON Error Shape

```json
{
  "success": false,
  "code": "validation_error",
  "message": "Invalid input parameters. Please check the highlighted fields.",
  "field_errors": {
    "email": "Please provide a valid email address."
  },
  "error": "Invalid input parameters. Please check the highlighted fields.",
  "request_id": "req-123456"
}
```

### Fields

| Field | Required | Type | Description |
|---|---|---|---|
| `success` | Yes | `boolean` | Always `false` on 4xx/5xx error responses. |
| `code` | Yes | `string` | Stable machine-readable error code (e.g. `validation_error`, `unauthorized`, `forbidden`, `not_found`, `method_not_allowed`, `rate_limit_exceeded`, `internal_error`). |
| `message` | Yes | `string` | Safe, non-empty human-readable message suitable for display (raw tracebacks and HTML error pages are never exposed). |
| `field_errors` | Optional | `object<string, string>` | Included when field-level validation errors are available. |
| `error` | Legacy alias | `string` | Preserved for backward-compatible consumers expecting a string `error` field. |
| `request_id` / `reference_id` | Optional | `string` | Correlation identifiers included when available for diagnostics/500 incidents. |

## Standard Status-to-Code Mapping

| HTTP Status | Default `code` | Category |
|---|---|---|
| `400`, `422` | `validation_error` | Validation / malformed request / CSRF (`csrf_error`, `invalid_host`) |
| `401` | `unauthorized` | Authentication (`session_expired`, `session_revoked`, `unauthorized`) |
| `403` | `forbidden` | Authorization (`forbidden`, `read_only_support_view`, `alumni_read_only`, `account_deactivated`) |
| `404` | `not_found` | Missing resource or route |
| `405` | `method_not_allowed` | Disallowed HTTP method |
| `409` | `conflict` | State conflict |
| `413` | `payload_too_large` | Upload/body limit (`REQUEST_ENTITY_TOO_LARGE` when emitted by size diagnostics) |
| `429` | `rate_limit_exceeded` | Rate or quota limit exceeded |
| `500`+ | `internal_error` | Server failure |

## Backend Implementation

- `utils/api_error_schema.py`:
  - `build_json_error_payload(...)` & `make_json_error_response(...)`: shared JSON builder used by validation, auth, not-found, rate-limit, CSRF, and 500 error handlers in `routes/__init__.py`.
  - `normalize_error_payload(...)` & `normalize_json_error_response(...)`: registered in `@app.after_request` before gzip compression so legacy blueprint responses (`{error}`, `{detail}`, `{message}`, nested `{error: {...}}`, or plain text / HTML on JSON routes) are normalized automatically.
- `utils/input_validator.py`: `ValidationError.to_dict()` emits `code="validation_error"`, `message`, and optional `field_errors`, and unhandled `ValidationError` exceptions are formatted by `@app.errorhandler(ValidationError)`.

## Frontend Helper (`static/js/api_error_helper.js`)

Loaded globally in `templates/base.html` and exposed on `window.ApiErrorHelper` (plus `window.parseApiError`, `window.readApiErrorResponse`, and `window.showApiError`):

- `parseApiError(payloadOrText, fallbackMessage)` -> `{ code, message, fieldErrors }`
- `readApiErrorResponse(response, fallbackMessage)` -> `Promise<{ code, message, fieldErrors, status }>`
- `showApiError(inputOrResponse, options)` -> extracts the error safely without throwing, updates optional container/field error DOM elements via `textContent`, and shows a toast via `showToast(...)`.

Unknown object shapes, nested `detail`/`error` formats, HTML error pages, empty bodies, and malformed JSON all fall back cleanly to a clear user-facing message.
