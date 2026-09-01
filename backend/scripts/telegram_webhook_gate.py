"""Phase 36 临时 Telegram webhook 最小门面。

只供一次性验收：cloudflared 只能指向本服务，而本服务只转发精确 webhook
POST。它不会代理工作台、health 或 docs，也不会记录请求正文、Secret 或 URL。
"""

from __future__ import annotations

import argparse
import http.client
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PATH = "/api/v1/telegram/webhook"
MAX_BODY_BYTES = 262_144
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


class WebhookGate(BaseHTTPRequestHandler):
    backend_port: int

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        logging.info("telegram gate status=%s", args[1] if len(args) > 1 else "unknown")

    def do_POST(self) -> None:  # noqa: N802
        if self.path != PATH:
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            size = -1
        if size < 0 or size > MAX_BODY_BYTES:
            self.send_error(413)
            return
        body = self.rfile.read(size)
        headers = {"Content-Type": self.headers.get("Content-Type", "application/json")}
        secret = self.headers.get(SECRET_HEADER)
        if secret:
            headers[SECRET_HEADER] = secret
        connection = http.client.HTTPConnection("127.0.0.1", self.backend_port, timeout=15)
        try:
            connection.request("POST", PATH, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read(MAX_BODY_BYTES)
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except OSError:
            self.send_error(502)
        finally:
            connection.close()

    def do_GET(self) -> None:  # noqa: N802
        self.send_error(405)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--backend-port", type=int, required=True)
    args = parser.parse_args()
    WebhookGate.backend_port = args.backend_port
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ThreadingHTTPServer(("127.0.0.1", args.port), WebhookGate).serve_forever()


if __name__ == "__main__":
    main()
