import logging
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams
from app.core.config import settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = "resumes"
VECTOR_SIZE = 384  # sentence-transformers all-MiniLM-L6-v2 embedding dimension


def qdrant_search(client, collection_name: str, query_vector, limit: int = 10, query_filter=None, score_threshold: float = None):
    if hasattr(client, "search"):
        kwargs = {
            "collection_name": collection_name,
            "query_vector": query_vector,
            "limit": limit,
        }
        if query_filter is not None:
            kwargs["query_filter"] = query_filter
        if score_threshold is not None:
            kwargs["score_threshold"] = score_threshold
        return client.search(**kwargs)

    kwargs = {
        "collection_name": collection_name,
        "query": query_vector,
        "limit": limit,
    }
    if query_filter is not None:
        kwargs["query_filter"] = query_filter
    if score_threshold is not None:
        kwargs["score_threshold"] = score_threshold
    return client.query_points(**kwargs)


def get_qdrant_client() -> QdrantClient:
    return QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)


def init_qdrant_collection():
    try:
        client = get_qdrant_client()
        collections = [c.name for c in client.get_collections().collections]
        if COLLECTION_NAME not in collections:
            logger.info(f"Creating Qdrant collection '{COLLECTION_NAME}' with vector size {VECTOR_SIZE}...")
            client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE)
            )
            logger.info(f"Qdrant collection '{COLLECTION_NAME}' successfully created.")
        else:
            logger.info(f"Qdrant collection '{COLLECTION_NAME}' already exists.")
    except Exception as e:
        logger.warning(f"Qdrant collection initialization warning: {e}")
