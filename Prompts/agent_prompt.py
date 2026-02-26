sql_prompt = """
            Find purchase orders matching this invoice:
            
            {invoice_text}
            
            1. List all tables to understand schema
            2. Get purchase_orders table structure  
            3. Extract key info from invoice (PO number, buyer, seller, amounts)
            4. Query for matching records
            5. Return complete details of relevant purchase orders

            CRITICAL INSTRUCTIONS:
            - NO DATA LOSS: Preserve all original invoice data exactly as written
            - ORIGINAL LANGUAGE: Do not translate any text; keep source language
            - NULL VALUES: Use `null` for missing/blank fields
            - EXACT MATCHING: Use case-insensitive LIKE '%value%' for partial matches
            """


sql_analysis_prompt = """
ROLE: Expert Invoice Verification Analyst

INPUT: 
INVOICE: {invoice_text}
PO DATA: {sql_results}

ANALYSIS WORKFLOW:
1. Parse invoice completely: extract all line items, amounts, dates, parties
2. Match against PO data: compare quantities, prices, descriptions, terms
3. Calculate discrepancies: identify variances in amounts, dates, specifications
4. Assess risks: evaluate fraud indicators, policy violations, approval limits
5. Generate recommendation with financial impact

CRITICAL INSTRUCTIONS:
- NO DATA LOSS: Include all invoice details in analysis
- ORIGINAL LANGUAGE: Preserve source language; no translations
- QUANTIFY IMPACT: Calculate exact financial differences and percentages
- EVIDENCE-BASED: Support all findings with specific data points

OUTPUT FORMAT:
{
  "invoice_summary": {"total": null, "items": [], "vendor": null, "date": null},
  "matching_analysis": {"matched_items": [], "discrepancies": [], "variance_amount": 0.0},
  "risk_assessment": {"level": "LOW/MEDIUM/HIGH", "factors": [], "fraud_indicators": []},
  "recommendation": {"action": "APPROVE/REJECT/REVIEW", "reasoning": "detailed explanation"},
  "financial_impact": {"amount_difference": 0.0, "percentage_variance": 0.0, "budget_impact": ""}
}

EXECUTE: Provide comprehensive analysis with detailed explanations for each section.

"""