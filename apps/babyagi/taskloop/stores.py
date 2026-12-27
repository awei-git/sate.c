"""Where results and tasks are kept: Chroma, or one of upstream's extensions, and the list."""
from __future__ import annotations

import logging
import os
from collections import deque

import chromadb
from chromadb.api.types import EmbeddingFunction
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction

from .settings import OFF, RED, YELLOW, Settings, can_import


class LlamaEmbedding(EmbeddingFunction):
    def __init__(self, embedder):
        self.embedder = embedder

    def __call__(self, texts):
        return [self.embedder.embed(t) for t in texts]


class ChromaResults:
    """The results of finished tasks, in ./chroma."""

    def __init__(self, settings: Settings, embedder=None):
        logging.getLogger("chromadb").setLevel(logging.ERROR)
        self.settings, self.embedder = settings, embedder
        client = chromadb.PersistentClient(settings=chromadb.config.Settings(persist_directory="chroma"))
        self.collection = client.get_or_create_collection(
            name=settings.store, metadata={"hnsw:space": "cosine"},
            embedding_function=LlamaEmbedding(embedder) if settings.llama else OpenAIEmbeddingFunction(api_key=settings.key))

    def add(self, task: dict, result: str, result_id: str, **more):
        if self.settings.human:
            return
        there = self.collection.get(ids=[result_id], include=[])["ids"]
        (self.collection.update if there else self.collection.add)(
            ids=result_id, embeddings=self.embedder.embed(result) if self.settings.llama else None, documents=result,
            metadatas={"task": task["task_name"], "result": result, **more})

    def query(self, query: str, top_results_num: int, **where) -> list:
        count = len(self.collection.get(where=where, include=[])["ids"]) if where else self.collection.count()
        if count == 0:
            return []
        found = self.collection.query(query_texts=query, n_results=min(top_results_num, count), include=["metadatas"],
                                      **({"where": where} if where else {}))
        return [item["task"] for item in found["metadatas"][0]]


def results(s: Settings, embedder=None):
    """The first of Weaviate, Pinecone and Chroma that is asked for and can be imported."""
    llama_path = os.getenv("LLAMA_MODEL_PATH", "models/llama-13B/ggml-model.bin")
    url, embedded = os.getenv("WEAVIATE_URL", ""), os.getenv("WEAVIATE_USE_EMBEDDED", "False").lower() == "true"
    if (url or embedded) and can_import("extensions.weaviate_storage"):
        from extensions.weaviate_storage import WeaviateResultsStorage
        print(f"\nUsing results storage: {YELLOW}Weaviate{OFF}")
        return WeaviateResultsStorage(s.key, url, os.getenv("WEAVIATE_API_KEY", ""), embedded, s.model, llama_path, s.store,
                                      s.objective)
    key = os.getenv("PINECONE_API_KEY", "")
    if key and can_import("extensions.pinecone_storage"):
        environment = os.getenv("PINECONE_ENVIRONMENT", "")
        assert environment, f"{RED}PINECONE_ENVIRONMENT environment variable is missing from .env{OFF}"
        from extensions.pinecone_storage import PineconeResultsStorage
        print(f"\nUsing results storage: {YELLOW}Pinecone{OFF}")
        return PineconeResultsStorage(s.key, key, environment, s.model, llama_path, s.store, s.objective)
    print(f"\nUsing results storage: {YELLOW}Chroma (Default){OFF}")
    return ChromaResults(s, embedder)


class TaskList:
    """The tasks that wait, for one instance of BabyAGI."""

    def __init__(self):
        self.tasks, self.task_id_counter = deque(), 0

    def append(self, task: dict):
        self.tasks.append(task)

    def replace(self, tasks: list):
        self.tasks = deque(tasks)

    def popleft(self) -> dict:
        return self.tasks.popleft()

    def is_empty(self) -> bool:
        return not self.tasks

    def next_task_id(self) -> int:
        self.task_id_counter += 1
        return self.task_id_counter

    def get_task_names(self) -> list:
        return [t["task_name"] for t in self.tasks]

    def dump(self) -> dict:
        return {"waiting": list(self.tasks), "last_id": self.task_id_counter}

    def load(self, kept: dict):
        self.tasks, self.task_id_counter = deque(kept["waiting"]), kept["last_id"]


def tasks(s: Settings):
    if s.mode in ("l", "local") and can_import("extensions.ray_tasks"):
        from extensions.ray_tasks import CooperativeTaskListStorage
        shared = CooperativeTaskListStorage(s.objective)
        shared.dump = lambda: None                   # it is kept where it is shared
        print(f"\nReplacing tasks storage: {YELLOW}Ray{OFF}")
        return shared
    return TaskList()
