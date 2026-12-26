"""
Multi-Language Interview Transcription & Translation Service.
=============================================================
Supports multi-language speech recognition locales (English, Hindi, Hinglish,
Tamil, Telugu, Bengali, etc.), normalizes common code-mixed phrases (e.g., Hinglish),
and produces a side-by-side "said vs. meant" comparison with clarity-loss feedback.
"""

import re
from typing import Any, Dict, List

SUPPORTED_TRANSCRIPTION_LANGUAGES: Dict[str, str] = {
    "en-US": "English (US)",
    "en-IN": "English (India)",
    "hi-IN": "Hindi / Hinglish",
    "ta-IN": "Tamil / Tanglish",
    "te-IN": "Telugu",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
}

# Common Hinglish / code-mixed filler & connector normalization
HINGLISH_PHRASE_MAP: Dict[str, str] = {
    "matlab": "meaning",
    "basically": "essentially",
    "toh": "so",
    "aur": "and",
    "lekin": "but",
    "kyunki": "because",
    "jaise ki": "for example",
    "samajh lo": "consider that",
    "kaafi": "quite",
    "bahut": "very",
    "humne": "we",
    "maine": "I",
    "kiya tha": "implemented",
    "banaya tha": "built",
    "use kiya": "used",
    "resolve kiya": "resolved",
    "issue aaya tha": "an issue occurred",
}


def analyze_and_translate_transcript(
    transcript: str,
    source_language: str = "hi-IN",
) -> Dict[str, Any]:
    """
    Normalizes code-mixed or regional interview transcripts into clear English,
    returning side-by-side 'said' vs 'meant' text and clarity-loss feedback.
    """
    original = (transcript or "").strip()
    if not original:
        return {
            "original_text": "",
            "translated_text": "",
            "source_language": source_language,
            "code_mixing_detected": False,
            "detected_phrases": [],
            "clarity_losses": [],
            "clarity_feedback": "No spoken transcript provided.",
        }

    translated = original
    detected_phrases: List[str] = []
    for src_phrase, eng_equiv in HINGLISH_PHRASE_MAP.items():
        pattern = re.compile(rf"\b{re.escape(src_phrase)}\b", re.IGNORECASE)
        if pattern.search(translated):
            detected_phrases.append(src_phrase)
            translated = pattern.sub(eng_equiv, translated)

    code_mixing_detected = len(detected_phrases) > 0 or source_language != "en-US"
    clarity_losses: List[str] = []

    if detected_phrases:
        clarity_losses.append(
            f"Code-mixed terms ({', '.join(detected_phrases[:4])}) may sound informal in formal English interviews."
        )
    if re.search(r"\b(uh|um|like|you know|matlab)\b", original, re.IGNORECASE):
        clarity_losses.append(
            "Conversational fillers can dilute technical precision; replace them with direct action verbs."
        )
    if not clarity_losses:
        clarity_feedback = "No significant clarity loss detected between your spoken phrasing and English meaning."
    else:
        clarity_feedback = " ".join(clarity_losses)

    return {
        "original_text": original,
        "translated_text": translated,
        "source_language": source_language,
        "code_mixing_detected": code_mixing_detected,
        "detected_phrases": detected_phrases,
        "clarity_losses": clarity_losses,
        "clarity_feedback": clarity_feedback,
    }
