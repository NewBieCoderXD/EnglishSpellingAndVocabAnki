#!/usr/bin/env python3
"""Inspect and validate the vocabulary data spread over cards/words/.

cards/schema.yaml declares `files: ["words/*.yaml"]`, so the builder itself
concatenates the per-letter files in sorted order — there is no generated
aggregate file. This script is the reading/QA side of that layout:

    python3 tools/words.py check                 # YAML + fields + synonym coverage + placement
    python3 tools/words.py extract assumption    # print one entry, verbatim
    python3 tools/words.py list                  # counts per file and per deck component
    python3 tools/words.py sentences             # every SynonymsV2 card, right and wrong sentences
    python3 tools/words.py lint                  # flag mechanical substitution breakage (a/an, prepositions)

`check` also enforces the one convention the builder cannot: an entry lives in
the file matching its own initial letter, so a word never drifts into the wrong
file as the deck grows.
"""

import argparse
import re
import sys
import textwrap
from collections import Counter
from pathlib import Path

try:
    import yaml
except ImportError:
    # This venv was built for python3.12; if the system only has a newer
    # interpreter, the pyyaml C extension is unusable but its pure-Python
    # fallback works, so put the venv's site-packages on the path.
    for _p in sorted((Path(__file__).resolve().parent.parent / "tools/.venv").glob("lib/python*/site-packages")):
        sys.path.insert(0, str(_p))
    import yaml

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "cards"
PARTS = CARDS / "words"
GLOB = "words/*.yaml"
ENTRY_RE = re.compile(r"^  - word: (?P<word>.*)$")

REQUIRED = [
    "word",
    "ipa",
    "pos",
    "tip",
    "definition",
    "example",
    "synonyms",
    "syn_pos",
    "syn_example",
]


def part_files():
    return sorted(CARDS.glob(GLOB))


def parse_file(path):
    """Return the records of one part file, plus its verbatim text blocks."""
    text = path.read_text(encoding="utf-8")
    records = yaml.safe_load(text)["words"]
    lines = text.split("\n")
    starts = [i for i, line in enumerate(lines) if ENTRY_RE.match(line)]
    blocks = [
        lines[s : (starts[n + 1] if n + 1 < len(starts) else len(lines))]
        for n, s in enumerate(starts)
    ]
    return records, blocks


def letter_of(word):
    first = word.strip().lower()[:1]
    return first if "a" <= first <= "z" else "_"


def all_entries():
    """Yield (path, records, blocks) for every part file, in build order."""
    for path in part_files():
        records, blocks = parse_file(path)
        yield path, records, blocks


def cmd_check(args):
    files = part_files()
    if not files:
        print(f"FAIL no part files match {GLOB}")
        sys.exit(1)

    problems = []
    counts = Counter()
    total = 0

    for path, records, blocks in all_entries():
        if len(records) != len(blocks):
            problems.append(f"{path.name}: parsed {len(records)} records but found {len(blocks)} entries")
            continue
        total += len(records)
        for record, block in zip(records, blocks):
            word = record.get("word", "<unnamed>")
            counts[word] += 1
            if not isinstance(word, str) or not word.strip():
                problems.append(f"{path.name}: an entry has no word")
                continue
            if word != ENTRY_RE.match(block[0]).group("word").strip():
                problems.append(f"{word}: entry text does not match the parsed record")

            expected = letter_of(word)
            if path.stem != expected:
                problems.append(f"{word}: sits in {path.name}, which should hold '{expected}' words")

            missing = [f for f in REQUIRED if f not in record]
            if missing:
                problems.append(f"{word}: missing required field(s) {', '.join(missing)}")

            notes = record.get("syn_notes") or {}
            near = record.get("syn_near") or []
            avoid = dict(record.get("syn_avoid") or {})
            ctxs = record.get("syn_examples") or []
            for ctx in ctxs:
                if not ctx.get("the"):
                    problems.append(f"{word}: a syn_example has no `the` sentence")
                syns = ctx.get("syns") or []
                if not syns:
                    problems.append(f"{word}: a syn_example accepts no synonym")
                if not isinstance(syns, list):
                    problems.append(f"{word}: a syn_example has a non-list syns")
                    continue
                if "avoid" in ctx and not isinstance(ctx["avoid"], dict):
                    problems.append(f"{word}: a syn_example has a non-mapping avoid")
                    continue
                ctx_avoid = ctx.get("avoid") or {}
                colloc = (ctx.get("collocation") or "").strip()
                if colloc:
                    if colloc.lower() not in (ctx.get("the") or "").lower():
                        problems.append(f"{word}: collocation {colloc!r} is not in the sentence")
                    if not find_token(colloc, word.lower()):
                        problems.append(f"{word}: collocation {colloc!r} does not contain {word!r}")
                sentence = ctx["the"].lower().replace(".", "").split() if ctx.get("the") else []
                for syn in syns:
                    if " " not in syn and syn.lower() in sentence:
                        problems.append(f"{word}: accepted {syn!r} is already printed in its sentence")
                    if syn not in notes:
                        problems.append(f"{word}: accepted {syn!r} has no syn_notes gloss")
                avoid.update(ctx_avoid)
                accepted = set(syns) | set(ctx.get("types") or [])
                overlap_near = accepted & set(near)
                if overlap_near:
                    problems.append(
                        f"{word}: accepted in a context but also in syn_near: "
                        f"{', '.join(sorted(overlap_near))}"
                    )
                overlap_ctx_avoid = accepted & set(ctx_avoid)
                if overlap_ctx_avoid:
                    problems.append(
                        f"{word}: accepted in a context but also in that context's avoid: "
                        f"{', '.join(sorted(overlap_ctx_avoid))}"
                    )
                accepted_heads = {s.split()[0] for s in accepted if s.split()}
                accepted_heads |= set(ctx.get("syns_heads") or [])
                for syn in record.get("synonyms") or []:
                    if syn not in accepted and syn not in accepted_heads and syn not in avoid:
                        problems.append(
                            f"{word}: rejected synonym {syn!r} has no reason "
                            f"(syn_avoid or a per-context avoid)"
                        )
            for syn in near:
                if syn not in avoid:
                    problems.append(f"{word}: syn_near {syn!r} has no reject reason")
            for syn in avoid:
                if syn not in (record.get("synonyms") or []) and syn not in near:
                    problems.append(f"{word}: syn_avoid {syn!r} is never rejected")

    dupes = sorted(w for w, n in counts.items() if n > 1)
    if dupes:
        print(f"note: {len(dupes)} word(s) appear more than once: {', '.join(dupes)}")

    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        print(f"\n{len(problems)} problem(s)")
        sys.exit(1)
    print(f"ok: {total} entries in {len(files)} files, {len(counts)} words, all checks pass")


def cmd_list(args):
    total = 0
    for path, records, blocks in all_entries():
        lines = sum(len(b) for b in blocks)
        n = len(records)
        total += n
        print(f"  {path.relative_to(ROOT)}: {n} {'entry' if n == 1 else 'entries'}, {lines} lines")
    print(f"  total: {total} entries in {len(part_files())} files")

    comps = Counter()
    contexts = 0
    for _, records, _ in all_entries():
        for record in records:
            for comp in record.get("components") or []:
                comps[comp] += 1
            contexts += len(record.get("syn_examples") or [])
    print(f"  entries: {total}")
    for comp, n in comps.most_common():
        print(f"  {comp}: {n} entries")
    print(f"  contexts (SynonymsV2 cards): {contexts}")


def dedupe(seq):
    seen = set()
    out = []
    for item in seq:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def role_of(lemma, token):
    """Describe how `token` inflects `lemma` (plural, suffix, plain...)."""
    lt = token.lower()
    if lt == lemma:
        return ("plain", "")
    if lt.startswith(lemma):
        return ("suffix", lt[len(lemma):])
    if lemma.endswith("y") and lt.endswith("ies") and lt == lemma[:-1] + "ies":
        return ("plural", "ies")
    for suf in ("ing", "ed", "es", "s"):
        if lt == lemma + suf:
            return ("plural" if suf in ("es", "s") else "suffix", suf)
    return ("plain", "")


def apply_role(word, role):
    """Inflect `word` the same way the card's sentence inflects its target."""
    kind, extra = role
    if kind == "plain" or not extra:
        return word
    if kind == "plural" or extra in ("es", "s"):
        if word.endswith("y"):
            return word[:-1] + "ies"
        if word.endswith(("s", "ch", "sh", "x", "z")):
            return word + "es"
        return word + "s"
    return word + extra


def find_token(sentence, lemma):
    """Locate the card's target word in the sentence, inflected or not."""
    for m in re.finditer(r"[A-Za-z]+(?:['\u2019][A-Za-z]+)?", sentence):
        if m.group().lower() == lemma or role_of(lemma, m.group())[0] != "plain":
            return m
    return None


def locate_target(sentence, record, ctx):
    """Return (match, role) for the span the learner must replace.

    A per-context `collocation` (e.g. "good at") is matched as one fixed phrase,
    so the whole thing is underlined and blanked; otherwise the headword is
    matched and its inflection is reported so inflected answers can follow it.
    """
    colloc = (ctx.get("collocation") or "").strip()
    if colloc:
        m = re.search(
            r"(?<![A-Za-z])" + re.escape(colloc) + r"(?![A-Za-z])",
            sentence,
            re.IGNORECASE,
        )
        return m, ("plain", "")
    lemma = record["word"].lower()
    m = find_token(sentence, lemma)
    if not m:
        return None, None
    return m, role_of(lemma, m.group())


def substitute_at(sentence, match, word):
    rendered = word
    if match.group()[:1].isupper():
        rendered = rendered[:1].upper() + rendered[1:]
    tail = sentence[match.end():]
    if " " in word.strip():
        last = word.strip().split()[-1].lower()
        if last in PREPOSITIONS:
            # A phrasal synonym ("add to") already carries the sentence's
            # preposition ("contribute to X" -> "add to X"), so drop the copy.
            tail = re.sub(rf"^(\s+){re.escape(last)}\b", "", tail, count=1)
    return sentence[: match.start()] + rendered + tail


def fill_reason(text, indent):
    return textwrap.fill(
        re.sub(r"\s+", " ", text or "").strip(),
        width=96,
        initial_indent=indent,
        subsequent_indent=indent,
    )


def card_id(record, n):
    tag = record.get("syn_id") or record.get("word")
    return f"synv2-{tag}-{n}"


def print_context(ctx, record, n):
    sentence = (ctx.get("the") or "").strip()
    syns = ctx.get("syns") or []
    types = ctx.get("types") or []
    accepted = set(syns) | set(types)
    accepted_heads = {s.split()[0] for s in accepted if s.split()}
    accepted_heads |= set(ctx.get("syns_heads") or [])
    synonyms = record.get("synonyms") or []
    near = record.get("syn_near") or []
    ctx_avoid = ctx.get("avoid") or {}
    syn_avoid = record.get("syn_avoid") or {}
    syn_notes = record.get("syn_notes") or {}

    print(f"  Card {n} ({card_id(record, n)}): {sentence}")

    match, role = locate_target(sentence, record, ctx)
    if match is None:
        print("    !! target word not found in the sentence")
        return
    accepted_forms = {apply_role(s, role).lower() for s in syns} | {t.lower() for t in types}

    print("    RIGHT — accepted:")
    shown = set()
    for syn in syns:
        form = apply_role(syn, role)
        shown.add(form.lower())
        gloss = syn_notes.get(syn)
        print(f"      {form}")
        print(f"        → {substitute_at(sentence, match, form)}")
        print(f"          {gloss}" if gloss else "          !! no syn_notes gloss")
    for t in types:
        if t.lower() in shown:
            continue
        shown.add(t.lower())
        gloss_key = next(
            (s for s in syn_notes if apply_role(s, role).lower() == t.lower()), None
        )
        print(f"      {t}")
        print(f"        → {substitute_at(sentence, match, t)}")
        print(
            f"          {syn_notes.get(gloss_key)}"
            if gloss_key
            else "          !! no syn_notes gloss"
        )

    rejects = dedupe(
        [w for w in synonyms if w not in accepted and w not in accepted_heads]
        + [w for w in near if w not in accepted and w not in accepted_heads]
        + [w for w in ctx_avoid if w not in accepted and w not in accepted_heads]
    )
    if rejects:
        print("    WRONG — rejected:")
    for word in rejects:
        reason = ctx_avoid.get(word) or syn_avoid.get(word)
        form = apply_role(word, role)
        if form.lower() in accepted_forms:
            print(f"      {word}")
            print(f"        → {substitute_at(sentence, match, word)}")
            print(f"          (!) {form} is accepted — the rejection covers only {word}")
        else:
            print(f"      {form}")
            print(f"        → {substitute_at(sentence, match, form)}")
        if reason:
            print(fill_reason(reason, "          "))
        else:
            print("          !! no reject reason")


def cmd_sentences(args):
    target = args.word.lower() if args.word else None
    printed = 0
    for _, records, _ in all_entries():
        for record in records:
            word = record.get("word")
            if not word:
                continue
            if target and word.lower() != target:
                continue
            ctxs = record.get("syn_examples") or []
            if not ctxs:
                continue
            if printed:
                print()
            print(f"{word} {record.get('syn_pos', '')}".rstrip())
            for n, ctx in enumerate(ctxs, 1):
                print_context(ctx, record, n)
            printed += 1
    if not printed:
        raise SystemExit(f"no synonym cards for {args.word!r}" if target else "no synonym cards found")


PREPOSITIONS = {
    "in", "on", "at", "to", "of", "for", "with", "by", "from", "into", "about",
    "over", "under", "after", "before", "up", "down", "out", "off", "upon",
    "onto", "within", "without", "against", "among", "between", "through",
    "during", "toward", "towards", "across", "behind", "beyond", "beside",
    "despite", "except", "inside", "outside", "past", "since", "than", "via",
    "per", "as", "like", "than",
}

# Letter-based stand-ins for the a/an sound rule; good enough to flag for a human.
_AN_BY_LETTER = ("hour", "honest", "honor", "honour", "heir")
_A_BY_LETTER = ("uni", "use", "usu", "utili", "union", "united", "univer",
                "unique", "unit", "uniform", "user", "eu", "one", "once")


def needs_an(word):
    w = word.strip().lower()
    if not w:
        return False
    if w[0] in "aeiou":
        return not w.startswith(_A_BY_LETTER)
    return w.startswith(_AN_BY_LETTER)


def prep_runs(text):
    """Count adjacent word pairs that are both prepositions (e.g. 'to to').

    Hyphenated compounds stay one token, so 'up-to-date' is not read as 'up to'
    doubling a following preposition, while 'built-in in' still trips it.
    """
    words = re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", text.lower())
    return sum(
        1
        for a, b in zip(words, words[1:])
        if a.split("-")[-1] == b.split("-")[0] and a.split("-")[-1] in PREPOSITIONS
    )


def lint_context(ctx, record):
    """Warnings for one SynonymsV2 context: an accepted answer that, once
    substituted for the target, breaks the sentence (wrong a/an, doubled
    preposition). Rejected words are skipped: the card says they do not fit."""
    sentence = (ctx.get("the") or "").strip()
    match, role = locate_target(sentence, record, ctx)
    if not match:
        return []
    before = sentence[: match.start()]
    art = re.search(r"(?i)\b(a|an)\s+$", before)
    syns = ctx.get("syns") or []
    types = ctx.get("types") or []
    out = []
    for word in dedupe([(w, "syn") for w in syns] + [(w, "type") for w in types]):
        form = word[0] if word[1] == "type" else apply_role(word[0], role)
        label = word[0]
        if art and needs_an(form) != (art.group(1).lower() == "an"):
            out.append(
                ("accepted", label, f'article: “{art.group(1)} {form}..." should be '
                 f'{"an" if needs_an(form) else "a"} {form}')
            )
        if prep_runs(substitute_at(sentence, match, form)) > prep_runs(sentence):
            out.append(
                ("accepted", label, f"preposition: {form!r} doubles a preposition already in the sentence")
            )
    return out


def cmd_lint(args):
    total = 0
    for _, records, _ in all_entries():
        for record in records:
            for n, ctx in enumerate(record.get("syn_examples") or [], 1):
                for label, word, detail in lint_context(ctx, record):
                    print(f"{card_id(record, n)}: {label} {word!r}: {detail}")
                    total += 1
    if not total:
        print("OK no mechanical substitution problems found")
    else:
        print(f"\n{total} warning(s) across the SynonymsV2 cards")
        sys.exit(1)


def cmd_extract(args):
    needle = args.word.lower()
    hits = []
    for path, records, blocks in all_entries():
        for record, block in zip(records, blocks):
            hits.append((path, record.get("word", ""), block))

    exact = [h for h in hits if h[1].lower() == needle]
    loose = [h for h in hits if needle in h[1].lower() and h not in exact]
    chosen = exact or loose
    if not chosen:
        raise SystemExit(f"no entry matching {args.word!r}")
    if not exact and not args.all:
        print(f"# {len(loose)} partial matches: {', '.join(h[1] for h in loose)}", file=sys.stderr)
    for path, word, block in chosen:
        if args.paths:
            print(f"# {path.relative_to(ROOT)}")
        print("\n".join(block))
        if len(chosen) > 1:
            print()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="validate YAML, fields, synonym coverage and file placement").set_defaults(func=cmd_check)
    sub.add_parser("list", help="counts per file and per deck component").set_defaults(func=cmd_list)

    p_sent = sub.add_parser(
        "sentences",
        help="dump every SynonymsV2 card as right (accepted) and wrong (rejected) sentences",
    )
    p_sent.add_argument("word", nargs="?", help="only this word (case-insensitive)")
    p_sent.set_defaults(func=cmd_sentences)

    p_lint = sub.add_parser(
        "lint",
        help="flag substitutions that break the sentence (wrong a/an, doubled prepositions)",
    )
    p_lint.set_defaults(func=cmd_lint)

    p_extract = sub.add_parser("extract", help="print the entries for one word, verbatim")
    p_extract.add_argument("word")
    p_extract.add_argument("--all", action="store_true", help="print partial matches too")
    p_extract.add_argument("--paths", action="store_true", help="prefix each entry with its file")
    p_extract.set_defaults(func=cmd_extract)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()