# Agent instructions

## Word cards (`cards/words/*.yaml`)

- Keep `syn_example` example-shaped: a short phrase or quoted sentence with a brief tag, e.g. `'"There was a sharp rise in sales" — noun usage: the + rise.'` Never rewrite it into an explanation or meta-commentary.
- Put acceptability contrasts and reject reasons in `syn_avoid`, per-context `avoid`, or `syn_nuance` — not in `syn_example`, `example`, or `definition`.
- Keep `syn_nuance` and word-level `syn_avoid` context-free: describe the family or the word in general, never one card's sentence. Do not name nouns or actors from an example, refer to "this frame", "the first/second frame" or "the deck", or say which synonyms fit a particular context. Counts such as "all three/five" must refer to the whole family in `synonyms`, not to a subset picked by a context. Put sentence-specific contrasts and reasons in that context's `avoid` map.
- When changing which synonyms are accepted, edit only the relevant `syns`/`avoid` lists and their reasons; leave example fields as examples.
