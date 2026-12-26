"""AI programming quote generator and SVG renderer."""

from quote.ai_quote import (
    ARCHIVE_PATH, FALLBACK_QUOTES, GROQ_AVAILABLE, GROQ_MODELS, GROQ_URL,
    MIN_ARCHIVE, NEW_QUOTE_CHANCE, NON_ENGLISH_ROTATE_CHANCE, OPENROUTER_URL,
    OUTPUT_REF, STYLE, SYSTEM_PROMPT, TARGET_LANGUAGES, USER_PROMPT,
    call_provider, card_from_svg, choose_quote, comparable_quote,
    fetch_ai_quote, load_archive, main, parse_quote_payload,
    pick_target_language, render_quote_svg, tokenize_quote,
)
