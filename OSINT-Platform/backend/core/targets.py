"""
Pure target normalization and matching rules.

No database, FastAPI, or tool-specific imports live here so Core Engine,
Scope Management, and future connectors share identical identifier semantics.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

TARGET_TYPES = frozenset({"domain", "ip", "cidr", "url", "email", "asn"})

MAX_ASN = 4_294_967_295

_ASN_RE = re.compile(r"^(?:as)?(\d{1,10})$", re.IGNORECASE)
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_EMAIL_LOCAL_RE = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+$")


@dataclass(frozen=True)
class NormalizedRule:
    type: str
    value: str
    include_subdomains: bool = False
    note: str | None = None


def _ensure_no_whitespace(value: str, target_type: str) -> None:
    if any(char.isspace() for char in value):
        raise ValueError(f"{target_type} value must not contain whitespace")


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def normalize_domain_name(raw: str, *, allow_single_label: bool = False) -> str:
    domain = raw.strip().lower()

    if not domain:
        raise ValueError("domain value cannot be empty")
    if "://" in domain:
        raise ValueError("domain must not include a URL scheme; use type 'url' instead")
    if any(ch in domain for ch in ("/", "@", ":", "?", "#", "\\")):
        raise ValueError("domain must not include path, port, credentials, or query")
    _ensure_no_whitespace(domain, "domain")

    if "*" in domain:
        raise ValueError("wildcards are only allowed as a leading '*.' in scope rules")

    # A single trailing dot represents the DNS root and is equivalent.
    if domain.endswith("."):
        domain = domain[:-1]

    if not domain:
        raise ValueError("domain value cannot be empty")

    if _parse_ip(domain) is not None:
        raise ValueError("value is an IP address; use type 'ip' or 'cidr' instead")

    try:
        ascii_domain = domain.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError(f"invalid internationalized domain name: {raw!r}") from exc

    if len(ascii_domain) > 253:
        raise ValueError("domain exceeds maximum length of 253 characters")

    labels = ascii_domain.split(".")
    if not allow_single_label and len(labels) < 2:
        raise ValueError("domain must contain at least two labels (e.g. example.com)")

    for label in labels:
        if not _DOMAIN_LABEL_RE.match(label):
            raise ValueError(f"invalid domain label {label!r} in {raw!r}")

    return ascii_domain


def normalize_target_value(target_type: str, raw_value: str) -> str:
    """Normalize and validate a target value, raising ValueError with a reason."""
    if target_type not in TARGET_TYPES:
        allowed = ", ".join(sorted(TARGET_TYPES))
        raise ValueError(f"unsupported target type {target_type!r}; expected one of: {allowed}")

    if not isinstance(raw_value, str):
        raise ValueError("target value must be a string")

    value = raw_value.strip()
    if not value:
        raise ValueError(f"{target_type} value cannot be empty")

    if target_type == "domain":
        return normalize_domain_name(value)

    if target_type == "ip":
        _ensure_no_whitespace(value, "ip")
        try:
            return str(ipaddress.ip_address(value))
        except ValueError as exc:
            raise ValueError(f"invalid IPv4 or IPv6 address: {raw_value!r}") from exc

    if target_type == "cidr":
        _ensure_no_whitespace(value, "cidr")
        try:
            return str(ipaddress.ip_network(value, strict=True))
        except ValueError as exc:
            try:
                suggested = ipaddress.ip_network(value, strict=False)
            except ValueError:
                raise ValueError(f"invalid CIDR network: {raw_value!r}") from exc
            raise ValueError(
                f"CIDR network {raw_value!r} has host bits set; "
                f"use {str(suggested)!r} for the network or type 'ip' for a single host"
            ) from exc

    if target_type == "asn":
        _ensure_no_whitespace(value, "asn")
        match = _ASN_RE.match(value)
        if match is None:
            raise ValueError(f"invalid ASN {raw_value!r}; expected format AS12345 or 12345")
        number = int(match.group(1))
        if number > MAX_ASN:
            raise ValueError(f"ASN must be between 0 and {MAX_ASN}")
        return f"AS{number}"

    if target_type == "email":
        _ensure_no_whitespace(value, "email")
        email = value.lower()
        if email.count("@") != 1:
            raise ValueError("email must contain exactly one '@'")
        local, _, domain_part = email.partition("@")
        if not (1 <= len(local) <= 64):
            raise ValueError("email local part must be between 1 and 64 characters")
        if local.startswith(".") or local.endswith(".") or ".." in local:
            raise ValueError("email local part has invalid dot placement")
        if not _EMAIL_LOCAL_RE.match(local):
            raise ValueError("email local part contains invalid characters")
        domain = normalize_domain_name(domain_part, allow_single_label=True)
        normalized = f"{local}@{domain}"
        if len(normalized) > 254:
            raise ValueError("email exceeds maximum length of 254 characters")
        return normalized

    if target_type == "url":
        _ensure_no_whitespace(value, "url")
        try:
            parts = urlsplit(value)
            port = parts.port
        except ValueError as exc:
            raise ValueError(f"invalid URL: {exc}") from exc

        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            raise ValueError("url must use http or https scheme")
        if parts.username is not None or parts.password is not None:
            raise ValueError("url must not contain embedded credentials")
        if not parts.hostname:
            raise ValueError("url must include a hostname")

        raw_host = parts.hostname
        ip_host = _parse_ip(raw_host)
        if ip_host is not None:
            host_text = str(ip_host)
            netloc_host = f"[{host_text}]" if ip_host.version == 6 else host_text
        else:
            netloc_host = normalize_domain_name(raw_host, allow_single_label=True)

        default_port = 80 if scheme == "http" else 443
        netloc = netloc_host
        if port is not None and port != default_port:
            netloc = f"{netloc_host}:{port}"

        path = parts.path or "/"
        # Fragments are client-side only and never sent to servers.
        return urlunsplit((scheme, netloc, path, parts.query, ""))

    raise ValueError(f"unhandled target type: {target_type}")


def normalize_rule(
    target_type: str,
    raw_value: str,
    include_subdomains: bool | None = None,
    note: str | None = None,
) -> NormalizedRule:
    """
    Normalize a scope rule.

    A leading '*.' on a domain rule is shorthand for include_subdomains=True.
    include_subdomains defaults to True for domains and is forbidden elsewhere.
    """
    if target_type not in TARGET_TYPES:
        allowed = ", ".join(sorted(TARGET_TYPES))
        raise ValueError(f"unsupported target type {target_type!r}; expected one of: {allowed}")

    if not isinstance(raw_value, str):
        raise ValueError("target value must be a string")

    value = raw_value.strip()
    if target_type == "domain" and value.startswith("*."):
        if include_subdomains is False:
            raise ValueError("wildcard '*.' conflicts with include_subdomains=false")
        include_subdomains = True
        value = value[2:]

    if target_type != "domain":
        if include_subdomains:
            raise ValueError("include_subdomains is only supported for type 'domain'")
        include_subdomains = False
    elif include_subdomains is None:
        include_subdomains = True

    normalized_value = normalize_target_value(target_type, value)
    cleaned_note = note.strip() if isinstance(note, str) else None
    if cleaned_note == "":
        cleaned_note = None

    return NormalizedRule(
        type=target_type,
        value=normalized_value,
        include_subdomains=bool(include_subdomains),
        note=cleaned_note,
    )


def _extract_url_host(normalized_url: str) -> tuple[str, str]:
    host = urlsplit(normalized_url).hostname or ""
    ip_host = _parse_ip(host)
    if ip_host is not None:
        return "ip", str(ip_host)
    return "domain", host


def rule_matches(
    rule: NormalizedRule,
    target_type: str,
    target_value: str,
    *,
    for_exclusion: bool = False,
) -> bool:
    """
    Check whether a normalized rule covers a normalized concrete target.

    For exclusions, CIDR rules deny on any overlap; for allowlists, a CIDR
    target must be wholly contained within the allowed network.
    """
    if rule.type == "domain":
        if target_type == "domain":
            candidate = target_value
        elif target_type == "url":
            host_kind, candidate = _extract_url_host(target_value)
            if host_kind != "domain":
                return False
        else:
            return False

        if candidate == rule.value:
            return True
        return rule.include_subdomains and candidate.endswith(f".{rule.value}")

    if rule.type == "cidr":
        rule_net = ipaddress.ip_network(rule.value)
        if target_type == "ip":
            address = ipaddress.ip_address(target_value)
            return address.version == rule_net.version and address in rule_net
        if target_type == "cidr":
            target_net = ipaddress.ip_network(target_value)
            if target_net.version != rule_net.version:
                return False
            if for_exclusion:
                return target_net.overlaps(rule_net)
            return target_net.subnet_of(rule_net)
        if target_type == "url":
            host_kind, candidate = _extract_url_host(target_value)
            if host_kind != "ip":
                return False
            address = ipaddress.ip_address(candidate)
            return address.version == rule_net.version and address in rule_net
        return False

    if rule.type == "ip":
        if target_type == "ip":
            return target_value == rule.value
        if target_type == "url":
            host_kind, candidate = _extract_url_host(target_value)
            return host_kind == "ip" and candidate == rule.value
        if target_type == "cidr" and for_exclusion:
            target_net = ipaddress.ip_network(target_value)
            address = ipaddress.ip_address(rule.value)
            return address.version == target_net.version and address in target_net
        return False

    # asn, email, url: exact match on canonical representation.
    return rule.type == target_type and rule.value == target_value
