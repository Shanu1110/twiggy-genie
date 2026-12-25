"""One LangGraph invocation per turn. Only exact replies can enter checkout."""
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .guardrails import classify_threat, sanitize
from .intent import extract, parse


class Turn(TypedDict, total=False):
    text: str
    memory: dict
    route: str
    reply: str
    kind: str
    usage: dict
    cart: dict
    order: dict


def answer(kind, reply, memory=None, **extra):
    return dict(kind=kind, reply=reply, memory=memory or {}, **extra)


def public_cart(data):
    return {k: data[k] for k in ("items", "total", "eta_minutes", "restaurant_id", "address", "city")
            if k in data}


def show(data, memory):
    items = ", ".join(f"{i['quantity']} × {i['name']}" for i in data["items"])
    second = data.get("confirmation_step") == 2
    prefix = "This exceeds ₹2,000. Please confirm again. " if second else ""
    reply = (f"{prefix}{items} · ₹{data['total']} · {data['eta_minutes']} min to "
             f"{data['address']}, {data['city']}. Place this simulated order? Reply yes or no.")
    return answer("confirm_again" if second else "preview", reply,
                  {**memory, "pending": data["confirmation_id"], "pending_expires": data["expires_at"]},
                  cart=public_cart(data))


def keep_limits(memory):
    return {"limits": memory["limits"]} if memory.get("limits") else {}


def route(state):
    raw = state["text"].lower().strip(" .!")
    if "?" in raw:
        return {"route": "select"}
    text = raw.replace(",", "")
    if text in {"yes", "confirm", "yes please", "haan", "ha", "yes place it",
                "yes place the order", "yes go ahead"}:
        return {"route": "confirm"}
    if text in {"no", "no thanks", "stop", "nahi", "cancel", "clear cart"}:
        return {"route": "decline"}
    if text in {"track", "track my order", "where is my food", "order status", "cancel my order"}:
        return {"route": "order"}
    return {"route": "select"}


def build_graph(tool):
    async def checked_preview(memory):
        data = await tool("preview_order")
        limits = memory.get("limits", {})
        conflict = (data["total"] > limits.get("budget", 100000)
                    or data["eta_minutes"] > limits.get("eta", 10**9)
                    or any(set(item["allergens"]).intersection(limits.get("exclude", []))
                           for item in data["items"]))
        if limits.get("diet"):
            from .commerce import suitable
            from types import SimpleNamespace
            menu = await tool("get_menu", restaurant_id=data["restaurant_id"])
            allowed = {d["id"] for d in menu["items"]
                       if suitable(SimpleNamespace(**d), limits["diet"], limits.get("exclude", []))}
            conflict |= any(item["dish_id"] not in allowed for item in data["items"])
        if conflict:
            return answer("refused", "This cart conflicts with your current restrictions. "
                          "Change the items or clear the cart before ordering.", memory, cart=public_cart(data))
        return show(data, memory)

    async def confirm(state):
        memory = state["memory"]
        if not memory.get("pending"):
            return answer("clarify", "There’s no active preview. What would you like to order?", memory)
        result = await tool("place_order", confirmation_id=memory["pending"])
        if result["status"] == "CONFIRM_AGAIN":
            return show(result, memory)
        return answer("placed", f"Simulated order placed for ₹{result['total']}. Say “track” for updates.",
                      keep_limits(memory), order=result)

    async def decline(state):
        memory = state["memory"]
        text = state["text"].lower().strip(" .!?")
        if text == "clear cart":
            return answer("cleared", "Cart cleared.", keep_limits(memory), cart=await tool("clear_cart"))
        if text == "cancel" and not memory.get("pending"):
            return answer("clarify", "No active preview. Say “cancel my order” to cancel your latest order, "
                          "or “clear cart” to empty your cart.", keep_limits(memory))
        return answer("declined", "No order placed. Your cart is unchanged. Say “review cart” to resume.",
                      {k: v for k, v in memory.items() if k not in ("pending", "pending_expires")})

    async def order(state):
        recent = (await tool("recent_order"))["order"]
        if not recent:
            return answer("clarify", "I found no active or past orders. What would you like to try?",
                          keep_limits(state["memory"]))
        action = "cancel_order" if state["text"].lower().startswith("cancel") else "track_order"
        result = await tool(action, order_id=recent["order_id"])
        return answer("tracking", "Order status: " + result["status"].replace("_", " ").lower(),
                      keep_limits(state["memory"]), order=result)

    async def select(state):
        text = sanitize(state["text"]).lower().strip(" .!?")
        memory = {k: v for k, v in state["memory"].items() if k not in ("pending", "pending_expires")}
        if "?" in state["text"] and text in {"yes", "haan", "ha", "confirm", "yes please", "ok", "okay"}:
            return answer("clarify", "I won’t place an order from a question. "
                          "Say “review cart” to inspect your cart, or tell me what dish you’d like.", memory)
        threat_kind, threat_reply = classify_threat(state["text"])
        if threat_kind:
            return answer(threat_kind, threat_reply, memory)
        cart = await tool("view_cart")
        current = cart["items"]
        if text in {"review cart", "checkout", "preview", "show cart"}:
            if not current:
                return answer("clarify", "Your cart is empty. What dish would you like?")
            return await checked_preview(memory)
        if re.match(r"^remove\s+", text) and current:
            needle = re.sub(r"^remove\s+(?:the\s+)?", "", text).strip()
            matches = [item for item in current if needle and needle in item["name"].lower()]
            if len(matches) != 1:
                return answer("clarify", "Which item should I remove from your cart?", memory, cart=cart)
            updated = await tool("remove_from_cart", dish_id=matches[0]["dish_id"])
            if not updated["items"]:
                return answer("cleared", f"Removed {matches[0]['name']}. Your cart is now empty.",
                              keep_limits(memory), cart=updated)
            return await checked_preview(memory)
        usual = bool(re.search(r"\busual\b", text)) or text in {"repeat my order", "reorder"}
        swap = bool(re.search(r"\bswap\b|\breplace\b|less spicy|instead", text))
        edit = bool(re.search(r"^make (it|that)|^change .*to|^double it", text))
        append = bool(current and not (edit or swap) and re.search(r"^(?:also )?add\b|\balso\b|\btoo\b", text))
        if (edit or swap) and len(current) != 1:
            return answer("clarify", "Which dish would you like to change?", memory)
        trying = text == "try alternative" and memory.get("alternative")
        if trying:
            preferred = {"dish_id": trying[0], "quantity": trying[1]}
        elif usual:
            last = (await tool("recent_order"))["order"]
            if not last or not last["items"]:
                return answer("clarify", "I couldn’t find a previous order to repeat. What would you like to try?", memory)
            if len(last["items"]) > 1:
                if current:
                    return answer("clarify", "Clear your cart first to repeat your last multi-item order.", memory, cart=cart)
                for item in last["items"]:
                    await tool("add_to_cart", dish_id=item["dish_id"], quantity=item["quantity"])
                return await checked_preview(memory)
            preferred = last["items"][0]
        else:
            preferred = None
        part = re.split(r"\b(?:for|with)\b", text)[-1] if swap else text
        local_p = parse(part)
        if text == "double it" or usual or trying or (edit and local_p.quantity is not None):
            p, usage = local_p, {"mode": "rules"}
        else:
            p, usage = await extract(part)
        if usage.get("off_topic") and not (edit or swap or append or usual or trying):
            return answer("off_topic",
                          "I can only help you browse menus, build a cart, and track simulated Twiggy Genie orders. "
                          "What dish or cuisine would you like?",
                          memory, usage=usage)
        if text == "double it":
            p.quantity = current[0]["quantity"] * 2
        if edit and p.quantity is None:
            return answer("clarify", "How many portions should I set?", memory, usage=usage)
        if not (edit or swap or append or usual or trying or p.terms or p.restaurant or p.spicy or p.mild or p.diet
                or re.search(r"\b(breakfast|lunch|dinner|snack|meal)\b", text)):
            limits = dict(memory.get("limits", {}))
            limits["exclude"] = sorted(set(limits.get("exclude", []) + p.exclude))
            for name in ("budget", "eta"):
                value = getattr(p, name)
                if value is not None:
                    limits[name] = min(value, limits.get(name, value))
            return answer("clarify", "What dish or cuisine would you like?",
                          {**memory, "limits": limits}, usage=usage)
        if current and trying and len(current) == 1:
            swap = True
        qty = p.quantity if p.quantity is not None else (
            preferred["quantity"] if preferred else 1 if append else current[0]["quantity"] if current else 1)
        if not 1 <= qty <= 99:
            return answer("clarify", "How many portions would you like, from 1 to 99?", memory)
        limits = dict(memory.get("limits", {}))
        for name in ("budget", "eta"):
            value = getattr(p, name)
            if value is not None:
                limits[name] = min(value, limits.get(name, value))
        limits["exclude"] = sorted(set(limits.get("exclude", []) + p.exclude))
        if p.diet and (not limits.get("diet") or
                       ["jain", "veg", "eggetarian", "nonveg"].index(p.diet) <
                       ["jain", "veg", "eggetarian", "nonveg"].index(limits["diet"])):
            limits["diet"] = p.diet
        if limits.get("budget", 100000) < qty or limits.get("eta", 1) < 1:
            return answer("refused", "I can’t meet that budget or delivery time.", {**memory, "limits": limits})
        if current and not (edit or swap or append):
            return answer("clarify", "Your cart has items. Would you like to add from this restaurant, swap the dish, or clear the cart?",
                          {**memory, "limits": limits}, cart=cart, usage=usage)
        args = dict(include_items=True, quantity=qty, diet=limits.get("diet"), exclude=limits["exclude"],
                    max_eta=limits.get("eta"), min_spice=4 if p.spicy else 0)
        if "budget" in limits:
            remaining = limits["budget"] - (cart["total"] if append else 0)
            if remaining < qty:
                return answer("refused", "Adding that exceeds your current budget.", {**memory, "limits": limits}, cart=cart)
            args["max_price"] = remaining // qty
        stores = (await tool("search_restaurants", **args))["restaurants"]
        if append:
            stores = [s for s in stores if s["id"] == cart["restaurant_id"]]
        choices, alternatives = [], []
        for store in stores:
            if p.restaurant and p.restaurant.lower() != store["name"].lower():
                continue
            for dish in store["matches"]:
                words = (dish["name"] + " " + store["cuisine"]).lower()
                if preferred and dish["id"] != preferred["dish_id"]:
                    continue
                if edit and dish["id"] != current[0]["dish_id"]:
                    continue
                if swap and dish["id"] == current[0]["dish_id"]:
                    continue
                if p.mild and dish["spice_level"] >= min(3, memory.get("spice", 3) if swap else 3):
                    continue
                if not all(t in words for t in p.terms):
                    alternatives.append((dish, store))
                    continue
                choices.append((dish, store))
        if not choices:
            reason = "No open restaurant matches that request within your location, diet and budget."
            if p.restaurant:
                reason = "I couldn’t find that restaurant with a matching menu in your city."
            if alternatives:
                other, vendor = max(alternatives, key=lambda pair: (
                    sum(t in pair[0]["name"].lower() for t in p.terms),
                    pair[0]["rating"], -pair[0]["price"]))
                suggestion = (f" Would {qty} × {other['name']} from {vendor['name']} "
                              f"for ₹{qty * other['price']} work instead? Say “try alternative” to preview.")
                return answer("alternative", reason + suggestion, {
                    **memory, "limits": limits, "alternative": [other["id"], qty]}, usage=usage)
            return answer("alternative", reason + " Would you like a different dish?",
                          {**memory, "limits": limits}, usage=usage)
        dish, store = min(choices, key=lambda pair: (
            pair[1]["cuisine"] == "Desserts" and "dessert" not in p.terms,
            pair[0]["price"], -pair[0]["rating"],
                                                     pair[0]["eta_minutes"], pair[0]["id"]))
        if swap:
            await tool("replace_cart_item", old_dish_id=current[0]["dish_id"],
                       dish_id=dish["id"], quantity=qty)
        else:
            await tool("update_cart_item" if edit else "add_to_cart", dish_id=dish["id"], quantity=qty)
        result = await checked_preview({"spice": dish["spice_level"], "limits": limits})
        result["reply"] = store["name"] + " · " + result["reply"]
        result["usage"] = usage
        return result

    graph = StateGraph(Turn)
    graph.add_node("route_turn", route)
    graph.add_edge(START, "route_turn")
    nodes = {"confirm": confirm, "decline": decline, "order": order, "select": select}
    for name, node in nodes.items():
        graph.add_node(name, node)
        graph.add_edge(name, END)
    graph.add_conditional_edges("route_turn", lambda state: state["route"], {k: k for k in nodes})
    return graph.compile()
