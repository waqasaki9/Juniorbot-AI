import chromadb, os
client = chromadb.PersistentClient(path="data/chroma")
print("Using path:", os.path.abspath("data/chroma"))
print("Collections:", [c.name for c in client.list_collections()])
