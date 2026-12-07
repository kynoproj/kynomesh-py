# AI Agent Directives

## Contribution Requirements

- **Be brief.** Code comments, commit messages, PR descriptions and issues
  should be short, plain English, and read the way an experienced maintainer
  writes by hand. Reviewer time and agent context windows are limited.
  - Write short, direct sentences with one idea each, subject first.
  - Use the real identifiers from the code. Don't coin new names, and avoid noun
    stacks like "the store-wide pin-lock pre-flight".
  - Prefer verbs to abstract nouns: "evicts" instead of "performs eviction".
  - Say each thing once. Don't restate the diff, open with "This PR …" or "This
    commit …", or repeat the same explanation in several comments.
  - Explain why only when the code doesn't make it obvious, in a clause or a
    line.
  - Avoid:
    - em-dashes, and chains of semicolons
    - headings, bold, or test plans in commit messages
    - epigrams and contrast pairs, like "X, not Y" or "So treat ENOENT as what
      it is."
    - numbers added for color, like "measured at a flat 51ms"
    - giving code motives or editorializing about it, like "wants", "decides",
      "is responsible for", "lands", "owns", or "X is what makes Y". Plain
      active voice is fine: "the reaper collects" is how Go doc comments read.
    - filler words: load-bearing, footgun, surfaced, robust, comprehensive,
      seamless, leverage
    - "No behavior change" unless the diff is a pure refactor
    - long sentences that pile up clauses, or put the subject after a long
      lead-in

- **Semantic PR Titles:** You must use Semantic Pull Request formatting for your
  PR title. Valid prefixes are:
  - `ci:` - Updates or improvements for the Continuous Integration workflows
  - `fix:` - Bug fixes
  - `feat:` - New features
  - `test:` - Addition of tests to the code base, or improvements of existing
    ones
  - `docs:` - Documentation improvements
  - `chore:` - Internals, build processes, unit tests, etc.
  - `refactor:` - Refactoring of the code base, without adding new features or
    fixing bugs
  - `revert:` - Reverts a previous commit
