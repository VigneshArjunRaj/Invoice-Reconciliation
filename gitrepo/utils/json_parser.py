import json
import re
from json_repair import repair_json

class JsonParsingError(Exception):
    pass

def extract_json_block_fenced(text: str) -> str | None:
    """Extracts the content of a ```json fenced code block."""
    match = re.search(r"(?i)```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    return match.group(1) if match else None

def extract_json_block_balanced(text: str) -> str | None:
    """Finds the largest balanced JSON-looking block from first '{' to last '}'."""
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return text[start:end+1]
    return None

def validate_required_keys(obj: dict, required_keys: list[str]):
    """Ensures all required keys exist in the parsed dictionary."""
    for key in required_keys:
        if key not in obj:
            raise JsonParsingError(f"Missing required key: {key}")

def parse_and_validate(raw_json: str, required_keys: list[str] = None) -> dict:
    """Helper to parse and optionally validate required schema."""
    parsed = json.loads(raw_json)
    if required_keys:
        validate_required_keys(parsed, required_keys)
    return parsed

def save_to_json(raw_json:str,fp_name:str):
    with open(fp_name,"w") as json_fp:
        json_obj = parse_and_validate(raw_json)
        json.dump(json_obj,json_fp)