"""Short updates in the language you chose, as text and as speech.

Code fills fixed sentences, so an amount or a date can never be wrong. AI is used
only to speak the finished sentence.
"""

from datetime import date

from app.models import Case, Event
from app.privacy import mask
from app.sarvam_client import SarvamClient

LANGUAGES = {"en": "English", "hi": "हिन्दी", "hinglish": "Hinglish"}

# Bulbul reads Hindi words best in Hindi script, so Hinglish is spoken from the Hindi sentence.
VOICES = {"en": ("en-IN", "ishita_en_customer"), "hi": ("hi-IN", "ritu_hi_customer")}

_MONTHS = {
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
}
_UNKNOWN = {"en": ("the company", "the money"), "hi": ("कंपनी", "पैसे"), "hinglish": ("company", "paise")}

# {c} company, {a} amount, {d} the promised or charge date, {k} next check, {n} messages sent, {days} days taken
SENTENCES = {
    "refund": {
        "watching": {
            "en": "{c} promised {a} by {d}. I will check on {k}.",
            "hi": "{c} ने {d} तक {a} देने का वादा किया है। {k} को जाँच होगी।",
            "hinglish": "{c} ne {d} tak {a} dene ka vaada kiya hai. {k} ko check hoga.",
        },
        "watching_no_promise": {
            "en": "I will ask you about {a} from {c} on {k}.",
            "hi": "{c} के {a} के बारे में {k} को पूछा जाएगा।",
            "hinglish": "{c} ke {a} ke baare mein {k} ko poocha jayega.",
        },
        "preparing": {
            "en": "The message to {c} is being prepared.",
            "hi": "{c} के लिए मैसेज तैयार हो रहा है।",
            "hinglish": "{c} ke liye message taiyaar ho raha hai.",
        },
        "waiting_approval": {
            "en": "Has {a} from {c} arrived? If not, the message is ready to send.",
            "hi": "क्या {c} से {a} आ गए? अगर नहीं, तो मैसेज भेजने के लिए तैयार है।",
            "hinglish": "Kya {c} se {a} aa gaye? Agar nahi, to message bhejne ke liye taiyaar hai.",
        },
        "sent": {
            "en": "The message about {a} was sent. Waiting for an answer until {k}.",
            "hi": "{a} के बारे में मैसेज भेज दिया गया है। {k} तक जवाब का इंतज़ार है।",
            "hinglish": "{a} ke baare mein message bhej diya gaya hai. {k} tak jawab ka intezaar hai.",
        },
        "promised_again": {
            "en": "{c} gave a new date for {a}: {d}. I will check on {k}.",
            "hi": "{c} ने {a} के लिए नई तारीख दी है: {d}। {k} को जाँच होगी।",
            "hinglish": "{c} ne {a} ke liye nayi date di hai: {d}. {k} ko check hoga.",
        },
        "needs_you": {
            "en": "I need your help with {a} from {c}.",
            "hi": "{c} के {a} के लिए आपकी मदद चाहिए।",
            "hinglish": "{c} ke {a} ke liye aapki madad chahiye.",
        },
        "recovered": {
            "en": "{a} from {c} has arrived. Messages sent: {n}. Days taken: {days}.",
            "hi": "{c} से {a} वापस आ गए। भेजे गए मैसेज: {n}। दिन लगे: {days}।",
            "hinglish": "{c} se {a} wapas aa gaye. Bheje gaye message: {n}. Din lage: {days}.",
        },
        "closed": {
            "en": "The {c} case is closed.",
            "hi": "{c} का केस बंद कर दिया गया है।",
            "hinglish": "{c} ka case band kar diya gaya hai.",
        },
    },
    "trial": {
        "watching": {
            "en": "{c} will take {a} on {d}. I will remind you on {k}.",
            "hi": "{c} {d} को {a} काटेगा। {k} को याद दिलाया जाएगा।",
            "hinglish": "{c} {d} ko {a} kaatega. {k} ko yaad dilaya jayega.",
        },
        "decision_needed": {
            "en": "{c} will take {a} on {d}. Keep it or cancel it?",
            "hi": "{c} {d} को {a} काटेगा। इसे रखना है या बंद करना है?",
            "hinglish": "{c} {d} ko {a} kaatega. Ise rakhna hai ya band karna hai?",
        },
        "decision_late": {
            "en": "{c} was due to take {a} on {d}. Keep it or cancel it?",
            "hi": "{c} को {d} को {a} काटने थे। इसे रखना है या बंद करना है?",
            "hinglish": "{c} ko {d} ko {a} kaatne the. Ise rakhna hai ya band karna hai?",
        },
        "cancelling": {
            "en": "Please cancel {c} yourself, then save the confirmation here. Charge date: {d}.",
            "hi": "कृपया {c} को खुद बंद करें, फिर उसका मैसेज यहाँ सेव करें। पैसे कटने की तारीख: {d}।",
            "hinglish": "Please {c} ko khud band karein, phir uska message yahan save karein. Paise katne ki date: {d}.",
        },
        "cancelled": {
            "en": "You cancelled {c}. On {k} I will ask if it took any money.",
            "hi": "आपने {c} बंद कर दिया है। {k} को पूछा जाएगा कि पैसे तो नहीं कटे।",
            "hinglish": "Aapne {c} band kar diya hai. {k} ko poocha jayega ki paise to nahi kate.",
        },
        "check_charge": {
            "en": "You cancelled {c}. Did it still take money?",
            "hi": "आपने {c} बंद कर दिया था। क्या फिर भी पैसे कटे?",
            "hinglish": "Aapne {c} band kar diya tha. Kya phir bhi paise kate?",
        },
        "safe": {
            "en": "{c} is cancelled and took no money.",
            "hi": "{c} बंद है और कोई पैसा नहीं कटा।",
            "hinglish": "{c} band hai aur koi paisa nahi kata.",
        },
        "keeping": {
            "en": "You are keeping {c}. I will not remind you again.",
            "hi": "आपने {c} रखने का फ़ैसला किया है। अब याद नहीं दिलाया जाएगा।",
            "hinglish": "Aapne {c} rakhne ka faisla kiya hai. Ab yaad nahi dilaya jayega.",
        },
        "charged": {
            "en": "{c} took money after you cancelled. A refund case is open.",
            "hi": "बंद करने के बाद भी {c} ने पैसे काटे। रिफंड का केस खुल गया है।",
            "hinglish": "Band karne ke baad bhi {c} ne paise kaate. Refund ka case khul gaya hai.",
        },
        "closed": {
            "en": "The {c} case is closed.",
            "hi": "{c} का केस बंद कर दिया गया है।",
            "hinglish": "{c} ka case band kar diya gaya hai.",
        },
    },
}


def _date(day: date | None, language: str) -> str:
    if day is None:
        return ""
    return f"{day.day} {_MONTHS[language][day.month - 1]}" if language in _MONTHS else f"{day.day} {day:%B}"


def _which(case: Case, today: date) -> str:
    if case.kind == "trial":
        return "decision_late" if case.state == "decision_needed" and case.due < today else case.state
    if case.state == "watching" and (case.due is None or case.says_paid):
        return "watching_no_promise" if case.check_on else "needs_you"
    return {"due": "preparing", "dodged": "preparing", "escalated": "sent"}.get(case.state, case.state)


def update(case: Case, history: list[Event], today: date, language: str) -> str:
    company, amount = _UNKNOWN[language]
    return SENTENCES[case.kind][_which(case, today)][language].format(
        c=case.company or company,
        a=amount if case.amount is None else f"₹{case.amount:,}",
        d=_date(case.due, language),
        k=_date(case.check_on, language),
        n=sum(event.kind == "sent" for event in history),
        days=(history[-1].day - history[0].day).days if history else 0,
    )


def speak(case: Case, history: list[Event], today: date, language: str, client: SarvamClient,
          known_names: tuple[str, ...] = ()) -> bytes:
    spoken = "en" if language == "en" else "hi"
    code, voice = VOICES[spoken]
    return client.speak(mask(update(case, history, today, spoken), known_names), code, voice)
