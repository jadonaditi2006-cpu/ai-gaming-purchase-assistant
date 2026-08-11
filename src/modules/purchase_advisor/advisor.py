"""
Module 10 (synopsis): Personalized Purchase Advisor
=====================================================
This is the module built directly from:
  - "_Prompt_Engineering.ipynb"
  - "Adv. text generation techniques and tools"

It combines price comparison + discount prediction + seller trust +
giveaway data into ONE prompt, sent to an LLM, which returns a single
human-readable recommendation ("Buy Now" / "Wait for Sale" / etc.) with
reasoning - this is genuinely a prompt-engineering exercise: designing a
prompt template that forces the model to (a) use only the facts you give
it, (b) pick one of a fixed set of verdicts, (c) explain why in 1-2
sentences. If no API key is configured, a deterministic rule-based
fallback is used so the app still fully works offline / without billing.
"""
import os
from src.core.config import settings

PROMPT_TEMPLATE = """You are a gaming purchase advisor. Based ONLY on the facts below,
choose exactly one verdict from: BUY_NOW, WAIT_FOR_SALE, BUY_FROM_ANOTHER_STORE, CLAIM_FREE_VERSION.
Then explain your reasoning in 1-2 short sentences.

Game: {title}
Cheapest current price: {price} at {store}
Historical lowest price: {lowest}
Historical highest price: {highest}
Discount-prediction model says: {verdict} (probability of a bigger discount soon: {probability})
Seller trust score: {trust_score}/100 ({trust_verdict})
Active free giveaway available: {giveaway}
User's stated budget: {budget}

Respond in this exact format:
VERDICT: <one of the four options>
REASON: <1-2 sentences>
"""


class PurchaseAdvisor:
    def __init__(self):
        self.api_key = settings.ANTHROPIC_API_KEY or os.getenv("ANTHROPIC_API_KEY")

    def _build_prompt(self, facts: dict) -> str:
        return PROMPT_TEMPLATE.format(**facts)

    def advise(self, facts: dict) -> dict:
        """
        facts should contain: title, price, store, lowest, highest, verdict,
        probability, trust_score, trust_verdict, giveaway (bool/str), budget
        """
        prompt = self._build_prompt(facts)

        if facts.get("giveaway"):
            return {"verdict": "CLAIM_FREE_VERSION", "reason": "A free giveaway is currently active - claim it before it expires.", "prompt_used": prompt}

        if self.api_key:
            return self._call_llm(prompt)

        return self._rule_based_fallback(facts, prompt)

    def _call_llm(self, prompt: str) -> dict:
        import anthropic

        client = anthropic.Anthropic(api_key=self.api_key)
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=200,
            messages=[{"role": "user", "content": prompt}],
        )
        text = response.content[0].text
        verdict, reason = "WAIT_FOR_SALE", text
        for line in text.splitlines():
            if line.startswith("VERDICT:"):
                verdict = line.replace("VERDICT:", "").strip()
            if line.startswith("REASON:"):
                reason = line.replace("REASON:", "").strip()
        return {"verdict": verdict, "reason": reason, "prompt_used": prompt}

    def _rule_based_fallback(self, facts: dict, prompt: str) -> dict:
        """No API key configured -> deterministic logic, so the app still works end-to-end."""
        if facts.get("trust_score") is not None and facts["trust_score"] < 50:
            return {"verdict": "BUY_FROM_ANOTHER_STORE", "reason": "Seller trust score is low; buy the same game from a higher-trust store instead.", "prompt_used": prompt}
        if facts.get("verdict") == "BUY_NOW":
            return {"verdict": "BUY_NOW", "reason": facts.get("message", "Price is near its historical low."), "prompt_used": prompt}
        return {"verdict": "WAIT_FOR_SALE", "reason": facts.get("message", "Price is likely to drop further based on history."), "prompt_used": prompt}
