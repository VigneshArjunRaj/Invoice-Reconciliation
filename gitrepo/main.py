import sqlite3

db_path = "document_processing.db"
conn = sqlite3.connect(db_path)
cursor = conn.cursor()


cursor.execute("""INSERT INTO goods_receipts (gr_number, gr_date, po_ref, item, qty_received,
                   condition, warehouse) 
VALUES 
    ('GR2025-004', '2025-07-27', 'PO1001', 'Laptop 14"', 4, 'Good', 'WH-BKK1'),
    ('GR2025-002', '2025-07-23', 'PO1002', 'Laser Printer', 1, 'Good', 'WH-BKK2'),
    ('GR2025-005', '2025-07-25', 'PO1002', 'Laser Printer', 1, 'Good', 'WH-BKK2'),
    

    ('GR2025-006', '2025-07-29', 'PO1003', 'Office Chair', 8, 'Good', 'WH-BKK1'),
    ('GR2025-007', '2025-08-01', 'PO1003', 'Office Chair', 7, 'Good', 'WH-BKK1'),
    

    ('GR2025-008', '2025-07-25', 'PO1004', 'A4 Paper', 10, 'Good', 'WH-BKK2'),
    ('GR2025-009', '2025-07-27', 'PO1004', 'A4 Paper', 10, 'Good', 'WH-BKK2'),
    ('GR2025-010', '2025-08-01', 'PO1004', 'A4 Paper', 5, 'Good', 'WH-BKK2'),
    
    ('GR2025-011', '2025-07-28', 'PO1005', 'Monitor Stand', 3, 'Good', 'WH-BKK1'),
    ('GR2025-012', '2025-07-29', 'PO1005', 'Monitor Stand', 2, 'Good', 'WH-BKK1');
""")

conn.commit()
cursor.close()
conn.close()