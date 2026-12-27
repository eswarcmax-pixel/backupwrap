# Technology registry

`frontend/src/lib/technologyResolver.js` is the list itself. Rules:

- Only a value the backup server reports as a platform, type or operating system is resolved.
  Host and job names are never used.
- A version number is kept apart: "Windows Server 2025" is Windows, version 2025.
- "S3-compatible" is generic object storage, not Amazon.
- Anything not listed is "Unknown technology".

To add one: add a line with its id, label, category and lower-case aliases, then run
`node --test frontend/tests/technologyResolver.test.mjs`.
