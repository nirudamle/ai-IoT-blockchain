import json, time

class AuditLogger:
    def log(self, typ, data):
        print(json.dumps({"ts": int(time.time()), "type": typ, "data": data}))
