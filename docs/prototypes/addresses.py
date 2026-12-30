"""Prototype of the address rules in SECURITY.md section 2.3."""
import ipaddress as ip
NAT64, SIXTO4 = ip.ip_network('64:ff9b::/96'), ip.ip_network('2002::/16')
def inner(a):
    if a.version == 6:
        if a.ipv4_mapped: return a.ipv4_mapped
        if a in NAT64: return ip.IPv4Address(int(a) & 0xffffffff)
        if a.sixtofour: return a.sixtofour
        if a.teredo: return a.teredo[1]
    return a
def allowed(text, listed=()):
    a = inner(ip.ip_address(text)); listed = [ip.ip_address(x) for x in listed]
    if a.is_link_local or a.is_multicast or a.is_unspecified or (a.is_reserved and not a.is_loopback) or str(a) == '255.255.255.255': return 'never'
    if a in listed: return 'yes, listed'
    return 'yes, public' if a.is_global else 'no, not listed'
if __name__ == '__main__':
    for t in ('93.184.216.34', '2606:2800:220:1::1', '10.0.0.5', '10.0.0.6', '127.0.0.1', '::1', '100.64.0.1', '169.254.169.254', 'fe80::1', '0.0.0.0', '::', '224.0.0.1', '240.0.0.1', '255.255.255.255', '192.0.2.1', 'fd00::1',
              '::ffff:10.0.0.6', '::ffff:169.254.169.254', '64:ff9b::a9fe:a9fe', '64:ff9b::5db8:d822', '2002:7f00:1::'):
        print(t.ljust(26), allowed(t, listed=['10.0.0.5']), '| Python is_global:', ip.ip_address(t).is_global)
