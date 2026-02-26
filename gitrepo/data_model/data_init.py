from pydantic import BaseModel, EmailStr
from typing import Optional, Dict

from decimal import Decimal
from enum import Enum
from langchain.callbacks.base import BaseCallbackHandler
# Database path
DATABASE_PATH = "document_processing.db"

# Pydantic Models
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    user_id: int
    username: str
    email: str
    created_at: str

class UserLogin(BaseModel):
    username: str
    password: str

class DocumentResponse(BaseModel):
    doc_id: str
    user_id: int
    file_name: str
    file_path: str
    markdown_path: str
    uploaded_at: str
    message: str

## Goods Reciepts


class GRCondition(str, Enum):
    GOOD = "Good"
    DAMAGED = "Damaged"
    PARTIAL_DAMAGE = "Partial Damage"
    REJECTED = "Rejected"


class GoodsReceiptCreate(BaseModel):
    gr_number: str
    gr_date: str
    po_ref: str
    item: str
    qty_received: int
    condition: GRCondition = GRCondition.GOOD
    warehouse: str


class GoodsReceiptResponse(BaseModel):
    gr_id: int
    gr_number: str
    gr_date: str
    po_ref: str
    item: str
    qty_received: int
    condition: str
    warehouse: str
    created_at: str
    updated_at: str


class GoodsReceiptUpdate(BaseModel):
    gr_date: Optional[str] = None
    po_ref: Optional[str] = None
    item: Optional[str] = None
    qty_received: Optional[int] = None
    condition: Optional[GRCondition] = None
    warehouse: Optional[str] = None


class POStatus(str, Enum):
    OPEN = "Open"
    DELIVERED = "Delivered"
    PARTIALLY_DELIVERED = "Partially Delivered"
    CANCELLED = "Cancelled"

class PurchaseOrderCreate(BaseModel):
    po_number: str
    date: str
    buyer_name: str
    seller_name: str
    item_code: str
    description: str
    quantity: int
    unit_price: float
    delivery_date: str
    status: POStatus = POStatus.OPEN

class PurchaseOrderResponse(BaseModel):
    po_id: int
    po_number: str
    date: str
    buyer_name: str
    seller_name: str
    item_code: str
    description: str
    quantity: int
    unit_price: float
    total: float
    delivery_date: str
    status: str
    created_at: str

class PurchaseOrderUpdate(BaseModel):
    date: Optional[str] = None
    buyer_name: Optional[str] = None
    seller_name: Optional[str] = None
    item_code: Optional[str] = None
    description: Optional[str] = None
    quantity: Optional[int] = None
    unit_price: Optional[float] = None
    delivery_date: Optional[str] = None
    status: Optional[POStatus] = None




class StreamingCallbackHandler(BaseCallbackHandler):
    def __init__(self):
        self.tokens = []
    
    def on_llm_new_token(self, token: str, **kwargs) -> None:
        self.tokens.append(token)

class SearchRequest(BaseModel):
    question: str
    user_id: int
    doc_id: Optional[str] = None  
    context_id: Optional[int] = None 

class StreamSearchRequest(BaseModel):
    question: str
    user_id: int
    doc_id: Optional[str] = None
    context_id: Optional[int] = None
    stream: bool = True

class DocumentResponse(BaseModel):
    page_content: str
    metadata: dict = {}