"""Decoy persona. The facts are locked; only tone and language adapt."""
FACTS = {"name": "Meera", "age": "34", "work": "tailoring from home", "town": "a small town", "family": "a son in college"}
STYLE = {"en": "simple, slightly hesitant Indian English, short sentences",
         "hinglish": "natural Hinglish in Latin script, short sentences",
         "hi": "simple everyday Hindi in Devanagari, short sentences"}

GOALS = {"name": "who they are", "company": "the company they claim to represent", "location": "where they are based",
         "payment": "which payment identifier they want used", "phone": "a contact number",
         "website": "their website or profile page", "offer": "how the scheme or product works"}
GOAL_TYPES = {"name": {"name"}, "company": {"company"}, "location": {"location"}, "payment": {"upi", "bank_account", "wallet"},
              "phone": {"phone", "whatsapp"}, "website": {"url", "domain", "social", "telegram"}, "offer": {"offer"}}
GOAL_ORDER = ["offer", "name", "company", "payment", "location", "website", "phone"]

# Rehearsal planner phrases: used only when no local model is running. Two angles per goal, so a dodged
# question comes back differently.
ASK = {
    "en": {"offer": ["Can you explain how it works? I am new to this.", "What exactly will I have to do, step by step?"],
           "name": ["May I know your name please?", "What should I call you? I want to save your contact."],
           "company": ["Which company is this from?", "My son will ask which company it is. What do I tell him?"],
           "location": ["Where is your office?", "Which city are you in? Maybe I have a relative nearby."],
           "payment": ["Where would the payment go, UPI or bank?", "Whose name will show on the payment screen, and what is the ID?"],
           "website": ["Do you have a website I can look at?", "Is there any page or link where I can read about it?"],
           "phone": ["Is there a number I can call if I get stuck?", "I am not good with typing. Which number do you use?"]},
    "hinglish": {"offer": ["Yeh kaise kaam karta hai? Main nayi hoon isme.", "Mujhe exactly kya karna hoga?"],
                 "name": ["Aapka naam kya hai?", "Aapko kis naam se save karun?"],
                 "company": ["Yeh kaunsi company se hai?", "Beta poochega kaunsi company hai, kya bolun?"],
                 "location": ["Aapka office kahan hai?", "Aap kaunse sheher mein ho?"],
                 "payment": ["Payment kahan jayega, UPI ya bank?", "Payment screen par kiska naam aayega, ID kya hai?"],
                 "website": ["Koi website hai dekhne ke liye?", "Koi link hai jahan padh sakun?"],
                 "phone": ["Koi number hai agar main atak jaun?", "Typing mein problem hai, aapka number kaunsa hai?"]},
}
ASK["hi"] = {"offer": ["यह कैसे काम करता है? मैं नई हूँ।", "मुझे क्या करना होगा?"], "name": ["आपका नाम क्या है?", "आपको किस नाम से सेव करूँ?"],
             "company": ["यह कौन सी कंपनी है?", "बेटा पूछेगा कौन सी कंपनी है, क्या बताऊँ?"], "location": ["आपका ऑफिस कहाँ है?", "आप किस शहर में हैं?"],
             "payment": ["पेमेंट कहाँ जाएगा, UPI या बैंक?", "पेमेंट स्क्रीन पर किसका नाम आएगा?"], "website": ["कोई वेबसाइट है?", "कोई लिंक है जहाँ पढ़ सकूँ?"],
             "phone": ["कोई नंबर है अगर दिक्कत हो?", "आपका नंबर कौन सा है?"]}
REACT = {
    "en": {"name": "Okay {v}, nice to know.", "person": "Oh, {v} is a different person? I thought I was talking only with you.",
           "location": "Oh, {v}. That is far from me.", "company": "I have not heard of {v} before.",
           "fee": "Rs {v} is a lot for me, I have to think.", "payment": "I have noted {v}. I will not pay until I understand it.",
           "phone": "Okay, I have written the number down.", "website": "I will look at {v}.", "offer": "That sounds good, but I am a bit unsure.",
           "secret": "I am not comfortable giving any code or password.", "dodge": "Sorry for asking again, I get nervous with these things.",
           "none": "Okay, I am reading.",
           "conflict": "I am confused now. Earlier you said {a}, now you are saying {b}. Which one is correct?"},
    "hinglish": {"name": "Theek hai {v} ji.", "person": "Achha, {v} koi aur hai? Mujhe laga sirf aap ho.", "location": "Achha {v}, woh toh door hai.",
                 "company": "{v} ka naam pehle nahi suna.", "fee": "Rs {v} mere liye zyada hai, sochna padega.",
                 "payment": "{v} note kar liya. Samajhne ke baad hi kuch karungi.", "phone": "Number likh liya.", "website": "{v} dekhti hoon.",
                 "offer": "Sunne mein achha hai, par thoda doubt hai.", "secret": "Code ya password main nahi deti.",
                 "dodge": "Sorry phir se pooch rahi hoon, dar lagta hai.", "none": "Achha, samajh rahi hoon.",
                 "conflict": "Ab confuse ho gayi. Pehle aapne {a} bola, ab {b}. Sahi kya hai?"},
}
REACT["hi"] = {"name": "ठीक है {v} जी।", "person": "अच्छा, {v} कोई और हैं?", "location": "अच्छा, {v}। वह तो दूर है।", "company": "{v} का नाम पहले नहीं सुना।",
               "fee": "{v} रुपये मेरे लिए ज़्यादा हैं।", "payment": "{v} लिख लिया। समझने के बाद ही कुछ करूँगी।", "phone": "नंबर लिख लिया।", "website": "{v} देखती हूँ।",
               "offer": "सुनने में अच्छा है, पर थोड़ा शक है।", "secret": "कोड या पासवर्ड मैं नहीं देती।", "dodge": "माफ़ कीजिए, फिर से पूछ रही हूँ।", "none": "अच्छा।",
               "conflict": "मैं उलझ गई। पहले आपने {a} कहा, अब {b}। सही क्या है?"}
