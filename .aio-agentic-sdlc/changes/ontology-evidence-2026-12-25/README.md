# Cross-language Ontology Portability evidence, 2026-12-25

Both criteria of Cross-language Ontology Portability (`15302505`) are met, so
their evidence is recorded in one go. The node is mapped to the
`TypeScriptParser` class. It is complete and leaves the diff.

## What the owner decided

On 2026-12-25 the owner accepted the seven node types and eight edge types as
language-neutral, on a decision card
(`cmsg_01H6h6R14w6V5U5ujGndShfc8BQPF7cHGqkrpHjQJQqoRy`). That is the
`review:ontology-boundary` record.

The mapping to `TypeScriptParser` is a recommendation by Claude, recorded in
his name under his 2026-12-22 instruction to go with such recommendations
(`cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf`). He didn't review it
individually.

## Weak matches, stated plainly

- "Portable" is proven for Python and TypeScript only, and on one small
  fixture project. A third language could still need a new type.
- TypeScript interfaces, type aliases, enums and declaration files are left
  out of the graph. They can't be mapped.
