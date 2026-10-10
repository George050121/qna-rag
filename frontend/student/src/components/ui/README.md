# `frontend/student/src/components/ui/`

Small presentational primitives in the shadcn/ui style. They hold no state and
make no API calls. Each one wraps a native element, applies Tailwind classes,
and lets callers override them through `className`. Classes are merged with
`cn()` from `../../lib/utils`, so a caller's class wins over a conflicting
default.

| File | Exports | Variants |
|---|---|---|
| `button.tsx` | `Button` | `variant`: `default` (indigo), `outline`, `ghost`, `destructive`; `size`: `sm`, `md`, `lg`. Disabled buttons fade and ignore clicks. |
| `badge.tsx` | `Badge` | `default` (indigo), `success` (emerald), `warning` (amber), `outline`. Used for OPEN/CLOSED status, categories and author role. |
| `card.tsx` | `Card`, `CardHeader`, `CardContent` | No variants; header and content only add padding. |
| `input.tsx` | `Input` | Text input with the shared dark styling. |
| `textarea.tsx` | `Textarea` | Multi-line version of `Input`. |

## Notes

- **Colors are hardcoded for a dark theme.** Classes like `bg-slate-800`,
  `border-slate-700`, `text-slate-200` and `bg-indigo-600` are written
  directly into each component. There are no semantic tokens (such as
  `bg-surface` or `text-muted`), so a light theme isn't possible without
  editing every file. Pages also use raw palette classes inline, not only
  these components. T8 (semantic color tokens and a light/dark toggle) has to
  change both.
- **Copies exist in the other apps.** `frontend/staff/src/components/ui/` and
  `frontend/admin/src/components/ui/` are byte-for-byte identical to this
  directory. Nothing is shared between apps, so a change here has to be
  repeated in the other two.
