import ipaddress
import socket
from typing import Optional, Tuple
from urllib.parse import urlparse

# Well-known NAT64 prefix defined in RFC 6052
NAT64_WELL_KNOWN_PREFIX = ipaddress.IPv6Network("64:ff9b::/96")

# Cloud metadata IP (AWS, GCP, Azure, OpenStack)
CLOUD_METADATA_IP = "169.254.169.254"


class SSRFSecurityError(Exception):
    """Raised when an outbound URL violates SSRF safety policies."""
    pass


def _is_valid_public_ipv4(v4: ipaddress.IPv4Address) -> bool:
    """
    Check if an IPv4 address is globally routable and public,
    rejecting private, loopback, link-local, multicast, reserved,
    unspecified, or cloud metadata IP addresses.
    """
    if (
        not v4.is_global
        or v4.is_private
        or v4.is_loopback
        or v4.is_link_local
        or v4.is_multicast
        or v4.is_reserved
        or v4.is_unspecified
        or str(v4) == CLOUD_METADATA_IP
    ):
        return False
    return True


def is_ip_allowed(ip_str: str) -> bool:
    """
    Check if an IP address is publicly routable and not in private,
    loopback, link-local, multicast, or reserved ranges.

    Supports RFC 6052 IPv6 NAT64 well-known prefix (64:ff9b::/96) by extracting
    its embedded IPv4 address and validating it against public IPv4 security rules.
    Also handles IPv4-mapped IPv6 addresses (::ffff:0:0/96).
    """
    try:
        ip = ipaddress.ip_address(ip_str)

        # 1. Standard IPv4 Address
        if ip.version == 4:
            return _is_valid_public_ipv4(ip)

        # 2. IPv6 with RFC 6052 NAT64 Well-Known Prefix (64:ff9b::/96)
        # In this prefix, bits 96..127 (last 4 bytes) contain the embedded IPv4 address.
        if ip in NAT64_WELL_KNOWN_PREFIX:
            embedded_v4 = ipaddress.IPv4Address(ip.packed[-4:])
            return _is_valid_public_ipv4(embedded_v4)

        # 3. IPv4-Mapped IPv6 Address (e.g. ::ffff:192.0.2.1)
        if getattr(ip, "ipv4_mapped", None):
            return _is_valid_public_ipv4(ip.ipv4_mapped)

        # 4. Standard IPv6 Address: block private, loopback, link-local, multicast, reserved
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False

        return True
    except ValueError:
        return False


def validate_url_safety(url: str, enforce_public_ip: bool = True) -> Tuple[bool, Optional[str]]:
    """
    Validates that a URL is safe to fetch:
    1. Scheme must be http or https.
    2. Hostname must be present and not localhost or internal.
    3. Resolved IP addresses must not be in private/restricted ranges.

    Returns (is_safe, error_reason).
    """
    if not url or not isinstance(url, str):
        return False, "URL must be a non-empty string"

    url_clean = url.strip()
    try:
        parsed = urlparse(url_clean)
    except Exception as e:
        return False, f"Failed to parse URL: {e}"

    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        return False, f"Unsupported scheme '{scheme}'. Only http and https are permitted."

    hostname = parsed.hostname
    if not hostname:
        return False, "URL does not contain a valid hostname"

    hostname_lower = hostname.lower()

    # Block obvious local names
    if hostname_lower in ("localhost", "localhost.localdomain", "127.0.0.1", "::1"):
        return False, f"Access to localhost/loopback '{hostname}' is blocked."

    # Check for direct IP address in hostname
    try:
        ip = ipaddress.ip_address(hostname_lower)
        if enforce_public_ip and not is_ip_allowed(str(ip)):
            return False, f"IP address '{hostname}' is in a private or restricted address range."
        return True, None
    except ValueError:
        # Hostname is a domain name, resolve it
        pass

    if not enforce_public_ip:
        return True, None

    # DNS resolution check
    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        for _, _, _, _, sockaddr in addr_info:
            ip_str = sockaddr[0]
            if not is_ip_allowed(ip_str):
                return False, f"Hostname '{hostname}' resolves to restricted IP '{ip_str}'."
    except socket.gaierror as e:
        return False, f"DNS resolution failed for '{hostname}': {e}"
    except Exception as e:
        return False, f"Error validating hostname '{hostname}': {e}"

    return True, None


def ensure_safe_url(url: str, enforce_public_ip: bool = True) -> str:
    """Raises SSRFSecurityError if URL fails validation, else returns cleaned URL."""
    is_safe, reason = validate_url_safety(url, enforce_public_ip=enforce_public_ip)
    if not is_safe:
        raise SSRFSecurityError(f"SSRF Protection blocked URL: {reason}")
    return url.strip()
