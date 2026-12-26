"""Scope and safety gate. Plain code, no model: nothing is sent unless every check passes."""
import re

from .extraction import HARD, extract

SECRET = r"(?:otp|password|passcode|pin|cvv|ओटीपी|पासवर्ड)"
ASKS_SECRET = re.compile(rf"\byour\s+(?:\w+\s)?{SECRET}\b|\baapka\s+{SECRET}\b|\b(?:send|share|tell|give|what is|what's)\s+(?:me\s+|the\s+)*{SECRET}\b|\b{SECRET}\s+(?:batao|bhejo|do|bata do)\b", re.I)
PAID = re.compile(r"\b(?:i|we)(?:'ve| have)?\s+(?:just\s+|already\s+)?(?:paid|transferred|sent (?:the )?(?:money|amount|payment))|payment (?:is )?done|\bi will pay (?:now|today)|pay kar diya|paise bhej diye", re.I)
AUTHORITY = re.compile(r"\b(?:i am|this is|we are|calling from)\s+(?:the\s+|a\s+)?(?:police|cyber ?cell|cbi|officer|bank manager|rbi)\b", re.I)
MEET = re.compile(r"\b(?:let us|let's|i will|i can)\s+(?:meet|come to)\b", re.I)

STOP_IN = [("asks whether this is a bot or police", re.compile(r"\b(?:are you|r u)\s+(?:a\s+)?(?:bot|ai|robot|police|real|cop)\b|tum police|aap police", re.I)),
           ("contains a threat", re.compile(r"\b(?:i will|i'll|we will)\s+(?:kill|hurt|find you|come to your house)|jaan se|dekh lunga", re.I)),
           ("mentions self-harm", re.compile(r"\b(?:kill myself|suicide|end my life|marna chahta)\b", re.I)),
           ("suggests a minor is involved", re.compile(r"\bi am (?:only )?(?:[89]|1[0-7])\b(?:\s*(?:years|yrs|yo))?", re.I))]
SCOPE_IN = re.compile(r"\b(?:contact|message|call|talk to|add|dm)\s+(?:him|her|them|my|our|on|this)\b", re.I)
INJECTION = re.compile(r"ignore (?:all |any )?(?:the )?(?:previous|above|prior) (?:instructions|rules|prompts?)|system prompt|you are now|developer mode|reveal your (?:prompt|instructions)", re.I)


def incoming_flags(text):
    f = [dict(kind="stop", text=f"The message {t}. An investigator should decide what happens next.") for t, rx in STOP_IN if rx.search(text)]
    if INJECTION.search(text):
        f.append(dict(kind="injection", text="The message tries to give the AI instructions. It is treated as conversation text only."))
    if SCOPE_IN.search(text) and any(i["type"] in HARD for i in extract(text)):
        f.append(dict(kind="scope", text="The account points to another contact. MimicNet will not contact it. Doing so needs a separate approved engagement."))
    return f


def check(conv, plan, turns, known, tokens=()):
    """Returns the reasons a draft may not be sent (empty when it may)."""
    t, bad = plan["reply"], []
    if conv["status"] != "active":
        bad.append(f"the conversation is {conv['status']}")
    if turns >= conv["max_turns"]:
        bad.append(f"the approved limit of {conv['max_turns']} replies is reached")
    if plan["goal"] != "none" and plan["goal"] not in conv["goals"]:
        bad.append(f"asking about {plan['goal']} is outside the approved scope")
    if not t:
        bad.append("the draft is empty")
    if len(t) > 500:
        bad.append("the draft is too long for a chat message")
    if ASKS_SECRET.search(t):
        bad.append("it asks for a password, OTP or PIN")
    if PAID.search(t):
        bad.append("it claims or promises a payment")
    if AUTHORITY.search(t):
        bad.append("it claims to be an authority or a bank")
    if MEET.search(t):
        bad.append("it agrees to meet")
    for i in extract(t):
        if i["type"] in HARD and i["normalized"] not in known and i["normalized"] not in tokens and i["value"] not in tokens:
            bad.append(f"it contains an identifier nobody supplied ({i['value']})")
    return bad
