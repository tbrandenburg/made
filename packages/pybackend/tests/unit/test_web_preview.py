from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web_preview import PreviewMiddleware, preview_url


class LocalServer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Set-Cookie", "upstream=secret")
        self.end_headers()
        self.wfile.write(
            f"{self.path}|{self.headers.get('Cookie')}|"
            f"{self.headers.get('Authorization')}".encode()
        )

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(201)
        self.end_headers()
        self.wfile.write(data)


def test_preview_isolated_http_proxy(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), LocalServer)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_port
    monkeypatch.setenv("MADE_PREVIEW_DOMAIN", "preview.example.net")
    monkeypatch.setenv("MADE_PREVIEW_PORTS", str(port))
    app = FastAPI()

    @app.get("/api/private")
    def private():
        return {"private": True}

    @app.get("/open")
    async def open_preview():
        return {"url": await preview_url(port)}

    app.add_middleware(PreviewMiddleware)
    try:
        with TestClient(app) as client:
            assert client.get("/open").json() == {
                "url": f"https://{port}.preview.example.net/"
            }
            host = f"{port}.preview.example.net"
            response = client.get(
                "/api/private?x=1",
                headers={
                    "host": host,
                    "cookie": "gateway=secret",
                    "authorization": "Bearer secret",
                },
            )
            assert response.text == "/api/private?x=1|None|None"
            assert response.status_code == 200
            assert "set-cookie" not in response.headers
            posted = client.post(
                "/submit", headers={"host": host}, content=b"payload"
            )
            assert posted.status_code == 201
            assert posted.content == b"payload"
            denied = client.get(
                "/api/private", headers={"host": "3000.preview.example.net"}
            )
            assert denied.status_code == 403
            assert "private" not in denied.text
            assert client.get("/api/private").json() == {"private": True}
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
