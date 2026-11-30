import pytest
from app.tools.ssrf_guard import SSRFSecurityError, ensure_safe_url, is_ip_allowed, validate_url_safety


def test_private_ip_blocking():
    """Verify private and restricted IPv4 and IPv6 address detection."""
    assert not is_ip_allowed("127.0.0.1")
    assert not is_ip_allowed("10.0.0.1")
    assert not is_ip_allowed("192.168.1.1")
    assert not is_ip_allowed("172.16.0.1")
    assert not is_ip_allowed("169.254.169.254")
    assert not is_ip_allowed("::1")
    assert not is_ip_allowed("0.0.0.0")

    # Public IP should pass
    assert is_ip_allowed("8.8.8.8")
    assert is_ip_allowed("1.1.1.1")


def test_nat64_reported_address_allowed():
    """Verify the reported Manipal Hospitals NAT64 address is allowed (embeds public 13.203.36.213)."""
    # 64:ff9b::dcb:24d5 -> 13.203.36.213 (AWS ap-south-1 public IP)
    assert is_ip_allowed("64:ff9b::dcb:24d5")


def test_nat64_embedding_private_ipv4_blocked():
    """Verify NAT64 addresses embedding private IPv4 subnets are blocked."""
    # 10.0.0.1 -> 0a00:0001 (a00:1)
    assert not is_ip_allowed("64:ff9b::a00:1")
    assert not is_ip_allowed("64:ff9b::10.0.0.1")

    # 192.168.1.1 -> c0a8:0101 (c0a8:101)
    assert not is_ip_allowed("64:ff9b::c0a8:101")
    assert not is_ip_allowed("64:ff9b::192.168.1.1")

    # 172.16.0.1 -> ac10:0001 (ac10:1)
    assert not is_ip_allowed("64:ff9b::ac10:1")
    assert not is_ip_allowed("64:ff9b::172.16.0.1")


def test_nat64_embedding_localhost_blocked():
    """Verify NAT64 addresses embedding 127.0.0.1 loopback are blocked."""
    # 127.0.0.1 -> 7f00:0001 (7f00:1)
    assert not is_ip_allowed("64:ff9b::7f00:1")
    assert not is_ip_allowed("64:ff9b::127.0.0.1")


def test_nat64_embedding_link_local_and_metadata_blocked():
    """Verify NAT64 addresses embedding link-local or cloud metadata IPs are blocked."""
    # 169.254.169.254 -> a9fe:a9fe (AWS/GCP/Azure metadata)
    assert not is_ip_allowed("64:ff9b::a9fe:a9fe")
    assert not is_ip_allowed("64:ff9b::169.254.169.254")

    # 169.254.0.1 -> a9fe:0001 (a9fe:1)
    assert not is_ip_allowed("64:ff9b::a9fe:1")
    assert not is_ip_allowed("64:ff9b::169.254.0.1")


def test_normal_public_and_restricted_ipv6():
    """Verify standard public and restricted IPv6 addresses are properly classified."""
    # Public IPv6
    assert is_ip_allowed("2001:4860:4860::8888")  # Google DNS
    assert is_ip_allowed("2606:4700:4700::1111")  # Cloudflare DNS

    # Restricted IPv6
    assert not is_ip_allowed("::1")                  # Loopback
    assert not is_ip_allowed("fe80::1")              # Link-local
    assert not is_ip_allowed("fc00::1")              # Unique local (ULA)
    assert not is_ip_allowed("fd00::1")              # Unique local (ULA)
    assert not is_ip_allowed("ff02::1")              # Multicast
    assert not is_ip_allowed("::")                   # Unspecified
    assert not is_ip_allowed("2001:db8::1")          # Documentation prefix


def test_validate_url_safety_with_nat64():
    """Verify validate_url_safety correctly accepts public NAT64 and rejects restricted NAT64."""
    # Public NAT64 in URL
    is_safe, reason = validate_url_safety("http://[64:ff9b::dcb:24d5]/about")
    assert is_safe
    assert reason is None

    # Loopback NAT64 in URL
    is_safe, reason = validate_url_safety("http://[64:ff9b::7f00:1]/secret")
    assert not is_safe
    assert "restricted" in reason.lower()

    # Cloud metadata NAT64 in URL
    is_safe, reason = validate_url_safety("http://[64:ff9b::169.254.169.254]/latest/meta-data")
    assert not is_safe
    assert "restricted" in reason.lower()


def test_validate_url_safety_rejects_malicious_schemes():
    """Ensure non-http/https schemes are blocked."""
    is_safe, reason = validate_url_safety("ftp://example.com/resource")
    assert not is_safe
    assert "Unsupported scheme" in reason

    is_safe, reason = validate_url_safety("file:///etc/passwd")
    assert not is_safe
    assert "Unsupported scheme" in reason


def test_validate_url_safety_blocks_localhost():
    """Ensure localhost and loopback hostnames are rejected."""
    for host in ["http://localhost:8000/api", "http://127.0.0.1/admin", "http://[::1]/"]:
        is_safe, reason = validate_url_safety(host)
        assert not is_safe, f"Expected {host} to be blocked"

    with pytest.raises(SSRFSecurityError):
        ensure_safe_url("http://127.0.0.1:8000/secret")


def test_validate_url_safety_blocks_private_subnets():
    """Ensure direct private IP hostnames are rejected."""
    for host in ["http://10.0.0.5/page", "http://192.168.1.50/data", "http://172.20.0.1/"]:
        is_safe, reason = validate_url_safety(host)
        assert not is_safe, f"Expected {host} to be blocked"


def test_validate_url_safety_allows_public_domains():
    """Ensure well-formed public domain names are accepted without resolving if enforce_public_ip=False."""
    is_safe, reason = validate_url_safety("https://www.mayoclinic.org/about", enforce_public_ip=False)
    assert is_safe
    assert reason is None
