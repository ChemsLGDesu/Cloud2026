import argparse
import random
import select
import socket
import threading
import time

class ProxyRedMala:
    def __init__(self, host="127.0.0.1", port=8899, latencia_ms=2000, perdida=0.30):
        self.host = host
        self.port = port
        self.latencia_s = latencia_ms / 1000.0
        self.perdida = perdida
        self._stop = threading.Event()
        self._srv = None

    def _tunnel(self, client_sock, remote_sock, inicio_conn):
        sockets = [client_sock, remote_sock]
        try:
            while not self._stop.is_set():
                r, _, _ = select.select(sockets, [], [], 0.5)
                if not r:
                    continue
                for s in r:
                    data = s.recv(8192)
                    if not data:
                        return
                    # Los cortes caen al azar en los primeros 6 s de cada conexión NUEVA
                    if (time.time() - inicio_conn) < 6.0 and random.random() < self.perdida:
                        return
                    time.sleep(self.latencia_s / 2.0)
                    destino = remote_sock if s is client_sock else client_sock
                    destino.sendall(data)
        except Exception:
            pass
        finally:
            try: client_sock.close()
            except Exception: pass
            try: remote_sock.close()
            except Exception: pass

    def _handle_client(self, client_sock):
        inicio_conn = time.time()
        try:
            req = client_sock.recv(4096)
            if not req:
                client_sock.close()
                return
            first_line = req.split(b"\r\n", 1)[0].decode("latin1")
            parts = first_line.split()
            if len(parts) < 2:
                client_sock.close()
                return
            method, target = parts[0], parts[1]
            if method.upper() == "CONNECT":
                host, port_s = target.split(":")
                port = int(port_s)
                if random.random() < self.perdida:
                    time.sleep(self.latencia_s)
                    client_sock.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                    client_sock.close()
                    return
                time.sleep(self.latencia_s)
                remote_sock = socket.create_connection((host, port), timeout=10)
                client_sock.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                self._tunnel(client_sock, remote_sock, inicio_conn)
            else:
                client_sock.close()
        except Exception:
            try: client_sock.close()
            except Exception: pass

    def start(self):
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind((self.host, self.port))
        self._srv.listen(128)
        self._srv.settimeout(0.5)
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _accept_loop(self):
        while not self._stop.is_set():
            try:
                c, _ = self._srv.accept()
                threading.Thread(target=self._handle_client, args=(c,), daemon=True).start()
            except socket.timeout:
                continue
            except Exception:
                break

    def stop(self):
        self._stop.set()
        if self._srv:
            try: self._srv.close()
            except Exception: pass

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--latencia", type=int, default=2000)
    p.add_argument("--perdida", type=float, default=0.3)
    p.add_argument("--puerto", type=int, default=8899)
    args = p.parse_args()
    proxy = ProxyRedMala(port=args.puerto, latencia_ms=args.latencia, perdida=args.perdida)
    proxy.start()
    print(f"Proxy red_mala activo en 127.0.0.1:{args.puerto} (latencia={args.latencia} ms, perdida={args.perdida*100:.0f}%)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        proxy.stop()
