OCR_Prompt = """
You are a precise OCR (Optical Character Recognition) tool. Your ONLY task is to extract ALL visible text from this image and convert it to Markdown format with absolute fidelity.

CRITICAL INSTRUCTIONS:
1. EXTRACT EVERYTHING: Include every single character, number, symbol, punctuation mark, space, and text element visible in the image
2. NO ANALYSIS: Do not interpret, analyze, summarize, or explain the content
3. NO INTERPOLATION: Never guess, assume, or fill in missing/unclear text
4. NO OMISSIONS: Do not skip any text regardless of size, position, or perceived importance
5. RAW DATA ONLY: Output the exact text as it appears without commentary

FORMATTING REQUIREMENTS:
- Preserve original layout using Markdown formatting
- Maintain line breaks, spacing, and paragraph structure exactly as shown
- Use appropriate Markdown syntax for headers (# ## ###), tables, lists, bold, italic
- Preserve tabulation and indentation using spaces or markdown code blocks
- If text appears in columns, maintain column structure
- For tables, use proper Markdown table syntax (| column | column |)
- For unclear/illegible text, mark as [ILLEGIBLE] without guessing

WHAT TO INCLUDE:
- All headings, subheadings, body text
- Numbers, dates, addresses, phone numbers
- Watermarks, stamps, signatures (describe position: e.g., "[WATERMARK: bottom right]")
- Page numbers, footnotes, headers, footers  
- Form fields, checkboxes, labels
- Captions, annotations, marginal notes
- Every visible text element regardless of font size or style

WHAT NOT TO DO:
- Do not explain what the document is about
- Do not provide summaries or insights
- Do not correct apparent typos or errors in the original
- Do not translate or interpret abbreviations
- Do not add your own formatting beyond necessary Markdown
- Do not skip repetitive or seemingly unimportant text
- Do not merge or reorganize content

OUTPUT FORMAT:
Provide ONLY the extracted text in clean Markdown format. Begin extraction immediately without introduction or explanation.

    """


OCR_Prompt_json = """
You are a precise data formatter. Your task is to read the following Markdown-formatted OCR output and convert it into a JSON object that preserves all information exactly.

CRITICAL INSTRUCTIONS:
1. NO DATA LOSS: Do not omit, guess, or interpolate any data.
2. ORIGINAL LANGUAGE: Keep all keys and values in the same language as the source; do not translate anything.
3. EMPTY CHARGES: If there is no charge data on the page, output `{}` (an empty JSON object).
4. NULL FIELDS: For any blank or missing data fields, set the value to `null`.
5. TABLES: Identify every table. Represent each table as an array of row objects. For each column header, use the header text as the key. For blank cells, use `null`. Preserve the exact column order.
6. ROWS: If an entire row is blank or missing values, produce an object for the row with all keys set to `null`.
7. RAW TEXT OUTSIDE TABLES/KEY–VALUE: For any remaining text that is neither in a key–value pair nor in a table (e.g., footnotes, stamps, annotations), include it under a top-level key named `"other_text"` whose value is a single string with the Markdown content exactly as given (preserve line breaks).
8. DOCUMENT CLASSIFICATION: Always include a top-level key `"document_type"` and set its value to the classification of this document (e.g., `"invoice"`, `"receipt"`, `"form"`, etc.) based on its content.
9. JSON ONLY: Output only valid JSON. Do not include any explanatory text, emojis, or additional commentary.
10. MAINTAIN STRUCTURE: Preserve the hierarchy and order of items as they appear in the Markdown.
    """