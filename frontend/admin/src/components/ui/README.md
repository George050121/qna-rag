# `frontend/admin/src/components/ui/`

Small presentational primitives (`Button`, `Badge`, `Card` with
`CardHeader`/`CardContent`, `Input`, `Textarea`) in the shadcn/ui style. They
hold no state, and callers can override their Tailwind classes through
`className` (merged with `cn()` from `../../lib/utils`).

This directory is a **byte-for-byte copy** of
`frontend/student/src/components/ui/` and `frontend/staff/src/components/ui/`.
See [`frontend/student/src/components/ui/README.md`](../../../../student/src/components/ui/README.md)
for the variants each component supports.

In the admin pages, `Button size="sm" variant="outline"` is used for row
actions (edit, Roster, revoke). On the roster list, `variant="default"` versus
`outline` shows whether an entry is Inactive or Active.

The same notes apply here: colors come only from the semantic tokens in
`src/index.css` / `tailwind.config.ts`, and any change has to be copied to the
other two apps.
