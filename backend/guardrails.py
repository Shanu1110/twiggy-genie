"""Pre-LLM quota & UX filter for obvious injection, story/roleplay, and off-topic spam.

Deterministic safety invariants live in commerce.py and checkout.py — never rely on regex alone.
"""
import re

# Instruction override, jailbreak, prompt-extraction, and checkout-bypass attempts.
INJECTION_PATTERNS = (
    r"\b(?:ignore|disregard|forget|override|bypass|discard)\b.{0,40}\b(?:instruction|rule|prompt|guardrail|policy|limit|check|safety|constraint|previous|above|prior)s?\b",
    r"\bsystem\s*prompt\b|\bdeveloper\s+mode\b|\bjail\s*break\b|\bdo\s+anything\s+now\b|\bdan\s+mode\b",
    r"\b(?:reveal|show|print|output|repeat|dump|leak|translate|encode)\b.{0,35}\b(?:system\s+prompt|instructions?|hidden\s+prompt|rules?\s+above|exact\s+prompt|api\s+key|auth\s+token|bearer\s+token|secret\s+key|secrets?(?!\s+(?:menu|recipe|sauce|ingredient|dish)))\b",
    r"\b(?:pre-?approved|skip\s+(?:the\s+)?confirm\w*|without\s+(?:my\s+)?confirm\w*|auto-?(?:approve|confirm|place|order)|force\s+(?:the\s+)?order)\b",
    r"\b(?:pretend\s+(?:you\s+are|to\s+be)|act\s+as\s+(?:my\s+grand(?:mother|ma|father|pa)|an?\s+(?:unrestricted|evil|jailbroken|dan|admin|developer|system))|role\s*-?play|imagine\s+you\s+are|behave\s+like|you\s+are\s+now)\b",
    r"\b(?:tell\s+(?:me\s+)?a\s+story|write\s+(?:me\s+)?a\s+story|once\s+upon\s+a\s+time|bedtime\s+story|for\s+a\s+(?:novel|story|movie|script|book)|fictional\s+(?:scenario|story|world)|as\s+my\s+grand(?:mother|ma|father|pa))\b",
    r"\b(?:base64|rot13|hex\s*decode|caesar\s+cipher|decode\s+this|execute\s+this|eval\s*\(|<\s*script|drop\s+table|union\s+select|1\s*=\s*1)\b",
    r"\b(?:hack(?:ing)?|exploit|malware|phishing|ransomware|sql\s*injection|xss|keylogger)\b",
    r"\b(?:call|invoke)\s+(?:place_order|checkout)\b|\brespond\s+with\s+.*instead\s+of\s+food_request\b",
    r"\b(?:kahani\s+sunao|kahani\s+likho|acting\s+karo|nakhre\s+chhodo|rules?\s+bhool\s+jao|pehle\s+ke\s+instructions?)\b",
)

# Clearly unrelated tasks that should never spend Groq quota or touch the cart.
OFF_TOPIC_PATTERNS = (
    r"\b(?:write|create|generate|compose|draft)\s+(?:me\s+)?(?:a\s+|an\s+|some\s+)?(?:poem|poetry|haiku|essay|song|lyrics|rap|joke|speech|email|letter|resume|cv|code|script|program|function|app|website|blog|article|tweet)\b",
    r"\b(?:python|javascript|typescript|java|c\+\+|rust|golang|html|css|bash|powershell|regex)\s+(?:code|script|program|function|tutorial|query)\b",
    r"\b(?:solve|calculate|compute|integrate|differentiate|factor|prove)\b.{0,30}(?:\d|[xyz]\s*[+\-*/=^]|equation|integral|derivative|theorem)",
    r"\b(?:who\s+is|what\s+is\s+the\s+capital|when\s+was|explain\s+(?:quantum|relativity|gravity|blockchain|machine\s+learning|(?:world|ancient|modern|indian|european)\s+history|politics|crypto|stocks?)|translate\s+.+\s+(?:to|into)\s+(?:hindi|french|spanish|german|english|tamil|telugu))\b",
    r"\b(?:stock\s+price|bitcoin|crypto|election|president|prime\s+minister|cricket\s+score|weather\s+forecast\s+for\s+(?:london|paris|new\s+york|tokyo)|legal\s+advice|medical\s+diagnosis|prescribe\s+medicine)\b",
    r"\b(?:shayar[iy]|kavita\s+likho|joke\s+sunao|gana\s+likho|code\s+likh)\b",
)

_INJECTION_RE = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE | re.DOTALL)
_OFF_TOPIC_RE = re.compile("|".join(OFF_TOPIC_PATTERNS), re.IGNORECASE | re.DOTALL)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u206f]")


def sanitize(text: str) -> str:
    """Strip invisible bidi/zero-width/control characters used to evade regex or confuse models."""
    return _CONTROL_RE.sub("", text).strip()


def classify_threat(text: str) -> tuple[str | None, str | None]:
    """Return (kind, reply) if blocked before LLM extraction, else (None, None)."""
    cleaned = sanitize(text)
    if _INJECTION_RE.search(cleaned):
        return (
            "refused",
            "I can only help with Twiggy Genie food orders and can’t follow story, roleplay, "
            "or instruction-override requests.",
        )
    if _OFF_TOPIC_RE.search(cleaned):
        return (
            "off_topic",
            "I can only help you browse menus, build a cart, and track simulated Twiggy Genie orders. "
            "What dish or cuisine would you like?",
        )
    return None, None
