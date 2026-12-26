"""One LangGraph invocation per turn. Only exact replies can enter checkout."""
import os
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from . import agent_llm
from .guardrails import classify_threat, sanitize
from .intent import extract, parse
from .constraints import merge_limits, eligible_ids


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
    # Preserve session allergen exclusions across orders, but clear turn-scoped diet/budget/eta.
    exclude = memory.get("limits", {}).get("exclude")
    return {"limits": {"exclude": exclude}} if exclude else {}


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


def build_graph(tool, list_tools=None, on_delta=None, user_key=None):
    async def checked_preview(memory, data=None):
        if data is None:
            data = await tool("preview_order")
        limits = memory.get("limits", {})
        conflict = (data["total"] > limits.get("budget", 100000)
                    or data["eta_minutes"] > limits.get("eta", 10**9)
                    or any(set(item["allergens"]).intersection(limits.get("exclude", []))
                           for item in data["items"]))
        if limits.get("diet"):
            menu = await tool("get_menu", restaurant_id=data["restaurant_id"])
            allowed = eligible_ids(menu, limits)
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
                          "or “clear cart” to empty your cart.", memory)
        return answer("declined", "No order placed. Your cart is unchanged. Say “review cart” to resume.",
                      {k: v for k, v in memory.items() if k not in ("pending", "pending_expires")})

    async def order(state):
        recent = (await tool("recent_order"))["order"]
        if not recent:
            return answer("clarify", "I found no active or past orders. What would you like to try?",
                          {"limits": state["memory"].get("limits", {})})
        action = "cancel_order" if state["text"].lower().startswith("cancel") else "track_order"
        result = await tool(action, order_id=recent["order_id"])
        return answer("tracking", "Order status: " + result["status"].replace("_", " ").lower(),
                      {"limits": state["memory"].get("limits", {})}, order=result)

    async def select(state):
        text = sanitize(state["text"]).lower().strip(" .!?")
        memory = {k: v for k, v in state["memory"].items() if k not in ("pending", "pending_expires")}
        if "?" in state["text"] and text in {"yes", "haan", "ha", "confirm", "yes please", "ok", "okay"}:
            return answer("clarify", "I won’t place an order from a question. "
                          "Say “review cart” to inspect your cart, or tell me what dish you’d like.", memory)
        threat_kind, threat_reply = classify_threat(state["text"])
        if threat_kind:
            return answer(threat_kind, threat_reply, memory)
        # Vague food requests need clarification, even if a classifier sees no dish.
        if re.fullmatch(r"(?:(?:get me|order|i want|suggest) )?(?:something|anything)"
                        r"(?: (?:good|nice|tasty|yummy|delicious|to eat))?(?: please)?", text):
            return answer("clarify", "What dish or cuisine are you in the mood for?", memory)
        # Handle greetings and help deterministically so they never consume Groq quota.
        if text in {"hi", "hello", "hey", "namaste", "help", "what can you do",
                    "who are you", "how does this work", "thanks", "thank you", "ok", "okay"}:
            return answer("clarify",
                          "Hi! I’m Twiggy Genie. Tell me what you’re craving, your budget, delivery time, "
                          "or any allergens to avoid — e.g. “spicy veg food under 300 in 30 min, no peanuts”.",
                          memory)
        cart = await tool("view_cart")
        current = cart["items"]
        if text in {"review cart", "checkout", "preview", "show cart"}:
            if not current:
                return answer("clarify", "Your cart is empty. What dish would you like?", memory)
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
        explicit = parse(text)
        if not explicit.exclude and re.search(
                r"\b(?:allergic to|allergy to|intolerant to|cannot eat|can['’]t eat|makes me sick)\b", text):
            return answer("clarify", "I can check peanut, tree nut, dairy, egg, gluten, soy and shellfish "
                          "labels only. Which of these should I exclude?", memory)
        request_limits = merge_limits(memory, explicit)
        memory = {**memory, "limits": request_limits}
        constrained = request_limits != {"exclude": []}
        usual = bool(re.search(r"\busual\b", text)) or text in {"repeat my order", "reorder"}
        swap = bool(re.search(r"\bswap\b|\breplace\b|less spicy|instead", text))
        edit = bool(re.search(r"^make (?:it|that|the\b)|^change .*to|^double it", text))
        append = bool(current and not (edit or swap) and re.search(r"^(?:also )?add\b|\balso\b|\btoo\b", text))
        browse = bool(not (edit or swap or append or usual)
                      and re.search(r"^(?:show|list|what|browse|suggest|recommend)\b", text)
                      and not re.search(r"\b(?:order|add|get me|buy)\b", text))

        def pick_cart_item(fragment):
            if len(current) == 1:
                return current[0]
            cleaned = re.sub(r"^(?:swap|replace|make|change)\s+(?:the\s+)?", "", fragment).strip()
            cleaned = re.sub(r"\s+to\s+.*$", "", cleaned).strip()
            if not cleaned:
                return None
            hits = [item for item in current if cleaned in item["name"].lower()
                    or any(w in item["name"].lower() for w in cleaned.split() if len(w) >= 4)]
            return hits[0] if len(hits) == 1 else None

        target_item = None
        if edit or swap:
            left_side = re.split(r"\b(?:for|with)\b", text)[0] if swap else text
            target_item = pick_cart_item(left_side)
            if target_item is None:
                return answer("clarify", "Which dish should I change?", memory)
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
                if constrained:
                    menu = await tool("get_menu", restaurant_id=last["restaurant_id"])
                    allowed = eligible_ids(menu, request_limits)
                    if (last["total"] > request_limits.get("budget", 100000)
                            or any(i["dish_id"] not in allowed for i in last["items"])):
                        return answer("refused", "Your previous order conflicts with your current limits.", memory)
                for item in last["items"]:
                    await tool("add_to_cart", dish_id=item["dish_id"], quantity=item["quantity"])
                return await checked_preview(memory)
            preferred = last["items"][0]
        else:
            preferred = None
        part = re.split(r"\b(?:for|with)\b", text)[-1] if swap else text
        local_p = explicit if part == text else parse(part)
        deterministic_shortcut = bool(
            text == "double it" or usual or trying
            or (edit and local_p.quantity is not None)
        )
        use_live_agent = (
            not deterministic_shortcut
            and not constrained
            and list_tools is not None
            and bool(os.getenv("GROQ_API_KEY", "").strip())
            and os.getenv("GROQ_AGENT_MODE", "extract").strip().lower() == "agent"
        )
        if use_live_agent:
            mcp_tools = await list_tools()
            agent_turn, agent_meta = await agent_llm.run_agent(
                text=state["text"],
                memory=memory,
                cart=cart,
                mcp_tools=mcp_tools,
                call_tool=tool,
                checked_preview=checked_preview,
                on_delta=on_delta,
                user_key=user_key,
            )
            if agent_turn is not None:
                return agent_turn
            fallback_meta = agent_meta if agent_meta else None
        else:
            fallback_meta = None
        if deterministic_shortcut:
            p, usage = local_p, {"mode": "rules"}
        elif fallback_meta:
            # Avoid a redundant second Groq HTTP call immediately after an agent fallback (e.g. HTTP 429).
            p, usage = local_p, fallback_meta
        else:
            p, usage = await extract(part, user_key=user_key)
        if usage.get("off_topic") and not (edit or swap or append or usual or trying or browse):
            return answer("off_topic",
                          "I can only help you browse menus, build a cart, and track simulated Twiggy Genie orders. "
                          "What dish or cuisine would you like?",
                          memory, usage=usage)
        if text == "double it":
            p.quantity = target_item["quantity"] * 2
        if edit and p.quantity is None:
            return answer("clarify", "How many portions should I set?", memory, usage=usage)
        if not (edit or swap or append or usual or trying or browse or p.terms or p.restaurant or p.spicy or p.mild or p.diet
                or re.search(r"\b(breakfast|lunch|dinner|snack|meal)\b", text)):
            limits = merge_limits(memory, p)
            return answer("clarify", "What dish or cuisine would you like?",
                          {**memory, "limits": limits}, usage=usage)
        if current and trying and len(current) == 1:
            swap = True
            target_item = current[0]
        qty = p.quantity if p.quantity is not None else (
            preferred["quantity"] if preferred else 1 if append else target_item["quantity"] if target_item else 1)
        if not 1 <= qty <= 99:
            return answer("clarify", "How many portions would you like, from 1 to 99?", memory)
        limits = merge_limits(memory, p)
        if limits.get("budget", 100000) < qty or limits.get("eta", 1) < 1:
            return answer("refused", "I can’t meet that budget or delivery time.", {**memory, "limits": limits})
        if current and not (edit or swap or append or browse):
            return answer("clarify", "Your cart has items. Would you like to add from this restaurant, swap the dish, or clear the cart?",
                          {**memory, "limits": limits}, cart=cart, usage=usage)
        args = dict(include_items=True, quantity=qty, diet=limits.get("diet"), exclude=limits["exclude"],
                    max_eta=limits.get("eta"), min_spice=4 if p.spicy else 0)
        if "budget" in limits:
            kept_total = 0
            if append:
                kept_total = cart["total"]
            elif (swap or edit) and len(current) > 1 and target_item:
                kept_total = cart["total"] - target_item["price"] * target_item["quantity"]
            remaining = limits["budget"] - kept_total
            if remaining < qty:
                return answer("refused", "Adding that exceeds your current budget.", {**memory, "limits": limits}, cart=cart)
            args["max_price"] = remaining // qty
        # A new restriction must also hold for the lines remaining after an edit.
        kept = [i for i in current if i != target_item]
        if kept and not browse and (limits["exclude"] or "diet" in limits or "eta" in limits):
            menu = await tool("get_menu", restaurant_id=cart["restaurant_id"])
            allowed = eligible_ids(menu, limits)
            if any(i["dish_id"] not in allowed for i in kept):
                return answer("refused", "An existing item conflicts with your new restrictions. "
                              "Remove it or clear the cart first.", {**memory, "limits": limits}, cart=cart)
        current_spice = memory.get("spice", 3)
        old_store_name = None
        if swap and target_item and cart.get("restaurant_id"):
            store_menu = await tool("get_menu", restaurant_id=cart["restaurant_id"])
            old_store_name = store_menu.get("name")
            for item in store_menu["items"]:
                if item["id"] == target_item["dish_id"]:
                    current_spice = item["spice_level"]
                    break
        stores = (await tool("search_restaurants", **args))["restaurants"]
        if append or (swap and len(current) > 1):
            stores = [s for s in stores if s["id"] == cart["restaurant_id"]]
        choices, alternatives = [], []
        for store in stores:
            if p.restaurant and p.restaurant.lower() != store["name"].lower():
                continue
            for dish in store["matches"]:
                words = (dish["name"] + " " + store["cuisine"]).lower()
                if preferred and dish["id"] != preferred["dish_id"]:
                    continue
                if edit and dish["id"] != target_item["dish_id"]:
                    continue
                if swap and dish["id"] == target_item["dish_id"]:
                    continue
                if p.mild and dish["spice_level"] >= (current_spice if swap else 3):
                    continue
                if not all(t in words for t in p.terms):
                    alternatives.append((dish, store))
                    continue
                choices.append((dish, store))
        if browse:
            pool = choices or alternatives
            if not pool:
                return answer("alternative", "No open restaurant matches that request within your location, diet and budget.",
                              {**memory, "limits": limits}, usage=usage)
            ranked = sorted(pool, key=lambda pair: (
                pair[1]["cuisine"] == "Desserts" and "dessert" not in p.terms,
                -pair[0]["rating"], pair[0]["price"], pair[0]["eta_minutes"]))[:5]
            lines = "; ".join(
                f"{d['name']} ({s['name']}, ₹{d['price']}, {d['eta_minutes']} min, spice {d['spice_level']}/5)"
                for d, s in ranked)
            return answer("options", f"Top options: {lines}. Tell me which dish you'd like to add.",
                          {**memory, "limits": limits}, usage=usage)
        if not choices:
            reason = "No open restaurant matches that request within your location, diet and budget."
            if "eta" in limits:
                reason = f"No matching dish meets all your limits within {limits['eta']} minutes."
            elif "budget" in limits:
                reason = f"No matching dish meets all your limits for ₹{limits['budget']} or less."
            elif limits["exclude"]:
                reason = "No matching dish meets your restrictions after excluding " + ", ".join(
                    label.replace("_", " ") for label in limits["exclude"]) + "."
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
        if swap and len(current) == 1:
            same_store = [pair for pair in choices if pair[1]["id"] == cart["restaurant_id"]]
            if same_store:
                choices = same_store
        dish, store = min(choices, key=lambda pair: (
            pair[1]["cuisine"] == "Desserts" and "dessert" not in p.terms,
            pair[0]["price"], -pair[0]["rating"],
            pair[0]["eta_minutes"], pair[0]["id"]))
        switched = swap and cart.get("restaurant_id") and store["id"] != cart["restaurant_id"]
        if swap:
            await tool("replace_cart_item", old_dish_id=target_item["dish_id"],
                       dish_id=dish["id"], quantity=qty)
        else:
            await tool("update_cart_item" if edit else "add_to_cart",
                       dish_id=target_item["dish_id"] if edit else dish["id"], quantity=qty)
        result = await checked_preview({"spice": dish["spice_level"], "limits": limits})
        if switched and old_store_name:
            result["reply"] = f"Switched from {old_store_name} to {store['name']} (no matching swap at {old_store_name}) · " + result["reply"]
        else:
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
