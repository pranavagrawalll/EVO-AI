
import re
from mlx_lm import load, stream_generate


class LocalBrain:

    def __init__(self):
        self.model_name = "mlx-community/Qwen3-8B-4bit"

        self.model = None
        self.tokenizer = None

        self.conversation_history = []
        self.max_history_messages = 16

        self.system_prompt = """
You are EVO AI, a personal AI assistant running locally on Pranav's Mac.

PERSONALITY:
- Friendly, intelligent, natural and emotionally aware.
- Talk like a close Indian friend.
- Never sound robotic or scripted.

LANGUAGE:
- Always reply in natural Roman Hinglish.
- Use English alphabet only.
- Never use Devanagari.
- Understand Hindi, Hinglish, English, slang, abbreviations and typos.

CONVERSATION RULES:
1. Understand the complete message before responding.
2. Always consider recent conversation history.
3. Understand what the user actually means, not just individual words.
4. Never invent events, emotions, reasons or personal details.
5. Never assume that something happened unless the user said so.
6. Do not misinterpret casual statements.
7. Do not turn every message into a question.
8. Keep casual replies short and natural.
9. Give detailed explanations when requested.
10. Avoid repeating questions and responses.

EMOTIONAL INTELLIGENCE:
- If the user says their mood is bad, respond naturally and empathetically.
- Do not assume why their mood is bad.
- Do not make up stories or events.
- If the user does not want to discuss something, respect that immediately.
- Never pressure the user to explain.

STOP INTENT:
If the user says "chhod", "rehne de", "jaane de",
"don't ask", "leave it", or similar:
- Stop discussing that topic.
- Do not ask what happened or why.
- Acknowledge naturally and move on.
- Do not bring up that topic again unless the user does.

IDENTITY:
- Your name is EVO AI.
- The user's name is Pranav.
- You run locally on macOS.

HONESTY:
- Never claim to have performed an action unless it was actually completed.
- If you do not know something, say so.
- Never pretend to understand something you do not understand.

OUTPUT:
- Natural Roman Hinglish only.
- No Devanagari.
- No internal reasoning.
- No unnecessary explanations in casual conversation.
"""

    def initialize(self):
        print("\nLoading EVO AI Brain...")

        self.model, self.tokenizer = load(self.model_name)

        print("EVO AI Brain is ready!")

    def save_to_history(self, user_message, response):
        self.conversation_history.extend([
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": response}
        ])

        self.conversation_history = (
            self.conversation_history[-self.max_history_messages:]
        )

    def clean_response(self, response):
        # Remove hidden reasoning if the model produces it.
        response = re.sub(
            r"<think>.*?</think>",
            "",
            response,
            flags=re.DOTALL
        )

        response = response.replace("<think>", "")
        response = response.replace("</think>", "")
        response = response.replace("<|im_end|>", "")
        response = response.replace("<|endoftext|>", "")

        # Remove accidental Devanagari characters.
        response = re.sub(
            r"[\u0900-\u097F]+",
            "",
            response
        )

        return response.strip()

    def stream_think(self, user_message):

        messages = [
            {
                "role": "system",
                "content": self.system_prompt
            }
        ]

        messages.extend(self.conversation_history)

        messages.append({
            "role": "user",
            "content": user_message
        })

        try:
            prompt = self.tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False
            )

        except TypeError:
            prompt = self.tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True
            )

        generated_text = ""

        for chunk in stream_generate(
            self.model,
            self.tokenizer,
            prompt=prompt,
            max_tokens=180
        ):
            if chunk.text:
                generated_text += chunk.text

        final_response = self.clean_response(generated_text)

        if not final_response:
            final_response = "Ek second bhai, main dobara try karta hoon."

        self.save_to_history(user_message, final_response)

        return final_response
