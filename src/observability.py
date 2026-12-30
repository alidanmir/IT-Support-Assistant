import json
import logging
import time
import uuid

logger = logging.getLogger("it_support")

class RequestTrace:
    def __init__(self):
        self.request_id = str(uuid.uuid4())
        self.started = time.perf_counter()
        self.tools = []

    def record_tool(self, name, duration_ms=0):
        self.tools.append({"name": name, "duration_ms": round(duration_ms, 2)})

    def finish(self, route, **extra):
        record = {"request_id": self.request_id, "route": route, "tools": self.tools,
                  "latency_ms": round((time.perf_counter() - self.started) * 1000, 2), **extra}
        logger.info(json.dumps(record, separators=(",", ":")))
        return record
