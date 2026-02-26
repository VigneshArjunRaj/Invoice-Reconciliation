"""
Contains classes for vectorizing, Indexing and Retrieving Data for the RAG Application
"""

from langchain_community.vectorstores import FAISS

import os
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from mcp.server.fastmcp import FastMCP
from langchain_huggingface import HuggingFaceEmbeddings

mcp = FastMCP("vector_retrieve")
model_name = "BAAI/bge-large-en-v1.5"
embedding_model = HuggingFaceEmbeddings(model_name=model_name)

context = """
# CPB SOFTWARE (GERMANY) GMBH
Im Bruck 3, 63897 Miltengenberg
Telefon: +49 9371 978 0
germany@cpb-software.com
www.cpb-software.com

CPB Software (Germany) GmbH � Im Bruck 3 � 63897 Miltengenberg Main

## Musterkunde AG
Mr. John Doe  
Musterstr. 23  
12345 Musterstadt

Name: Stefanie Muller  
Phone: +49 9371 978 60

# Invoice WMACCESS Internet

| VAT No. DE199378386 | | | |
|---------------------|----------------|----------------|----------------|
| Invoice No        | Customer No    | Invoice Period | Date           |
| 123104001          | 12345          | 01.02.2024 - 29.02.2024 | 1. M�rz 2024 |

## Service Description | Amount | quantity | Total Amount
|------------------------|--------|----------|--------------
| Basic Fee wmView | 130,00 � | 1 | 130,00 � |
| Basic fee for additional user accounts | 10,00 � | 0 | 0,00 � |
| Basic Fee wmPos | 50,00 � | 0 | 0,00 � |
| Basic Fee wmGuide | 1.000,00 � | 0 | 0,00 � |
| Charge of user accounts | 10,00 � | 0 | 0,00 � |
| Transaction Fee T1 | 0,58 � | 14 | 8,12 � |
| Transaction Fee T2 | 0,70 � | 0 | 0,00 � |
| Transaction Fee T3 | 1,50 � | 162 | 243,00 � |
| Transaction Fee T4 | 0,50 � | 0 | 0,00 � |
| Transaction Fee T5 | 0,80 � | 0 | 0,00 � |
| Transaction Fee T6 | 1,80 � | 0 | 0,00 � |
| Transaction Fee G1 | 0,30 � | 0 | 0,00 � |
| Transaction Fee G2 | 0,30 � | 0 | 0,00 � |
| Transaction Fee G3 | 0,40 � | 0 | 0,00 � |
| Transaction Fee G4 | 0,40 � | 0 | 0,00 � |
| Transaction Fee G5 | 0,30 � | 0 | 0,00 � |
| Transaction Fee G6 | 0,30 � | 0 | 0,00 � |

| **Total** | | | **381,12 �** |
| **VAT 19 %** | | | **72,41 �** |
| **Gross Amount incl. VAT** | | | **453,53 �** |

*Terms of Payment: Immediate payment without discount. Any bank charges must be paid by the invoice recipient. Bank fees at our expense will be charged to the invoice recipient!*

*Please credit the amount invoiced to IBAN DE29 1234 5678 9012 3456 78 | BIC GENODE51MIC (SEPA Credit Transfer)*

*This invoice is generated automatically and will not be signed.*
"""

@mcp.tool("context_retriever")
def vector_similarity_search(question:str) -> list[Document]:
    """
    _summary_
    Retrieve context from the Invoice
    """
    text_splitter = RecursiveCharacterTextSplitter()
    documents_str = text_splitter.split_text(context)
    documents = []
    for doc in documents_str:
        documents.append(Document(page_content=doc))

    vector_store = FAISS.from_documents(documents, embedding_model)
    retriever = vector_store.as_retriever()

    return retriever.invoke(question)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")