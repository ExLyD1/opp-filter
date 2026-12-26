"""
The fixed tag vocabulary.

This is the load-bearing piece of the whole cost architecture. Matching a post
to a user is free *only* because both sides of the comparison speak this exact
vocabulary: the extractor tags posts from it, the profile parser tags users
from it, and the matcher is then a set intersection in Postgres rather than an
LLM call.

Two rules that must never be broken:

1. The SAME block of text goes into both the extraction prompt and the profile
   prompt. If they drift, posts and users stop speaking the same language and
   matching silently degrades to noise.
2. Model output is validated against SLUGS and unknown tags are dropped. A
   model inventing `startup_accelerator` when the tag is `accelerator` would
   otherwise produce a tag nothing can ever match.

Changing this list means re-tagging every existing PostAnalysis. It is a
migration, not a config tweak -- bump TAXONOMY_VERSION when you do.
"""

TAXONOMY_VERSION = 1
VERTICAL = "opportunities"

# slug -> (Ukrainian label for the UI, English gloss for the model)
TAGS: dict[str, tuple[str, str]] = {
    # What field is it about
    "entrepreneurship": ("Підприємництво", "founding and running your own venture"),
    "startups": ("Стартапи", "startup ecosystem, founders, early-stage companies"),
    "business": ("Бізнес і менеджмент", "business administration, management, strategy"),
    "leadership": ("Лідерство", "leadership development, soft skills, public speaking"),
    "it_dev": ("Програмування та IT", "software development, programming, engineering"),
    "data_ai": ("Дані та ШІ", "data science, machine learning, artificial intelligence"),
    "design": ("Дизайн", "graphic, product, UX/UI design"),
    "marketing": ("Маркетинг", "marketing, advertising, PR, communications"),
    "finance": ("Фінанси", "finance, economics, accounting, investment"),
    "engineering": ("Інженерія", "mechanical, civil, electrical engineering, robotics"),
    "science": ("Наука", "scientific research, academia, STEM research"),
    "medicine": ("Медицина", "medicine, healthcare, biology, life sciences"),
    "law_politics": ("Право і політика", "law, public policy, politics, governance"),
    "media": ("Медіа і журналістика", "journalism, media production, content"),
    "arts": ("Мистецтво і культура", "visual arts, music, theatre, literature, culture"),
    "sports": ("Спорт", "sports, athletics, physical activity"),
    "environment": ("Екологія", "environment, climate, sustainability"),
    "social_impact": (
        "Волонтерство і соціальні проєкти",
        "volunteering, charity, humanitarian and social work",
    ),
    "education": ("Освіта і викладання", "teaching, pedagogy, education systems"),
    "languages": ("Вивчення мов", "language learning, speaking clubs, translation"),
    # What kind of thing is it
    "hackathon": ("Хакатон", "hackathon, datathon, game jam, build-in-a-weekend event"),
    "competition": ("Конкурс", "competition, contest, olympiad, case championship"),
    "scholarship": ("Стипендія", "scholarship or tuition funding for study"),
    "grant": ("Грант", "grant or funding for a project or venture"),
    "internship": ("Стажування", "internship or traineeship, paid or unpaid"),
    "job": ("Робота", "paid employment, part-time or full-time position"),
    "exchange": ("Обмін і навчання за кордоном", "exchange programme, study abroad"),
    "conference": ("Конференція і форум", "conference, forum, summit, networking event"),
    "camp": ("Табір", "multi-day camp, retreat, or residential programme"),
    "course": ("Курс", "course, bootcamp, training programme, school"),
    "mentorship": ("Менторство", "mentorship or coaching programme"),
    "accelerator": ("Акселератор", "accelerator, incubator, venture programme"),
}

SLUGS: frozenset[str] = frozenset(TAGS)


def validate_tags(raw: object) -> list[str]:
    """
    Keep only known slugs, deduplicated, order preserved.

    Everything the model returns passes through here. Silently dropping an
    invented tag is correct: a tag nothing can match is worse than no tag.
    """
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            continue
        slug = item.strip().lower()
        if slug in SLUGS and slug not in seen:
            seen.add(slug)
            out.append(slug)
    return out


def label(slug: str, lang: str = "uk") -> str:
    """Display label for a slug. English uses a short gloss."""
    entry = TAGS.get(slug)
    if not entry:
        return slug
    if lang == "en":
        return slug.replace("_", " ")
    return entry[0]


def prompt_block() -> str:
    """
    The taxonomy as it appears in prompts.

    Identical text for extraction and profile parsing -- that identity is what
    makes the two sides comparable. It is also static, which makes it the part
    of the system prompt worth marking with cache_control.
    """
    lines = [f"- {slug}: {gloss}" for slug, (_, gloss) in TAGS.items()]
    return "\n".join(lines)


def as_rows() -> dict:
    """Serialisable form stored in the taxonomies table."""
    return {
        slug: {"label_uk": label_uk, "gloss": gloss}
        for slug, (label_uk, gloss) in TAGS.items()
    }
