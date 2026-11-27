#!/usr/bin/env python3
"""Network probe for tests/netns-firewall-test. Prints one line:

  probe.py tcp HOST PORT [--src ADDR] [--bittorrent]
      reply <text> | refused | reset | eperm | unreachable | timeout | closed
  probe.py udp HOST PORT [--src ADDR]
      reply <text> | refused | eperm | unreachable | timeout
  probe.py dns SERVER NAME
      A <address> | refused | eperm | unreachable | timeout
"""
import errno
import random
import socket
import struct
import sys

BITTORRENT = b"\x13BitTorrent protocol" + b"\x00" * 8 + b"\x11" * 20 + b"\x22" * 20


def classify(exc):
    if isinstance(exc, socket.timeout):
        return "timeout"
    if isinstance(exc, ConnectionRefusedError):
        return "refused"
    if isinstance(exc, ConnectionResetError):
        return "reset"
    if isinstance(exc, PermissionError):
        return "eperm"
    if getattr(exc, "errno", None) in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EACCES):
        return "unreachable"
    return "error %s" % exc


def tcp(host, port, src=None, bittorrent=False):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(4)
    try:
        if src:
            s.bind((src, 0))
        s.connect((host, port))
        s.sendall(BITTORRENT if bittorrent else b"hello\n")
        data = s.recv(200)
        return "reply " + data.decode().strip() if data else "closed"
    except OSError as e:
        return classify(e)
    finally:
        s.close()


def udp(host, port, src=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(3)
    try:
        if src:
            s.bind((src, 0))
        s.connect((host, port))
        s.send(b"x")
        return "reply " + s.recv(200).decode().strip()
    except OSError as e:
        return classify(e)
    finally:
        s.close()


def dns(server, name):
    qid = random.randint(0, 65535)
    q = struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0)
    for label in name.rstrip(".").split("."):
        q += bytes([len(label)]) + label.encode()
    q += b"\x00" + struct.pack("!HH", 1, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(3)
    try:
        s.connect((server, 53))
        s.send(q)
        r = s.recv(512)
        return "A " + socket.inet_ntoa(r[-4:])
    except OSError as e:
        return classify(e)
    finally:
        s.close()


def main():
    a = sys.argv[1:]
    if a[0] == "tcp":
        src = a[a.index("--src") + 1] if "--src" in a else None
        print(tcp(a[1], int(a[2]), src, "--bittorrent" in a))
    elif a[0] == "udp":
        src = a[a.index("--src") + 1] if "--src" in a else None
        print(udp(a[1], int(a[2]), src))
    elif a[0] == "dns":
        print(dns(a[1], a[2]))


if __name__ == "__main__":
    main()
