from pymongo import MongoClient, ASCENDING
from datetime import datetime

class OffchainStore:
    def __init__(self, cfg):
        self.client = MongoClient(cfg["uri"])
        self.db = self.client[cfg["db"]]
        c = cfg["collections"]
        self.col_events = self.db[c["events"]]
        self.col_batches = self.db[c["batches"]]
        self.col_proofs = self.db[c["proofs"]]
        self._ensure_indexes()

    def _ensure_indexes(self):
        self.col_events.create_index([("ts", ASCENDING)])
        self.col_events.create_index([("batched", ASCENDING)])
        self.col_events.create_index([("event_hash", ASCENDING)], unique=True)
        self.col_batches.create_index([("root_hash", ASCENDING)], unique=True)
        self.col_proofs.create_index([("event_id", ASCENDING)])

    def save_events(self, docs):
        for d in docs:
            d.setdefault("batched", False)
            d.setdefault("created_at", datetime.utcnow())
        res = self.col_events.insert_many(docs)
        return res.inserted_ids

    def get_pending_for_batch(self, limit=200, max_seconds=15):
        # simple FIFO by ts & created_at
        cur = self.col_events.find({"batched": False}).sort([("ts", 1), ("created_at", 1)]).limit(limit)
        return list(cur)

    def save_batch(self, meta):
        meta["committed_at"] = datetime.utcnow()
        return self.col_batches.insert_one(meta).inserted_id

    def save_proof(self, event_id, siblings):
        self.col_proofs.insert_one({
            "event_id": event_id,
            "siblings": [s.hex() for s in siblings],
            "index": 0  # simple placeholder; not needed for demo
        })

    def mark_batched(self, ids, batch_id):
        self.col_events.update_many(
            {"_id": {"$in": ids}},
            {"$set": {"batched": True, "batch_id": batch_id}}
        )

    def pending_count(self):
        return self.col_events.count_documents({"batched": False})
