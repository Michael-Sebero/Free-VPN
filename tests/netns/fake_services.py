#!/usr/bin/env python3
"""Stand-in services for tests/netns-firewall-test.

  fake_services.py gateway I2P_PORT   Tor TransPort (reports the original destination it
                                      was given, as Tor sees it), Tor DNSPort (answers every
                                      name with 10.192.0.7, a Tor virtual address), I2P
                                      console, I2P proxy, SSH, WireGuard port, I2P peer port
  fake_services.py internet           the router and "the internet": every service answers
                                      DIRECT, and DNS answers 6.6.6.6, so any of them
                                      replying to a client means traffic leaked around Tor
"""
import socket
import struct
import sys
import threading
import time

SO_ORIGINAL_DST = 80


def serve_tcp(addr, port, handler):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((addr, port))
    s.listen(64)

    def loop():
        while True:
            conn, _ = s.accept()
            threading.Thread(target=handler, args=(conn,), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()


def serve_udp(addr, port, responder):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind((addr, port))

    def loop():
        while True:
            data, peer = s.recvfrom(4096)
            answer = responder(data)
            if answer is not None:
                s.sendto(answer, peer)

    threading.Thread(target=loop, daemon=True).start()


def reply_after_read(conn, text):
    # Wait for the client's first bytes, so a refused BitTorrent handshake never gets an answer
    conn.settimeout(2)
    try:
        conn.recv(4096)
    except OSError:
        pass
    try:
        conn.sendall(text.encode() + b"\n")
    except OSError:
        pass
    conn.close()


def fixed(text):
    return lambda conn: reply_after_read(conn, text)


def tor_transport(conn):
    raw = conn.getsockopt(socket.SOL_IP, SO_ORIGINAL_DST, 16)
    port, ip = struct.unpack("!2xH4s8x", raw)
    reply_after_read(conn, "TOR %s:%d" % (socket.inet_ntoa(ip), port))


def dns_answer(ip):
    def respond(query):
        i = 12
        while query[i] != 0:
            i += query[i] + 1
        question = query[12:i + 5]
        header = query[:2] + b"\x81\x80" + struct.pack("!HHHH", 1, 1, 0, 0)
        answer = b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + socket.inet_aton(ip)
        return header + question + answer
    return respond


def main():
    role = sys.argv[1]
    if role == "gateway":
        i2p_port = int(sys.argv[2])
        for addr in ("127.0.0.1", "10.66.66.1"):
            serve_tcp(addr, 9040, tor_transport)
            serve_udp(addr, 5353, dns_answer("10.192.0.7"))
            serve_tcp(addr, 7657, fixed("CONSOLE"))
        serve_tcp("10.66.66.1", 4444, fixed("I2PPROXY"))
        serve_tcp("10.66.66.1", 7656, fixed("SAM"))
        serve_tcp("0.0.0.0", 22, fixed("SSH"))
        serve_tcp("10.66.66.1", 9150, fixed("SOCKS"))
        serve_udp("0.0.0.0", 51820, lambda d: b"WG")
        serve_tcp("0.0.0.0", i2p_port, fixed("I2PPEER"))
    elif role == "internet":
        for addr in ("1.1.1.1", "9.9.9.9", "192.168.50.1"):
            for port in (80, 443, 6881):
                serve_tcp(addr, port, fixed("DIRECT"))
            serve_udp(addr, 53, dns_answer("6.6.6.6"))
            serve_udp(addr, 443, lambda d: b"DIRECT")
    else:
        sys.exit("role must be gateway or internet")
    print("ready", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
