import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from src.rag import IndexNotReady, LaborRAG

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Egyptian Labor Law RAG API")

# Enable CORS for Streamlit frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize RAG system
rag_system = LaborRAG(chunks_file="data/files/chunks.json", index_file="data/files/index.npz")


@app.post("/ask")
async def ask_question(request: dict):
    """
    Handle user queries about Egyptian Labor Law.

    Args:
        request: Dictionary containing the user's query

    Returns:
        Text response with the answer including citations and related questions
    """
    try:
        query = request.get("query")
        if not query:
            raise HTTPException(status_code=400, detail="Query is required")

        logger.info(f"Received query: {query}")

        # Run the complete RAG pipeline
        answer = rag_system.run_query(query)

        if not answer:
            raise HTTPException(status_code=404, detail="No answer generated")

        # Generate related questions
        related_questions = rag_system.generate_related_questions(query, answer)

        logger.info("Successfully processed query")

        return {"answer": answer, "related_questions": related_questions}

    except HTTPException:
        raise
    except IndexNotReady as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        logger.error(f"Error processing query: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "message": "Egyptian Labor Law RAG API is running",
        "index_ready": rag_system.ready,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
