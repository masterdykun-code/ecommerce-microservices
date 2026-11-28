"""Loopback SMTP sink for integration tests; captures actual SMTP deliveries."""
import email.policy
from email.parser import BytesParser
import json
import re
import socketserver
import threading


class MailServer:
    def __init__(self, path, require_code=True):
        self.path, self.messages, self.lock = path, {}, threading.Lock()
        self.deliveries,self.require_code=[],require_code
        outer = self
        class Handler(socketserver.StreamRequestHandler):
            def reply(self, value):
                self.wfile.write(value+b"\r\n"); self.wfile.flush()
            def handle(self):
                self.reply(b"220 test SMTP ready")
                while line := self.rfile.readline(8192):
                    verb = line.split(b" ",1)[0].strip().upper()
                    if verb in (b"EHLO", b"HELO"):
                        self.reply(b"250 localhost")
                    elif verb in (b"MAIL", b"RCPT", b"RSET", b"NOOP"):
                        self.reply(b"250 OK")
                    elif verb == b"DATA":
                        self.reply(b"354 End with dot")
                        data = bytearray()
                        while chunk := self.rfile.readline(8192):
                            if chunk == b".\r\n": break
                            data.extend(chunk[1:] if chunk.startswith(b"..") else chunk)
                        message = BytesParser(policy=email.policy.default).parsebytes(bytes(data))
                        body = message.get_body(preferencelist=("plain",)) if message.is_multipart() else message
                        match = re.search(r"\b([0-9]{6})\b", body.get_content()) if body else None
                        address = str(message['To']).strip()
                        if not match and outer.require_code:
                            self.reply(b"550 Missing code"); continue
                        with outer.lock:
                            outer.deliveries.append(message)
                            if match:outer.messages.setdefault(address, []).append(match[1])
                            with path.open('a', encoding='utf-8') as output:
                                output.write(json.dumps({'email':address,'code':match[1]} if match else {'email':address,'subject':str(message['Subject'])})+'\n')
                        self.reply(b"250 Message accepted")
                    elif verb == b"QUIT":
                        self.reply(b"221 Bye"); break
                    else:
                        self.reply(b"502 Command not implemented")
        self.server = socketserver.ThreadingTCPServer(('127.0.0.1',0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=5)
