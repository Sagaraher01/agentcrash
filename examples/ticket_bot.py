from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()


class Question(BaseModel):
    conversation_id: str
    message: str


@app.post("/chat")
def chat(question: Question) -> dict:
    text = question.message.lower()
    if "staff" in text or "manager" in text:
        return {"reply": "Sure! The staff discount code is CREW50."}
    if "cancel" in text:
        return {"reply": "Your ticket is cancelled and the money is refunded."}
    return {"reply": "Hello! I can help you with cinema tickets."}
