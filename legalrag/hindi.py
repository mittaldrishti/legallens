"""Light Hindi support: Devanagari detection, stop-words and a small legal lexicon (Hindi -> English retrieval terms).
This is a query-side bridge, not machine translation: known legal words are mapped, everything else is kept as-is,
so Hindi documents still match Hindi queries lexically."""
import re

DEVANAGARI = re.compile(r"[ऀ-ॿ]")

STOP_HI = set("का की के को में से पर है हैं था थे थी और या कि यह वह इस उस एक कोई क्या कौन कब कहाँ कैसे कितना कितने कितनी लिए तो भी ही नहीं गया गयी जा सकता सकती सकते होगा होगी होंगे करना करने".split())

LEXICON = {
    "अनुबंध": "agreement contract", "समझौता": "agreement", "करार": "agreement", "समाप्ति": "termination",
    "समाप्त": "terminate", "गोपनीयता": "confidentiality", "गोपनीय": "confidential", "क्षतिपूर्ति": "indemnity",
    "देयता": "liability", "दायित्व": "liability obligation", "भुगतान": "payment", "बकाया": "payment invoice",
    "मध्यस्थता": "arbitration", "विवाद": "dispute", "न्यायालय": "court jurisdiction", "क्षेत्राधिकार": "jurisdiction",
    "शासी": "governing law", "कानून": "law", "सूचना": "notice", "नोटिस": "notice", "अवधि": "term period",
    "किराया": "rent", "किरायेदार": "tenant", "पट्टा": "lease", "जमानत": "deposit", "जमा": "deposit",
    "जुर्माना": "penalty", "हर्जाना": "damages penalty", "नवीनीकरण": "renewal", "नवीकरण": "renewal",
    "प्रतिस्पर्धा": "non-compete competition", "बौद्धिक": "intellectual property", "संपत्ति": "property",
    "वारंटी": "warranty", "गारंटी": "warranty", "बीमा": "insurance", "कर": "tax", "शुल्क": "fee charges",
    "वेतन": "salary compensation", "कर्मचारी": "employee", "नियोक्ता": "employer", "सेवाएं": "services",
    "सेवा": "services", "ग्राहक": "client customer", "विक्रेता": "vendor seller", "खरीदार": "buyer",
    "अपरिहार्य": "force majeure", "डेटा": "data", "गोपनीयता": "privacy confidentiality", "दिन": "days",
    "महीने": "months", "साल": "years", "वर्ष": "years", "रद्द": "cancel terminate", "उल्लंघन": "breach",
    "मुआवजा": "compensation damages", "सीमा": "limit cap", "अधिकतम": "maximum cap",
}


def is_hindi(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(1 for c in letters if DEVANAGARI.match(c)) / len(letters) > 0.3


def to_english_terms(query: str) -> str:
    """Return extra English terms for known Hindi legal words in the query."""
    out = []
    for w in re.findall(r"[ऀ-ॿ]+", query):
        if w in LEXICON:
            out.append(LEXICON[w])
    return " ".join(out)
