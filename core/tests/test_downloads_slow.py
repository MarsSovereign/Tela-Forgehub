"""A connection that crawls is made anew and goes on where it was."""
import http.server
import threading
import time

from forgehub_core import downloads as D


def test_a_crawling_connection_is_made_anew(tmp_path, monkeypatch):
    data, asked = bytes(range(256)) * 2048, []                              # 512 KB

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            a, b = map(int, self.headers["Range"][6:].split("-"))
            part = data[a:b + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(data)}")
            self.send_header("Content-Length", str(len(part)))
            self.end_headers()
            if len(part) > 1:
                asked.append(a)
            try:
                if len(asked) == 1:                                        # the first one crawls
                    self.wfile.write(part[:1 << 16])
                    for i in range(1 << 16, len(part), 1 << 16):
                        time.sleep(.4)
                        self.wfile.write(part[i:i + (1 << 16)])
                else:
                    self.wfile.write(part)
            except OSError:
                pass

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(D, "WAIT", .3)
    monkeypatch.setattr(D, "SLOW", 1 << 20)
    began = time.time()
    D.fetch(f"http://127.0.0.1:{s.server_port}/f", tmp_path / "f")
    s.shutdown()
    assert (tmp_path / "f").read_bytes() == data and len(asked) == 2 and asked[1] > 0 and time.time() - began < 2.5
