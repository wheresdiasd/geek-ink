"""Transparent character matching and user-pinnable artist suggestion engine."""

from __future__ import annotations

import re

from geek_ink.catalog import Catalog, CatalogError
from geek_ink.domain import (
    ArtistMatch,
    ArtistMatchBreakdown,
    ArtistSelection,
    ArtistStyleProfile,
    ArtistWork,
    CharacterMatch,
    CharacterSpec,
    Placement,
    TattooIdea,
    Universe,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_PAREN_RE = re.compile(r"\(([^)]+)\)")

_GENERIC_WORDS = frozenset(
    {
        "a",
        "accent",
        "across",
        "action",
        "against",
        "an",
        "and",
        "angle",
        "arm",
        "around",
        "art",
        "as",
        "at",
        "back",
        "background",
        "behind",
        "beneath",
        "beside",
        "between",
        "blade",
        "bold",
        "bust",
        "by",
        "calf",
        "chest",
        "clean",
        "color",
        "colors",
        "colour",
        "composition",
        "contrast",
        "crisp",
        "deep",
        "design",
        "detail",
        "details",
        "dynamic",
        "edge",
        "edges",
        "effect",
        "effects",
        "element",
        "elements",
        "eye",
        "eyes",
        "face",
        "fine",
        "flash",
        "flow",
        "for",
        "forearm",
        "foreground",
        "frame",
        "framed",
        "framing",
        "from",
        "full",
        "glow",
        "graphic",
        "high",
        "in",
        "ink",
        "into",
        "is",
        "it",
        "key",
        "layer",
        "layered",
        "light",
        "lighting",
        "limb",
        "line",
        "lines",
        "linework",
        "low",
        "mass",
        "masses",
        "mode",
        "mood",
        "moody",
        "motif",
        "motifs",
        "near",
        "negative",
        "of",
        "on",
        "one",
        "onto",
        "or",
        "outer",
        "over",
        "palette",
        "panel",
        "panels",
        "pattern",
        "patterns",
        "piece",
        "placement",
        "pop",
        "pose",
        "raised",
        "raw",
        "rich",
        "rim",
        "scale",
        "shading",
        "shadow",
        "shadows",
        "sharp",
        "sheet",
        "shoulder",
        "side",
        "silhouette",
        "skin",
        "sleeve",
        "soft",
        "space",
        "spot",
        "style",
        "tattoo",
        "texture",
        "textures",
        "the",
        "thigh",
        "three",
        "through",
        "tight",
        "to",
        "tone",
        "tones",
        "toward",
        "towards",
        "two",
        "under",
        "upper",
        "with",
        "work",
    }
)

_COLOR_STOPWORDS = frozenset({"dark", "light", "pale", "deep", "bright", "muted", "soft", "warm"})

# Keep bare "stitch" out of patch synonyms so Disney's Stitch does not match embroidery.
_STYLE_SYNONYM_GROUPS: dict[str, tuple[str, ...]] = {
    "gritty": ("gritty", "grit", "distressed", "distress", "raw", "rough", "dry-brush", "scratchy"),
    "comic": ("comic", "comics", "graphic novel", "graphic-novel", "superhero", "ben-day", "nib"),
    "halftone": ("halftone", "halftones", "screentone", "dot-matrix", "ben-day"),
    "chiaroscuro": (
        "chiaroscuro",
        "spot-black",
        "spot black",
        "noir",
        "crosshatch",
        "crosshatching",
    ),
    "anime": ("anime", "shonen", "otaku", "otattoo", "cel-shaded", "cel"),
    "manga": ("manga", "seinen", "speed lines", "speed-lines", "screentone"),
    "watercolor": ("watercolor", "watercolour", "wash", "washes", "splatter", "drips"),
    "fine_line": (
        "fine-line",
        "fine line",
        "fineline",
        "single-needle",
        "single needle",
        "micro",
        "delicate",
    ),
    "woodcut": ("woodcut", "woodblock", "linocut", "bookplate", "ukiyo-e"),
    "engraving": ("engraving", "engraved", "copperplate", "etching", "burin", "hatching"),
    "sticker": ("sticker", "decal", "die-cut", "peel-off", "vinyl"),
    "patch": ("patch", "patches", "embroidered", "embroidery", "stitched", "woven", "merrowed"),
    "pixel": ("pixel", "pixel-art", "8-bit", "16-bit", "sprite", "sprites", "dithering"),
    "realism": ("realism", "realistic", "hyper-realistic", "photorealistic", "photographic"),
    "dark": ("dark", "grimdark", "gothic", "macabre", "brooding", "apocalyptic"),
    "horror": ("horror", "eerie", "haunting", "demonic", "horror-beauty", "horror-cute"),
    "pastel": ("pastel", "pastels", "dusty", "storybook", "cozy", "dreamy"),
    "kawaii": ("kawaii", "cute", "chibi", "glitter", "magical-girl", "magical girl"),
    "ghibli": ("ghibli", "miyazaki", "meadow", "portal", "scenic"),
    "geometric": ("geometric", "geometry", "polygon", "faceted", "low-poly", "color-block"),
    "traditional": (
        "traditional",
        "neo-traditional",
        "american-traditional",
        "irezumi",
        "old-school",
    ),
}

_UNIVERSE_CATEGORY_AFFINITY: dict[str, dict[str, float]] = {
    "comics": {
        "comic_pop_culture": 0.90,
        "specialty_dark_fantasy": 0.45,
        "anime_manga": 0.35,
        "video_games_ghibli": 0.25,
    },
    "sci_fi": {
        "comic_pop_culture": 0.85,
        "specialty_dark_fantasy": 0.70,
        "video_games_ghibli": 0.35,
        "anime_manga": 0.25,
    },
    "animation": {
        "video_games_ghibli": 0.85,
        "comic_pop_culture": 0.60,
        "anime_manga": 0.45,
        "specialty_dark_fantasy": 0.35,
    },
    "video_games": {
        "video_games_ghibli": 0.90,
        "anime_manga": 0.65,
        "specialty_dark_fantasy": 0.55,
        "comic_pop_culture": 0.40,
    },
    "anime": {
        "anime_manga": 0.95,
        "video_games_ghibli": 0.50,
        "specialty_dark_fantasy": 0.45,
        "comic_pop_culture": 0.30,
    },
    "fantasy": {
        "specialty_dark_fantasy": 0.95,
        "comic_pop_culture": 0.55,
        "video_games_ghibli": 0.55,
        "anime_manga": 0.30,
    },
}

_PLACEMENT_TERMS: dict[Placement, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "forearm": (
        ("forearm", "forearms"),
        ("arm", "arms", "limb", "limbs", "wrist", "vertical", "narrow", "flat"),
    ),
    "upper_arm_sleeve": (
        ("sleeve", "sleeves", "upper arm", "upper-arm", "full arm", "full-arm", "bicep", "biceps"),
        ("arm", "arms", "shoulder", "wrap", "panoramic", "limb", "limbs"),
    ),
    "calf": (
        ("calf", "calves"),
        ("leg", "legs", "ankle", "ankles", "cylindrical", "vertical", "limb", "limbs"),
    ),
    "shoulder_blade": (
        ("shoulder blade", "shoulder", "shoulders", "back", "backs"),
        ("flat", "broad", "panel", "chest", "crest"),
    ),
    "chest": (
        ("chest", "torso", "torsos"),
        ("broad", "flat", "symmetrical", "emblem", "centered"),
    ),
    "thigh": (
        ("thigh", "thighs"),
        ("leg", "legs", "broad", "large", "vertical", "panel"),
    ),
}

_COLOR_MODE_TERMS: dict[str, tuple[str, ...]] = {
    "duotone_accent": (
        "duotone",
        "spot-black",
        "spot black",
        "one defiant",
        "single hue",
        "focal hue",
        "selective",
        "optional",
        "accent",
        "accents",
        "crimson",
        "vermilion",
        "scarlet",
        "red",
    ),
    "pure_blackwork": (
        "blackwork",
        "pure black",
        "carbon black",
        "zero color",
        "no color",
        "woodcut",
        "engraving",
        "etching",
    ),
    "black_and_grey": (
        "black and grey",
        "black-and-grey",
        "black & grey",
        "black and gray",
        "grey wash",
        "gray wash",
        "monochrome",
        "greyscale",
        "grayscale",
        "charcoal",
    ),
    "neon": ("neon", "electric", "acid", "cyberpunk", "bioluminescent"),
    "pastel": ("pastel", "pastels", "dusty", "storybook", "baby blue", "lavender", "mint"),
    "full_color": (
        "full color",
        "full-color",
        "saturated",
        "vibrant",
        "colorful",
        "vivid",
        "jewel",
        "prism",
        "bright",
    ),
}

_WEIGHT_STYLE_MOOD = 0.45
_WEIGHT_UNIVERSE = 0.25
_WEIGHT_PLACEMENT = 0.15
_WEIGHT_COLOR = 0.15


def _strip_apostrophes(text: str) -> str:
    return text.lower().replace("'", "").replace("\u2019", "")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(_strip_apostrophes(text))


def _normalize_phrase(text: str) -> str:
    return " ".join(_tokenize(text))


def _compact_ngrams(tokens: list[str], max_n: int = 4) -> set[str]:
    grams: set[str] = set()
    limit = len(tokens)
    for start in range(limit):
        buf = ""
        for end in range(start, min(limit, start + max_n)):
            buf += tokens[end]
            grams.add(buf)
    return grams


def _phrase_in_text(phrase: str, normalized_text: str, raw_lower: str) -> bool:
    clean = phrase.lower().strip()
    if not clean:
        return False
    if ("-" in clean or "&" in clean) and re.search(
        rf"(?<!\w){re.escape(clean)}(?!\w)", raw_lower
    ):
        return True
    norm_phrase = _normalize_phrase(clean)
    if not norm_phrase:
        return False
    return bool(re.search(rf"(?<!\w){re.escape(norm_phrase)}(?!\w)", normalized_text))


def _build_character_aliases(character: CharacterSpec) -> list[str]:
    raw_aliases: list[str] = [
        character.id.replace("_", " "),
        character.name,
    ]
    for match in _PAREN_RE.findall(character.name):
        raw_aliases.append(match)
    without_parens = _PAREN_RE.sub(" ", character.name)
    raw_aliases.append(without_parens)

    expanded: list[str] = []
    for alias in raw_aliases:
        expanded.append(alias)
        if "/" in alias:
            expanded.extend(part.strip() for part in alias.split("/") if part.strip())

    seen: set[str] = set()
    result: list[str] = []
    for alias in expanded:
        norm = _normalize_phrase(alias)
        if norm and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def _alias_matches_prompt(
    alias: str,
    prompt_norm: str,
    prompt_compact_grams: set[str],
) -> bool:
    if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", prompt_norm):
        return True
    compact = alias.replace(" ", "")
    return len(compact) >= 5 and compact in prompt_compact_grams


def _distinctive_tokens(items: list[str], *, exclude_color_words: bool = False) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        for tok in _tokenize(item):
            if len(tok) < 3 or tok in _GENERIC_WORDS:
                continue
            if exclude_color_words and tok in _COLOR_STOPWORDS:
                continue
            if tok not in seen:
                seen.add(tok)
                result.append(tok)
    return result


def _score_character(
    character: CharacterSpec,
    universe: Universe,
    prompt_norm: str,
    prompt_tokens: set[str],
    prompt_compact_grams: set[str],
) -> tuple[float, list[str]]:
    score = 0.0
    matched: list[str] = []

    aliases = _build_character_aliases(character)
    matched_alias = next(
        (
            alias
            for alias in sorted(aliases, key=len, reverse=True)
            if _alias_matches_prompt(alias, prompt_norm, prompt_compact_grams)
        ),
        None,
    )
    if matched_alias is not None:
        score += 10.0
        matched.append(f"name:{matched_alias}")

    universe_aliases = _build_universe_aliases(universe)
    matched_universe = next(
        (
            alias
            for alias in sorted(universe_aliases, key=len, reverse=True)
            if _alias_matches_prompt(alias, prompt_norm, prompt_compact_grams)
        ),
        None,
    )
    if matched_universe is not None:
        score += 2.5
        matched.append(f"universe:{matched_universe}")

    motif_tokens = _distinctive_tokens(character.visual_motifs + character.iconic_props)
    for tok in motif_tokens:
        if tok in prompt_tokens:
            score += 1.2
            matched.append(f"motif:{tok}")

    color_tokens = _distinctive_tokens(character.color_cues, exclude_color_words=True)
    for tok in color_tokens:
        if tok in prompt_tokens:
            score += 0.5
            matched.append(f"color:{tok}")

    return round(score, 4), matched


def _build_universe_aliases(universe: Universe) -> list[str]:
    candidates = [universe.id.replace("_", " "), universe.name]
    seen: set[str] = set()
    result: list[str] = []
    for item in candidates:
        norm = _normalize_phrase(item)
        if norm and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def match_character(idea: TattooIdea, catalog: Catalog) -> CharacterMatch:
    """Match a tattoo idea prompt against catalog characters with transparent weights."""
    prompt_tokens_list = _tokenize(idea.prompt)
    prompt_norm = " ".join(prompt_tokens_list)
    prompt_tokens = set(prompt_tokens_list)
    prompt_compact_grams = _compact_ngrams(prompt_tokens_list)

    best_character: CharacterSpec | None = None
    best_universe: Universe | None = None
    best_score = -1.0
    best_terms: list[str] = []

    for universe in catalog.universes:
        for character in universe.characters:
            score, terms = _score_character(
                character,
                universe,
                prompt_norm,
                prompt_tokens,
                prompt_compact_grams,
            )
            if score > best_score:
                best_score = score
                best_character = character
                best_universe = universe
                best_terms = terms

    if best_character is None or best_universe is None or best_score <= 0.0:
        fallback_universe = catalog.universes[0]
        fallback_character = fallback_universe.characters[0]
        return CharacterMatch(
            character=fallback_character,
            universe=fallback_universe,
            score=0.0,
            matched_terms=[],
            rationale=(
                f"No catalog signals matched prompt; fell back to {fallback_character.name} "
                f"({fallback_universe.name})."
            ),
        )

    rationale = (
        f"Matched {best_character.name} ({best_universe.name}) with score {best_score:.2f} "
        f"from {', '.join(best_terms[:6])}."
    )
    return CharacterMatch(
        character=best_character,
        universe=best_universe,
        score=best_score,
        matched_terms=best_terms,
        rationale=rationale,
    )


def _artist_primary_text(artist: ArtistStyleProfile) -> tuple[str, str]:
    raw = " ".join([*artist.specialties, artist.style_dna.substyle]).lower()
    return _normalize_phrase(raw), raw


def _artist_full_text(artist: ArtistStyleProfile) -> tuple[str, str]:
    dna = artist.style_dna
    raw = " ".join(
        [
            *artist.specialties,
            dna.substyle,
            dna.linework,
            dna.shading,
            dna.color_palette,
            dna.composition,
            dna.negative_space,
            dna.contrast_notes,
            dna.skin_flow_notes,
            artist.inspiration_notes,
        ]
    ).lower()
    return _normalize_phrase(raw), raw


_STYLE_VOCAB_TOKENS = frozenset(
    tok for terms in _STYLE_SYNONYM_GROUPS.values() for term in terms for tok in _tokenize(term)
)


def _score_style_mood(
    prompt_norm: str,
    prompt_lower: str,
    prompt_tokens: set[str],
    character_match: CharacterMatch,
    artist: ArtistStyleProfile,
) -> tuple[float, list[str]]:
    primary_norm, primary_raw = _artist_primary_text(artist)
    full_norm, full_raw = _artist_full_text(artist)
    full_tokens = set(_tokenize(full_raw))
    primary_tokens = set(_tokenize(primary_raw))

    active_groups = [
        group
        for group, terms in _STYLE_SYNONYM_GROUPS.items()
        if any(_phrase_in_text(term, prompt_norm, prompt_lower) for term in terms)
    ]

    signals: list[str] = []
    if active_groups:
        group_total = 0.0
        for group in active_groups:
            terms = _STYLE_SYNONYM_GROUPS[group]
            primary_hits = sum(
                1 for term in terms if _phrase_in_text(term, primary_norm, primary_raw)
            )
            full_hits = sum(1 for term in terms if _phrase_in_text(term, full_norm, full_raw))
            if primary_hits > 0 and full_hits >= 2:
                group_score = 1.0
            elif primary_hits > 0:
                group_score = 0.85
            elif full_hits >= 2:
                group_score = 0.75
            elif full_hits == 1:
                group_score = 0.60
            else:
                group_score = 0.0
            if group_score > 0.0:
                signals.append(f"style:{group}")
            group_total += group_score
        group_avg = group_total / len(active_groups)
    else:
        group_avg = 0.0

    # Exclude character/universe identity words and non-style motif nouns (e.g. "stitch", "strands")
    # so subject descriptors do not hijack style scoring.
    excluded_tokens: set[str] = set()
    for alias in (
        *_build_character_aliases(character_match.character),
        *_build_universe_aliases(character_match.universe),
    ):
        excluded_tokens.update(_tokenize(alias))
    for matched_term in character_match.matched_terms:
        _, _, raw_term = matched_term.partition(":")
        for tok in _tokenize(raw_term):
            if tok not in _STYLE_VOCAB_TOKENS:
                excluded_tokens.add(tok)

    direct_prompt_tokens = {
        tok
        for tok in prompt_tokens
        if len(tok) >= 4 and tok not in _GENERIC_WORDS and tok not in excluded_tokens
    }
    if direct_prompt_tokens:
        direct_hits = sorted(direct_prompt_tokens & full_tokens)
        primary_direct_hits = direct_prompt_tokens & primary_tokens
        direct_score = min(
            1.0,
            (len(direct_hits) + 0.5 * len(primary_direct_hits))
            / max(2.0, float(len(direct_prompt_tokens))),
        )
        for tok in direct_hits:
            marker = f"term:{tok}"
            if marker not in signals:
                signals.append(marker)
    else:
        direct_score = 0.0

    combined = min(1.0, 0.80 * group_avg + 0.20 * direct_score) if active_groups else direct_score
    return round(combined, 4), signals


def _score_universe_affinity(
    character_match: CharacterMatch,
    artist: ArtistStyleProfile,
    works: list[ArtistWork] | None,
) -> tuple[float, list[str]]:
    universe = character_match.universe
    character = character_match.character
    category_map = _UNIVERSE_CATEGORY_AFFINITY.get(universe.category, {})
    score = category_map.get(artist.category, 0.30)
    signals: list[str] = [f"category:{artist.category}"]

    artist_norm, artist_raw = _artist_full_text(artist)
    universe_aliases = _build_universe_aliases(universe)
    if any(_phrase_in_text(alias, artist_norm, artist_raw) for alias in universe_aliases):
        score += 0.10
        signals.append(f"artist_universe:{universe.id}")

    char_aliases = _build_character_aliases(character)
    if any(
        _phrase_in_text(alias, artist_norm, artist_raw)
        and (alias != "stitch" or "disney" in artist_norm)
        for alias in char_aliases
    ):
        score += 0.10
        signals.append(f"artist_character:{character.id}")

    if works:
        artist_works = [work for work in works if work.artist_id == artist.id]
        if any(character.id in work.character_tags for work in artist_works):
            score += 0.15
            signals.append(f"portfolio_character:{character.id}")
        elif any(universe.id in work.universe_tags for work in artist_works):
            score += 0.08
            signals.append(f"portfolio_universe:{universe.id}")

    return round(min(1.0, score), 4), signals


def _score_placement_scale(
    placement: Placement,
    artist: ArtistStyleProfile,
) -> tuple[float, list[str]]:
    primary_terms, secondary_terms = _PLACEMENT_TERMS[placement]
    combined_raw = f"{artist.style_dna.skin_flow_notes} {artist.style_dna.composition}".lower()
    combined_norm = _normalize_phrase(combined_raw)

    primary_hits = [
        term for term in primary_terms if _phrase_in_text(term, combined_norm, combined_raw)
    ]
    secondary_hits = [
        term for term in secondary_terms if _phrase_in_text(term, combined_norm, combined_raw)
    ]

    if primary_hits:
        score = min(1.0, 0.80 + 0.10 * min(2, len(secondary_hits)))
        return round(score, 4), [f"placement:{primary_hits[0]}"]
    if secondary_hits:
        score = min(0.70, 0.45 + 0.10 * len(secondary_hits))
        return round(score, 4), [f"placement_fit:{secondary_hits[0]}"]
    return 0.25, []


def _score_color_mode(
    prompt_norm: str,
    prompt_lower: str,
    artist: ArtistStyleProfile,
) -> tuple[float, list[str]]:
    active_modes = [
        mode
        for mode, terms in _COLOR_MODE_TERMS.items()
        if any(_phrase_in_text(term, prompt_norm, prompt_lower) for term in terms)
    ]
    if not active_modes:
        return 0.5, []

    artist_raw = (
        f"{artist.style_dna.color_palette} {artist.style_dna.shading} {artist.style_dna.substyle}"
    ).lower()
    artist_norm = _normalize_phrase(artist_raw)

    # Prefer duotone_accent when the prompt pairs accent/duotone/spot-black with a red cue.
    if "duotone_accent" in active_modes and "full_color" in active_modes:
        active_modes = [m for m in active_modes if m != "full_color"]

    matched_modes: list[str] = []
    mode_total = 0.0
    for mode in active_modes:
        hits = sum(
            1 for term in _COLOR_MODE_TERMS[mode] if _phrase_in_text(term, artist_norm, artist_raw)
        )
        if hits >= 2:
            mode_score = 1.0
        elif hits == 1:
            mode_score = 0.70
        else:
            mode_score = 0.10
        if hits > 0:
            matched_modes.append(f"color_mode:{mode}")
        mode_total += mode_score

    return round(mode_total / len(active_modes), 4), matched_modes


def _score_artist(
    idea: TattooIdea,
    character_match: CharacterMatch,
    artist: ArtistStyleProfile,
    works: list[ArtistWork] | None,
) -> ArtistMatch:
    prompt_lower = _strip_apostrophes(idea.prompt)
    prompt_tokens_list = _tokenize(idea.prompt)
    prompt_norm = " ".join(prompt_tokens_list)
    prompt_tokens = set(prompt_tokens_list)

    style_mood, style_signals = _score_style_mood(
        prompt_norm, prompt_lower, prompt_tokens, character_match, artist
    )
    universe_affinity, universe_signals = _score_universe_affinity(character_match, artist, works)
    placement_scale, placement_signals = _score_placement_scale(idea.placement, artist)
    color_mode, color_signals = _score_color_mode(prompt_norm, prompt_lower, artist)

    total = round(
        _WEIGHT_STYLE_MOOD * style_mood
        + _WEIGHT_UNIVERSE * universe_affinity
        + _WEIGHT_PLACEMENT * placement_scale
        + _WEIGHT_COLOR * color_mode,
        4,
    )
    breakdown = ArtistMatchBreakdown(
        style_mood_score=style_mood,
        universe_affinity_score=universe_affinity,
        placement_scale_score=placement_scale,
        color_mode_score=color_mode,
        total_score=total,
    )
    signals = [*style_signals, *universe_signals, *placement_signals, *color_signals]
    rationale = (
        f"{artist.name} scored {total:.4f} "
        f"(style={style_mood:.2f}, universe={universe_affinity:.2f}, "
        f"placement={placement_scale:.2f}, color={color_mode:.2f})."
    )
    return ArtistMatch(
        artist=artist,
        breakdown=breakdown,
        matched_signals=signals,
        rationale=rationale,
    )


def suggest_artists(
    idea: TattooIdea,
    character_match: CharacterMatch,
    catalog: Catalog,
    works: list[ArtistWork] | None = None,
    top_k: int = 3,
) -> list[ArtistMatch]:
    """Score all catalog artists on 4 transparent signals and return the top-k matches."""
    if top_k < 1:
        raise ValueError("top_k must be at least 1")
    scored = [_score_artist(idea, character_match, artist, works) for artist in catalog.artists]
    scored.sort(key=lambda match: (-match.breakdown.total_score, match.artist.id))
    return scored[:top_k]


def resolve_artist_selection(
    idea: TattooIdea,
    character_match: CharacterMatch,
    catalog: Catalog,
    works: list[ArtistWork] | None = None,
    top_k: int = 3,
) -> ArtistSelection:
    """Resolve the active artist selection while always returning top-k suggestions."""
    if not catalog.artists:
        raise CatalogError(
            "No artist style profiles are configured in catalog/artists.json. "
            "Add at least one artist profile before running artist matching."
        )
    suggestions = suggest_artists(idea, character_match, catalog, works=works, top_k=top_k)
    if idea.pinned_artist_id is not None:
        pinned_artist = catalog.get_artist(idea.pinned_artist_id)
        pinned_match = _score_artist(idea, character_match, pinned_artist, works)
        return ArtistSelection(
            selected=pinned_match,
            pinned=True,
            suggestions=suggestions,
        )
    return ArtistSelection(
        selected=suggestions[0],
        pinned=False,
        suggestions=suggestions,
    )
