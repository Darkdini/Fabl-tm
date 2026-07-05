# -*- coding: utf-8 -*-
"""Третий мир: Война Королей — сервер.

Запуск:  python3 server/main.py [порт]
Клиент:  http://localhost:8080 в любом браузере (телефон/ПК).
"""
import os, sys, threading, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db
import engine
from api import Api
from httpws import Server

CLIENT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "client")


class Hub:
    """Реестр подключённых клиентов, пуш событий онлайн-игрокам."""
    def __init__(self):
        self._clients = {}     # user_id -> set(WSClient)
        self._lock = threading.Lock()

    def register(self, client):
        with self._lock:
            self._clients.setdefault(client.user_id, set()).add(client)

    def unregister(self, client):
        if client.user_id is None:
            return
        with self._lock:
            s = self._clients.get(client.user_id)
            if s:
                s.discard(client)
                if not s:
                    del self._clients[client.user_id]

    def notify(self, uid, msg):
        with self._lock:
            targets = list(self._clients.get(uid, ()))
        for c in targets:
            c.send({"push": msg})

    def broadcast_users(self, uids, msg):
        for uid in uids:
            self.notify(uid, msg)

    def broadcast_all(self, msg):
        with self._lock:
            targets = [c for s in self._clients.values() for c in s]
        for c in targets:
            c.send({"push": msg})

    def online_ids(self):
        with self._lock:
            return list(self._clients.keys())


def make_ws_handler(hub, api):
    def handler(client):
        try:
            while client.alive:
                msg = client.recv_message()
                if msg is None:
                    break
                if not isinstance(msg, dict):
                    continue
                resp = api.handle(client, msg)
                resp["seq"] = msg.get("seq")
                client.send(resp)
        finally:
            hub.unregister(client)
    return handler


def tick_loop(hub):
    while True:
        try:
            engine.tick(hub.notify)
        except Exception:
            traceback.print_exc()
        time.sleep(1.0)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    db.init()
    engine.ensure_world()
    hub = Hub()
    api = Api(hub)
    threading.Thread(target=tick_loop, args=(hub,), daemon=True).start()
    print("=" * 52)
    print("  ТРЕТИЙ МИР: ВОЙНА КОРОЛЕЙ — сервер запущен")
    print(f"  Откройте в браузере:  http://localhost:{port}")
    print("  (в Termux: там же на телефоне, Ctrl+C — выход)")
    print("=" * 52)
    Server("0.0.0.0", port, CLIENT_DIR, make_ws_handler(hub, api)).serve_forever()


if __name__ == "__main__":
    main()
