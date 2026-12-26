"""Common Roman Hindi requests. Never infer approval from part of a sentence."""
import re


def normalize(text):
    t = text.casefold().strip(" .!")
    exact = {
        "haan": "yes", "haan ji": "yes", "haan kar do": "yes", "haan ji, order kar do": "yes",
        "haan ji order kar do": "yes", "haan order kar do": "yes",
        "nahi": "no", "nahin": "no", "mat karo": "no",
        "mera order kahan hai": "track", "khana kahan hai": "track",
        "order cancel karo": "cancel my order", "wahi dobara": "my usual",
        "cart dikhao": "review cart", "cart khali karo": "clear cart",
    }
    if t in exact:
        return exact[t], True
    if re.fullmatch(r"(?:isko |ise |quantity )?(ek|do|teen|chaar|\d+) kar (?:do|dena)", t):
        qty = re.search(r"\b(ek|do|teen|chaar|\d+)\b", t)[1]
        return "make it " + {"ek":"1", "do":"2", "teen":"3", "chaar":"4"}.get(qty, qty), True
    if re.search(r"\b(?:kam (?:teekha|tikha|spicy)|mirch kam)\b", t) and re.search(
            r"badal|swap|iski jagah|kar do", t):
        return "swap it for something less spicy", True
    hindi = bool(re.search(r"\b(bhai|chahiye|manga|mangao|andar|teekha|tikha|bina|bagair|nahi|nahin|"
                           r"kuch|dikhao|nashta|khana|mein|rupaye|bhejo|shakahari|mujhe|lao|"
                           r"moongfali|mungfali|doodh|dudh|anda|ande|mirchi|batao|dedo|karo|kar do|"
                           r"wala|ek|teen|chaar)\b", t))
    if not hindi and not re.match(r"^do (?:dosa|masala|paneer|biryani|idli|veg|chicken|paratha|vada|chole|roll|bowl|salad|thali)\b", t):
        return text, False
    t = re.sub(r"(?:₹\s*)?(\d+)\s*(?:rupaye|rupees|rs)?\s*(?:ke andar|se kam|tak)", r"under \1", t)
    t = re.sub(r"\b(moongfali|mungfali)\b", "peanut", t)
    t = re.sub(r"\b(doodh|dudh)\b", "dairy", t)
    t = re.sub(r"\b(anda|ande)\b", "egg", t)
    # Negate every allergen listed before a trailing Hindi negation ("moongfali aur doodh ke bina").
    allergen_word = r"(?:peanuts?|tree[ _-]?nuts?|cashews?|almonds?|egg|gluten|dairy|milk|soy|soya|nuts?|shellfish|prawns?|shrimp|crab)"
    t = re.sub(
        rf"({allergen_word}(?:\s*(?:,|aur|or|and)\s*{allergen_word})*)\s+(?:ke\s+bina|bina|bagair|mat\s+dalna|se\s+allergy|nahin|nahi)\b",
        lambda m: " ".join("without " + w for w in re.findall(allergen_word, m[1])),
        t,
    )
    t = re.sub(r"\b(bina|bagair)\b", "without", t)
    # Handle trailing spice negation before mapping teekha/tikha -> spicy.
    t = re.sub(r"\b(?:zyada\s+)?(?:teekha|tikha|spicy|mirchi)\s+(?:nahi|nahin|mat|kam)\b", "mild", t)
    t = re.sub(r"\b(kam teekha|kam tikha|mirchi kam|kam spicy)\b", "mild", t)
    t = re.sub(r"\b(teekha|tikha|chatpata|teekhi|tikhi)\b", "spicy", t)
    t = re.sub(r"\bshakahari\b", "vegetarian", t)
    t = re.sub(r"\bnashta\b", "breakfast", t)
    t = re.sub(r"\bkhana\b", "meal", t)
    t = re.sub(r"\bkar (?:do|dena)\b", "", t).strip()
    t = re.sub(r"^(?:(?:bhai|mujhe|please) +)+", "", t)
    t = re.sub(r"^(ek|do|teen|chaar) ", lambda m: {
        "ek":"one ", "do":"two ", "teen":"three ", "chaar":"four "}[m[1]], t)
    # Translated text must never become an accidental authorization.
    if t in {"yes", "confirm", "yes please", "haan", "ha", "yes place it"}:
        return text, True
    return t, True


def localize(turn):
    kind = turn["kind"]
    if kind in ("preview", "confirm_again"):
        c = turn["cart"]
        lines = ", ".join(f"{i['quantity']} × {i['name']}" for i in c["items"])
        prompt = "₹2,000 se zyada hai. Dobara confirm karein?" if kind == "confirm_again" else "Demo order kar doon?"
        return (f"{lines} · ₹{c['total']} · {c['eta_minutes']} min · "
                f"{c['address']}, {c['city']}. {prompt} Haan ya nahi.")
    if kind == "placed":
        return f"₹{turn['order']['total']} ka demo order ho gaya. Status ke liye “track” likhein."
    if kind == "tracking":
        return "Aapke order ka status: " + turn["order"]["status"].replace("_", " ").lower()
    if kind == "declined":
        return "Order nahi kiya. Cart dekhne ke liye “cart dikhao” likhein."
    if kind == "alternative":
        return "Yeh option nahi mila. " + turn["reply"]
    if kind == "clarify":
        return "Kaunsi dish chahiye?" if "dish" in turn["reply"] else turn["reply"]
    return turn["reply"]
