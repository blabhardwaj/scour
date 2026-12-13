import asyncio
from threading import Lock


class Broker:
    def __init__(self):
        self.lock = Lock()
        self.listeners = {}

    def subscribe(self, run_id):
        queue, loop = asyncio.Queue(), asyncio.get_running_loop()
        with self.lock:
            self.listeners.setdefault(run_id, set()).add((loop, queue))
        return queue

    def unsubscribe(self, run_id, queue):
        with self.lock:
            listeners = self.listeners.get(run_id, set())
            listeners.discard(next((item for item in listeners if item[1] is queue), None))
            if not listeners:
                self.listeners.pop(run_id, None)

    def publish(self, run_id, event):
        with self.lock:
            listeners = list(self.listeners.get(run_id, ()))
        for loop, queue in listeners:
            loop.call_soon_threadsafe(queue.put_nowait, event)
