
import re

STOP_WORDS = {
    "the", "and", "for", "with", "from", "that", "this", "are", "our",
    "you", "your", "into", "about", "will", "have", "has", "their",
    "they", "can", "could", "would", "should", "a", "an", "to", "of",
    "in", "on", "at", "by", "is", "it", "as", "be", "or"
}


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    return [
        word for word in words
        if word not in STOP_WORDS and len(word) > 1
    ]


def relevance_score(interests: list[str], post_text: str) -> float:
    """Calculate baseline relevance using token overlap."""
    post_tokens = set(tokenize(post_text))

    if not post_tokens:
        return 0.0

    interest_tokens = set()

    for interest in interests:
        interest_tokens.update(tokenize(interest))

    if not interest_tokens:
        return 0.0

    overlap = len(post_tokens & interest_tokens)
    precision = overlap / len(post_tokens)
    recall = overlap / len(interest_tokens)

    if precision + recall == 0:
        return 0.0

    return round(
        2 * precision * recall / (precision + recall), 4
    )


def personalized_relevance_score(
    interests: list[str],
    post_text: str,
    feedback_examples: list[tuple[str, bool]],
) -> float:
    """Adjust relevance using the agent's previous feedback."""

    score = relevance_score(interests, post_text)
    post_tokens = set(tokenize(post_text))

    if not post_tokens:
        return 0.0

    for previous_content, useful in feedback_examples:
        previous_tokens = set(tokenize(previous_content))

        if not previous_tokens:
            continue

        union = post_tokens | previous_tokens

        if not union:
            continue

        similarity = len(post_tokens & previous_tokens) / len(union)

        if useful:
            score += 0.15 * similarity
        else:
            score -= 0.20 * similarity

    return round(max(0.0, min(1.0, score)), 4)


def has_spam_signals(content: str) -> bool:
    lowered = content.lower().strip()

    links = re.findall(r"https?://\S+", lowered)
    words = tokenize(content)

    repeated = any(
        len(word) > 8 and len(set(word)) == 1
        for word in words
    )

    excessive_exclamations = content.count("!") > 5

    excessive_repetition = (
        len(words) >= 10 and len(set(words)) / len(words) < 0.4
    )

    return (
        len(links) > 3
        or repeated
        or excessive_exclamations
        or excessive_repetition
    )
