"""AI surrealist quote generator and SVG renderer."""

from quote.ai_quote import (
    API_BUDGET_FLOOR, API_BUDGET_TIERS, API_STRIDE_FLOOR, API_STRIDE_TIERS,
    ARCHIVE_PATH, FALLBACK_QUOTES, GROQ_AVAILABLE, GROQ_MODELS,
    GROQ_MODELS_URL, GROQ_PRIMARY_WEIGHT, GROQ_URL, HISTORY_PROMPT_LIMIT,
    MAX_ARCHIVE, MAX_FILL_BATCH, MIN_ARCHIVE, OPENROUTER_MAX_TOKENS,
    OPENROUTER_URL, OUTPUT_REF, STYLE, SYSTEM_PROMPT, USER_PROMPT,
    api_generate_chance, call_provider, card_from_svg, choose_quote,
    comparable_quote, fetch_ai_quote, generate_stride_hours, load_archive,
    main, parse_quote_payload, render_quote_svg, tokenize_quote,
)
