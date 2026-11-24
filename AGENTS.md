# Agent instructions

## Word cards (`cards/words/*.yaml`)

- Keep `syn_example` example-shaped: a short phrase or quoted sentence with a brief tag, e.g. `'"There was a sharp rise in sales" — noun usage: the + rise.'` Never rewrite it into an explanation or meta-commentary.
- Put acceptability contrasts and reject reasons in `syn_avoid`, per-context `avoid`, or `syn_nuance` — not in `syn_example`, `example`, or `definition`.
- When changing which synonyms are accepted, edit only the relevant `syns`/`avoid` lists and their reasons; leave example fields as examples.
