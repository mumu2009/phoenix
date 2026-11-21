#!/usr/bin/env python3
"""Serve the phoenix tree over HTTP for RDK X5 network boot.
Usage: python tools/rdk_netboot_serve.py [port=8090]
"""
import http.server
import socketserver
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
HANDLER = http.server.SimpleHTTPRequestHandler


class QuietHandler(HANDLER):
    def log_message(self, fmt, *args):  # keep the log tiny
        pass


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


with Server(("0.0.0.0", PORT), QuietHandler) as httpd:
    print(f"RDK netboot server on 0.0.0.0:{PORT}", flush=True)
    httpd.serve_forever()
