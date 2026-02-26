from data_model.data_init import *
import sqlite3
import hashlib
import secrets
import logging
from fastapi import HTTPException
import uuid
from typing import List

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Database connection helper
def get_db_connection():
    """Get database connection"""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row  # This allows us to access columns by name
    return conn

# Password hashing utilities
def hash_password(password: str) -> str:
    """Hash password using SHA-256 with salt"""
    salt = secrets.token_hex(16)
    password_hash = hashlib.sha256((password + salt).encode()).hexdigest()
    return f"{salt}:{password_hash}"

def verify_password(password: str, hashed_password: str) -> bool:
    """Verify password against hash"""
    try:
        salt, hash_part = hashed_password.split(':')
        password_hash = hashlib.sha256((password + salt).encode()).hexdigest()
        return password_hash == hash_part
    except ValueError:
        return False

# Update the init_database function - add this after the contexts table creation
def init_database():
    """Initialize SQLite database with tables"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Create users table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                username VARCHAR(150) UNIQUE NOT NULL,
                email VARCHAR(254) UNIQUE NOT NULL,
                password_hash VARCHAR(256) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Create documents table (updated with markdown_path)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                doc_id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
                user_id INTEGER NOT NULL,
                file_name VARCHAR(255) NOT NULL,
                file_path TEXT NOT NULL,
                markdown_path TEXT,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            )
        """)
        
        # Create contexts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS contexts (
                context_id INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                ocr_text TEXT,
                chat_history TEXT,
                matching_results TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE,
                UNIQUE(user_id, doc_id)
            )
        """)
        
        # ADD THIS NEW TABLE - Create purchase_orders table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS purchase_orders (
                po_id INTEGER PRIMARY KEY AUTOINCREMENT,
                po_number VARCHAR(50) UNIQUE NOT NULL,
                date DATE NOT NULL,
                buyer_name VARCHAR(255) NOT NULL,
                seller_name VARCHAR(255) NOT NULL,
                item_code VARCHAR(100) NOT NULL,
                description TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                unit_price DECIMAL(10,2) NOT NULL CHECK(unit_price >= 0),
                total DECIMAL(10,2) GENERATED ALWAYS AS (quantity * unit_price) STORED,
                delivery_date DATE NOT NULL,
                status VARCHAR(50) NOT NULL DEFAULT 'Open',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor.execute("""
                CREATE TABLE IF NOT EXISTS goods_receipts (
                    gr_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    gr_number VARCHAR(50) UNIQUE NOT NULL,
                    gr_date DATE NOT NULL,
                    po_ref VARCHAR(50) NOT NULL,
                    item VARCHAR(255) NOT NULL,
                    qty_received INTEGER NOT NULL CHECK(qty_received > 0),
                    condition VARCHAR(100) NOT NULL DEFAULT 'Good',
                    warehouse VARCHAR(100) NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (po_ref) REFERENCES purchase_orders(po_number)
                )
                """)
        
        # Create indexes for better performance
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_user_id ON documents(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_contexts_user_id ON contexts(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_contexts_doc_id ON contexts(doc_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_po_number ON purchase_orders(po_number)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_po_status ON purchase_orders(status)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_po_buyer ON purchase_orders(buyer_name)")
        
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_po_buyer_seller ON purchase_orders(buyer_name, seller_name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_po_amount_range ON purchase_orders(total)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_po_date_range ON purchase_orders(date)")


        
        # Create a view for active POs only
        cursor.execute("""
            CREATE VIEW IF NOT EXISTS active_purchase_orders AS
            SELECT * FROM purchase_orders 
            WHERE status IN ('Open', 'Pending', 'Approved')
        """)
        
        # Create a summary view for quick matching
        cursor.execute("""
            CREATE VIEW IF NOT EXISTS po_summary AS
            SELECT 
                po_number,
                buyer_name,
                seller_name,
                total,
                date,
                status,
                'PO-' || po_number || ' | ' || buyer_name || ' | $' || total AS search_text
            FROM purchase_orders
        """)
        
        conn.commit()
        logger.info("Database initialized successfully")
        
    except sqlite3.Error as e:
        logger.error(f"Database initialization error: {e}")
        conn.rollback()
        raise
    finally:
        conn.close()


# Database helper functions
def create_user_db(username: str, email: str, password: str) -> dict:
    """Create a new user in the database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Hash password
        password_hash = hash_password(password)
        
        # Insert user
        cursor.execute("""
            INSERT INTO users (username, email, password_hash)
            VALUES (?, ?, ?)
        """, (username, email, password_hash))
        
        user_id = cursor.lastrowid
        conn.commit()
        
        # Get the created user
        cursor.execute("""
            SELECT user_id, username, email, created_at
            FROM users WHERE user_id = ?
        """, (user_id,))
        
        user = cursor.fetchone()
        return dict(user) if user else None
        
    except sqlite3.IntegrityError as e:
        if "username" in str(e):
            raise HTTPException(status_code=400, detail="Username already exists")
        elif "email" in str(e):
            raise HTTPException(status_code=400, detail="Email already exists")
        else:
            raise HTTPException(status_code=400, detail="User creation failed")
    except sqlite3.Error as e:
        logger.error(f"Database error creating user: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

def get_user_by_id_db(user_id: int) -> dict:
    """Get user by ID from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT user_id, username, email, created_at
            FROM users WHERE user_id = ?
        """, (user_id,))
        
        user = cursor.fetchone()
        return dict(user) if user else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting user: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

def get_user_by_username_db(username: str) -> dict:
    """Get user by username from database (including password hash for authentication)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT user_id, username, email, password_hash, created_at
            FROM users WHERE username = ?
        """, (username,))
        
        user = cursor.fetchone()
        return dict(user) if user else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting user by username: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

def get_all_users_db() -> List[dict]:
    """Get all users from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT user_id, username, email, created_at
            FROM users ORDER BY created_at DESC
        """)
        
        users = cursor.fetchall()
        return [dict(user) for user in users]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting all users: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

def delete_user_db(user_id: int) -> bool:
    """Delete user from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
        conn.commit()
        
        return cursor.rowcount > 0
        
    except sqlite3.Error as e:
        logger.error(f"Database error deleting user: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

# Add these functions after your existing database helper functions

def create_purchase_order_db(po_data: PurchaseOrderCreate) -> dict:
    """Create a new purchase order in the database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO purchase_orders (
                po_number, date, buyer_name, seller_name, item_code, 
                description, quantity, unit_price, delivery_date, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            po_data.po_number, po_data.date, po_data.buyer_name, po_data.seller_name,
            po_data.item_code, po_data.description, po_data.quantity, po_data.unit_price,
            po_data.delivery_date, po_data.status
        ))
        
        po_id = cursor.lastrowid
        conn.commit()
        
        # Get the created purchase order
        cursor.execute("""
            SELECT po_id, po_number, date, buyer_name, seller_name, item_code,
                   description, quantity, unit_price, total, delivery_date, status, created_at
            FROM purchase_orders WHERE po_id = ?
        """, (po_id,))
        
        po = cursor.fetchone()
        return dict(po) if po else None
        
    except sqlite3.IntegrityError as e:
        if "po_number" in str(e):
            raise HTTPException(status_code=400, detail="PO Number already exists")
        else:
            raise HTTPException(status_code=400, detail="Purchase order creation failed")
    except sqlite3.Error as e:
        logger.error(f"Database error creating purchase order: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_purchase_order_by_id_db(po_id: int) -> dict:
    """Get purchase order by ID from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT po_id, po_number, date, buyer_name, seller_name, item_code,
                   description, quantity, unit_price, total, delivery_date, status, created_at
            FROM purchase_orders WHERE po_id = ?
        """, (po_id,))
        
        po = cursor.fetchone()
        return dict(po) if po else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting purchase order: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_purchase_order_by_po_number_db(po_number: str) -> dict:
    """Get purchase order by PO number from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT po_id, po_number, date, buyer_name, seller_name, item_code,
                   description, quantity, unit_price, total, delivery_date, status, created_at
            FROM purchase_orders WHERE po_number = ?
        """, (po_number,))
        
        po = cursor.fetchone()
        return dict(po) if po else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting purchase order by PO number: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_all_purchase_orders_db(status: Optional[str] = None, buyer_name: Optional[str] = None) -> List[dict]:
    """Get all purchase orders from database with optional filters"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        query = """
            SELECT po_id, po_number, date, buyer_name, seller_name, item_code,
                   description, quantity, unit_price, total, delivery_date, status, created_at
            FROM purchase_orders
        """
        params = []
        conditions = []
        
        if status:
            conditions.append("status = ?")
            params.append(status)
        
        if buyer_name:
            conditions.append("buyer_name LIKE ?")
            params.append(f"%{buyer_name}%")
        
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        
        query += " ORDER BY created_at DESC"
        
        cursor.execute(query, params)
        pos = cursor.fetchall()
        return [dict(po) for po in pos]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting all purchase orders: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def update_purchase_order_db(po_id: int, po_data: PurchaseOrderUpdate) -> dict:
    """Update purchase order in database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Build dynamic update query
        update_fields = []
        params = []
        
        for field, value in po_data.dict(exclude_unset=True).items():
            if value is not None:
                update_fields.append(f"{field} = ?")
                params.append(value)
        
        if not update_fields:
            raise HTTPException(status_code=400, detail="No fields to update")
        
        # Add updated_at timestamp
        update_fields.append("updated_at = CURRENT_TIMESTAMP")
        params.append(po_id)
        
        query = f"UPDATE purchase_orders SET {', '.join(update_fields)} WHERE po_id = ?"
        cursor.execute(query, params)
        
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Purchase order not found")
        
        conn.commit()
        
        # Return updated purchase order
        return get_purchase_order_by_id_db(po_id)
        
    except sqlite3.Error as e:
        logger.error(f"Database error updating purchase order: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def delete_purchase_order_db(po_id: int) -> bool:
    """Delete purchase order from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("DELETE FROM purchase_orders WHERE po_id = ?", (po_id,))
        conn.commit()
        return cursor.rowcount > 0
        
    except sqlite3.Error as e:
        logger.error(f"Database error deleting purchase order: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()




# Goods Reciept Helper Functions --------------

import sqlite3
import logging
from typing import List, Optional
from fastapi import HTTPException

logger = logging.getLogger(__name__)

def create_goods_receipt_db(gr_data: GoodsReceiptCreate) -> dict:
    """Create a new goods receipt in the database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO goods_receipts (
                gr_number, gr_date, po_ref, item, qty_received, 
                condition, warehouse
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            gr_data.gr_number, gr_data.gr_date, gr_data.po_ref, gr_data.item,
            gr_data.qty_received, gr_data.condition, gr_data.warehouse
        ))
        
        gr_id = cursor.lastrowid
        conn.commit()
        
        # Get the created goods receipt
        cursor.execute("""
            SELECT gr_id, gr_number, gr_date, po_ref, item, qty_received,
                   condition, warehouse, created_at, updated_at
            FROM goods_receipts WHERE gr_id = ?
        """, (gr_id,))
        
        gr = cursor.fetchone()
        return dict(gr) if gr else None
        
    except sqlite3.IntegrityError as e:
        if "gr_number" in str(e):
            raise HTTPException(status_code=400, detail="GR Number already exists")
        elif "po_ref" in str(e):
            raise HTTPException(status_code=400, detail="Referenced PO number does not exist")
        else:
            raise HTTPException(status_code=400, detail="Goods receipt creation failed")
    except sqlite3.Error as e:
        logger.error(f"Database error creating goods receipt: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_goods_receipt_by_id_db(gr_id: int) -> dict:
    """Get goods receipt by ID from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT gr_id, gr_number, gr_date, po_ref, item, qty_received,
                   condition, warehouse, created_at, updated_at
            FROM goods_receipts WHERE gr_id = ?
        """, (gr_id,))
        
        gr = cursor.fetchone()
        return dict(gr) if gr else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting goods receipt: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_goods_receipt_by_gr_number_db(gr_number: str) -> dict:
    """Get goods receipt by GR number from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT gr_id, gr_number, gr_date, po_ref, item, qty_received,
                   condition, warehouse, created_at, updated_at
            FROM goods_receipts WHERE gr_number = ?
        """, (gr_number,))
        
        gr = cursor.fetchone()
        return dict(gr) if gr else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting goods receipt by GR number: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_all_goods_receipts_db(
    condition: Optional[str] = None, 
    warehouse: Optional[str] = None,
    po_ref: Optional[str] = None
) -> List[dict]:
    """Get all goods receipts from database with optional filters"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        query = """
            SELECT gr_id, gr_number, gr_date, po_ref, item, qty_received,
                   condition, warehouse, created_at, updated_at
            FROM goods_receipts
        """
        params = []
        conditions = []
        
        if condition:
            conditions.append("condition = ?")
            params.append(condition)
        
        if warehouse:
            conditions.append("warehouse LIKE ?")
            params.append(f"%{warehouse}%")
            
        if po_ref:
            conditions.append("po_ref = ?")
            params.append(po_ref)
        
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        
        query += " ORDER BY created_at DESC"
        
        cursor.execute(query, params)
        grs = cursor.fetchall()
        return [dict(gr) for gr in grs]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting all goods receipts: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_goods_receipts_by_po_db(po_ref: str) -> List[dict]:
    """Get all goods receipts for a specific purchase order"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT gr_id, gr_number, gr_date, po_ref, item, qty_received,
                   condition, warehouse, created_at, updated_at
            FROM goods_receipts WHERE po_ref = ?
            ORDER BY created_at DESC
        """, (po_ref,))
        
        grs = cursor.fetchall()
        return [dict(gr) for gr in grs]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting goods receipts by PO: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def update_goods_receipt_db(gr_id: int, gr_data: GoodsReceiptUpdate) -> dict:
    """Update goods receipt in database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Build dynamic update query
        update_fields = []
        params = []
        
        for field, value in gr_data.dict(exclude_unset=True).items():
            if value is not None:
                update_fields.append(f"{field} = ?")
                params.append(value)
        
        if not update_fields:
            raise HTTPException(status_code=400, detail="No fields to update")
        
        # Add updated_at timestamp
        update_fields.append("updated_at = CURRENT_TIMESTAMP")
        params.append(gr_id)
        
        query = f"UPDATE goods_receipts SET {', '.join(update_fields)} WHERE gr_id = ?"
        cursor.execute(query, params)
        
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Goods receipt not found")
        
        conn.commit()
        
        # Return updated goods receipt
        return get_goods_receipt_by_id_db(gr_id)
        
    except sqlite3.IntegrityError as e:
        if "po_ref" in str(e):
            raise HTTPException(status_code=400, detail="Referenced PO number does not exist")
        else:
            raise HTTPException(status_code=400, detail="Goods receipt update failed")
    except sqlite3.Error as e:
        logger.error(f"Database error updating goods receipt: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def delete_goods_receipt_db(gr_id: int) -> bool:
    """Delete goods receipt from database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("DELETE FROM goods_receipts WHERE gr_id = ?", (gr_id,))
        conn.commit()
        return cursor.rowcount > 0
        
    except sqlite3.Error as e:
        logger.error(f"Database error deleting goods receipt: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_goods_receipts_summary_by_warehouse_db() -> List[dict]:
    """Get goods receipts summary grouped by warehouse"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT warehouse, 
                   COUNT(*) as total_receipts,
                   SUM(qty_received) as total_quantity,
                   COUNT(DISTINCT po_ref) as unique_pos
            FROM goods_receipts
            GROUP BY warehouse
            ORDER BY total_quantity DESC
        """)
        
        results = cursor.fetchall()
        return [dict(result) for result in results]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting warehouse summary: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()


def get_goods_receipts_summary_by_condition_db() -> List[dict]:
    """Get goods receipts summary grouped by condition"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT condition, 
                   COUNT(*) as total_receipts,
                   SUM(qty_received) as total_quantity,
                   ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM goods_receipts), 2) as percentage
            FROM goods_receipts
            GROUP BY condition
            ORDER BY total_receipts DESC
        """)
        
        results = cursor.fetchall()
        return [dict(result) for result in results]
        
    except sqlite3.Error as e:
        logger.error(f"Database error getting condition summary: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()




# Database helper functions for documents
def create_document_db(user_id: int, file_name: str, file_path: str, markdown_path: str) -> dict:
    """Create a new document record in the database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Generate UUID for document
        doc_id = str(uuid.uuid4())
        
        # Insert document
        cursor.execute("""
            INSERT INTO documents (doc_id, user_id, file_name, file_path, markdown_path)
            VALUES (?, ?, ?, ?, ?)
        """, (doc_id, user_id, file_name, file_path, markdown_path))
        
        conn.commit()
        
        # Get the created document
        cursor.execute("""
            SELECT doc_id, user_id, file_name, file_path, markdown_path, uploaded_at
            FROM documents WHERE doc_id = ?
        """, (doc_id,))
        
        document = cursor.fetchone()
        return dict(document) if document else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error creating document: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

def create_context_db(doc_id: str, user_id: int, ocr_text: str) -> dict:
    """Create or update context record for the document"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Insert or replace context (handles the unique constraint)
        cursor.execute("""
            INSERT OR REPLACE INTO contexts (doc_id, user_id, ocr_text, last_updated)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        """, (doc_id, user_id, ocr_text))
        
        context_id = cursor.lastrowid
        conn.commit()
        
        # Get the created/updated context
        cursor.execute("""
            SELECT context_id, doc_id, user_id, ocr_text, last_updated
            FROM contexts WHERE context_id = ?
        """, (context_id,))
        
        context = cursor.fetchone()
        return dict(context) if context else None
        
    except sqlite3.Error as e:
        logger.error(f"Database error creating context: {e}")
        raise HTTPException(status_code=500, detail="Database error")
    finally:
        conn.close()

def verify_user_exists(user_id: int) -> bool:
    """Verify that user exists in database"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
        user = cursor.fetchone()
        return user is not None
        
    except sqlite3.Error as e:
        logger.error(f"Database error verifying user: {e}")
        return False
    finally:
        conn.close()