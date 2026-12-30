/**
 * Unified Front-End API Error Helper (#3408)
 * ==========================================
 * Extracts `{ code, message, fieldErrors }` from unified `#3408` JSON payloads,
 * legacy `{ error }`, `{ detail }`, `{ message }`, plain text, HTML error pages,
 * or unknown payload shapes without throwing, and surfaces the message cleanly.
 */
(function (root) {
  "use strict";

  var STATUS_DEFAULT_MESSAGES = {
    400: "Invalid request parameters. Please check your input and try again.",
    401: "Authentication required. Please sign in and try again.",
    403: "You do not have permission to perform this action.",
    404: "The requested resource could not be found.",
    405: "The HTTP method is not allowed for this request.",
    409: "The request conflicts with the current state.",
    413: "The submitted payload is too large.",
    422: "Some submitted fields are invalid. Please review your input.",
    429: "Too many requests. Please wait a moment and try again.",
    500: "An unexpected server error occurred. Please try again later.",
    502: "Upstream service error. Please try again later.",
    503: "Service temporarily unavailable. Please try again shortly.",
    504: "The request timed out. Please try again.",
  };

  function sanitizeClientErrorText(rawText, fallback) {
    if (typeof rawText !== "string") return fallback;
    var trimmed = rawText.trim();
    if (!trimmed) return fallback;
    if (/^\s*(?:<!doctype\s+html|<html|<head|<body|<title|<div|<p\b)/i.test(trimmed)) {
      return fallback;
    }
    var stripped = trimmed
      .replace(/<[^>]+>/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (!stripped) return fallback;
    if (stripped.length > 500) {
      return stripped.slice(0, 497).trim() + "...";
    }
    return stripped;
  }

  function normalizeClientFieldErrors(rawFields) {
    if (!rawFields || typeof rawFields !== "object") return null;
    var normalized = {};
    if (Array.isArray(rawFields)) {
      for (var i = 0; i < rawFields.length; i += 1) {
        var item = rawFields[i];
        if (item && typeof item === "object") {
          var rawLoc = item.field || item.name || item.loc;
          var field = Array.isArray(rawLoc)
            ? rawLoc
                .filter(function (p) {
                  return p !== "body" && p !== "query" && p !== "";
                })
                .join(".")
            : String(rawLoc || "").trim();
          var msg = String(item.message || item.msg || "").trim();
          if (field && msg) {
            normalized[field] = msg;
          }
        }
      }
    } else {
      var keys = Object.keys(rawFields);
      for (var j = 0; j < keys.length; j += 1) {
        var key = String(keys[j] || "").trim();
        if (!key) continue;
        var valRaw = rawFields[keys[j]];
        if (Array.isArray(valRaw)) {
          var joined = valRaw
            .map(function (x) {
              return String(x || "").trim();
            })
            .filter(Boolean)
            .join("; ");
          if (joined) normalized[key] = joined;
        } else {
          var val = String(valRaw || "").trim();
          if (val) normalized[key] = val;
        }
      }
    }
    return Object.keys(normalized).length > 0 ? normalized : null;
  }

  /**
   * Normalize any error payload or string into `{ code, message, fieldErrors }`.
   * @param {any} payloadOrText
   * @param {string} [fallbackMessage]
   * @returns {{ code: string, message: string, fieldErrors: Object|null }}
   */
  function parseApiError(payloadOrText, fallbackMessage) {
    var defaultFallback = "Something went wrong. Please try again.";
    var safeFallback = sanitizeClientErrorText(
      String(fallbackMessage || defaultFallback),
      defaultFallback
    );
    var defaultResult = { code: "unknown_error", message: safeFallback, fieldErrors: null };

    if (payloadOrText === null || payloadOrText === undefined) {
      return defaultResult;
    }

    if (typeof payloadOrText === "string") {
      return {
        code: "unknown_error",
        message: sanitizeClientErrorText(payloadOrText, safeFallback),
        fieldErrors: null,
      };
    }

    if (payloadOrText instanceof Error) {
      return {
        code: "client_error",
        message: sanitizeClientErrorText(payloadOrText.message, safeFallback),
        fieldErrors: null,
      };
    }

    if (typeof payloadOrText !== "object") {
      return defaultResult;
    }

    var nestedErr =
      payloadOrText.error &&
      typeof payloadOrText.error === "object" &&
      !Array.isArray(payloadOrText.error)
        ? payloadOrText.error
        : null;

    var rawCode =
      payloadOrText.code ||
      payloadOrText.error_code ||
      (nestedErr && nestedErr.code) ||
      (typeof payloadOrText.error === "string" &&
      /^[a-z][a-z0-9_]{2,}$/i.test(payloadOrText.error.trim())
        ? payloadOrText.error.trim()
        : "") ||
      "unknown_error";

    var rawMessage =
      payloadOrText.message ||
      (nestedErr && nestedErr.message) ||
      payloadOrText.error_description ||
      payloadOrText.msg ||
      payloadOrText.description ||
      "";

    if (!rawMessage && typeof payloadOrText.detail === "string") {
      rawMessage = payloadOrText.detail;
    } else if (!rawMessage && Array.isArray(payloadOrText.detail)) {
      rawMessage = payloadOrText.detail
        .map(function (item) {
          return item && typeof item === "object" ? item.msg || item.message : String(item || "");
        })
        .filter(Boolean)
        .join("; ");
    }

    if (!rawMessage && typeof payloadOrText.error === "string") {
      var errText = payloadOrText.error.trim();
      if (!/^[a-z][a-z0-9_]{2,}$/.test(errText)) {
        rawMessage = errText;
      }
    }

    var fieldErrors = normalizeClientFieldErrors(
      payloadOrText.field_errors ||
        (nestedErr && nestedErr.field_errors) ||
        payloadOrText.errors ||
        (Array.isArray(payloadOrText.detail) ? payloadOrText.detail : null) ||
        (payloadOrText.details && payloadOrText.details.fields)
    );

    if (!rawMessage && fieldErrors) {
      var fieldValues = Object.values(fieldErrors);
      rawMessage = fieldValues.length > 0 ? fieldValues[0] : "";
    }

    return {
      code: String(rawCode || "unknown_error").trim() || "unknown_error",
      message: sanitizeClientErrorText(rawMessage, safeFallback),
      fieldErrors: fieldErrors,
    };
  }

  /**
   * Read an HTTP Fetch Response safely without throwing on non-JSON or empty bodies.
   * @param {Response} response
   * @param {string} [fallbackMessage]
   * @returns {Promise<{ code: string, message: string, fieldErrors: Object|null, status: number }>}
   */
  async function readApiErrorResponse(response, fallbackMessage) {
    var status = response && typeof response.status === "number" ? response.status : 0;
    var statusFallback =
      STATUS_DEFAULT_MESSAGES[status] || fallbackMessage || "Request failed. Please try again.";

    if (!response) {
      var emptyParsed = parseApiError(null, statusFallback);
      emptyParsed.status = status;
      return emptyParsed;
    }

    var bodyPayload = null;
    try {
      var contentType =
        response.headers && typeof response.headers.get === "function"
          ? String(response.headers.get("content-type") || "").toLowerCase()
          : "";
      if (contentType.indexOf("application/json") !== -1 && typeof response.json === "function") {
        try {
          bodyPayload = await response.json();
        } catch (_jsonErr) {
          if (typeof response.text === "function") {
            bodyPayload = await response.text();
          }
        }
      } else if (typeof response.text === "function") {
        var rawText = await response.text();
        if (rawText && rawText.trim().charAt(0) === "{") {
          try {
            bodyPayload = JSON.parse(rawText);
          } catch (_parseErr) {
            bodyPayload = rawText;
          }
        } else {
          bodyPayload = rawText;
        }
      } else if (typeof response.json === "function") {
        bodyPayload = await response.json();
      }
    } catch (_readErr) {
      bodyPayload = null;
    }

    var parsed = parseApiError(bodyPayload, statusFallback);
    parsed.status = status;
    return parsed;
  }

  /**
   * Extract and display an API error message (and optional field errors) gracefully.
   * @param {any} inputOrResponse
   * @param {object|string} [optionsOrFallback]
   * @returns {Promise<{code: string, message: string, fieldErrors: Object|null}>}
   */
  async function showApiError(inputOrResponse, optionsOrFallback) {
    var opts =
      typeof optionsOrFallback === "string"
        ? { fallbackMessage: optionsOrFallback }
        : optionsOrFallback && typeof optionsOrFallback === "object"
          ? optionsOrFallback
          : {};
    var fallback = opts.fallbackMessage || "Something went wrong. Please try again.";
    var isResponseLike =
      Boolean(inputOrResponse) &&
      typeof inputOrResponse === "object" &&
      typeof inputOrResponse.status === "number" &&
      (typeof inputOrResponse.json === "function" || typeof inputOrResponse.text === "function");

    var parsed = isResponseLike
      ? await readApiErrorResponse(inputOrResponse, fallback)
      : parseApiError(inputOrResponse, fallback);

    if (opts.container && typeof opts.container === "object") {
      opts.container.textContent = parsed.message;
      if (opts.container.classList && typeof opts.container.classList.remove === "function") {
        opts.container.classList.remove("d-none");
      }
    }

    if (opts.fieldContainers && typeof opts.fieldContainers === "object" && parsed.fieldErrors) {
      var fields = Object.keys(opts.fieldContainers);
      for (var i = 0; i < fields.length; i += 1) {
        var fieldName = fields[i];
        var el = opts.fieldContainers[fieldName];
        if (el && typeof el === "object" && parsed.fieldErrors[fieldName]) {
          el.textContent = parsed.fieldErrors[fieldName];
          if (el.classList && typeof el.classList.remove === "function") {
            el.classList.remove("d-none");
          }
        }
      }
    }

    if (opts.toast !== false) {
      if (typeof opts.onToast === "function") {
        opts.onToast(parsed.message, "error");
      } else if (root && typeof root.showToast === "function") {
        root.showToast(parsed.message, "error");
      }
    }

    return parsed;
  }

  var api = {
    parseApiError: parseApiError,
    readApiErrorResponse: readApiErrorResponse,
    showApiError: showApiError,
  };

  if (root && typeof root === "object") {
    root.ApiErrorHelper = api;
    root.parseApiError = parseApiError;
    root.readApiErrorResponse = readApiErrorResponse;
    root.showApiError = showApiError;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
