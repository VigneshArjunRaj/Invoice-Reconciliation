import os
from configuration import Config
import json
import base64
from langchain_community.callbacks import get_openai_callback
from Prompts.ocr_prompt import OCR_Prompt, OCR_Prompt_json
import pymupdf
from io import BytesIO
from langchain_core.messages import HumanMessage, SystemMessage
import logging
from langchain_openai import ChatOpenAI
import time

logger = logging.getLogger(__name__) 

logging.basicConfig(filename='OCR_Ingestion.log', level=logging.INFO)

config = Config()
ocr_model_client = config.ocr_model if config.ocr_model else ""
#doctr_ocr_model = config.doctr_model
openai_ocr_model = config.openai_ocr_model
gemma_model = config.gemma_model



def convert_base64(pdf_file):

    doc = pymupdf.open(stream=pdf_file.read(),filetype="pdf",)
    zoom = 1.0
    images = [page.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom)).pil_image()
          for page in doc]
    
    encoded_images = []

    for image in images:
        buffered = BytesIO()
        image.save(buffered, format="JPEG")
        encoded_string = base64.b64encode(buffered.getvalue()).decode('utf-8')
        encoded_images.append(f"data:image/jpeg;base64,{encoded_string}")
    
    return encoded_images

def process_openai_ocr(pdf_file: str):
    pdf_files = convert_base64(pdf_file)

    system_message = SystemMessage(OCR_Prompt)
    
    message = {
        "role": "user",
        "content": [{"type": "image_url","image_url": {"url":pdf_file}} for pdf_file in pdf_files],
    }

    response = openai_ocr_model.invoke([system_message,message])


    return response.context
    

def process_text_json(response_text:str):
    system_message = SystemMessage(OCR_Prompt_json)

    user_message = HumanMessage(f"""
                        INPUT (Markdown OCR):
                                
                        {response_text}
                                
                        OUTPUT (JSON):""")


    response = gemma_model.invoke([system_message,user_message])


    return response.context




    

    