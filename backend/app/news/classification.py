import json
import re
from app.ai.service import client
from app.config import settings

REGIONS = ["Andhra Pradesh","Arunachal Pradesh","Assam","Bihar","Chhattisgarh","Goa","Gujarat","Haryana","Himachal Pradesh","Jharkhand","Karnataka","Kerala","Madhya Pradesh","Maharashtra","Manipur","Meghalaya","Mizoram","Nagaland","Odisha","Punjab","Rajasthan","Sikkim","Tamil Nadu","Telangana","Tripura","Uttar Pradesh","Uttarakhand","West Bengal","Andaman and Nicobar Islands","Chandigarh","Dadra and Nagar Haveli and Daman and Diu","Delhi","Jammu and Kashmir","Ladakh","Lakshadweep","Puducherry"]
CATEGORIES = ["Government/Policy","Infrastructure/Transport","Crime/Public Safety","Disaster/Weather","Environment/Climate","Defence/Security","Major Court Decision","Business/Economy","Technology/Innovation","Education","Healthcare","Sports","Entertainment","Science","Other Significant Development"]

def classify_article(article):
    prompt = f"""
/no_think
Classify this Indian news article. Return JSON only.
Identify where the event happens or where its direct effects are felt, not the publisher's headquarters.
A passing mention is not relevance. Do not guess.
regions must contain only these regions: {", ".join(REGIONS)}.
region_scope: local, state, multi_state, national, or unknown.
national_impact is true only when a national development has a concrete direct effect on Indian states.
category must be one of: {", ".join(CATEGORIES)}.
Title: {str(article.get("title") or "")[:500]}
Publisher: {str(article.get("source") or "")[:100]}
Summary: {str(article.get("summary") or "")[:1800]}
Return {{"regions":[],"region_scope":"unknown","national_impact":false,"category":"Other Significant Development","confidence":0.0,"reason":""}}
"""
    response = client.chat(model=settings.OLLAMA_MODEL, think=False, format="json",
        options={"temperature":0,"top_p":0.7,"repeat_penalty":1.2,"num_ctx":2048,"num_predict":256},
        messages=[{"role":"user","content":prompt}])
    content = response.message.content or ""
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        if not match:
            raise ValueError("Classification model returned invalid JSON.")
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("Classification response must be an object.")
    regions = data.get("regions") if isinstance(data.get("regions"), list) else []
    canonical = {name.lower(): name for name in REGIONS}
    regions = list(dict.fromkeys(canonical[item.strip().lower()] for item in regions if isinstance(item,str) and item.strip().lower() in canonical))
    scope = data.get("region_scope")
    if scope not in {"local","state","multi_state","national","unknown"}: scope = "unknown"
    category = data.get("category")
    if category not in CATEGORIES: category = "Other Significant Development"
    try: confidence = max(0.0,min(1.0,float(data.get("confidence",0))))
    except (TypeError,ValueError): confidence = 0.0
    return {"regions":regions,"state":regions[0] if len(regions)==1 else None,
        "geo_scope":scope,"national_impact":data.get("national_impact") is True,
        "category":category,"confidence":confidence,"reason":str(data.get("reason") or "")[:1000]}
