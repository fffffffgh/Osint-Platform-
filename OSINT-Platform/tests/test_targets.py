import pytest
from pydantic import ValidationError

from backend.core.targets import (
    normalize_rule,
    normalize_target_value,
    rule_matches,
)
from backend.schemas.target import ScopeTargetRule, TargetSpec


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Example.COM", "example.com"),
        ("  Sub.Example.COM.  ", "sub.example.com"),
        ("пример.рф", "xn--e1afmkfd.xn--p1ai"),
        ("a-b.co.uk", "a-b.co.uk"),
    ],
)
def test_domain_normalization(raw, expected):
    assert normalize_target_value("domain", raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "localhost",
        "http://example.com",
        "example.com/path",
        "example.com:443",
        "user@example.com",
        "192.168.1.1",
        "-bad.example.com",
        "bad-.example.com",
        "bad_label.example.com",
        "exa mple.com",
        "example..com",
    ],
)
def test_domain_rejects_invalid(raw):
    with pytest.raises(ValueError):
        normalize_target_value("domain", raw)


def test_wildcard_rule_shorthand():
    rule = normalize_rule("domain", "*.Example.COM")
    assert rule.value == "example.com"
    assert rule.include_subdomains is True


def test_wildcard_conflicts_with_explicit_false():
    with pytest.raises(ValueError, match="conflicts"):
        normalize_rule("domain", "*.example.com", include_subdomains=False)


def test_include_subdomains_only_for_domain():
    with pytest.raises(ValidationError, match="only supported for type 'domain'"):
        ScopeTargetRule(type="ip", value="1.1.1.1", include_subdomains=True)

    rule = ScopeTargetRule(type="ip", value="1.1.1.1")
    assert rule.include_subdomains is False


@pytest.mark.parametrize(
    ("target_type", "raw", "expected"),
    [
        ("ip", " 203.0.113.5 ", "203.0.113.5"),
        ("ip", "2001:0db8:0000:0000:0000:0000:0000:0001", "2001:db8::1"),
        ("cidr", "10.0.0.0/8", "10.0.0.0/8"),
        ("cidr", "2001:db8::/32", "2001:db8::/32"),
        ("asn", "as13335", "AS13335"),
        ("asn", "64512", "AS64512"),
        ("email", "User.Name@Example.COM", "user.name@example.com"),
        ("url", "HTTP://Example.COM:80", "http://example.com/"),
        ("url", "https://Example.com:443/a/b?x=1#frag", "https://example.com/a/b?x=1"),
        ("url", "https://[2001:db8::1]:8443", "https://[2001:db8::1]:8443/"),
        ("url", "http://192.168.1.1:80/admin", "http://192.168.1.1/admin"),
    ],
)
def test_scalar_normalization(target_type, raw, expected):
    assert normalize_target_value(target_type, raw) == expected


def test_cidr_host_bits_error_suggests_network():
    with pytest.raises(ValueError, match="192.168.1.0/24"):
        normalize_target_value("cidr", "192.168.1.5/24")


@pytest.mark.parametrize(
    ("target_type", "raw"),
    [
        ("ip", "999.1.1.1"),
        ("ip", "example.com"),
        ("cidr", "10.0.0.0/99"),
        ("asn", "AS4294967296"),
        ("asn", "AS-1"),
        ("asn", "ASabc"),
        ("email", "a@@example.com"),
        ("email", ".user@example.com"),
        ("email", "us..er@example.com"),
        ("email", "user@"),
        ("url", "ftp://example.com"),
        ("url", "https://user:pass@example.com"),
        ("url", "https://example.com:99999"),
        ("url", "https:///no-host"),
    ],
)
def test_invalid_scalars_rejected(target_type, raw):
    with pytest.raises(ValueError):
        normalize_target_value(target_type, raw)


def test_domain_matching_requires_label_boundary():
    with_sub = normalize_rule("domain", "example.com", include_subdomains=True)
    without_sub = normalize_rule("domain", "example.com", include_subdomains=False)

    assert rule_matches(with_sub, "domain", "example.com")
    assert rule_matches(with_sub, "domain", "a.b.example.com")
    assert not rule_matches(with_sub, "domain", "badexample.com")
    assert not rule_matches(without_sub, "domain", "sub.example.com")


def test_domain_rule_matches_url_hostname():
    rule = normalize_rule("domain", "example.com")
    assert rule_matches(rule, "url", "https://sub.example.com/login")
    assert not rule_matches(rule, "url", "https://other.com/")


def test_ip_and_cidr_matching():
    net = normalize_rule("cidr", "10.0.0.0/8")
    ip = normalize_rule("ip", "10.1.2.3")

    assert rule_matches(net, "ip", "10.20.30.40")
    assert not rule_matches(net, "ip", "11.0.0.1")
    assert not rule_matches(net, "ip", "2001:db8::1")

    # Allowlist: CIDR target must be wholly inside allowed network.
    assert rule_matches(net, "cidr", "10.1.0.0/16")
    assert not rule_matches(net, "cidr", "0.0.0.0/0")

    # Exclusion: any overlap excludes; single excluded IP excludes covering CIDR.
    overlapping = normalize_rule("cidr", "10.1.0.0/16")
    assert rule_matches(overlapping, "cidr", "10.0.0.0/8", for_exclusion=True)
    assert rule_matches(ip, "cidr", "10.0.0.0/8", for_exclusion=True)
    assert not rule_matches(ip, "cidr", "10.0.0.0/8", for_exclusion=False)

    # URL with literal IP host.
    assert rule_matches(net, "url", "http://10.1.2.3:8080/")


def test_target_spec_normalizes():
    spec = TargetSpec(type=" DOMAIN ", value="Example.COM.")
    assert spec.type == "domain"
    assert spec.value == "example.com"
