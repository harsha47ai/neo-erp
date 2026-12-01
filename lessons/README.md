# Lessons

Each lesson teaches one concept from the [learning path](../docs/learning-path.md) and applies it inside Neo ERP.

## Lessons so far

| # | Lesson | What you build |
| --- | --- | --- |
| 01 | [Creating production-grade agents](01-production-grade-agents/) | A sales and inventory app with an order desk agent: scoped tools, limits, approvals, audit trail, offline tests |

## Folder layout

Every lesson folder follows the same template:

```
lessons/
  NN-lesson-name/
    README.md     # concept guide
    code/         # working code
    exercise.md   # hands-on exercise
```

- **`README.md` — concept guide.** What the concept is, why it matters to a business, how it is built in Neo ERP, and the trade-offs. Plain English first, code second.
- **`code/`** — the working code for the lesson. It should run on its own or against the Neo ERP core services, with setup steps in the guide.
- **`exercise.md`** — a short task to try yourself, with hints and what "done" looks like.

## Naming

- Use a two-digit part number and a short, lowercase, hyphenated name, for example `04-tool-use-and-mcp`.
- When a part has several lessons, add a letter: `04a-agents-vs-workflows`, `04b-design-patterns`.

## Starting a new lesson

Copy the template:

```bash
cp -r lessons/_template lessons/NN-lesson-name
```

Then fill in the three files. Keep examples generic: fictional companies, sample data, no real customer information.
