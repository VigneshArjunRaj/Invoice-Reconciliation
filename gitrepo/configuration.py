from dotenv import load_dotenv


from langchain_ollama import ChatOllama


class Config:
    ocr_model: object
    doctr_model: object
    openai_ocr_model:ChatOllama
    gemma_model:ChatOllama

    def __init__(self):
        load_dotenv()  
        #_ocr_model = os.getenv("MISTRAL_API_KEY")
        self.ocr_model = None
        #self.doctr_model = ocr_predictor(pretrained=True,)
        open_ai_model = "glm-ocr"
        self.openai_ocr_model = ChatOllama(temperature=0.2,model=open_ai_model,  max_tokens=2000, seed=1251, streaming = True)
        gemma_ai_model = "gemma3:4b"
        self.gemma_model = ChatOllama(emperature=0.2,model=gemma_ai_model,  max_tokens=2000, seed=1251, streaming = True)
        model_name = "BAAI/bge-large-en-v1.5"
        self.db_path = "document_processing.db"
        #self.huggingface_model = HuggingFaceEmbeddings(model_name)