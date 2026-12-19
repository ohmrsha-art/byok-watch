"""Deterministic diagnosis from normalized observations. No issue ID, repository or answer key is used."""
import re

ACTIONS = {
    "unknown": "Abstain. Capture the failing operation and its first error.",
    "auth": "Check the effective credential, validity and scope on the rejecting service.",
    "quota": "Check the affected model's billing, available quota and rate limits.",
    "network": "Check reachability and timeouts from the application host.",
    "endpoint": "Check the URL, route and API version against the selected protocol.",
    "model": "Check deployment or model availability and access for this account.",
    "parameter": "Change the rejected option or request field named by the provider.",
    "context": "Reduce the input or output budget to the model's supported context.",
    "format": "Check the response shape and parser for this operation.",
    "policy": "Inspect the application's access policy or sign-in requirement for this feature.",
    "credential_format": "Inspect the credential format for invalid characters before transport.",
    "credential_source": "Check which credential source reaches this operation after settings are loaded.",
    "handoff": "Check the handoff from verified setup to runtime authentication on the failing path.",
    "route": "Compare the configured destination or deployment with the one actually used.",
    "options": "Compare the configured request options with the serialized provider payload.",
    "catalog": "Compare provider model metadata with the application's discovery and import logic.",
    "stream": "Inspect stream event parsing and completion handling, including final frames.",
    "protocol": "Compare protocol, URL shape and API-version handling across the two tested configurations.",
    "request_size": "Compare the failing and working payload limits, then test a lower bound.",
    "capability": "Isolate the failing feature on the same model. Check feature-specific payload or adapter support.",
    "response": "Application output differs from the observed provider result. Inspect response conversion.",
    "local": "Inspect the local runtime or configuration check that stopped the request before transmission.",
}

def basic(x):
    """Strong control. Also credit a useful error observed during a production request."""
    e = x.get("error", "").lower()
    s = x.get("status")
    def has(pattern):
        return re.search(pattern, e) is not None
    if has("conflicting credential sources"):
        return "credential_source"
    if has("reserved provider prefix|provider mismatch"):
        return "route"
    if has("feature unsupported"):
        return "capability"
    if has("invalid character|non-ascii|invalid header value"):
        return "credential_format"
    if s == 429 or has("quota|rate limit|insufficient credit|billing limit"):
        return "quota"
    if has("context length|context window|too many tokens"):
        return "context"
    if has("unsupported parameter|invalid field|invalid parameter|not supported with|must be|too long|unexpected parameter|missing required"):
        return "parameter"
    if has("model not found|deployment not found|unknown model|no access to model"):
        return "model"
    if has("sign.in required|blocked by policy|private url blocked|plan required"):
        return "policy"
    if s in (401,403) or has("authentication|unauthorized|invalid key|invalid api key|key required|missing key|credential"):
        return "auth"
    if s == 404 or has("invalid url|invalid endpoint|route not found|api version"):
        return "endpoint"
    if has("timeout|timed out|dns|connection reset|connection refused|unreachable"):
        return "network"
    if has("invalid json|unexpected shape|format error|parse error|schema mismatch"):
        return "format"
    return "unknown"


def diagnose(x, *, include_host=True):
    """Match observable contrasts, then preserve the basic diagnosis as a fallback."""
    base = basic(x)
    def differs(a,b):
        return a in x and b in x and x[a] != x[b]
    if include_host:
        if differs("configured_route","sent_route"):
            return "route"
        if differs("configured_source","used_source"):
            return "credential_source"
        if differs("configured_option","sent_option"):
            return "options"
        if differs("provider_metadata","imported_metadata"):
            return "catalog"
        if differs("provider_output","displayed_output"):
            return "response"
        if x.get("sent") is False and x.get("local_error") and base == "unknown":
            return "local"
    if (x.get("stream_content") or x.get("stream_started")) and x.get("stream_error"):
        return "stream"
    if x.get("same_request_changed_only")=="endpoint" and x.get("alternate_ok"):
        return "protocol"
    if x.get("same_request_changed_only")=="size" and x.get("alternate_ok"):
        return "request_size"
    if include_host and x.get("check_ok") and base == "auth":
        return "handoff"
    if base=="unknown" and x.get("simple_call_ok") and x.get("feature_failed"):
        return "capability"
    return base

