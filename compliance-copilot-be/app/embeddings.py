from functools import lru_cache

from .config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, OPENAI_API_KEY, OPENAI_TIMEOUT_SECONDS


class OpenAIEmbeddingProvider:
    def __init__(self) -> None:
        if not OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY là bắt buộc để dùng OpenAI embeddings.")
        from langchain_openai import OpenAIEmbeddings

        self.client = OpenAIEmbeddings(
            model=EMBEDDING_MODEL,
            dimensions=EMBEDDING_DIMENSIONS,
            api_key=OPENAI_API_KEY,
            timeout=OPENAI_TIMEOUT_SECONDS,
            max_retries=2,
        )

    def documents(self, texts: list[str]) -> list[list[float]]:
        return self.client.embed_documents(texts)

    def query(self, text: str) -> list[float]:
        return self.client.embed_query(text)


@lru_cache
def get_embeddings() -> OpenAIEmbeddingProvider:
    return OpenAIEmbeddingProvider()
