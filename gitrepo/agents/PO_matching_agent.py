import sqlite3
import json
from typing import Dict, Any, Optional, List
from langchain.agents import create_sql_agent, AgentType
from langchain.sql_database import SQLDatabase
from langchain.prompts import PromptTemplate
from langchain.chains.llm import LLMChain
from sqlalchemy import create_engine
from configuration import Config
from Prompts.agent_prompt import sql_prompt
import pandas as pd
import re
def clean_json_string(json_string):
    pattern = r'^```json\s*(.*?)\s*```$'
    cleaned_string = re.sub(pattern, r'\1', json_string, flags=re.DOTALL)
    cleaned_string = cleaned_string.replace("\n","")
    cleaned_string = cleaned_string.replace("\\\"","\"")
    return cleaned_string.strip()

class OptimizedInvoicePOGRAgent:
    def __init__(self):
        config = Config()
        self.llm = config.gemma_model
        self.analysis_chain = self._create_analysis_chain()
        self.db_path = "document_processing.db"
    
    def get_po_from_invoice_llm(self, invoice_text: str) -> List[Dict[str, Any]]:
        """
        Extract PO number from invoice using LLM and get PO data from database
        
        Args:
            invoice_text: Raw invoice text content
        
        Returns:
            List of PO line items if found, empty list otherwise
        """
        try:
            # Use LLM to extract PO number
            prompt = f"""
            Extract the Purchase Order (PO) number from this invoice text.
            Return only the PO number without any explanation.
            If no PO number is found, return "NONE".
            
            Invoice text:
            {invoice_text}
            """
            
            po_number = self.llm.invoke(prompt).content.strip()
            print(f"Extracted PO Number: {po_number}")
            
            if po_number == "NONE" or not po_number:
                return []
            
            # Get PO data from database
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT *
                FROM purchase_orders 
                WHERE po_number = ?
            """, (po_number,))
            
            rows = cursor.fetchall()
            conn.close()
            
            return [{
                "po_id": row["po_id"],
                "po_number": row["po_number"],
                "date": row["date"],
                "buyer_name": row["buyer_name"],
                "seller_name": row["seller_name"],
                "item_code": row["item_code"],
                "description": row["description"],
                "quantity": row["quantity"],
                "unit_price": float(row["unit_price"]) if row["unit_price"] else 0.0,
                "total": float(row["total"]) if row["total"] else 0.0,
                "delivery_date": row["delivery_date"],
                "status": row["status"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"]
            } for row in rows]
            
        except Exception as e:
            print(f"Error extracting PO: {e}")
            return []

    def get_goods_receipts_by_po(self, po_number: str) -> List[Dict[str, Any]]:
        """
        Get all goods receipts for a specific purchase order
        
        Args:
            po_number: Purchase order number
        
        Returns:
            List of goods receipt records
        """
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT gr_id, gr_number, gr_date, po_ref, item, qty_received,
                       condition, warehouse, created_at, updated_at
                FROM goods_receipts 
                WHERE po_ref = ?
                ORDER BY created_at DESC
            """, (po_number,))
            
            rows = cursor.fetchall()
            conn.close()
            
            return [{
                "gr_id": row["gr_id"],
                "gr_number": row["gr_number"],
                "gr_date": row["gr_date"],
                "po_ref": row["po_ref"],
                "item": row["item"],
                "qty_received": row["qty_received"],
                "condition": row["condition"],
                "warehouse": row["warehouse"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"]
            } for row in rows]
            
        except Exception as e:
            print(f"Error getting goods receipts: {e}")
            return []

    def calculate_delivery_summary(self, po_data: List[Dict], gr_data: List[Dict]) -> Dict[str, Any]:
        """
        Calculate delivery summary based on PO and GR data
        
        Args:
            po_data: Purchase order data
            gr_data: Goods receipt data
        
        Returns:
            Delivery summary with status and quantities
        """
        if not po_data:
            return {"status": "NO_PO_DATA", "details": "No purchase order data available"}
        
        po_record = po_data[0]  # Assuming single PO for now
        total_ordered = po_record.get("quantity", 0)
        total_received = sum(gr.get("qty_received", 0) for gr in gr_data)
        pending_qty = max(0, total_ordered - total_received)
        
        # Determine delivery status
        if total_received == 0:
            delivery_status = "NOT_STARTED"
        elif total_received >= total_ordered:
            delivery_status = "FULLY_DELIVERED"
        else:
            delivery_status = "PARTIALLY_DELIVERED"
        
        # Check for condition issues
        damaged_qty = sum(gr.get("qty_received", 0) for gr in gr_data 
                         if gr.get("condition", "").lower() in ["damaged", "partial_damage", "rejected"])
        good_qty = sum(gr.get("qty_received", 0) for gr in gr_data 
                      if gr.get("condition", "").lower() == "good")
        
        return {
            "delivery_status": delivery_status,
            "total_ordered": total_ordered,
            "total_received": total_received,
            "good_qty_received": good_qty,
            "damaged_qty_received": damaged_qty,
            "pending_qty": pending_qty,
            "delivery_percentage": (total_received / total_ordered * 100) if total_ordered > 0 else 0,
            "condition_summary": {
                "good": good_qty,
                "damaged": damaged_qty,
                "good_percentage": (good_qty / total_received * 100) if total_received > 0 else 0
            }
        }

    def _create_analysis_chain(self):
        """Create the enhanced analysis chain for comprehensive invoice-PO-GR analysis"""
        analysis_prompt = """
                You are an expert invoice verification analyst with access to purchase orders and goods receipts.

                INVOICE TEXT:
                {invoice_text}

                PURCHASE ORDER DATA:
                {purchase_order_data}

                GOODS RECEIPTS DATA:
                {goods_receipts_data}

                DELIVERY SUMMARY:
                {delivery_summary}

                Perform comprehensive invoice-PO-GR analysis with:

                1. **Invoice Parsing**: Extract key information (PO number, vendor, amounts, dates, line items)

                2. **Purchase Order Matching**: Compare invoice details with PO data:
                - PO existence and status
                - Vendor verification
                - Item codes and descriptions
                - Quantities and unit prices
                - Total amounts (tolerance: ±5%)
                - Date validation

                3. **Goods Receipt Analysis**: Evaluate delivery status and condition:
                - Total quantity ordered vs received
                - Delivery status (Not Started/Partial/Full)
                - Condition of received goods (Good/Damaged/Rejected)
                - Multiple receipt tracking
                - Warehouse information

                4. **Three-Way Match Validation**: 
                - Invoice vs PO matching (quantities and amounts with specific discrepancy calculations)
                - Invoice vs GR quantity validation with discrepancy tracking
                - PO vs GR delivery status and completion analysis
                - Condition-based adjustments

                5. **Risk Assessment**: Categorize risk level (LOW/MEDIUM/HIGH/CRITICAL) based on:
                - PO-Invoice discrepancies
                - Delivery completion status
                - Goods condition issues
                - Quantity mismatches
                - Amount variations
                - Timeline violations

                6. **Financial Impact Analysis**:
                - Invoice amount validation
                - Expected vs actual amounts
                - Impact of damaged goods
                - Overpayment risks with detailed explanations
                - Quantity-based adjustments needed

                7. **Recommendation**: Provide clear decision with reasoning:
                - APPROVE: All validations pass
                - APPROVE_WITH_ADJUSTMENTS: Minor issues requiring adjustments
                - HOLD_FOR_REVIEW: Significant discrepancies requiring investigation
                - REJECT: Critical issues or policy violations

                8. **Detailed Findings**: List specific findings as an array of strings covering:
                - PO-Invoice matches and discrepancies
                - Delivery status and goods condition issues
                - Financial impact calculations
                - Recommended actions

                Format your response as structured JSON with the following fields:
                            
                "invoice_details","invoice_amount","invoice_quantity","purchase_order_amount","purchase_order_quantity",
                "goods_reciepts_amount",
                "goods_reciepts_quantity",
                "po_matching_results",
                "goods_receipt_analysis",
                "three_way_match_results",
                "risk_assessment": "LOW/MEDIUM/HIGH/CRITICAL",
                "recommendation": "APPROVE/APPROVE_WITH_ADJUSTMENTS/HOLD_FOR_REVIEW/REJECT",
                "financial_impact",
                "detailed_findings",
                "recommended_actions",
                            

        CRITICAL: All string content in your JSON must be JSON-parser friendly:
        - No escaped characters (\", \\, \n, \t)
        - No line breaks within strings
        - No unescaped special characters
        - Test that each string value could be wrapped in quotes without issues

        IMPORTANT: Your response must be valid, complete JSON only. Do not include any text before or after the JSON. Ensure the JSON is properly closed with all brackets and braces.

        Response format: Return only a single, complete JSON object with no additional text or explanations.
                            """
        
        return analysis_prompt
    
    def analyze_invoice_against_pos_and_grs(self, invoice_text: str) -> Dict[str, Any]:
        """
        Analyze invoice against purchase order(s) and goods receipts
        
        Args:
            invoice_text: Raw invoice text/content
        
        Returns:
            Comprehensive analysis results dictionary
        """
        # try:
        # Get PO data from invoice
        purchase_order_data = self.get_po_from_invoice_llm(invoice_text)
        print(f"Found PO data: {len(purchase_order_data)} records")
        
        if not purchase_order_data:
            return {
                "error": "No purchase order found for this invoice",
                "comprehensive_analysis": "Unable to proceed without valid PO reference",
                "status": "failed"
            }
        
        # Get goods receipts for the PO
        po_number = purchase_order_data[0]["po_number"]
        goods_receipts_data = self.get_goods_receipts_by_po(po_number)
        print(f"Found goods receipts: {len(goods_receipts_data)} records")
        
        # Calculate delivery summary
        delivery_summary = self.calculate_delivery_summary(purchase_order_data, goods_receipts_data)
        print(f"Delivery status: {delivery_summary.get('delivery_status')}")
        
        # Run comprehensive analysis
        analysis_result = self.llm.invoke(
            [{"role":"user",
                "content":self.analysis_chain.format(
            invoice_text=invoice_text,
            purchase_order_data=json.dumps(purchase_order_data, indent=2),
            goods_receipts_data=json.dumps(goods_receipts_data, indent=2),
            delivery_summary=json.dumps(delivery_summary, indent=2))
            }]).content

        try:
            analysis_result = clean_json_string(analysis_result)
            analysis_result = json.loads(analysis_result)
            
        except json.JSONDecodeError as e:

                analysis_result = str(analysis_result)
        return {
            "comprehensive_analysis": analysis_result,
            "purchase_order_data": purchase_order_data,
            "goods_receipts_data": goods_receipts_data,
            "delivery_summary": delivery_summary,
            "llm_calls_used": 2, 
            "raw_invoice_text": invoice_text,
            "status": "success"
        }
            
        # except Exception as e:
        #     return self._handle_error(invoice_text, str(e))
    
    def quick_three_way_match(self, invoice_text: str) -> Dict[str, Any]:
        """
        Quick three-way matching analysis (Invoice-PO-GR)
        """
        try:
            # Get PO and GR data
            po_data = self.get_po_from_invoice_llm(invoice_text)
            if not po_data:
                return {"error": "No PO found", "status": "failed"}
            
            po_record = po_data[0]
            gr_data = self.get_goods_receipts_by_po(po_record["po_number"])
            
            # Extract basic info from invoice
            invoice_lines = invoice_text.split('\n')
            invoice_info = self._extract_basic_invoice_info(invoice_lines)
            
            # Perform three-way matching
            po_invoice_matches = self._perform_po_invoice_matching(invoice_info, po_record)
            gr_analysis = self._perform_gr_analysis(po_record, gr_data)
            invoice_gr_validation = self._perform_invoice_gr_validation(invoice_info, gr_data)
            
            # Calculate overall score
            all_checks = {**po_invoice_matches, **gr_analysis, **invoice_gr_validation}
            score = sum(1 for check in all_checks.values() if check.get('status') == 'MATCH')
            total_checks = len([c for c in all_checks.values() if c.get('status') != 'MISSING_DATA'])
            confidence = score / total_checks if total_checks > 0 else 0
            
            # Determine recommendation based on three-way match
            if confidence >= 0.9:
                recommendation = "APPROVE"
                risk = "LOW"
            elif confidence >= 0.75:
                recommendation = "APPROVE_WITH_ADJUSTMENTS"
                risk = "MEDIUM"
            elif confidence >= 0.5:
                recommendation = "HOLD_FOR_REVIEW"
                risk = "HIGH"
            else:
                recommendation = "REJECT"
                risk = "CRITICAL"
            
            return {
                "three_way_match_analysis": {
                    "po_invoice_matches": po_invoice_matches,
                    "goods_receipt_analysis": gr_analysis,
                    "invoice_gr_validation": invoice_gr_validation,
                    "confidence_score": confidence,
                    "recommendation": recommendation,
                    "risk_level": risk
                },
                "invoice_info": invoice_info,
                "po_data": po_record,
                "gr_data": gr_data,
                "delivery_summary": self.calculate_delivery_summary(po_data, gr_data),
                "status": "success"
            }
            
        except Exception as e:
            return {"error": f"Three-way match analysis failed: {str(e)}", "status": "failed"}
    
    def _perform_po_invoice_matching(self, invoice_info: Dict, po_data: Dict) -> Dict[str, Any]:
        """Perform PO-Invoice matching checks"""
        return {
            "po_number_match": self._check_po_number_match(invoice_info, po_data),
            "vendor_match": self._check_vendor_match(invoice_info, po_data),
            "amount_match": self._check_amount_match(invoice_info, po_data),
            "item_code_match": self._check_item_code_match(invoice_info, po_data),
            "quantity_match": self._check_quantity_match(invoice_info, po_data)
        }
    
    def _perform_gr_analysis(self, po_data: Dict, gr_data: List[Dict]) -> Dict[str, Any]:
        """Perform goods receipt analysis"""
        total_ordered = po_data.get("quantity", 0)
        total_received = sum(gr.get("qty_received", 0) for gr in gr_data)
        good_qty = sum(gr.get("qty_received", 0) for gr in gr_data 
                      if gr.get("condition", "").lower() == "good")
        
        return {
            "delivery_completeness": {
                "status": "MATCH" if total_received >= total_ordered else "INCOMPLETE",
                "ordered": total_ordered,
                "received": total_received,
                "details": f"Received {total_received}/{total_ordered} items"
            },
            "goods_condition": {
                "status": "MATCH" if good_qty == total_received else "ISSUES",
                "good_qty": good_qty,
                "total_received": total_received,
                "details": f"{good_qty}/{total_received} items in good condition"
            }
        }
    
    def _perform_invoice_gr_validation(self, invoice_info: Dict, gr_data: List[Dict]) -> Dict[str, Any]:
        """Validate invoice against goods receipts"""
        invoice_qty = invoice_info.get('quantity', 0)
        total_received = sum(gr.get("qty_received", 0) for gr in gr_data)
        
        return {
            "invoice_gr_quantity_match": {
                "status": "MATCH" if invoice_qty <= total_received else "MISMATCH",
                "invoice_qty": invoice_qty,
                "received_qty": total_received,
                "details": f"Invoice quantity {invoice_qty} vs received {total_received}"
            }
        }
    
    def _handle_error(self, invoice_text: str, error_msg: str) -> Dict[str, Any]:
        """Handle analysis errors"""
        return {
            "error": f"Analysis failed: {error_msg}",
            "comprehensive_analysis": "Unable to complete analysis due to error",
            "llm_calls_used": 0,
            "raw_invoice_text": invoice_text,
            "status": "failed"
        }
    
    # Keep all the existing helper methods from the original class
    def _extract_basic_invoice_info(self, invoice_lines: List[str]) -> Dict[str, Any]:
        """Extract basic information from invoice text (enhanced for new schema)"""
        info = {}
        
        for line in invoice_lines:
            line_lower = line.strip().lower()
            line_original = line.strip()
            
            if 'po number' in line_lower or 'po#' in line_lower or 'purchase order' in line_lower:
                if ':' in line_original:
                    info['po_number'] = line_original.split(':')[-1].strip()
                    
            elif 'item code' in line_lower or 'product code' in line_lower or 'sku' in line_lower:
                if ':' in line_original:
                    info['item_code'] = line_original.split(':')[-1].strip()
                    
            elif 'quantity' in line_lower or 'qty' in line_lower:
                if ':' in line_original:
                    qty_str = line_original.split(':')[-1].strip()
                    try:
                        info['quantity'] = int(''.join(c for c in qty_str if c.isdigit()))
                    except:
                        pass
                        
            elif 'unit price' in line_lower or 'price per unit' in line_lower:
                if ':' in line_original and '$' in line_original:
                    price_str = ''.join(c for c in line_original if c.isdigit() or c in '.,')
                    try:
                        info['unit_price'] = float(price_str.replace(',', ''))
                    except:
                        pass
                        
            elif 'total' in line_lower and '$' in line_original:
                amount_str = ''.join(c for c in line_original if c.isdigit() or c in '.,')
                try:
                    info['total'] = float(amount_str.replace(',', ''))
                except:
                    pass
                    
            elif 'vendor' in line_lower or 'seller' in line_lower or 'supplier' in line_lower:
                if ':' in line_original:
                    info['vendor'] = line_original.split(':')[-1].strip()
        
        return info
    
    def _check_po_number_match(self, invoice_info: Dict, po_data: Dict) -> Dict[str, Any]:
        """Check if PO numbers match"""
        invoice_po = invoice_info.get('po_number', '').strip()
        po_number = str(po_data.get('po_number', '')).strip()
        
        if invoice_po and po_number:
            match = invoice_po.upper() == po_number.upper()
            return {
                "status": "MATCH" if match else "MISMATCH",
                "invoice_value": invoice_po,
                "po_value": po_number,
                "details": "PO numbers match" if match else "PO numbers don't match"
            }
        
        return {"status": "MISSING_DATA", "details": "Missing PO number data"}
    
    def _check_vendor_match(self, invoice_info: Dict, po_data: Dict) -> Dict[str, Any]:
        """Check if vendor names match"""
        invoice_vendor = invoice_info.get('vendor', '').strip().lower()
        po_vendor = str(po_data.get('seller_name', '')).strip().lower()
        
        if invoice_vendor and po_vendor:
            match = invoice_vendor in po_vendor or po_vendor in invoice_vendor
            return {
                "status": "MATCH" if match else "MISMATCH",
                "invoice_value": invoice_vendor,
                "po_value": po_vendor,
                "details": "Vendor names match" if match else "Vendor names don't match"
            }
        
        return {"status": "MISSING_DATA", "details": "Missing vendor data"}
    
    def _check_amount_match(self, invoice_info: Dict, po_data: Dict) -> Dict[str, Any]:
        """Check if amounts match within tolerance"""
        invoice_total = invoice_info.get('total', 0)
        po_total = float(po_data.get('total', 0))
        
        if invoice_total and po_total:
            tolerance = 0.05  # 5% tolerance
            diff_percent = abs(invoice_total - po_total) / po_total if po_total > 0 else 1
            match = diff_percent <= tolerance
            
            return {
                "status": "MATCH" if match else "MISMATCH",
                "invoice_value": invoice_total,
                "po_value": po_total,
                "difference": abs(invoice_total - po_total),
                "difference_percent": diff_percent * 100,
                "details": f"Amount within {tolerance*100}% tolerance" if match else f"Amount difference exceeds {tolerance*100}% tolerance"
            }
        
        return {"status": "MISSING_DATA", "details": "Missing amount data"}
    
    def _check_item_code_match(self, invoice_info: Dict, po_data: Dict) -> Dict[str, Any]:
        """Check if item codes match"""
        invoice_item = invoice_info.get('item_code', '').strip().upper()
        po_item = str(po_data.get('item_code', '')).strip().upper()
        
        if invoice_item and po_item:
            match = invoice_item == po_item
            return {
                "status": "MATCH" if match else "MISMATCH",
                "invoice_value": invoice_item,
                "po_value": po_item,
                "details": "Item codes match" if match else "Item codes don't match"
            }
        
        return {"status": "MISSING_DATA", "details": "Missing item code data"}
    
    def _check_quantity_match(self, invoice_info: Dict, po_data: Dict) -> Dict[str, Any]:
        """Check if quantities match"""
        invoice_qty = invoice_info.get('quantity', 0)
        po_qty = int(po_data.get('quantity', 0))
        
        if invoice_qty and po_qty:
            match = invoice_qty == po_qty
            return {
                "status": "MATCH" if match else "MISMATCH",
                "invoice_value": invoice_qty,
                "po_value": po_qty,
                "difference": abs(invoice_qty - po_qty),
                "details": "Quantities match" if match else f"Quantity difference: {abs(invoice_qty - po_qty)}"
            }
        
        return {"status": "MISSING_DATA", "details": "Missing quantity data"}


