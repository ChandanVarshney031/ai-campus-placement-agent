import assert from "node:assert/strict";
import { createRequire } from "node:module";
import test from "node:test";

const require = createRequire(import.meta.url);
const {
  parseApiError,
  readApiErrorResponse,
  showApiError,
} = require("../../static/js/api_error_helper.js");

test("parseApiError reads canonical code, message, and field_errors", () => {
  const parsed = parseApiError({
    success: false,
    code: "validation_error",
    message: "Please fix highlighted fields.",
    field_errors: { email: "Invalid email address" },
  });

  assert.equal(parsed.code, "validation_error");
  assert.equal(parsed.message, "Please fix highlighted fields.");
  assert.deepEqual(parsed.fieldErrors, { email: "Invalid email address" });
});

test("parseApiError normalizes legacy error, detail, nested error, and list validation shapes", () => {
  assert.deepEqual(
    parseApiError({ success: false, error: "Consent is required." }),
    { code: "unknown_error", message: "Consent is required.", fieldErrors: null }
  );

  assert.deepEqual(
    parseApiError({ detail: "Missing bearer token" }),
    { code: "unknown_error", message: "Missing bearer token", fieldErrors: null }
  );

  assert.deepEqual(
    parseApiError({ ok: false, error: { code: "not_found", message: "Record missing" } }),
    { code: "not_found", message: "Record missing", fieldErrors: null }
  );

  const listShape = parseApiError({
    detail: [{ loc: ["body", "role"], msg: "Field required" }],
  });
  assert.equal(listShape.message, "Field required");
  assert.deepEqual(listShape.fieldErrors, { role: "Field required" });
});

test("parseApiError handles plain text, HTML error pages, null, and unknown objects gracefully", () => {
  assert.equal(
    parseApiError("Plain text failure", "Fallback").message,
    "Plain text failure"
  );
  assert.equal(
    parseApiError("<!DOCTYPE html><html><title>502</title></html>", "Server unavailable").message,
    "Server unavailable"
  );
  assert.equal(parseApiError(null, "Default error").message, "Default error");
  assert.equal(parseApiError({ unexpected: [1, 2, 3] }, "Unknown error").message, "Unknown error");
});

test("readApiErrorResponse safely handles JSON, plain text, HTML, and broken streams", async () => {
  const jsonResp = {
    status: 400,
    headers: { get: () => "application/json" },
    json: async () => ({
      success: false,
      code: "validation_error",
      message: "Company is required.",
      field_errors: { company: "Cannot be blank" },
    }),
  };
  const r1 = await readApiErrorResponse(jsonResp);
  assert.equal(r1.status, 400);
  assert.equal(r1.code, "validation_error");
  assert.equal(r1.message, "Company is required.");
  assert.deepEqual(r1.fieldErrors, { company: "Cannot be blank" });

  const textResp = {
    status: 500,
    headers: { get: () => "text/plain" },
    text: async () => "<!doctype html><html><body>Crash</body></html>",
  };
  const r2 = await readApiErrorResponse(textResp);
  assert.equal(r2.status, 500);
  assert.ok(r2.message.length > 0 && !r2.message.includes("<html"));

  const brokenResp = {
    status: 401,
    headers: { get: () => "application/json" },
    json: async () => {
      throw new SyntaxError("Unexpected token");
    },
    text: async () => {
      throw new Error("Stream closed");
    },
  };
  const r3 = await readApiErrorResponse(brokenResp);
  assert.equal(r3.status, 401);
  assert.match(r3.message, /Authentication required/i);
});

test("showApiError updates optional container and field error elements safely", async () => {
  const classRemoved = [];
  const container = {
    textContent: "",
    classList: { remove: (c) => classRemoved.push(c) },
  };
  const emailErrEl = { textContent: "" };

  const res = await showApiError(
    {
      success: false,
      code: "validation_error",
      message: "Invalid submission.",
      field_errors: { email: "Please enter a valid email." },
    },
    {
      container,
      fieldContainers: { email: emailErrEl },
      toast: false,
    }
  );

  assert.equal(res.message, "Invalid submission.");
  assert.equal(container.textContent, "Invalid submission.");
  assert.deepEqual(classRemoved, ["d-none"]);
  assert.equal(emailErrEl.textContent, "Please enter a valid email.");
});
