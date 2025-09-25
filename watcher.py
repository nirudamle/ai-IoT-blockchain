from pymongo import MongoClient

client = MongoClient("mongodb://localhost:27017/")
db = client["iot_data"]
collection = db["encrypted"]

print("Watching real-time inserts...")

with collection.watch() as stream:
    for change in stream:
        print("New Change:", change)
