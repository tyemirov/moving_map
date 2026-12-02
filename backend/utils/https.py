import http.server
import os
import ssl

# Choose the handler (this is similar to using `python3 -m http.server`)
handler = http.server.SimpleHTTPRequestHandler

bind_address = os.environ.get("MOVING_MAP_BIND_ADDRESS", "127.0.0.1")
port = 8084
httpd = http.server.HTTPServer((bind_address, port), handler)

context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(certfile="cert.pem", keyfile="key.pem")
httpd.socket = context.wrap_socket(httpd.socket, server_side=True)

print(f"Serving on https://{bind_address}:{port}")
httpd.serve_forever()
