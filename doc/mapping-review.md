# Human-readable mapping review

Reconciliation can find an Intention node and a Reality symbol with the same normalized name and
structural type. That narrows the search; it does not prove they have the same responsibility or
that the implementation satisfies the intent.

Run the read-only review before any identity marker is written:

```powershell
uv run dag-tool mapping review `
  --project-path X:\absolute\project `
  --intent-id <guid>
```

The default output is a human decision brief in this order:

1. **What is intended:** responsibility, approval state, confidence, acceptance criteria, and named
   relationships to other Intention nodes.
2. **What exists:** exact class, function, module or agent definition, source location, docstring, bases, public API,
   and bounded test functions that contain an exact symbol reference.
3. **What was established:** unique structural and source-location facts.
4. **What still needs human judgment:** responsibility equivalence, behavioral evidence, each
   unverified acceptance criterion, and open Intent IR ambiguities.
5. **Decision choices:** approve, reject, or defer. Defer is the default.
6. **Audit metadata:** GUIDs and the digest needed by the approval command.

Related tests are discovery aids, not behavioral proof. Mapping approval means only “this exact
source symbol is the canonical implementation identity for this Intention node.” It does not approve
the Intent IR, close ambiguities, or mark acceptance criteria as satisfied.

Use JSON only for automation or complete evidence inspection:

```powershell
uv run dag-tool mapping review `
  --project-path X:\absolute\project `
  --intent-id <guid> `
  --format json
```

The evidence digest binds the full reviewed Intent semantics, the exact candidate source hash, the
human decision brief, and displayed related-test evidence. The approval command regenerates the
review under lock and rejects changed evidence.

## What can be mapped

| Reality observes | Mapped to | The receipt goes stale when |
| --- | --- | --- |
| A Python, TypeScript or JavaScript class or function | That definition | The definition changes |
| A Python, TypeScript or JavaScript module | The whole file | Anything in the file changes |
| An agent definition under `.agents/agents/` | The whole file | Anything in the file changes |

The Intention node must have the same type as the candidate. If the type is
wrong, move the node back to review, change it with
`dag-tool node update --type`, and have it approved again. A file can
hold a receipt for each requirement it implements. Linking one doesn't make the
others stale. A module receipt goes at the top of the file. It needs a docstring, an import or
other code below it, because a marker directly above a definition claims that
definition instead.

Moving the file, or renaming the class or function, makes the receipt stale. The
marker travels with the code, so `dag-tool mapping receipt review` shows the old
and the new path or name, and a named approver decides whether it is still the
same implementation. The receipt keeps the original approval.

In an agent definition, the receipt is two YAML comments above the first
frontmatter key, so the values the host reads don't change.

## What Reality does not observe

Directories, data files, systems and containers never become Reality nodes with
a source location, so nodes of those kinds can't be mapped. This is a permanent
limit, not missing work:

- A directory or a data file existing says nothing about whether the software
  does what the node asks for. The code that reads and writes it does, and that
  code can be mapped.
- A system or a container is a boundary around many files. No single source
  location is its implementation.

Classify such a node as `framework_tooling_drift`, and state the requirement on
the component that does the work.

Of the relationships, Reality observes two: what contains what, and which module
imports which. Imports are resolved only within the project. A `depends_on` that
starts or ends at a class, function or agent is not observed, and neither are
`calls`, `reads` and the other types. An import belongs to its file, so it can't
say which class in the file needs it. This is a permanent limit too; classify
such a relationship as `framework_tooling_drift`.

Modules may import each other in a circle. Reality reports the circle, and
`dag-tool validate --reality` accepts it. An Intention DAG still can't have one.
