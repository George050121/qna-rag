# `frontend/staff/src/components/ui/`

Small presentational primitives (`Button`, `Badge`, `Card` with
`CardHeader`/`CardContent`, `Input`, `Textarea`) in the shadcn/ui style. They
hold no state, and callers can override their Tailwind classes through
`className` (merged with `cn()` from `../../lib/utils`).

This directory is a **byte-for-byte copy** of `frontend/student/src/components/ui/`
(and of the admin app's). See
[`frontend/student/src/components/ui/README.md`](../../../../student/src/components/ui/README.md)
for the variants each component supports.

The staff app uses two variants that the student pages don't:
- `Button size="sm" variant="outline"` for **Close thread / Reopen**,
  **Mark verified** and the category delete button.
- `Button variant="default"` for an answer that is already verified, so the
  button stays highlighted.

The same notes apply here: colors come only from the semantic tokens in
`src/index.css` / `tailwind.config.ts`, and any change has to be copied to the
other two apps.
