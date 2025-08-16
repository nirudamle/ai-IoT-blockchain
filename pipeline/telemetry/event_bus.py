import asyncio, json, threading
import websockets

class EventBus:
    def __init__(self, host, port):
        self.host, self.port = host, port
        self.clients = set()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        asyncio.set_event_loop(self.loop)
        server = websockets.serve(self._handler, self.host, self.port)
        self.loop.run_until_complete(server)
        self.loop.run_forever()

    async def _handler(self, ws):
        self.clients.add(ws)
        try:
            async for _ in ws: pass
        finally:
            self.clients.remove(ws)

    def emit(self, typ, payload):
        msg = json.dumps({"type": typ, "payload": payload})
        asyncio.run_coroutine_threadsafe(self._broadcast(msg), self.loop)

    async def _broadcast(self, msg):
        stale = []
        for c in self.clients:
            try:
                await c.send(msg)
            except:
                stale.append(c)
        for s in stale:
            self.clients.discard(s)
