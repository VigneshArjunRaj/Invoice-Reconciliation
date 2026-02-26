# main.py - Basic FastAPI Server with SQLite and User Management
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
import sqlite3
import secrets
from datetime import datetime
import logging
import os
import aiofiles
from pathlib import Path
from fastapi import UploadFile, Form
import secrets
from data_model.queries import *
from agents.ocr_ingestion_agent import process_openai_ocr
from agents.PO_matching_agent import OptimizedInvoicePOGRAgent
from fastapi.responses import StreamingResponse
from langchain.schema import HumanMessage, SystemMessage
from configuration import Config
import json

from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.docstore.document import Document

# Add these models after the existing Pydantic Models section
open_ai_model = Config().openai_ocr_model
# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# for vector search

# Cache vector stores based on content hash
_vector_store_cache: Dict[str, any] = {}

# FastAPI App
app = FastAPI(title="Document Processing API - Step 1", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Helper function to ensure directory exists
async def ensure_directory_exists(directory_path: str):
    """Create directory if it doesn't exist"""
    Path(directory_path).mkdir(parents=True, exist_ok=True)

# Helper function to generate random filename
def generate_random_filename(original_filename: str, extension: str = ".md") -> str:
    """Generate random filename while preserving original name info"""
    # Extract original name without extension
    name_without_ext = Path(original_filename).stem
    # Generate random suffix
    random_suffix = secrets.token_hex(8)
    return f"{name_without_ext}_{random_suffix}{extension}"



#Helper function to get context from DB
def get_context_from_db(user_id: int, doc_id: str = None, context_id: int = None) -> str:
    """
    Retrieve OCR text context from database
    
    Args:
        user_id: User ID for security/filtering
        doc_id: Optional specific document ID
        context_id: Optional specific context ID
    
    Returns:
        Combined OCR text context
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        if context_id:
            # Get specific context by context_id
            cursor.execute("""
                SELECT ocr_text, doc_id
                FROM contexts 
                WHERE context_id = ? AND user_id = ?
            """, (context_id, user_id))
            
            result = cursor.fetchone()
            if not result:
                raise HTTPException(status_code=404, detail="Context not found")
            
            return result["ocr_text"] or ""
            
        elif doc_id:
            # Get context for specific document
            cursor.execute("""
                SELECT ocr_text
                FROM contexts 
                WHERE doc_id = ? AND user_id = ?
            """, (doc_id, user_id))
            
            result = cursor.fetchone()
            if not result:
                raise HTTPException(status_code=404, detail="Document context not found")
            
            return result["ocr_text"] or ""
            
        else:
            # Get all contexts for user (combine all documents)
            cursor.execute("""
                SELECT c.ocr_text, d.file_name
                FROM contexts c
                JOIN documents d ON c.doc_id = d.doc_id
                WHERE c.user_id = ? AND c.ocr_text IS NOT NULL
                ORDER BY c.last_updated DESC
            """, (user_id,))
            
            results = cursor.fetchall()
            if not results:
                raise HTTPException(status_code=404, detail="No contexts found for user")
            
            # Combine all OCR texts with document separation
            combined_context = ""
            for result in results:
                if result["ocr_text"]:
                    combined_context += f"\n--- Document: {result['file_name']} ---\n"
                    combined_context += result["ocr_text"] + "\n"
            
            return combined_context.strip()
            
    except sqlite3.Error as e:
        logger.error(f"Database error getting context: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Unexpected error getting context: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")
    finally:
        conn.close()

def verify_user_document_access(user_id: int, doc_id: str) -> bool:
    """Verify that user has access to the document"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT 1 FROM documents 
            WHERE doc_id = ? AND user_id = ?
        """, (doc_id, user_id))
        
        return cursor.fetchone() is not None
        
    except sqlite3.Error as e:
        logger.error(f"Database error verifying access: {e}")
        return False
    finally:
        conn.close()

# API Endpoints


init_database()

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Document Processing API with Purchase Orders",
        "version": "1.0.0",
        "endpoints": {
            "create_user": "POST /users/",
            "get_user": "GET /users/{user_id}",
            "get_all_users": "GET /users/",
            "login": "POST /auth/login",
            "ocr_extract": "POST /api/v1/ocr/extract_text",
            "get_document":"/api/v1/documents/{doc_id}",
            "get_user_documents":"/api/v1/documents/user/{user_id}",
            "create_po": "POST /api/v1/purchase-orders/",
            "get_all_pos": "GET /api/v1/purchase-orders/",
            "get_po": "GET /api/v1/purchase-orders/{po_id}",
            "update_po": "PUT /api/v1/purchase-orders/{po_id}",
            "delete_po": "DELETE /api/v1/purchase-orders/{po_id}",
            "seed_po_data": "POST /api/v1/purchase-orders/seed-data/",
            "health": "GET /health"
        }
    }


@app.post("/users/", response_model=UserResponse)
async def create_user(user: UserCreate):
    """Create a new user"""
    if len(user.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters long")
    
    created_user = create_user_db(user.username, user.email, user.password)
    return UserResponse(**created_user)

@app.get("/users/{user_id}", response_model=UserResponse)
async def get_user(user_id: int):
    """Get user by ID"""
    user = get_user_by_id_db(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return UserResponse(**user)

# @app.get("/users/", response_model=List[UserResponse])
# async def get_all_users():
#     """Get all users"""
#     users = get_all_users_db()
#     return [UserResponse(**user) for user in users]

@app.post("/auth/login")
async def login(user_login: UserLogin):
    """Authenticate user login"""
    user = get_user_by_username_db(user_login.username)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    
    if not verify_password(user_login.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    
    # Remove password hash from response
    user_response = {k: v for k, v in user.items() if k != "password_hash"}
    
    return {
        "message": "Login successful",
        "user": user_response
    }

# @app.delete("/users/{user_id}")
# async def delete_user(user_id: int):
#     """Delete user"""
#     if not delete_user_db(user_id):
#         raise HTTPException(status_code=404, detail="User not found")
    
#     return {"message": "User deleted successfully"}

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    try:
        # Test database connection
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        conn.close()
        
        return {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "database": "connected"
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {
            "status": "unhealthy",
            "timestamp": datetime.now().isoformat(),
            "database": "disconnected",
            "error": str(e)
        }

# Update the existing get_database_stats function
@app.get("/db/stats")
async def get_database_stats():
    """Get database statistics"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Get user count
        cursor.execute("SELECT COUNT(*) as count FROM users")
        user_count = cursor.fetchone()["count"]
        
        # Get document count
        cursor.execute("SELECT COUNT(*) as count FROM documents")
        doc_count = cursor.fetchone()["count"]
        
        # Get context count
        cursor.execute("SELECT COUNT(*) as count FROM contexts")
        context_count = cursor.fetchone()["count"]
        
        # Get purchase order count
        cursor.execute("SELECT COUNT(*) as count FROM purchase_orders")
        po_count = cursor.fetchone()["count"]
        
        # Get PO status breakdown
        cursor.execute("""
            SELECT status, COUNT(*) as count 
            FROM purchase_orders 
            GROUP BY status
        """)
        po_status_breakdown = {row["status"]: row["count"] for row in cursor.fetchall()}
        
        return {
            "users": user_count,
            "documents": doc_count,
            "contexts": context_count,
            "purchase_orders": po_count,
            "po_status_breakdown": po_status_breakdown,
            "timestamp": datetime.now().isoformat()
        }
        
    except sqlite3.Error as e:
        logger.error(f"Database stats error: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()



# Puchase Order ----------------------

@app.post("/api/v1/purchase-orders/", response_model=PurchaseOrderResponse)
async def create_purchase_order(po: PurchaseOrderCreate):
    """Create a new purchase order"""
    created_po = create_purchase_order_db(po)
    return PurchaseOrderResponse(**created_po)


@app.get("/api/v1/purchase-orders/{po_id}", response_model=PurchaseOrderResponse)
async def get_purchase_order(po_id: int):
    """Get purchase order by ID"""
    po = get_purchase_order_by_id_db(po_id)
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return PurchaseOrderResponse(**po)


@app.get("/api/v1/purchase-orders/po-number/{po_number}", response_model=PurchaseOrderResponse)
async def get_purchase_order_by_number(po_number: str):
    """Get purchase order by PO number"""
    po = get_purchase_order_by_po_number_db(po_number)
    if not po:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return PurchaseOrderResponse(**po)


@app.get("/api/v1/purchase-orders/", response_model=List[PurchaseOrderResponse])
async def get_all_purchase_orders(
    status: Optional[str] = None,
    buyer_name: Optional[str] = None
):
    """Get all purchase orders with optional filters"""
    pos = get_all_purchase_orders_db(status=status, buyer_name=buyer_name)
    return [PurchaseOrderResponse(**po) for po in pos]


@app.put("/api/v1/purchase-orders/{po_id}", response_model=PurchaseOrderResponse)
async def update_purchase_order(po_id: int, po_data: PurchaseOrderUpdate):
    """Update purchase order"""
    updated_po = update_purchase_order_db(po_id, po_data)
    return PurchaseOrderResponse(**updated_po)


@app.delete("/api/v1/purchase-orders/{po_id}")
async def delete_purchase_order(po_id: int):
    """Delete purchase order"""
    if not delete_purchase_order_db(po_id):
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return {"message": "Purchase order deleted successfully"}


@app.post("/api/v1/purchase-orders/bulk-create/")
async def bulk_create_purchase_orders(pos: List[PurchaseOrderCreate]):
    """Create multiple purchase orders at once"""
    created_pos = []
    for po in pos:
        try:
            created_po = create_purchase_order_db(po)
            created_pos.append(PurchaseOrderResponse(**created_po))
        except HTTPException as e:
            logger.error(f"Failed to create PO {po.po_number}: {e.detail}")
            # Continue with other POs even if one fails
            continue
    
    return {
        "message": f"Created {len(created_pos)} purchase orders",
        "purchase_orders": created_pos
    }




# Goods Reciepts --------------

@app.post("/api/v1/goods-receipts/", response_model=GoodsReceiptResponse)
async def create_goods_receipt(gr: GoodsReceiptCreate):
    """Create a new goods receipt"""
    created_gr = create_goods_receipt_db(gr)
    return GoodsReceiptResponse(**created_gr)


@app.get("/api/v1/goods-receipts/{gr_id}", response_model=GoodsReceiptResponse)
async def get_goods_receipt(gr_id: int):
    """Get goods receipt by ID"""
    gr = get_goods_receipt_by_id_db(gr_id)
    if not gr:
        raise HTTPException(status_code=404, detail="Goods receipt not found")
    return GoodsReceiptResponse(**gr)


@app.get("/api/v1/goods-receipts/gr-number/{gr_number}", response_model=GoodsReceiptResponse)
async def get_goods_receipt_by_number(gr_number: str):
    """Get goods receipt by GR number"""
    gr = get_goods_receipt_by_gr_number_db(gr_number)
    if not gr:
        raise HTTPException(status_code=404, detail="Goods receipt not found")
    return GoodsReceiptResponse(**gr)


@app.get("/api/v1/goods-receipts/", response_model=List[GoodsReceiptResponse])
async def get_all_goods_receipts(
    condition: Optional[str] = None,
    warehouse: Optional[str] = None,
    po_ref: Optional[str] = None
):
    """Get all goods receipts with optional filters"""
    grs = get_all_goods_receipts_db(condition=condition, warehouse=warehouse, po_ref=po_ref)
    return [GoodsReceiptResponse(**gr) for gr in grs]


@app.get("/api/v1/goods-receipts/po/{po_ref}", response_model=List[GoodsReceiptResponse])
async def get_goods_receipts_by_po(po_ref: str):
    """Get all goods receipts for a specific purchase order"""
    grs = get_goods_receipts_by_po_db(po_ref)
    return [GoodsReceiptResponse(**gr) for gr in grs]


@app.put("/api/v1/goods-receipts/{gr_id}", response_model=GoodsReceiptResponse)
async def update_goods_receipt(gr_id: int, gr_data: GoodsReceiptUpdate):
    """Update goods receipt"""
    updated_gr = update_goods_receipt_db(gr_id, gr_data)
    return GoodsReceiptResponse(**updated_gr)


@app.delete("/api/v1/goods-receipts/{gr_id}")
async def delete_goods_receipt(gr_id: int):
    """Delete goods receipt"""
    if not delete_goods_receipt_db(gr_id):
        raise HTTPException(status_code=404, detail="Goods receipt not found")
    return {"message": "Goods receipt deleted successfully"}


@app.post("/api/v1/goods-receipts/bulk-create/")
async def bulk_create_goods_receipts(grs: List[GoodsReceiptCreate]):
    """Create multiple goods receipts at once"""
    created_grs = []
    for gr in grs:
        try:
            created_gr = create_goods_receipt_db(gr)
            created_grs.append(GoodsReceiptResponse(**created_gr))
        except HTTPException as e:
            logger.error(f"Failed to create GR {gr.gr_number}: {e.detail}")
            # Continue with other GRs even if one fails
            continue
    
    return {
        "message": f"Created {len(created_grs)} goods receipts",
        "goods_receipts": created_grs
    }


@app.get("/api/v1/goods-receipts/summary/by-warehouse/")
async def get_goods_receipts_summary_by_warehouse():
    """Get goods receipts summary grouped by warehouse"""
    summary = get_goods_receipts_summary_by_warehouse_db()
    return summary


@app.get("/api/v1/goods-receipts/summary/by-condition/")
async def get_goods_receipts_summary_by_condition():
    """Get goods receipts summary grouped by condition"""
    summary = get_goods_receipts_summary_by_condition_db()
    return summary



# Updated OCR endpoint
@app.post("/api/v1/ocr/extract_text", response_model=DocumentResponse)
async def extract_text(
    uploaded_file: UploadFile,
    user_id: int = Form(...)
):
    """
    Extract text from uploaded document using OCR and save to database
    
    Args:
        uploaded_file: The uploaded file
        user_id: ID of the user uploading the document
    
    Returns:
        DocumentResponse with document details and file paths
    """
    print(f"Inside extraction for user_id: {user_id}")
    
    # Verify user exists
    if not verify_user_exists(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    
    # Validate file
    if not uploaded_file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")
    
    # Check file size (optional: add max file size limit)
    # if uploaded_file.size > 10 * 1024 * 1024:  # 10MB limit
    #     raise HTTPException(status_code=413, detail="File too large")
    
    try:
        # Process OCR (your existing function)
        print("Processing OCR...")
        markdown = process_openai_ocr(uploaded_file.file)
        
        if not markdown:
            raise HTTPException(status_code=422, detail="OCR processing failed - no text extracted")
        
        # Setup file paths
        user_data_dir = f"user_data/{user_id}"
        await ensure_directory_exists(user_data_dir)
        
        # Generate random filename for markdown
        markdown_filename = generate_random_filename(uploaded_file.filename, ".md")
        markdown_path = f"{user_data_dir}/{markdown_filename}"
        
        # Save original file (optional - you might want to keep the original)
        original_filename = generate_random_filename(uploaded_file.filename, Path(uploaded_file.filename).suffix)
        original_file_path = f"{user_data_dir}/{original_filename}"
        
        # Reset file pointer for saving original file
        await uploaded_file.seek(0)
        
        # Save original uploaded file
        async with aiofiles.open(original_file_path, 'wb') as f:
            content = await uploaded_file.read()
            await f.write(content)
        
        # Save markdown content
        async with aiofiles.open(markdown_path, 'w', encoding='utf-8') as f:
            await f.write(markdown)
        
        print(f"Files saved - Original: {original_file_path}, Markdown: {markdown_path}")
        
        # Save to database
        document = create_document_db(
            user_id=user_id,
            file_name=uploaded_file.filename,
            file_path=original_file_path,
            markdown_path=markdown_path
        )
        
        if not document:
            raise HTTPException(status_code=500, detail="Failed to save document to database")
        
        # Save OCR text to contexts table
        context = create_context_db(
            doc_id=document["doc_id"],
            user_id=user_id,
            ocr_text=markdown
        )
        
        print(f"Document saved to database with doc_id: {document['doc_id']}")
        
        return DocumentResponse(
            user_id=document["user_id"],
            file_name=document["file_name"],
            file_path=document["file_path"],
            markdown_path=document["markdown_path"],
            uploaded_at=document["uploaded_at"],
            message="Document processed and saved successfully"
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Error processing OCR for user {user_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"OCR processing failed: {str(e)}")

@app.get("/api/v1/documents/user/{user_id}")
async def get_user_documents(user_id: int):
    """Get all documents for a user"""
    if not verify_user_exists(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT d.doc_id, d.file_name, d.file_path, d.markdown_path, d.uploaded_at,
                   c.ocr_text, c.last_updated as context_updated
            FROM documents d
            LEFT JOIN contexts c ON d.doc_id = c.doc_id
            WHERE d.user_id = ?
            ORDER BY d.uploaded_at DESC
        """, (user_id,))
        
        documents = cursor.fetchall()
        return [dict(doc) for doc in documents]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting user documents: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

@app.get("/users/{user_id}", response_model=UserResponse)
async def get_user(user_id: int):
    """Get user by ID"""
    user = get_user_by_id_db(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return UserResponse(**user)

@app.get("/users/", response_model=List[UserResponse])
async def get_all_users():
    """Get all users"""
    users = get_all_users_db()
    return [UserResponse(**user) for user in users]


@app.get("/api/v1/documents/{doc_id}")
async def get_document(doc_id: str):
    """Get specific document details"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT d.doc_id, d.user_id, d.file_name, d.file_path, d.markdown_path, d.uploaded_at,
                   c.ocr_text, c.chat_history, c.matching_results, c.last_updated as context_updated
            FROM documents d
            LEFT JOIN contexts c ON d.doc_id = c.doc_id
            WHERE d.doc_id = ?
        """, (doc_id,))
        
        document = cursor.fetchone()
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
        
        return dict(document)
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting document: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

@app.get("/api/v1/documents/{doc_id}/markdown")
async def get_document_markdown(doc_id: str):
    """Get the markdown content of a document"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT markdown_path, file_name FROM documents WHERE doc_id = ?
        """, (doc_id,))
        
        document = cursor.fetchone()
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
        
        markdown_path = document["markdown_path"]
        
        # Check if file exists
        if not os.path.exists(markdown_path):
            raise HTTPException(status_code=404, detail="Markdown file not found")
        
        # Read markdown content
        async with aiofiles.open(markdown_path, 'r', encoding='utf-8') as f:
            markdown_content = await f.read()
        
        return {
            "doc_id": doc_id,
            "file_name": document["file_name"],
            "markdown_path": markdown_path,
            "content": markdown_content
        }
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting markdown: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()



#COntext and chat management calls

@app.post("/search", response_model=List[DocumentResponse])
async def vector_similarity_search(request: SearchRequest):
    """
    Retrieve context from documents using vector similarity search with caching
    
    Args:
        request: SearchRequest containing question, user_id, and optional doc_id/context_id
    
    Returns:
        List of relevant document chunks
    """
    try:
        # Validate required fields
        if not request.user_id:
            raise HTTPException(status_code=400, detail="user_id is required")
        
        # Additional validation for document access if doc_id is provided
        if request.doc_id and not verify_user_document_access(request.user_id, request.doc_id):
            raise HTTPException(status_code=403, detail="Access denied to document")
        
        # Get context from database
        context = get_context_from_db(
            user_id=request.user_id,
            doc_id=request.doc_id,
            context_id=request.context_id
        )
        
        if not context.strip():
            raise HTTPException(status_code=404, detail="No content found to search")
        
        # Create a hash of the context for caching
        context_hash = hashlib.md5(context.encode()).hexdigest()
        
        # Check if we already have this vector store cached
        if context_hash not in _vector_store_cache:

            # You'll need to define your embedding_model here
            # from langchain_openai import OpenAIEmbeddings
            # embedding_model = OpenAIEmbeddings()
            
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200,
                length_function=len,
            )
            
            # Split the context into chunks
            documents_str = text_splitter.split_text(context)
            
            # Create Document objects with metadata
            documents = []
            for i, doc in enumerate(documents_str):
                metadata = {
                    "user_id": request.user_id,
                    "chunk_index": i,
                    "total_chunks": len(documents_str)
                }
                
                # Add document-specific metadata if available
                if request.doc_id:
                    metadata["doc_id"] = request.doc_id
                if request.context_id:
                    metadata["context_id"] = request.context_id
                
                documents.append(Document(page_content=doc, metadata=metadata))
            
            # Create vector store (you need to define embedding_model)
            # vector_store = FAISS.from_documents(documents, embedding_model)
            # _vector_store_cache[context_hash] = vector_store
            
            # For now, let's cache the documents themselves
            _vector_store_cache[context_hash] = {
                "documents": documents,
                "context": context
            }
            
            # Optional: Limit cache size to prevent memory issues
            if len(_vector_store_cache) > 10:
                oldest_key = next(iter(_vector_store_cache))
                del _vector_store_cache[oldest_key]
                logger.info(f"Removed oldest cache entry: {oldest_key}")
        
        # For demonstration, let's do a simple text search instead of vector search
        # In production, you would use the vector store retriever
        cached_data = _vector_store_cache[context_hash]
        documents = cached_data["documents"]
        
        # Simple text-based filtering (replace with actual vector search)
        relevant_docs = []
        question_lower = request.question.lower()
        
        for doc in documents:
            if any(word in doc.page_content.lower() for word in question_lower.split()):
                relevant_docs.append(doc)
        
        # If no direct matches, return first few chunks
        if not relevant_docs:
            relevant_docs = documents[:3]  # Return first 3 chunks
        
        # Limit results
        relevant_docs = relevant_docs[:5]  # Return max 5 results
        
        return [
            DocumentResponse(
                page_content=doc.page_content,
                metadata=doc.metadata
            ) for doc in relevant_docs
        ]
        
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Error in vector similarity search: {e}")
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")

# Additional endpoints for context management
@app.get("/contexts/user/{user_id}")
async def get_user_contexts(user_id: int):
    """Get all available contexts for a user"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT c.context_id, c.doc_id, d.file_name, c.last_updated,
                   LENGTH(c.ocr_text) as text_length
            FROM contexts c
            JOIN documents d ON c.doc_id = d.doc_id
            WHERE c.user_id = ? AND c.ocr_text IS NOT NULL
            ORDER BY c.last_updated DESC
        """, (user_id,))
        
        contexts = cursor.fetchall()
        return [dict(context) for context in contexts]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting user contexts: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

@app.get("/search/cache/stats")
async def get_cache_stats():
    """Get cache statistics"""
    return {
        "cached_contexts": len(_vector_store_cache),
        "cache_keys": list(_vector_store_cache.keys())
    }

@app.delete("/search/cache/clear")
async def clear_cache():
    """Clear the vector store cache"""
    global _vector_store_cache
    cleared_count = len(_vector_store_cache)
    _vector_store_cache.clear()
    return {"message": f"Cleared {cleared_count} cached vector stores"}


@app.post("/search/stream")
async def stream_search_response(request: StreamSearchRequest):
    """
    Stream OpenAI response with retrieved context
    """
    try:
        # Validate required fields
        if not request.user_id:
            raise HTTPException(status_code=400, detail="user_id is required")
        
        # Get context from database (reuse existing function)
        context = get_context_from_db(
            user_id=request.user_id,
            doc_id=request.doc_id,
            context_id=request.context_id
        )
        
        if not context.strip():
            raise HTTPException(status_code=404, detail="No content found")
        
        # Perform vector similarity search to get relevant chunks
        search_request = SearchRequest(
            question=request.question,
            user_id=request.user_id,
            doc_id=request.doc_id,
            context_id=request.context_id
        )
        
        # Get relevant documents using existing search function
        relevant_docs = await vector_similarity_search(search_request)
        
        # Combine relevant chunks for context
        combined_context = "\n\n".join([doc.page_content for doc in relevant_docs])
        
        # Initialize OpenAI chat model
        llm = open_ai_model
        
        # Create the streaming response generator
        async def generate_stream():
            try:
                # Create system and human messages
                system_message = SystemMessage(content=f"""
You are a helpful assistant that answers questions based on the provided document context.
Use only the information from the context to answer questions.
If the answer is not in the context, say "I cannot find this information in the provided documents."

Context:
{combined_context}
""")
                
                human_message = HumanMessage(content=request.question)
                
                # Stream the response
                async for chunk in llm.astream([system_message, human_message]):
                    if chunk.content:
                        # Format as Server-Sent Events
                        yield f"data: {json.dumps({'content': chunk.content, 'type': 'token'})}\n\n"
                
                # Send completion signal
                yield f"data: {json.dumps({'type': 'done'})}\n\n"
                
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'error': str(e)})}\n\n"
        
        return StreamingResponse(
            generate_stream(),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Content-Type": "text/event-stream"
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in stream search: {e}")
        raise HTTPException(status_code=500, detail=f"Stream search failed: {str(e)}")
    



def get_agent():
    return OptimizedInvoicePOGRAgent()


class InvoicePOAnalysisRequest:
    def __init__(self, data: dict):
        self.user_id = data.get('user_id')
        self.invoice_text = data.get('invoice_text', '')
        self.doc_id = data.get('doc_id')
        self.context_id = data.get('context_id')
        self.stream_response = data.get('stream_response', False)
        
        # Validation
        if not self.user_id:
            raise ValueError("user_id is required")
        if not self.invoice_text.strip():
            raise ValueError("invoice_text is required")


# Update your existing invoice analysis endpoint to handle the new structure
@app.post('/api/v1/invoice/analyze')
async def analyze_invoice_po(request_data: dict):
    """
    Invoice-PO analysis endpoint with document selection support
    """
    try:
        # Validate required fields
        if not request_data.get('user_id'):
            raise HTTPException(status_code=400, detail="user_id is required")

        user_id = request_data['user_id']
        
        # Handle different input modes
        invoice_text = ""
        
        if request_data.get('input_mode') == 'manual':
            # Manual text input
            invoice_text = request_data.get('invoice_text', '').strip()
            if not invoice_text:
                raise HTTPException(status_code=400, detail="invoice_text is required for manual input")
        
        elif request_data.get('input_mode') == 'document':
            # Document selection mode
            doc_id = request_data.get('doc_id')
            context_id = request_data.get('context_id')
            
            if not doc_id and not context_id:
                raise HTTPException(status_code=400, detail="doc_id or context_id is required for document input")
            
            # Get the document text from database
            conn = get_db_connection()
            cursor = conn.cursor()
            
            try:
                if context_id:
                    cursor.execute("""
                        SELECT ocr_text FROM contexts 
                        WHERE context_id = ? AND user_id = ?
                    """, (context_id, user_id))
                elif doc_id:
                    cursor.execute("""
                        SELECT ocr_text FROM contexts 
                        WHERE doc_id = ? AND user_id = ?
                    """, (doc_id, user_id))
                
                result = cursor.fetchone()
                if not result or not result['ocr_text']:
                    raise HTTPException(status_code=404, detail="Document text not found")
                
                invoice_text = result['ocr_text']
                
            finally:
                conn.close()
        
        else:
            raise HTTPException(status_code=400, detail="input_mode must be 'manual' or 'document'")

        # Create the analysis request object
        class InvoicePOAnalysisRequest:
            def __init__(self, data: dict):
                self.user_id = data.get('user_id')
                self.invoice_text = invoice_text
                self.doc_id = data.get('doc_id')
                self.context_id = data.get('context_id')
                self.stream_response = data.get('stream_response', False)
        
        analysis_request = InvoicePOAnalysisRequest(request_data)
        
        # Get agent instance and perform analysis
        agent = get_agent()  # Uncomment when you have this function
        result = agent.analyze_invoice_against_pos_and_grs(analysis_request.invoice_text)
        
      
        logger.error(result)
        
        # Format response
        response_data = {
            "status": "success",
            "user_id": analysis_request.user_id,
            "doc_id": analysis_request.doc_id,
            "context_id": analysis_request.context_id,
            "input_mode": request_data.get('input_mode'),
            "timestamp": datetime.now().isoformat(),
            "llm_calls_used": result["llm_calls_used"],
            "analysis": result["comprehensive_analysis"],
            "invoice_text": result["raw_invoice_text"]
        }
        
        return response_data
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in invoice analysis: {e}")
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=9000, reload=True)